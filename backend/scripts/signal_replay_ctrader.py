#!/usr/bin/env python3
"""
Signal Replay with cTrader Price Verification

This script replays historical signals against cTrader price data to:
1. Verify if SL/TP levels were actually hit
2. Calculate theoretical vs reported PnL
3. Detect discrepancies between reported and actual outcomes
4. Build confidence in signal provider quality

Usage:
    cd backend && python scripts/signal_replay_ctrader.py --help
    python scripts/signal_replay_ctrader.py replay --signal-id 123
    python scripts/signal_replay_ctrader.py batch --days 7
    python scripts/signal_replay_ctrader.py verify --symbol XAUUSD --entry 5030 --sl 5020 --tp 5050
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.models.db import Signal, Trade, SignalStatus, TradeStatus
from backend.models.session import AsyncSessionLocal
from backend.services.signal_parser import parse_signal
from backend.services.symbol_normalizer import normalize_symbol
from backend.services.ctrader_executor import ctrader_manager, CTraderExecutor

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
)
logger = logging.getLogger("signal_replay")


@dataclass
class ReplayResult:
    """Result of replaying a signal against historical prices."""
    signal_id: int
    symbol: str
    direction: str
    entry_price: float
    sl_price: float | None
    tp_price: float | None
    entry_time: datetime
    
    # Replay results
    theoretical_outcome: str | None = None  # "TP_HIT", "SL_HIT", "OPEN"
    theoretical_pnl_pips: float | None = None
    actual_outcome: str | None = None
    actual_pnl_pips: float | None = None
    
    # Price data at key moments
    price_at_entry: float | None = None
    max_favorable_price: float | None = None
    max_adverse_price: float | None = None
    
    # Discrepancy analysis
    outcome_matches: bool = False
    pnl_discrepancy_pips: float | None = None
    confidence_score: float = 0.0  # 0-1 confidence in the replay
    
    # Detailed price path (for visualization)
    price_path: list[dict] = field(default_factory=list)


class CTraderPriceFetcher:
    """Fetches historical price data from cTrader or fallback sources."""
    
    def __init__(self):
        self.client = None
        self.connected = False
        self.price_cache: dict[str, list[dict]] = {}  # symbol -> list of OHLCV bars
        
    async def connect(self, account_id: int | None = None):
        """Connect to cTrader for price data."""
        try:
            from ctc import CTraderClient
        except ImportError:
            logger.error("ctc library not installed")
            return False
        
        # Try to use existing executor first
        if account_id:
            executor = ctrader_manager.get_executor(account_id)
            if executor and executor.connected:
                self.client = executor.get_client()
                self.connected = True
                logger.info(f"Using existing cTrader connection for account {account_id}")
                return True
        
        # Create new connection from environment
        try:
            self.client = CTraderClient(
                client_id=settings.CTRADER_CLIENT_ID,
                client_secret=settings.CTRADER_CLIENT_SECRET,
                access_token=settings.CTRADER_ACCESS_TOKEN,
                account_id=int(settings.CTRADER_ACCOUNT_ID) if settings.CTRADER_ACCOUNT_ID else 0,
                host_type=settings.CTRADER_HOST_TYPE,
            )
            await self.client.__aenter__()
            self.connected = True
            logger.info("Connected to cTrader for price data")
            return True
        except Exception as e:
            logger.error(f"Failed to connect to cTrader: {e}")
            return False
    
    async def disconnect(self):
        """Disconnect from cTrader."""
        if self.client and self.connected:
            try:
                await self.client.__aexit__(None, None, None)
            except Exception:
                pass
            self.connected = False
    
    async def get_current_price(self, symbol: str) -> dict[str, float] | None:
        """Get current price for a symbol."""
        if not self.connected or not self.client:
            return None
        
        try:
            symbol_info = await self.client.symbols.get_symbol(symbol)
            if symbol_info:
                return {
                    "bid": float(getattr(symbol_info, "bid", 0)),
                    "ask": float(getattr(symbol_info, "ask", 0)),
                    "last": float(getattr(symbol_info, "last", 0)),
                }
        except Exception as e:
            logger.warning(f"Failed to get price for {symbol}: {e}")
        
        return None
    
    def _normalize_symbol(self, symbol: str) -> str:
        """Normalize symbol for yfinance lookup."""
        symbol = symbol.upper().strip()
        # Map common trading symbols to Yahoo Finance format
        mappings = {
            "XAUUSD": "GC=F",  # Gold futures (correct symbol)
            "XAGUSD": "SI=F",  # Silver futures  
            "GOLD": "GC=F",
            "SILVER": "SI=F",
            "US30": "^DJI",    # Dow Jones
            "NAS100": "^IXIC", # NASDAQ
            "UK100": "^FTSE",  # FTSE 100
            "DE40": "^GDAXI",  # DAX
            "JP225": "^N225",  # Nikkei
            "EURUSD": "EURUSD=X",  # EUR/USD forex
            "GBPUSD": "GBPUSD=X",  # GBP/USD forex
            "USDJPY": "USDJPY=X",  # USD/JPY forex
            "AUDUSD": "AUDUSD=X",  # AUD/USD forex
            "USDCAD": "USDCAD=X",  # USD/CAD forex
            "USDCHF": "USDCHF=X",  # USD/CHF forex
            "NZDUSD": "NZDUSD=X",  # NZD/USD forex
        }
        return mappings.get(symbol, symbol)
    
    async def fetch_historical_yfinance(
        self, 
        symbol: str, 
        start: datetime, 
        end: datetime,
        interval: str = "5m"
    ) -> list[dict] | None:
        """
        Fetch historical price data from Yahoo Finance as fallback.
        
        Args:
            symbol: Trading symbol (e.g., XAUUSD, EURUSD)
            start: Start datetime
            end: End datetime  
            interval: Data interval (1m, 5m, 15m, 1h, 1d)
        """
        try:
            import yfinance as yf
        except ImportError:
            return None
        
        # Normalize symbol
        yf_symbol = self._normalize_symbol(symbol)
        
        try:
            # Suppress yfinance output
            import logging as py_logging
            yf_logger = py_logging.getLogger('yfinance')
            yf_logger.setLevel(py_logging.CRITICAL)
            
            ticker = yf.Ticker(yf_symbol)
            
            # Download data
            df = ticker.history(start=start, end=end, interval=interval)
            
            if df.empty:
                return None
            
            # Convert to list of dicts
            bars = []
            for timestamp, row in df.iterrows():
                # Convert timezone properly (don't use .replace() as it doesn't convert the time)
                dt = timestamp.to_pydatetime()
                if dt.tzinfo is not None:
                    dt = dt.astimezone(timezone.utc)
                else:
                    dt = dt.replace(tzinfo=timezone.utc)
                
                bars.append({
                    "timestamp": dt,
                    "open": float(row["Open"]),
                    "high": float(row["High"]),
                    "low": float(row["Low"]),
                    "close": float(row["Close"]),
                    "volume": float(row["Volume"]) if "Volume" in row else 0,
                })
            
            return bars
            
        except Exception:
            return None
    
    async def get_price_at_time(self, symbol: str, timestamp: datetime) -> dict[str, float] | None:
        """Get the price at a specific historical time."""
        # Try to get from cache first
        if symbol in self.price_cache:
            for bar in self.price_cache[symbol]:
                bar_time = bar["timestamp"]
                if isinstance(bar_time, datetime) and bar_time.tzinfo is None:
                    bar_time = bar_time.replace(tzinfo=timezone.utc)
                if bar_time <= timestamp < bar_time + timedelta(minutes=5):
                    return {
                        "bid": bar["low"],
                        "ask": bar["high"],
                        "last": bar["close"],
                        "open": bar["open"],
                        "source": "cache",
                    }
        
        # Fallback to current price
        current = await self.get_current_price(symbol)
        if current:
            current["note"] = f"Historical price at {timestamp.isoformat()} - using current as approximation"
        return current
    
    async def load_historical_data(
        self, 
        symbol: str, 
        start: datetime, 
        end: datetime,
        use_yfinance: bool = True
    ) -> list[dict] | None:
        """Load and cache historical data for a symbol."""
        
        # Check if already cached
        if symbol in self.price_cache:
            cached = self.price_cache[symbol]
            if cached:
                cached_start = cached[0]["timestamp"]
                cached_end = cached[-1]["timestamp"]
                if cached_start <= start and cached_end >= end:
                    logger.info(f"Using cached historical data for {symbol}")
                    return cached
        
        # Check if dates are in the future (yfinance can't fetch future data)
        now = datetime.now(timezone.utc)
        if start > now:
            logger.warning(f"Cannot fetch historical data for future dates ({start}). Using fallback.")
            return None
        
        # Adjust end date if it's in the future
        if end > now:
            end = now
        
        # Try yfinance
        if use_yfinance:
            bars = await self.fetch_historical_yfinance(symbol, start, end)
            if bars:
                self.price_cache[symbol] = bars
                return bars
        
        return None
    
    def find_price_at_timestamp(self, symbol: str, timestamp: datetime) -> dict | None:
        """Find the price at a specific timestamp from cached data."""
        if symbol not in self.price_cache:
            return None
        
        bars = self.price_cache[symbol]
        
        # Make timestamp timezone-aware if needed
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        
        for bar in bars:
            bar_time = bar["timestamp"]
            if isinstance(bar_time, datetime) and bar_time.tzinfo is None:
                bar_time = bar_time.replace(tzinfo=timezone.utc)
            
            # Check if timestamp falls within this bar's period (assume 5-min bars)
            if bar_time <= timestamp < bar_time + timedelta(minutes=5):
                return {
                    "open": bar["open"],
                    "high": bar["high"],
                    "low": bar["low"],
                    "close": bar["close"],
                    "timestamp": bar_time,
                }
        
        return None
    
    def check_sl_tp_hit(
        self,
        symbol: str,
        entry: float,
        sl: float,
        tp: float,
        direction: str,
        entry_time: datetime,
        max_bars: int = 100
    ) -> dict | None:
        """
        Check if SL or TP was hit based on historical price action.
        
        Returns:
            dict with outcome, exit_price, exit_time, or None if no data
        """
        if symbol not in self.price_cache:
            return None
        
        bars = self.price_cache[symbol]
        
        # Find starting index (first bar after entry_time)
        start_idx = None
        for i, bar in enumerate(bars):
            bar_time = bar["timestamp"]
            if isinstance(bar_time, datetime) and bar_time.tzinfo is None:
                bar_time = bar_time.replace(tzinfo=timezone.utc)
            
            if bar_time >= entry_time:
                start_idx = i
                break
        
        if start_idx is None:
            return None
        
        # Check each bar for SL/TP hit
        bars_to_check = bars[start_idx:start_idx + max_bars]
        
        for bar in bars_to_check:
            bar_time = bar["timestamp"]
            if isinstance(bar_time, datetime) and bar_time.tzinfo is None:
                bar_time = bar_time.replace(tzinfo=timezone.utc)
            
            high = bar["high"]
            low = bar["low"]
            
            if direction == "BUY":
                # For BUY: Check if TP hit (high >= tp) or SL hit (low <= sl)
                if tp and high >= tp:
                    return {
                        "outcome": "TP_HIT",
                        "exit_price": tp,
                        "exit_time": bar_time,
                        "bars_held": bars_to_check.index(bar) + 1,
                    }
                if sl and low <= sl:
                    return {
                        "outcome": "SL_HIT",
                        "exit_price": sl,
                        "exit_time": bar_time,
                        "bars_held": bars_to_check.index(bar) + 1,
                    }
            else:  # SELL
                # For SELL: Check if TP hit (low <= tp) or SL hit (high >= sl)
                if tp and low <= tp:
                    return {
                        "outcome": "TP_HIT",
                        "exit_price": tp,
                        "exit_time": bar_time,
                        "bars_held": bars_to_check.index(bar) + 1,
                    }
                if sl and high >= sl:
                    return {
                        "outcome": "SL_HIT",
                        "exit_price": sl,
                        "exit_time": bar_time,
                        "bars_held": bars_to_check.index(bar) + 1,
                    }
        
        # No SL/TP hit within checked bars
        return {
            "outcome": "OPEN",
            "exit_price": None,
            "exit_time": None,
            "bars_held": len(bars_to_check),
        }


class SignalReplayer:
    """Replays signals against price data to verify outcomes."""
    
    def __init__(self):
        self.price_fetcher = CTraderPriceFetcher()
        self.historical_data_loaded: set[str] = set()
        
    async def load_historical_data_for_signal(
        self, 
        symbol: str, 
        entry_time: datetime, 
        days_ahead: int = 1
    ) -> bool:
        """
        Load historical price data for a signal.
        
        Args:
            symbol: Trading symbol
            entry_time: Signal entry time
            days_ahead: How many days of data to load after entry
            
        Returns:
            True if data loaded successfully
        """
        cache_key = f"{symbol}_{entry_time.date()}"
        if cache_key in self.historical_data_loaded:
            return True
        
        # Calculate date range
        start_time = entry_time - timedelta(hours=1)  # Some buffer before
        end_time = entry_time + timedelta(days=days_ahead)
        
        # Try to load data (silently)
        bars = await self.price_fetcher.load_historical_data(
            symbol=symbol,
            start=start_time,
            end=end_time,
            use_yfinance=True
        )
        
        if bars:
            self.historical_data_loaded.add(cache_key)
            return True
        
        return False
        
    async def replay_signal(self, signal: Signal, child_signals: list[Signal] | None = None) -> ReplayResult:
        """Replay a single signal and determine theoretical outcome using historical data."""
        # Parse signal data
        parsed = json.loads(signal.parsed_json) if signal.parsed_json else {}
        
        symbol = parsed.get("symbol", "")
        direction = parsed.get("direction", "")
        entry = parsed.get("entry")
        sl = parsed.get("sl")
        tp = parsed.get("tp1") or parsed.get("tp")
        
        result = ReplayResult(
            signal_id=signal.id,
            symbol=symbol,
            direction=direction,
            entry_price=entry or 0,
            sl_price=sl,
            tp_price=tp,
            entry_time=signal.received_at,
        )
        
        if not all([symbol, direction, entry]):
            result.theoretical_outcome = "INVALID"
            result.confidence_score = 0
            return result
        
        # Load historical data for this signal
        data_loaded = await self.load_historical_data_for_signal(symbol, signal.received_at)
        
        # Try to verify using historical price data
        if data_loaded and sl and tp:
            verification = self.price_fetcher.check_sl_tp_hit(
                symbol=symbol,
                entry=entry,
                sl=sl,
                tp=tp,
                direction=direction,
                entry_time=signal.received_at,
                max_bars=288,  # Check up to 1 day (288 * 5min = 24 hours)
            )
            
            if verification:
                result.theoretical_outcome = verification["outcome"]
                result.price_at_entry = entry  # Use entry price as reference
                
                if verification["outcome"] == "TP_HIT":
                    result.theoretical_pnl_pips = self._price_to_pips(symbol, abs(tp - entry))
                elif verification["outcome"] == "SL_HIT":
                    result.theoretical_pnl_pips = -self._price_to_pips(symbol, abs(sl - entry))
                
                # Calculate hold time if we have exit time
                if verification.get("exit_time"):
                    hold_duration = verification["exit_time"] - signal.received_at
                    result.price_path.append({
                        "timestamp": verification["exit_time"].isoformat(),
                        "outcome": verification["outcome"],
                        "exit_price": verification["exit_price"],
                        "hold_time_minutes": hold_duration.total_seconds() / 60,
                    })
                
                logger.info(
                    f"Signal #{signal.id}: Historical verification shows {verification['outcome']} "
                    f"after {verification.get('bars_held', 'N/A')} bars"
                )
            else:
                # No historical data available for verification period
                result.theoretical_outcome = "OPEN"
                logger.debug(f"Signal #{signal.id}: Could not verify - insufficient historical data")
        else:
            # Fallback to old method if no data
            result.theoretical_outcome = "OPEN"
            price_data = await self.price_fetcher.get_price_at_time(symbol, signal.received_at)
            if price_data:
                result.price_at_entry = price_data.get("bid") if direction == "SELL" else price_data.get("ask")
        
        # Check for actual outcome from child/update signals (Telegram reported)
        actual_outcome = None
        actual_pnl = None
        
        # First check the signal itself
        actual_outcome = self._extract_outcome_from_signal(signal)
        actual_pnl = self._extract_pnl_from_signal(signal)
        
        # Then check child signals (linked updates)
        if child_signals:
            for child in child_signals:
                child_outcome = self._extract_outcome_from_signal(child)
                child_pnl = self._extract_pnl_from_signal(child)
                if child_outcome:
                    actual_outcome = child_outcome
                if child_pnl:
                    actual_pnl = child_pnl
        
        result.actual_outcome = actual_outcome
        result.actual_pnl_pips = actual_pnl
        
        # Compare theoretical vs actual
        if result.theoretical_outcome and result.actual_outcome:
            result.outcome_matches = result.theoretical_outcome == result.actual_outcome
            if result.theoretical_pnl_pips is not None and result.actual_pnl_pips:
                result.pnl_discrepancy_pips = result.actual_pnl_pips - result.theoretical_pnl_pips
        
        result.confidence_score = self._calculate_confidence(result)
        
        return result
    
    def _calculate_theoretical_outcome(
        self, direction: str, entry: float, sl: float, tp: float
    ) -> str:
        """
        Calculate what the outcome should be based on price movement.
        
        In a real implementation with historical data, we would:
        1. Fetch price history from entry time forward
        2. Check if SL or TP was hit first
        3. Return the outcome
        
        For now, return OPEN since we need actual historical data.
        """
        return "OPEN"  # Placeholder - would be calculated from historical prices
    
    def _price_to_pips(self, symbol: str, price_diff: float) -> float:
        """Convert price difference to pips."""
        symbol = symbol.upper()
        
        # JPY pairs: 1 pip = 0.01
        if "JPY" in symbol:
            return round(price_diff / 0.01, 1)
        
        # XAUUSD (Gold): 1 pip = 0.1 (usually)
        if symbol in ["XAUUSD", "GOLD"]:
            return round(price_diff / 0.1, 1)
        
        # Standard forex: 1 pip = 0.0001
        return round(price_diff / 0.0001, 1)
    
    def _extract_outcome_from_signal(self, signal: Signal) -> str | None:
        """Extract the actual outcome from signal updates."""
        # Check signal text for outcome indicators
        text = signal.raw_text.upper()
        
        if "TP HIT" in text or "TAKE PROFIT" in text:
            return "TP_HIT"
        if "SL HIT" in text or "STOP LOSS" in text:
            return "SL_HIT"
        if "CLOSED" in text or "FULL CLOSE" in text:
            return "MANUAL_CLOSE"
        if "BREAKEVEN" in text:
            return "BREAKEVEN"
        
        return None
    
    def _extract_pnl_from_signal(self, signal: Signal) -> float | None:
        """Extract PnL from signal text."""
        import re
        
        patterns = [
            r'(\d+)\+?\s*PIPS?\s*PROFIT',
            r'(\d+)\+?\s*PIPS',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, signal.raw_text.upper())
            if match:
                try:
                    pnl = float(match.group(1))
                    # Check if it was a loss
                    if "LOSS" in signal.raw_text.upper() or "SL HIT" in signal.raw_text.upper():
                        return -pnl
                    return pnl
                except ValueError:
                    continue
        
        return None
    
    def _calculate_confidence(self, result: ReplayResult) -> float:
        """Calculate confidence score in the replay result."""
        confidence = 0.0
        
        # Higher confidence if we have price data
        if result.price_at_entry:
            confidence += 0.3
        
        # Higher confidence if outcomes match
        if result.outcome_matches:
            confidence += 0.4
        
        # Higher confidence if PnL matches
        if result.pnl_discrepancy_pips is not None:
            if abs(result.pnl_discrepancy_pips) < 5:  # Within 5 pips
                confidence += 0.3
            elif abs(result.pnl_discrepancy_pips) < 10:  # Within 10 pips
                confidence += 0.15
        
        return min(confidence, 1.0)


class ReplayReporter:
    """Generates reports from replay results."""
    
    def generate_report(self, results: list[ReplayResult]) -> str:
        """Generate a text report of replay results."""
        lines = []
        lines.append("=" * 80)
        lines.append("SIGNAL REPLAY REPORT WITH CTRADER PRICE VERIFICATION")
        lines.append("=" * 80)
        lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
        lines.append(f"Total Signals Replayed: {len(results)}")
        lines.append("")
        
        # Summary statistics
        completed = [r for r in results if r.actual_outcome]
        matches = [r for r in results if r.outcome_matches]
        high_confidence = [r for r in results if r.confidence_score >= 0.7]
        
        lines.append("-" * 40)
        lines.append("SUMMARY STATISTICS")
        lines.append("-" * 40)
        lines.append(f"Signals with Reported Outcome: {len(completed)}")
        match_pct = len(matches)/len(completed)*100 if completed else 0
        lines.append(f"Outcome Matches: {len(matches)} ({match_pct:.1f}% if completed)")
        lines.append(f"High Confidence Replays: {len(high_confidence)}")
        
        # PnL analysis
        pnls = [r.actual_pnl_pips for r in results if r.actual_pnl_pips is not None]
        if pnls:
            total_pnl = sum(pnls)
            avg_pnl = total_pnl / len(pnls)
            lines.append(f"Total Reported PnL: {total_pnl:.1f} pips")
            lines.append(f"Average PnL per Trade: {avg_pnl:.1f} pips")
        
        lines.append("")
        
        # Detailed results
        lines.append("-" * 40)
        lines.append("DETAILED RESULTS")
        lines.append("-" * 40)
        
        for result in results:
            lines.append(f"\nSignal #{result.signal_id}: {result.symbol} {result.direction}")
            lines.append(f"  Entry: {result.entry_price} @ {result.entry_time.isoformat()}")
            lines.append(f"  SL: {result.sl_price}, TP: {result.tp_price}")
            lines.append(f"  Theoretical Outcome: {result.theoretical_outcome}")
            lines.append(f"  Reported Outcome: {result.actual_outcome}")
            lines.append(f"  Reported PnL: {result.actual_pnl_pips} pips")
            lines.append(f"  Outcome Match: {'✅' if result.outcome_matches else '❌' if result.actual_outcome else '❓'}")
            lines.append(f"  Confidence: {result.confidence_score:.0%}")
            
            if result.pnl_discrepancy_pips:
                lines.append(f"  PnL Discrepancy: {result.pnl_discrepancy_pips:+.1f} pips")
        
        lines.append("")
        lines.append("=" * 80)
        
        return "\n".join(lines)
    
    def generate_json_report(self, results: list[ReplayResult]) -> dict:
        """Generate a JSON report."""
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_signals": len(results),
            "summary": {
                "with_reported_outcome": len([r for r in results if r.actual_outcome]),
                "outcome_matches": len([r for r in results if r.outcome_matches]),
                "high_confidence": len([r for r in results if r.confidence_score >= 0.7]),
            },
            "signals": [
                {
                    "signal_id": r.signal_id,
                    "symbol": r.symbol,
                    "direction": r.direction,
                    "entry_price": r.entry_price,
                    "sl_price": r.sl_price,
                    "tp_price": r.tp_price,
                    "entry_time": r.entry_time.isoformat(),
                    "theoretical_outcome": r.theoretical_outcome,
                    "theoretical_pnl_pips": r.theoretical_pnl_pips,
                    "actual_outcome": r.actual_outcome,
                    "actual_pnl_pips": r.actual_pnl_pips,
                    "outcome_matches": r.outcome_matches,
                    "pnl_discrepancy_pips": r.pnl_discrepancy_pips,
                    "confidence_score": r.confidence_score,
                }
                for r in results
            ],
        }


async def cmd_replay_single(args: argparse.Namespace):
    """Replay a single signal."""
    logger.info(f"Replaying signal {args.signal_id}")
    
    # Load signal from DB
    async with AsyncSessionLocal() as db:
        signal = await db.get(Signal, args.signal_id)
        if not signal:
            logger.error(f"Signal {args.signal_id} not found")
            return
    
    # Initialize replayer
    replayer = SignalReplayer()
    
    if not await replayer.price_fetcher.connect(args.account_id):
        logger.error("Failed to connect to cTrader")
        return
    
    try:
        result = await replayer.replay_signal(signal)
        
        reporter = ReplayReporter()
        report = reporter.generate_report([result])
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            logger.info(f"Report saved to {args.output}")
        else:
            print(report)
        
        if args.json_output:
            json_report = reporter.generate_json_report([result])
            with open(args.json_output, 'w') as f:
                json.dump(json_report, f, indent=2, default=str)
    
    finally:
        await replayer.price_fetcher.disconnect()


async def cmd_replay_batch(args: argparse.Namespace):
    """Replay batch of signals from last N days."""
    # Suppress numexpr warnings
    import logging as py_logging
    py_logging.getLogger('numexpr').setLevel(py_logging.CRITICAL)
    
    logger.info(f"Replaying signals from last {args.days} days")
    
    # Load signals from DB
    async with AsyncSessionLocal() as db:
        cutoff = datetime.now(timezone.utc) - timedelta(days=args.days)
        
        # Get entry signals
        result = await db.execute(
            select(Signal)
            .where(and_(
                Signal.received_at >= cutoff,
                Signal.message_intent == "ENTRY",
                Signal.status.in_([SignalStatus.PARSED, SignalStatus.EXECUTED]),
            ))
            .order_by(Signal.received_at)
        )
        entry_signals = list(result.scalars().all())
        
        # Get update signals (child signals with parent_signal_id)
        result = await db.execute(
            select(Signal)
            .where(and_(
                Signal.received_at >= cutoff,
                Signal.message_intent == "UPDATE",
                Signal.parent_signal_id.isnot(None),
            ))
            .order_by(Signal.received_at)
        )
        update_signals = list(result.scalars().all())
        
        # Group updates by parent_id
        updates_by_parent: dict[int, list[Signal]] = {}
        for update in update_signals:
            if update.parent_signal_id:
                if update.parent_signal_id not in updates_by_parent:
                    updates_by_parent[update.parent_signal_id] = []
                updates_by_parent[update.parent_signal_id].append(update)
    
    logger.info(f"Found {len(entry_signals)} entry signals and {len(update_signals)} updates to replay")
    
    if not entry_signals:
        logger.info("No entry signals found to replay")
        return
    
    # Initialize replayer
    replayer = SignalReplayer()
    
    if not await replayer.price_fetcher.connect(args.account_id):
        logger.error("Failed to connect to cTrader")
        return
    
    try:
        results = []
        for i, signal in enumerate(entry_signals):
            if i % 10 == 0:
                logger.info(f"Replaying signal {i+1}/{len(entry_signals)}")
            # Get child updates for this signal
            child_updates = updates_by_parent.get(signal.id, [])
            result = await replayer.replay_signal(signal, child_updates)
            results.append(result)
        
        # Generate report
        reporter = ReplayReporter()
        report = reporter.generate_report(results)
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            logger.info(f"Report saved to {args.output}")
        else:
            print(report)
        
        if args.json_output:
            json_report = reporter.generate_json_report(results)
            with open(args.json_output, 'w') as f:
                json.dump(json_report, f, indent=2, default=str)
            logger.info(f"JSON report saved to {args.json_output}")
    
    finally:
        await replayer.price_fetcher.disconnect()


async def cmd_verify_outcome(args: argparse.Namespace):
    """Verify a specific trade outcome manually."""
    logger.info(f"Verifying {args.symbol} {args.direction} @ {args.entry}")
    
    # Initialize price fetcher
    fetcher = CTraderPriceFetcher()
    if not await fetcher.connect(args.account_id):
        logger.error("Failed to connect to cTrader")
        return
    
    try:
        current_price = await fetcher.get_current_price(args.symbol)
        if not current_price:
            logger.error(f"Could not get price for {args.symbol}")
            return
        
        bid = current_price.get("bid", 0)
        ask = current_price.get("ask", 0)
        
        print(f"\nCurrent Price for {args.symbol}:")
        print(f"  Bid: {bid}")
        print(f"  Ask: {ask}")
        print(f"\nTrade Parameters:")
        print(f"  Direction: {args.direction}")
        print(f"  Entry: {args.entry}")
        print(f"  SL: {args.sl}")
        print(f"  TP: {args.tp}")
        
        # Calculate distances
        if args.direction.upper() == "BUY":
            sl_distance = args.entry - args.sl if args.sl else None
            tp_distance = args.tp - args.entry if args.tp else None
            current_pnl = bid - args.entry
        else:
            sl_distance = args.sl - args.entry if args.sl else None
            tp_distance = args.entry - args.tp if args.tp else None
            current_pnl = args.entry - ask
        
        print(f"\nAnalysis:")
        if sl_distance:
            print(f"  SL Distance: {sl_distance:.5f} ({sl_distance/0.0001:.1f} pips)")
        if tp_distance:
            print(f"  TP Distance: {tp_distance:.5f} ({tp_distance/0.0001:.1f} pips)")
        if tp_distance and sl_distance:
            rr = tp_distance / sl_distance
            print(f"  Risk:Reward Ratio: 1:{rr:.2f}")
        
        print(f"  Current PnL: {current_pnl:.5f} ({current_pnl/0.0001:+.1f} pips)")
        
        # Check if SL or TP would be hit
        if args.direction.upper() == "BUY":
            if args.sl and bid <= args.sl:
                print(f"  ⚠️  SL would be HIT (current bid {bid} <= SL {args.sl})")
            if args.tp and bid >= args.tp:
                print(f"  ✅ TP would be HIT (current bid {bid} >= TP {args.tp})")
        else:
            if args.sl and ask >= args.sl:
                print(f"  ⚠️  SL would be HIT (current ask {ask} >= SL {args.sl})")
            if args.tp and ask <= args.tp:
                print(f"  ✅ TP would be HIT (current ask {ask} <= TP {args.tp})")
    
    finally:
        await fetcher.disconnect()


def create_parser() -> argparse.ArgumentParser:
    """Create argument parser."""
    parser = argparse.ArgumentParser(
        description="Signal Replay with cTrader Price Verification",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Replay a single signal
  python signal_replay_ctrader.py replay --signal-id 123
  
  # Replay all signals from last 7 days
  python signal_replay_ctrader.py batch --days 7
  
  # Verify a specific trade setup
  python signal_replay_ctrader.py verify --symbol XAUUSD --direction BUY \\
      --entry 5030 --sl 5020 --tp 5050
        """
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Replay single command
    replay_parser = subparsers.add_parser("replay", help="Replay a single signal")
    replay_parser.add_argument("--signal-id", type=int, required=True, help="Signal ID to replay")
    replay_parser.add_argument("--account-id", type=int, help="cTrader account ID")
    replay_parser.add_argument("--output", "-o", help="Output file for report")
    replay_parser.add_argument("--json-output", "-j", help="Output file for JSON report")
    
    # Batch replay command
    batch_parser = subparsers.add_parser("batch", help="Replay batch of signals")
    batch_parser.add_argument("--days", type=int, default=7, help="Number of days to look back")
    batch_parser.add_argument("--account-id", type=int, help="cTrader account ID")
    batch_parser.add_argument("--output", "-o", help="Output file for report")
    batch_parser.add_argument("--json-output", "-j", help="Output file for JSON report")
    
    # Verify command
    verify_parser = subparsers.add_parser("verify", help="Verify a trade setup")
    verify_parser.add_argument("--symbol", required=True, help="Symbol (e.g., XAUUSD)")
    verify_parser.add_argument("--direction", required=True, choices=["BUY", "SELL"], help="Trade direction")
    verify_parser.add_argument("--entry", type=float, required=True, help="Entry price")
    verify_parser.add_argument("--sl", type=float, required=True, help="Stop loss price")
    verify_parser.add_argument("--tp", type=float, required=True, help="Take profit price")
    verify_parser.add_argument("--account-id", type=int, help="cTrader account ID")
    
    return parser


async def main():
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    if args.command == "replay":
        await cmd_replay_single(args)
    elif args.command == "batch":
        await cmd_replay_batch(args)
    elif args.command == "verify":
        await cmd_verify_outcome(args)
    else:
        parser.print_help()


if __name__ == "__main__":
    asyncio.run(main())
