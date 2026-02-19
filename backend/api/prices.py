"""
Price Data API endpoints.

Provides historical and real-time price data for chart visualization.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.session import get_db
from backend.services.ctrader_executor import ctrader_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/prices", tags=["prices"], dependencies=[Depends(require_auth)])


@router.get("/{symbol}/historical")
async def get_historical_prices(
    symbol: str,
    timeframe: str = Query("5m", description="Timeframe: 1m, 5m, 15m, 1h, 4h, 1d"),
    count: int = Query(100, ge=1, le=1000, description="Number of candles"),
    account_id: int | None = Query(None, description="Account ID to fetch from"),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Get historical price data (OHLCV candles) for a symbol.
    
    Used for chart visualization. Fetches from connected broker executor.
    """
    # Map timeframe string to minutes
    timeframe_map = {
        "1m": 1,
        "5m": 5,
        "15m": 15,
        "30m": 30,
        "1h": 60,
        "4h": 240,
        "1d": 1440,
    }
    
    if timeframe not in timeframe_map:
        raise HTTPException(
            status_code=400, 
            detail=f"Invalid timeframe. Must be one of: {', '.join(timeframe_map.keys())}"
        )
    
    # If account_id provided, use that executor
    # Otherwise, try to find any active cTrader executor
    executor = None
    
    if account_id:
        executor = ctrader_manager.get_executor(account_id)
    else:
        # Find first active executor
        active_accounts = ctrader_manager.active_accounts
        if active_accounts:
            executor = ctrader_manager.get_executor(active_accounts[0])
    
    if not executor or not executor.connected:
        # Fallback: Generate synthetic data
        logger.warning(f"No active executor for historical data, generating synthetic for {symbol}")
        candles = generate_synthetic_candles(symbol, timeframe_map[timeframe], count)
        
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "count": len(candles),
            "data": candles,
            "synthetic": True,
        }
    
    try:
        # Fetch from cTrader
        # Note: This requires ctrader-async library to support historical data fetching
        # For now, we'll generate synthetic data as placeholder
        
        # TODO: Implement actual historical data fetching when ctc library supports it
        # candles = await executor.get_historical_data(symbol, timeframe_map[timeframe], count)
        
        candles = generate_synthetic_candles(symbol, timeframe_map[timeframe], count)
        
        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "count": len(candles),
            "data": candles,
            "synthetic": True,  # Set to False when using real data
        }
        
    except Exception as e:
        logger.error(f"Failed to fetch historical data for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch historical data: {str(e)}")


@router.get("/{symbol}/current")
async def get_current_price(
    symbol: str,
    account_id: int | None = Query(None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Get current bid/ask price for a symbol.
    """
    executor = None
    
    if account_id:
        executor = ctrader_manager.get_executor(account_id)
    else:
        active_accounts = ctrader_manager.active_accounts
        if active_accounts:
            executor = ctrader_manager.get_executor(active_accounts[0])
    
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="No active broker connection available")
    
    try:
        # TODO: Implement current price fetching from executor
        # For now, return placeholder
        
        return {
            "symbol": symbol,
            "bid": 0.0,
            "ask": 0.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "synthetic": True,
        }
        
    except Exception as e:
        logger.error(f"Failed to fetch current price for {symbol}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to fetch current price: {str(e)}")


def generate_synthetic_candles(
    symbol: str,
    timeframe_minutes: int,
    count: int,
    base_price: float | None = None,
) -> list[dict[str, Any]]:
    """
    Generate synthetic OHLCV data for testing and fallback.
    
    Creates realistic-looking price movement around a base price.
    """
    import random
    
    # Determine base price based on common symbols
    if base_price is None:
        symbol_upper = symbol.upper()
        if "EUR" in symbol_upper or "GBP" in symbol_upper:
            base_price = 1.10000
        elif "USD" in symbol_upper and "JPY" in symbol_upper:
            base_price = 150.000
        elif "GOLD" in symbol_upper or "XAU" in symbol_upper:
            base_price = 2050.00
        elif "BTC" in symbol_upper:
            base_price = 50000.0
        else:
            base_price = 1.00000
    
    candles = []
    now = datetime.now(timezone.utc)
    current_price = base_price
    
    for i in range(count, 0, -1):
        # Calculate timestamp for this candle
        candle_time = now - timedelta(minutes=timeframe_minutes * i)
        
        # Generate OHLCV
        open_price = current_price
        
        # Random volatility (0.01% to 0.1% per candle)
        volatility = base_price * random.uniform(0.0001, 0.001)
        
        high = open_price + random.uniform(0, volatility)
        low = open_price - random.uniform(0, volatility)
        close = random.uniform(low, high)
        
        # Volume (random between 1000 and 10000)
        volume = random.randint(1000, 10000)
        
        candles.append({
            "time": candle_time.isoformat(),
            "open": round(open_price, 5),
            "high": round(high, 5),
            "low": round(low, 5),
            "close": round(close, 5),
            "volume": volume,
        })
        
        # Next candle starts where this one closed (with slight drift)
        current_price = close + random.uniform(-volatility/2, volatility/2)
    
    return candles
