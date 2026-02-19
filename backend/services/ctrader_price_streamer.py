"""
cTrader Event-Driven Price Streamer

Subscribes to ProtoOASpotEvent for real-time price updates.
Much more efficient than polling - prices are pushed from broker.
Broadcasts price updates via WebSocket for frontend consumption.
"""
import asyncio
import logging
from typing import Dict, Optional, Set
from datetime import datetime, timezone

from backend.api.ws import ws_manager
from backend.schemas.ws_events import WSEventType

logger = logging.getLogger(__name__)


class CTraderPriceStreamer:
    """
    Event-driven price streamer using cTrader ProtoOASpotEvent.
    
    Subscribes to symbols and maintains a cache of latest prices
    updated in real-time via broker events.
    
    Broadcasts all price updates via WebSocket for frontend consumption.
    """
    
    def __init__(self):
        self.subscribed_symbols: Set[str] = set()
        self.price_cache: Dict[str, Dict[str, float]] = {}
        self.client = None
        self.running = False
        self._stream_tasks: Dict[str, asyncio.Task] = {}
        self._broadcast_enabled = True
    
    async def start(self) -> None:
        """Initialize the price streamer."""
        if self.running:
            return
        
        try:
            # Get a cTrader client
            from backend.services.ctrader_executor import ctrader_manager
            
            self.client = ctrader_manager.get_any_client()
            
            if not self.client:
                logger.warning("No cTrader client available for price streaming")
                return
            
            self.running = True
            logger.info("cTrader price streamer started")
            
        except Exception as e:
            logger.error(f"Failed to start price streamer: {e}")
    
    async def stop(self) -> None:
        """Stop the price streamer and cancel all subscriptions."""
        self.running = False
        
        # Cancel all stream tasks
        for task in self._stream_tasks.values():
            if not task.done():
                task.cancel()
        
        self._stream_tasks.clear()
        logger.info("cTrader price streamer stopped")
    
    async def subscribe(self, symbol: str, account_id: Optional[int] = None) -> None:
        """
        Subscribe to real-time price updates for symbol.
        
        Uses stream_ticks() which listens to ProtoOASpotEvent.
        Supports fuzzy matching if account_id is provided.
        """
        if not self.client:
            await self.start()
            if not self.client:
                logger.error("Cannot subscribe - no client available")
                return
        
        # Check for broker-mapped symbol if account_id is provided
        broker_symbol = symbol
        if account_id:
            from backend.models.session import AsyncSessionLocal
            from backend.models.db import SymbolInfo
            from sqlalchemy import select, and_
            
            async with AsyncSessionLocal() as db:
                stmt = select(SymbolInfo.broker_symbol).where(
                    and_(SymbolInfo.account_id == account_id, SymbolInfo.symbol == symbol.upper())
                )
                res = await db.execute(stmt)
                db_broker_symbol = res.scalar_one_or_none()
                if db_broker_symbol:
                    broker_symbol = db_broker_symbol
                    logger.info(f"PriceStreamer: using broker-mapped symbol {symbol} -> {broker_symbol}")

        if broker_symbol in self.subscribed_symbols:
            logger.debug(f"Already subscribed to {broker_symbol}")
            return
        
        try:
            # Create streaming task for this symbol (using broker name)
            task = asyncio.create_task(self._stream_symbol(broker_symbol, original_symbol=symbol))
            self._stream_tasks[broker_symbol] = task
            
            self.subscribed_symbols.add(broker_symbol)
            logger.info(f"Subscribed to ProtoOASpotEvent for {broker_symbol}")
            
        except Exception as e:
            logger.error(f"Failed to subscribe to {broker_symbol}: {e}")
    
    async def _stream_symbol(self, symbol: str, original_symbol: Optional[str] = None) -> None:
        """Background task that streams ticks for a symbol and broadcasts via WebSocket."""
        # Use the name the frontend/rest of the app expects for the cache key if provided
        cache_key = original_symbol or symbol
        
        try:
            async with self.client.market_data.stream_ticks(symbol) as stream:
                async for tick in stream:
                    # Update price cache with latest tick
                    price_data = {
                        "bid": tick.bid,
                        "ask": tick.ask,
                        "mid": (tick.bid + tick.ask) / 2,
                        "spread": tick.ask - tick.bid,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                    self.price_cache[cache_key] = price_data
                    
                    # Also update under broker name just in case
                    if cache_key != symbol:
                        self.price_cache[symbol] = price_data
                    
                    logger.debug(f"Price update: {symbol} bid={tick.bid} ask={tick.ask}")
                    
                    # Broadcast to WebSocket clients if enabled and there are connected clients
                    if self._broadcast_enabled and ws_manager.active_count > 0:
                        try:
                            # Always broadcast using the canonical (expected) symbol name
                            await ws_manager.broadcast(
                                WSEventType.PRICE_UPDATE,
                                {
                                    "symbol": cache_key,
                                    "bid": tick.bid,
                                    "ask": tick.ask,
                                    "mid": (tick.bid + tick.ask) / 2,
                                    "spread": tick.ask - tick.bid,
                                    "timestamp": price_data["timestamp"],
                                }
                            )
                        except Exception as e:
                            logger.debug(f"Failed to broadcast price update: {e}")
                    
        except asyncio.CancelledError:
            logger.info(f"Stopped streaming {symbol}")
        except Exception as e:
            logger.error(f"Error streaming {symbol}: {e}")
            # Remove from subscribed if stream fails
            self.subscribed_symbols.discard(symbol)
    
    async def unsubscribe(self, symbol: str) -> None:
        """Unsubscribe from symbol price updates."""
        if symbol not in self.subscribed_symbols:
            return
        
        # Cancel the streaming task
        if symbol in self._stream_tasks:
            task = self._stream_tasks[symbol]
            if not task.done():
                task.cancel()
            del self._stream_tasks[symbol]
        
        self.subscribed_symbols.discard(symbol)
        logger.info(f"Unsubscribed from {symbol}")
    
    def get_cached_price(self, symbol: str) -> Optional[Dict[str, float]]:
        """Get latest cached price for symbol."""
        price = self.price_cache.get(symbol)
        
        if not price:
            return None
        
        # Check if price is stale (>10 seconds)
        if 'timestamp' in price:
            # Parse the ISO string timestamp back to datetime for comparison
            from datetime import datetime as dt
            timestamp_str = price['timestamp']
            if isinstance(timestamp_str, str):
                timestamp_dt = dt.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                age = (datetime.now(timezone.utc) - timestamp_dt).total_seconds()
                if age > 10:
                    logger.warning(f"Cached price for {symbol} is stale ({age:.1f}s old)")
        
        return price


# Global instance
ctrader_price_streamer = CTraderPriceStreamer()
