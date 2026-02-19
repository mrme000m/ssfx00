"""
Live Price Fetcher

Fetches real-time bid/ask prices from broker APIs (cTrader, MetaAPI).
Replaces mock data with actual live market prices.
"""
import logging
from typing import Dict, Optional, Protocol
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class PriceFetcher(Protocol):
    """Protocol for price fetchers (cTrader, MetaAPI, etc.)."""
    
    async def get_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """
        Fetch current bid/ask price for symbol.
        
        Returns:
            {"bid": float, "ask": float} or None if unavailable
        """
        ...
    
    async def subscribe_symbol(self, symbol: str) -> None:
        """Subscribe to real-time price updates for symbol."""
        ...
    
    async def unsubscribe_symbol(self, symbol: str) -> None:
        """Unsubscribe from symbol price updates."""
        ...


class CTraderPriceFetcher:
    """
    Fetches live prices from cTrader API.
    
    Uses the ctrader-async library to get real-time spot prices.
    """
    
    def __init__(self):
        self.client = None
        self.subscribed_symbols: set[str] = set()
        self._price_cache: Dict[str, Dict[str, float]] = {}
    
    async def initialize(self, account_id: int) -> None:
        """
        Initialize cTrader client for price fetching.
        
        Args:
            account_id: Database account ID to fetch credentials from
        """
        try:
            from backend.services.ctrader_executor import ctrader_manager
            
            # Get or create client for this account
            self.client = await ctrader_manager.get_client(account_id)
            
            if not self.client:
                logger.error(f"Failed to get cTrader client for account {account_id}")
                return
            
            logger.info(f"CTrader price fetcher initialized for account {account_id}")
            
        except Exception as e:
            logger.error(f"Failed to initialize cTrader price fetcher: {e}")
            self.client = None
    
    async def get_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """
        Get current bid/ask price from cTrader event-driven cache.
        
        Uses prices cached from ProtoOASpotEvent subscriptions.
        Much faster than polling, updates in real-time.
        """
        # Use event-driven price streamer
        from backend.services.ctrader_price_streamer import ctrader_price_streamer
        
        # Get price from streamer's cache (updated by real-time events)
        price = ctrader_price_streamer.get_cached_price(symbol)
        
        if price:
            # Update local cache too
            self._price_cache[symbol] = {
                **price,
                "timestamp": datetime.now(timezone.utc)
            }
            return {"bid": price["bid"], "ask": price["ask"]}
        
        # Fallback to local cache if streamer not ready
        if symbol in self._price_cache:
            cached = self._price_cache[symbol]
            # Return cached price if recent (within last 10 seconds)
            if 'timestamp' in cached:
                # Parse the ISO string timestamp back to datetime for comparison
                timestamp_str = cached['timestamp']
                if isinstance(timestamp_str, str):
                    timestamp_dt = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                    age = (datetime.now(timezone.utc) - timestamp_dt).total_seconds()
                    if age < 10:
                        return {"bid": cached["bid"], "ask": cached["ask"]}
                else:
                    # Fallback for datetime objects
                    age = (datetime.now(timezone.utc) - cached['timestamp']).total_seconds()
                    if age < 10:
                        return {"bid": cached["bid"], "ask": cached["ask"]}
        
        logger.debug(f"No cached price for {symbol}, may need to subscribe first")
        return None
    
    async def subscribe_symbol(self, symbol: str) -> None:
        """
        Subscribe to real-time ProtoOASpotEvent updates for symbol.
        
        Uses event-driven price streamer for optimal performance.
        """
        try:
            # Subscribe via event-driven streamer
            from backend.services.ctrader_price_streamer import ctrader_price_streamer
            
            await ctrader_price_streamer.subscribe(symbol)
            
            self.subscribed_symbols.add(symbol)
            logger.info(f"Subscribed to event-driven price updates for {symbol}")
            
        except Exception as e:
            logger.error(f"Failed to subscribe to {symbol}: {e}")
    
    async def unsubscribe_symbol(self, symbol: str) -> None:
        """Unsubscribe from symbol price updates."""
        if symbol in self.subscribed_symbols:
            try:
                # Unsubscribe via event-driven streamer
                from backend.services.ctrader_price_streamer import ctrader_price_streamer
                
                await ctrader_price_streamer.unsubscribe(symbol)
                
                self.subscribed_symbols.discard(symbol)
                logger.info(f"Unsubscribed from {symbol}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe from {symbol}: {e}")


class MetaAPIPriceFetcher:
    """
    Fetches live prices from MetaAPI.
    
    Supports MT4/MT5 platforms via MetaAPI cloud service.
    """
    
    def __init__(self):
        self.connection = None
        self.account_id = None
        self.subscribed_symbols: set[str] = set()
    
    async def initialize(self, account_id: int) -> None:
        """
        Initialize MetaAPI connection.
        
        Args:
            account_id: Database account ID
        """
        try:
            from backend.services.mt_executor import metaapi_manager
            
            # Get connection for this account
            self.connection = await metaapi_manager.get_connection(account_id)
            self.account_id = account_id
            
            if not self.connection:
                logger.error(f"Failed to get MetaAPI connection for account {account_id}")
                return
            
            # Wait for connection to sync
            await self.connection.wait_synchronized()
            
            logger.info(f"MetaAPI price fetcher initialized for account {account_id}")
            
        except Exception as e:
            logger.error(f"Failed to initialize MetaAPI price fetcher: {e}")
            self.connection = None
    
    async def get_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """
        Get current bid/ask price from MetaAPI.
        """
        if not self.connection:
            logger.warning("MetaAPI connection not initialized")
            return None
        
        try:
            # Get symbol price from MetaAPI
            price = await self.connection.get_symbol_price(symbol)
            
            if not price:
                logger.warning(f"No price data for {symbol} from MetaAPI")
                return None
            
            return {
                "bid": price.bid,
                "ask": price.ask,
            }
            
        except Exception as e:
            logger.error(f"Failed to fetch price for {symbol} from MetaAPI: {e}")
            return None
    
    async def subscribe_symbol(self, symbol: str) -> None:
        """
        Subscribe to symbol (MetaAPI handles subscriptions automatically).
        """
        self.subscribed_symbols.add(symbol)
        logger.info(f"Added {symbol} to MetaAPI price watch list")
    
    async def unsubscribe_symbol(self, symbol: str) -> None:
        """Unsubscribe from symbol."""
        self.subscribed_symbols.discard(symbol)
        logger.info(f"Removed {symbol} from MetaAPI price watch list")


class AggregatedPriceFetcher:
    """
    Aggregates prices from multiple sources (cTrader, MetaAPI).
    
    Falls back to alternative sources if primary fails.
    Prioritizes based on account type.
    """
    
    def __init__(self):
        self.ctrader_fetcher: Optional[CTraderPriceFetcher] = None
        self.metaapi_fetcher: Optional[MetaAPIPriceFetcher] = None
        self.primary_source: str = "ctrader"  # or "metaapi"
    
    async def initialize(self, ctrader_account_id: Optional[int] = None, 
                        metaapi_account_id: Optional[int] = None) -> None:
        """
        Initialize price fetchers for available broker connections.
        
        Args:
            ctrader_account_id: Account ID for cTrader connection
            metaapi_account_id: Account ID for MetaAPI connection
        """
        if ctrader_account_id:
            self.ctrader_fetcher = CTraderPriceFetcher()
            await self.ctrader_fetcher.initialize(ctrader_account_id)
            self.primary_source = "ctrader"
        
        if metaapi_account_id:
            self.metaapi_fetcher = MetaAPIPriceFetcher()
            await self.metaapi_fetcher.initialize(metaapi_account_id)
            if not ctrader_account_id:
                self.primary_source = "metaapi"
        
        logger.info(f"Aggregated price fetcher initialized (primary: {self.primary_source})")
    
    async def get_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """
        Get price from primary source, fallback to secondary if needed.
        """
        # Try primary source
        if self.primary_source == "ctrader" and self.ctrader_fetcher:
            price = await self.ctrader_fetcher.get_price(symbol)
            if price:
                return price
            
            # Fallback to MetaAPI
            if self.metaapi_fetcher:
                logger.debug(f"cTrader price failed for {symbol}, trying MetaAPI")
                return await self.metaapi_fetcher.get_price(symbol)
        
        elif self.primary_source == "metaapi" and self.metaapi_fetcher:
            price = await self.metaapi_fetcher.get_price(symbol)
            if price:
                return price
            
            # Fallback to cTrader
            if self.ctrader_fetcher:
                logger.debug(f"MetaAPI price failed for {symbol}, trying cTrader")
                return await self.ctrader_fetcher.get_price(symbol)
        
        logger.warning(f"Failed to get price for {symbol} from any source")
        return None
    
    async def subscribe_symbol(self, symbol: str) -> None:
        """Subscribe to symbol on all available sources."""
        if self.ctrader_fetcher:
            await self.ctrader_fetcher.subscribe_symbol(symbol)
        if self.metaapi_fetcher:
            await self.metaapi_fetcher.subscribe_symbol(symbol)
    
    async def unsubscribe_symbol(self, symbol: str) -> None:
        """Unsubscribe from symbol on all sources."""
        if self.ctrader_fetcher:
            await self.ctrader_fetcher.unsubscribe_symbol(symbol)
        if self.metaapi_fetcher:
            await self.metaapi_fetcher.unsubscribe_symbol(symbol)


# Global instance
live_price_fetcher = AggregatedPriceFetcher()
