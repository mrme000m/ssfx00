"""
Price Broadcasting Service

Fetches live prices from broker APIs and broadcasts them via WebSocket
for real-time risk calculation updates in the frontend.
"""
import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

from backend.api.ws import ws_manager
from backend.schemas.ws_events import WSEventType
from backend.services.price_data import PriceDataService

logger = logging.getLogger(__name__)


class PriceBroadcaster:
    """
    Broadcasts real-time price updates via WebSocket.
    
    Subscribes to common trading symbols and pushes updates to connected
    clients for live risk calculation and position monitoring.
    """
    
    def __init__(self, update_interval: float = 1.0):
        """
        Initialize price broadcaster.
        
        Args:
            update_interval: Seconds between price updates (default 1.0)
        """
        self.update_interval = update_interval
        self.price_service = PriceDataService()
        self.subscribed_symbols: set[str] = set()
        self.last_prices: Dict[str, Dict[str, float]] = {}
        self._running = False
        self._task: Optional[asyncio.Task] = None
    
    async def subscribe(self, symbol: str) -> None:
        """Add symbol to broadcast list and subscribe to live feed."""
        symbol_upper = symbol.upper()
        self.subscribed_symbols.add(symbol_upper)
        
        # Subscribe to live price feed
        from backend.services.live_price_fetcher import live_price_fetcher
        await live_price_fetcher.subscribe_symbol(symbol_upper)
        
        logger.info(f"Subscribed to price updates for {symbol_upper}")
    
    async def unsubscribe(self, symbol: str) -> None:
        """Remove symbol from broadcast list and unsubscribe from live feed."""
        symbol_upper = symbol.upper()
        self.subscribed_symbols.discard(symbol_upper)
        
        # Unsubscribe from live price feed
        from backend.services.live_price_fetcher import live_price_fetcher
        await live_price_fetcher.unsubscribe_symbol(symbol_upper)
        
        logger.info(f"Unsubscribed from price updates for {symbol_upper}")
    
    async def start(self) -> None:
        """Start broadcasting price updates."""
        if self._running:
            logger.warning("Price broadcaster already running")
            return
        
        self._running = True
        self._task = asyncio.create_task(self._broadcast_loop())
        logger.info("Price broadcaster started")
    
    async def stop(self) -> None:
        """Stop broadcasting price updates."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Price broadcaster stopped")
    
    async def _broadcast_loop(self) -> None:
        """Main broadcast loop - fetches and broadcasts prices."""
        while self._running:
            try:
                if self.subscribed_symbols and ws_manager.active_count > 0:
                    await self._fetch_and_broadcast()
                await asyncio.sleep(self.update_interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in price broadcast loop: {e}")
                await asyncio.sleep(self.update_interval)
    
    async def _fetch_and_broadcast(self) -> None:
        """Fetch prices for all subscribed symbols and broadcast."""
        for symbol in self.subscribed_symbols:
            try:
                # Fetch current price (bid/ask)
                price_data = await self._get_price(symbol)
                
                if price_data:
                    # Check if price changed (avoid spam)
                    if self._price_changed(symbol, price_data):
                        await ws_manager.broadcast(
                            WSEventType.PRICE_UPDATE,
                            {
                                "symbol": symbol,
                                "bid": price_data["bid"],
                                "ask": price_data["ask"],
                                "mid": (price_data["bid"] + price_data["ask"]) / 2,
                                "spread": price_data["ask"] - price_data["bid"],
                                "timestamp": datetime.now(timezone.utc).isoformat(),
                            }
                        )
                        self.last_prices[symbol] = price_data
            except Exception as e:
                logger.error(f"Failed to fetch price for {symbol}: {e}")
    
    async def _get_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """
        Fetch current bid/ask price for symbol from live broker API.
        
        Uses AggregatedPriceFetcher to get real-time prices from:
        - cTrader API (primary for cTrader accounts)
        - MetaAPI (primary for MT4/MT5 accounts)
        
        Falls back to alternative source if primary fails.
        """
        from backend.services.live_price_fetcher import live_price_fetcher
        
        try:
            # Fetch live price from broker
            price = await live_price_fetcher.get_price(symbol)
            
            if price:
                return price
            
            # If no live price available, log warning
            logger.warning(f"No live price available for {symbol}")
            return None
            
        except Exception as e:
            logger.error(f"Failed to fetch live price for {symbol}: {e}")
            return None
    
    def _price_changed(self, symbol: str, new_price: Dict[str, float]) -> bool:
        """
        Check if price changed significantly from last broadcast.
        
        Avoids spamming WebSocket with identical prices.
        """
        if symbol not in self.last_prices:
            return True
        
        last = self.last_prices[symbol]
        
        # Check if bid or ask changed by at least 1 pip
        pip_threshold = self._get_pip_threshold(symbol)
        
        bid_changed = abs(new_price["bid"] - last["bid"]) >= pip_threshold
        ask_changed = abs(new_price["ask"] - last["ask"]) >= pip_threshold
        
        return bid_changed or ask_changed
    
    def _get_pip_threshold(self, symbol: str) -> float:
        """Get minimum price change to trigger broadcast (1 pip)."""
        if "JPY" in symbol:
            return 0.01  # JPY pairs
        elif "XAU" in symbol or "GOLD" in symbol:
            return 0.10  # Gold
        elif "XAG" in symbol or "SILVER" in symbol:
            return 0.01  # Silver
        else:
            return 0.0001  # Standard forex


# Global singleton instance
price_broadcaster = PriceBroadcaster(update_interval=1.0)


# Helper functions for easy integration
async def start_price_broadcasting() -> None:
    """Start the global price broadcaster."""
    await price_broadcaster.start()


async def stop_price_broadcasting() -> None:
    """Stop the global price broadcaster."""
    await price_broadcaster.stop()


async def subscribe_to_symbol(symbol: str) -> None:
    """Subscribe to price updates for a symbol."""
    await price_broadcaster.subscribe(symbol)


async def unsubscribe_from_symbol(symbol: str) -> None:
    """Unsubscribe from price updates for a symbol."""
    await price_broadcaster.unsubscribe(symbol)
