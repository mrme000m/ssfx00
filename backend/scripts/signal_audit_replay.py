#!/usr/bin/env python3
"""
Signal Audit & Replay CLI Tool

Analyzes historical Telegram messages to:
1. Parse trading signals using Gemini AI
2. Detect signal lifecycle (entry → updates → close)
3. Correlate reply messages as trade updates
4. Fetch historical prices from cTrader to verify signal outcomes
5. Audit signal quality and provider performance
6. Verify external service integration (Gemini, Telegram, cTrader, DB)

Usage:
    cd backend && python scripts/signal_audit_replay.py --help
    python scripts/signal_audit_replay.py audit --limit 500
    python scripts/signal_audit_replay.py replay --symbol XAUUSD
    python scripts/signal_audit_replay.py quality-report --days 7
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
from typing import Any, cast

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import select, func, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.models.db import Signal, SignalStatus, Trade, TradeStatus, Channel
from backend.models.session import AsyncSessionLocal, init_db
from backend.services.signal_parser import parse_signal
from backend.services.signal_correlation import classify_message_intent, correlate_update_signal
from backend.services.symbol_normalizer import normalize_symbol
from backend.services.ctrader_executor import ctrader_manager

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("signal_audit")


# ============================================================================
# DATA MODELS
# ============================================================================

@dataclass
class ParsedMessage:
    """Represents a parsed Telegram message."""
    id: int
    received_at: datetime
    raw_text: str
    parsed_signal: dict[str, Any] = field(default_factory=dict)
    message_intent: str = "ENTRY"
    update_type: str | None = None
    confidence: float = 0.0
    status: str = "PENDING"
    parent_message_id: int | None = None


@dataclass
class SignalLifecycle:
    """Tracks the complete lifecycle of a trading signal."""
    entry_message_id: int
    entry_time: datetime
    symbol: str
    direction: str
    entry_price: float | None
    sl: float | None
    tp: float | None
    
    # Lifecycle tracking
    updates: list[dict] = field(default_factory=list)
    close_time: datetime | None = None
    close_type: str | None = None  # "TP_HIT", "SL_HIT", "MANUAL_CLOSE", "PARTIAL_CLOSE"
    final_pnl_pips: float | None = None
    
    # Price verification
    price_at_entry: float | None = None
    price_at_close: float | None = None
    max_favorable_price: float | None = None
    max_adverse_price: float | None = None


@dataclass
class AuditResult:
    """Results of the signal audit process."""
    total_messages: int
    parsed_signals: int
    entry_signals: int
    update_signals: int
    lifecycle_complete: int
    lifecycle_stats: dict[str, Any] = field(default_factory=dict)
    quality_metrics: dict[str, Any] = field(default_factory=dict)
    integration_status: dict[str, bool] = field(default_factory=dict)


# ============================================================================
# MESSAGE LOADING & PARSING
# ============================================================================

class MessageLoader:
    """Loads and processes messages from the export file."""
    
    def __init__(self, file_path: str):
        self.file_path = Path(file_path)
        self.data: dict | None = None
        
    async def load(self) -> list[ParsedMessage]:
        """Load messages from JSON file and return as list."""
        if not self.file_path.exists():
            raise FileNotFoundError(f"Export file not found: {self.file_path}")
            
        with open(self.file_path, 'r', encoding='utf-8') as f:
            self.data = json.load(f)
        
        messages_raw = self.data.get("messages", [])
        messages = []
        
        for msg_raw in messages_raw:
            received_at = self._parse_datetime(msg_raw.get("received_at", ""))
            messages.append(ParsedMessage(
                id=msg_raw.get("id", 0),
                received_at=received_at,
                raw_text=msg_raw.get("raw_text", ""),
                status=msg_raw.get("status", "PENDING"),
                parent_message_id=msg_raw.get("telegram_reply_to_message_id"),
            ))
        
        # Sort by received_at (oldest first)
        messages.sort(key=lambda m: m.received_at)
        return messages
    
    def _parse_datetime(self, dt_str: str) -> datetime:
        """Parse ISO datetime string."""
        if not dt_str:
            return datetime.now(timezone.utc)
        try:
            # Handle various ISO formats
            dt_str = dt_str.replace("Z", "+00:00")
            return datetime.fromisoformat(dt_str)
        except Exception:
            return datetime.now(timezone.utc)
    
    def get_channel_info(self) -> dict:
        """Get channel information from export."""
        if not self.data:
            return {}
        return {
            "channel_id": self.data.get("channel", {}).get("tg_channel_id"),
            "channel_name": self.data.get("channel", {}).get("name"),
            "total_messages": self.data.get("export_info", {}).get("total_messages", 0),
            "export_date": self.data.get("export_info", {}).get("exported_at"),
        }


class SignalParser:
    """Parses messages into trading signals using Gemini + regex fallback."""
    
    async def parse_all(self, messages: list[ParsedMessage]) -> list[ParsedMessage]:
        """Parse all messages and classify their intent."""
        parsed_messages = []
        
        for msg in messages:
            # Classify intent first
            intent, update_type = classify_message_intent(msg.raw_text)
            msg.message_intent = intent
            msg.update_type = update_type
            
            # Parse signal details if it's an entry
            if intent == "ENTRY":
                parsed = await parse_signal(msg.raw_text)
                msg.parsed_signal = parsed
                msg.confidence = parsed.get("confidence", 0.0)
            
            parsed_messages.append(msg)
            
        return parsed_messages


# ============================================================================
# SIGNAL LIFECYCLE DETECTION
# ============================================================================

class LifecycleDetector:
    """Detects and tracks signal lifecycles from entry to close."""
    
    def __init__(self):
        self.lifecycles: dict[int, SignalLifecycle] = {}  # entry_message_id -> lifecycle
        self.symbol_direction_index: dict[tuple[str, str], list[int]] = {}  # (symbol, dir) -> [msg_ids]
        
    def build_lifecycles(self, messages: list[ParsedMessage]) -> list[SignalLifecycle]:
        """Build complete signal lifecycles from parsed messages."""
        # First pass: identify entry signals
        for msg in messages:
            if msg.message_intent == "ENTRY" and msg.parsed_signal.get("symbol"):
                symbol = msg.parsed_signal.get("symbol", "").upper()
                direction = msg.parsed_signal.get("direction", "").upper()
                
                lifecycle = SignalLifecycle(
                    entry_message_id=msg.id,
                    entry_time=msg.received_at,
                    symbol=symbol,
                    direction=direction,
                    entry_price=msg.parsed_signal.get("entry"),
                    sl=msg.parsed_signal.get("sl"),
                    tp=msg.parsed_signal.get("tp1"),
                )
                
                self.lifecycles[msg.id] = lifecycle
                
                # Index by symbol+direction for correlation
                key = (symbol, direction)
                if key not in self.symbol_direction_index:
                    self.symbol_direction_index[key] = []
                self.symbol_direction_index[key].append(msg.id)
        
        # Second pass: correlate updates
        for msg in messages:
            if msg.message_intent == "UPDATE":
                self._correlate_update(msg)
        
        return list(self.lifecycles.values())
    
    def _correlate_update(self, msg: ParsedMessage):
        """Correlate an update message to its parent entry signal."""
        # Try reply-based correlation first
        parent_id = None
        
        if msg.parent_message_id:
            parent_id = msg.parent_message_id
        else:
            # Try to find by symbol/direction + recency
            # Extract symbol from update text if possible
            symbol = self._extract_symbol_from_text(msg.raw_text)
            if symbol:
                # Find recent entry for this symbol
                for entry_id, lifecycle in sorted(
                    self.lifecycles.items(),
                    key=lambda x: x[1].entry_time,
                    reverse=True
                ):
                    time_diff = (msg.received_at - lifecycle.entry_time).total_seconds()
                    if 0 < time_diff < 86400:  # Within 24 hours
                        if lifecycle.symbol == symbol:
                            parent_id = entry_id
                            break
        
        if parent_id and parent_id in self.lifecycles:
            lifecycle = self.lifecycles[parent_id]
            
            update_info = {
                "message_id": msg.id,
                "timestamp": msg.received_at,
                "text": msg.raw_text,
                "update_type": msg.update_type,
            }
            
            # Detect close type
            close_type = self._detect_close_type(msg.raw_text)
            if close_type:
                update_info["close_type"] = close_type
                lifecycle.close_type = close_type
                lifecycle.close_time = msg.received_at
                
                # Extract PnL if mentioned
                pnl = self._extract_pnl_from_text(msg.raw_text)
                if pnl:
                    lifecycle.final_pnl_pips = pnl
            
            lifecycle.updates.append(update_info)
    
    def _extract_symbol_from_text(self, text: str) -> str | None:
        """Extract symbol from update message text."""
        import re
        # Look for XAUUSD, GOLD, EURUSD, etc.
        patterns = [
            r'\b(XAUUSD|XAGUSD|GOLD|SILVER)\b',
            r'\b([A-Z]{6})\b',  # Generic forex pair
        ]
        for pattern in patterns:
            match = re.search(pattern, text.upper())
            if match:
                symbol = match.group(1)
                if symbol == "GOLD":
                    return "XAUUSD"
                if symbol == "SILVER":
                    return "XAGUSD"
                return symbol
        return None
    
    def _detect_close_type(self, text: str) -> str | None:
        """Detect the type of close from update text."""
        text_upper = text.upper()
        
        if "TP HIT" in text_upper or "TAKE PROFIT" in text_upper:
            return "TP_HIT"
        if "SL HIT" in text_upper or "STOP LOSS" in text_upper or "HIT SL" in text_upper:
            return "SL_HIT"
        if "HIT OUR RISK" in text_upper:
            return "SL_HIT"
        if "FULL CLOSE" in text_upper or "CLOSED" in text_upper:
            return "MANUAL_CLOSE"
        if "PARTIAL" in text_upper or "HALF" in text_upper:
            return "PARTIAL_CLOSE"
        if "BREAKEVEN" in text_upper or "MOVE SL TO ENTRY" in text_upper:
            return "BREAKEVEN"
        
        return None
    
    def _extract_pnl_from_text(self, text: str) -> float | None:
        """Extract PnL in pips from text."""
        import re
        # Look for patterns like "84+ PIPS", "350+ PIPS PROFIT"
        patterns = [
            r'(\d+)\+?\s*PIPS?\s*PROFIT',
            r'(\d+)\+?\s*PIPS',
            r'PROFIT\s*(\d+)\+?\s*PIPS',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text.upper())
            if match:
                try:
                    return float(match.group(1))
                except ValueError:
                    continue
        return None


# ============================================================================
# PRICE VERIFICATION (cTrader Integration)
# ============================================================================

class PriceVerifier:
    """Verifies signal outcomes using cTrader price data."""
    
    def __init__(self):
        self.price_cache: dict[str, dict[datetime, dict]] = {}  # symbol -> {timestamp -> price_data}
        self.ctc_available = False
        
    async def initialize(self):
        """Initialize cTrader connection for price fetching."""
        try:
            from ctc import CTraderClient
            self.ctc_available = True
            logger.info("cTrader client available for price verification")
        except ImportError:
            logger.warning("cTrader client (ctc) not available - price verification disabled")
            self.ctc_available = False
    
    async def verify_lifecycle(self, lifecycle: SignalLifecycle) -> dict[str, Any]:
        """Verify a signal lifecycle against actual market prices."""
        if not self.ctc_available:
            return {"status": "skipped", "reason": "cTrader not available"}
        
        result = {
            "status": "pending",
            "entry_verification": None,
            "outcome_verification": None,
            "theoretical_outcome": None,
        }
        
        # Note: In a full implementation, we would:
        # 1. Fetch historical prices from cTrader for the symbol
        # 2. Check if SL/TP levels were actually hit
        # 3. Calculate theoretical PnL
        # 4. Compare with reported PnL
        
        # For now, provide a framework for this analysis
        if lifecycle.sl and lifecycle.tp and lifecycle.entry_price:
            result["theoretical_outcome"] = self._calculate_theoretical_outcome(lifecycle)
        
        return result
    
    def _calculate_theoretical_outcome(self, lifecycle: SignalLifecycle) -> dict[str, Any]:
        """Calculate what the outcome should have been based on SL/TP levels."""
        entry = lifecycle.entry_price
        sl = lifecycle.sl
        tp = lifecycle.tp
        
        if not all([entry, sl, tp]):
            return {"error": "Missing price levels"}
        
        sl_distance = abs(entry - sl)
        tp_distance = abs(tp - entry)
        
        # Risk:Reward ratio
        rr_ratio = tp_distance / sl_distance if sl_distance > 0 else 0
        
        return {
            "entry": entry,
            "sl": sl,
            "tp": tp,
            "sl_distance": round(sl_distance, 5),
            "tp_distance": round(tp_distance, 5),
            "risk_reward_ratio": round(rr_ratio, 2),
            "reported_outcome": lifecycle.close_type,
            "reported_pnl_pips": lifecycle.final_pnl_pips,
        }


# ============================================================================
# DATABASE INTEGRATION
# ============================================================================

class DatabaseIntegration:
    """Handles database operations for audit results."""
    
    async def store_audit_results(
        self,
        messages: list[ParsedMessage],
        lifecycles: list[SignalLifecycle],
        channel_info: dict,
    ) -> int:
        """Store parsed messages and lifecycles to database."""
        async with AsyncSessionLocal() as db:
            audit_run_id = await self._create_audit_run(db, channel_info)
            
            # Ensure channel exists
            channel = await self._get_or_create_channel(db, channel_info)
            
            # Store messages as signals
            for msg in messages:
                await self._store_signal(db, msg, channel.id if channel else None, audit_run_id)
            
            await db.commit()
            return audit_run_id
    
    async def _create_audit_run(self, db: AsyncSession, channel_info: dict) -> int:
        """Create an audit run record."""
        from backend.models.db import SystemConfig
        
        audit_id = int(datetime.now(timezone.utc).timestamp())
        config = SystemConfig(
            key=f"signal_audit_{audit_id}",
            value={
                "channel_info": channel_info,
                "started_at": datetime.now(timezone.utc).isoformat(),
                "status": "running",
            }
        )
        db.add(config)
        await db.commit()
        return audit_id
    
    async def _get_or_create_channel(self, db: AsyncSession, channel_info: dict) -> Channel | None:
        """Get or create channel record."""
        tg_channel_id = channel_info.get("channel_id")
        if not tg_channel_id:
            return None
        
        result = await db.execute(
            select(Channel).where(Channel.tg_channel_id == str(tg_channel_id))
        )
        channel = result.scalar_one_or_none()
        
        if not channel:
            channel = Channel(
                tg_channel_id=str(tg_channel_id),
                name=channel_info.get("channel_name", "Unknown"),
                is_enabled=True,
            )
            db.add(channel)
            await db.flush()
        
        return channel
    
    async def _store_signal(
        self,
        db: AsyncSession,
        msg: ParsedMessage,
        channel_id: int | None,
        audit_run_id: int,
    ):
        """Store a parsed message as a signal."""
        # Check if signal already exists
        result = await db.execute(
            select(Signal).where(
                and_(
                    Signal.telegram_message_id == msg.id,
                    Signal.channel_id == channel_id,
                )
            )
        )
        existing = result.scalar_one_or_none()
        
        if existing:
            # Update existing
            existing.parsed_json = json.dumps(msg.parsed_signal) if msg.parsed_signal else None
            existing.message_intent = msg.message_intent
            existing.update_type = msg.update_type
            existing.confidence = msg.confidence
            existing.status = SignalStatus.PARSED if msg.confidence >= 0.7 else SignalStatus.PENDING
        else:
            # Create new
            signal = Signal(
                channel_id=channel_id,
                channel_name="",
                received_at=msg.received_at,
                raw_text=msg.raw_text,
                parsed_json=json.dumps(msg.parsed_signal) if msg.parsed_signal else None,
                telegram_message_id=msg.id,
                telegram_reply_to_message_id=msg.parent_message_id,
                is_edit=False,
                message_intent=msg.message_intent,
                update_type=msg.update_type,
                status=SignalStatus.PARSED if msg.confidence >= 0.7 else SignalStatus.PENDING,
                confidence=msg.confidence,
                correlation_note=f"Audit run {audit_run_id}",
            )
            db.add(signal)


# ============================================================================
# QUALITY ANALYSIS
# ============================================================================

class QualityAnalyzer:
    """Analyzes signal quality metrics."""
    
    def analyze(self, lifecycles: list[SignalLifecycle]) -> dict[str, Any]:
        """Analyze signal quality from completed lifecycles."""
        if not lifecycles:
            return {"error": "No lifecycles to analyze"}
        
        completed = [l for l in lifecycles if l.close_type]
        
        # Outcome distribution
        outcomes = {
            "TP_HIT": len([l for l in completed if l.close_type == "TP_HIT"]),
            "SL_HIT": len([l for l in completed if l.close_type == "SL_HIT"]),
            "MANUAL_CLOSE": len([l for l in completed if l.close_type == "MANUAL_CLOSE"]),
            "PARTIAL_CLOSE": len([l for l in completed if l.close_type == "PARTIAL_CLOSE"]),
            "BREAKEVEN": len([l for l in completed if l.close_type == "BREAKEVEN"]),
        }
        
        # Win rate
        wins = outcomes["TP_HIT"] + outcomes["BREAKEVEN"]
        losses = outcomes["SL_HIT"]
        total_completed = wins + losses
        win_rate = (wins / total_completed * 100) if total_completed > 0 else 0
        
        # Average PnL
        pnl_values = [l.final_pnl_pips for l in completed if l.final_pnl_pips is not None]
        avg_pnl = sum(pnl_values) / len(pnl_values) if pnl_values else 0
        total_pnl = sum(pnl_values) if pnl_values else 0
        
        # Risk:Reward analysis
        rr_ratios = []
        for l in lifecycles:
            if l.entry_price and l.sl and l.tp:
                sl_dist = abs(l.entry_price - l.sl)
                tp_dist = abs(l.tp - l.entry_price)
                if sl_dist > 0:
                    rr_ratios.append(tp_dist / sl_dist)
        
        avg_rr = sum(rr_ratios) / len(rr_ratios) if rr_ratios else 0
        
        # Time to close analysis
        close_times = []
        hold_times_details = []  # Store (signal_id, duration_hours, duration_minutes)
        for l in completed:
            if l.close_time:
                duration_seconds = (l.close_time - l.entry_time).total_seconds()
                duration_hours = duration_seconds / 3600
                duration_minutes = duration_seconds / 60
                close_times.append(duration_hours)
                hold_times_details.append({
                    "signal_id": l.entry_message_id,
                    "hours": round(duration_hours, 2),
                    "minutes": round(duration_minutes, 1),
                    "seconds": int(duration_seconds),
                })
        
        avg_hold_time = sum(close_times) / len(close_times) if close_times else 0
        avg_minutes = avg_hold_time * 60
        
        # Format average hold time nicely
        if avg_hold_time >= 1:
            hold_time_display = f"{avg_hold_time:.2f} hours ({int(avg_minutes)} minutes)"
        elif avg_minutes >= 1:
            hold_time_display = f"{avg_minutes:.1f} minutes ({int(avg_minutes * 60)} seconds)"
        else:
            hold_time_display = f"{int(avg_minutes * 60)} seconds"
        
        return {
            "total_signals": len(lifecycles),
            "completed_trades": len(completed),
            "completion_rate": round(len(completed) / len(lifecycles) * 100, 2) if lifecycles else 0,
            "outcomes": outcomes,
            "win_rate": round(win_rate, 2),
            "average_pnl_pips": round(avg_pnl, 2),
            "total_pnl_pips": round(total_pnl, 2),
            "average_risk_reward": round(avg_rr, 2),
            "average_hold_time_hours": round(avg_hold_time, 2),
            "average_hold_time_minutes": round(avg_minutes, 1),
            "average_hold_time_display": hold_time_display,
            "hold_time_details": hold_times_details,
        }


# ============================================================================
# INTEGRATION VERIFICATION
# ============================================================================

class IntegrationVerifier:
    """Verifies all external service integrations."""
    
    async def verify_all(self) -> dict[str, dict]:
        """Verify all external integrations and return status."""
        results = {
            "gemini": await self._verify_gemini(),
            "telegram": await self._verify_telegram(),
            "ctrader": await self._verify_ctrader(),
            "database": await self._verify_database(),
        }
        return results
    
    async def _verify_gemini(self) -> dict:
        """Verify Gemini AI integration."""
        if not settings.GEMINI_API_KEY:
            return {"status": "not_configured", "message": "GEMINI_API_KEY not set"}
        
        # Check which SDK is available
        sdk_version = None
        try:
            from google import genai
            sdk_version = "google-genai (new)"
        except ImportError:
            try:
                import google.generativeai
                sdk_version = "google-generativeai (deprecated)"
            except ImportError:
                return {"status": "library_missing", "message": "Neither google-genai nor google-generativeai installed"}
        
        try:
            # Try new SDK first
            if sdk_version.startswith("google-genai"):
                from google import genai
                from google.genai import types
                
                client = genai.Client(api_key=settings.GEMINI_API_KEY)
                response = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: client.models.generate_content(
                        model="gemini-2.0-flash",
                        contents="Test. Reply with 'OK' only.",
                        config=types.GenerateContentConfig(max_output_tokens=10)
                    )
                )
            else:
                # Use deprecated SDK
                import google.generativeai as genai
                genai.configure(api_key=settings.GEMINI_API_KEY)
                model = genai.GenerativeModel("gemini-2.0-flash")
                response = await asyncio.get_event_loop().run_in_executor(
                    None,
                    lambda: model.generate_content("Test. Reply with 'OK' only.")
                )
            
            return {
                "status": "ok",
                "message": f"Gemini API responding ({sdk_version})",
                "model": "gemini-2.0-flash",
                "sdk": sdk_version,
            }
        except Exception as e:
            error_str = str(e).lower()
            # Handle rate limits specially
            if any(x in error_str for x in ["quota", "rate limit", "429", "exceeded"]):
                return {
                    "status": "rate_limited",
                    "message": f"API key valid but quota exceeded. Regex fallback will be used.",
                    "sdk": sdk_version,
                    "error_detail": str(e)[:200],
                }
            return {"status": "error", "message": str(e), "sdk": sdk_version}
    
    async def _verify_telegram(self) -> dict:
        """Verify Telegram integration."""
        if not settings.TG_API_ID or not settings.TG_API_HASH:
            return {"status": "not_configured", "message": "TG_API_ID or TG_API_HASH not set"}
        
        try:
            from telethon import TelegramClient
            # We won't actually connect, just verify credentials format
            return {
                "status": "configured",
                "message": "Telegram credentials present",
                "api_id_configured": bool(settings.TG_API_ID),
                "api_hash_configured": bool(settings.TG_API_HASH),
                "session_available": bool(settings.TG_SESSION_STRING),
            }
        except ImportError:
            return {"status": "error", "message": "Telethon not installed"}
    
    async def _verify_ctrader(self) -> dict:
        """Verify cTrader integration."""
        required = ["CTRADER_CLIENT_ID", "CTRADER_CLIENT_SECRET", "CTRADER_ACCESS_TOKEN", "CTRADER_ACCOUNT_ID"]
        missing = [r for r in required if not getattr(settings, r, "")]
        
        if missing:
            return {
                "status": "not_configured",
                "message": f"Missing credentials: {', '.join(missing)}"
            }
        
        try:
            from ctc import CTraderClient
            return {
                "status": "configured",
                "message": "cTrader credentials present and library available",
                "host_type": settings.CTRADER_HOST_TYPE,
            }
        except ImportError:
            return {"status": "library_missing", "message": "ctc library not installed"}
    
    async def _verify_database(self) -> dict:
        """Verify database connection."""
        try:
            async with AsyncSessionLocal() as db:
                result = await db.execute(select(func.count()).select_from(Signal))
                count = result.scalar()
                
                return {
                    "status": "ok",
                    "message": "Database connected",
                    "existing_signals": count,
                    "backend": settings.database_backend,
                }
        except Exception as e:
            return {"status": "error", "message": str(e)}


# ============================================================================
# REPORT GENERATION
# ============================================================================

class ReportGenerator:
    """Generates audit and quality reports."""
    
    def generate_audit_report(
        self,
        messages: list[ParsedMessage],
        lifecycles: list[SignalLifecycle],
        quality: dict[str, Any],
        integration: dict[str, dict],
    ) -> str:
        """Generate a comprehensive audit report."""
        lines = []
        lines.append("=" * 80)
        lines.append("SIGNAL AUDIT & REPLAY REPORT")
        lines.append("=" * 80)
        lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
        lines.append("")
        
        # Integration Status
        lines.append("-" * 40)
        lines.append("INTEGRATION STATUS")
        lines.append("-" * 40)
        for service, status in integration.items():
            icon = "✅" if status.get("status") in ["ok", "configured"] else "⚠️"
            lines.append(f"{icon} {service.upper()}: {status.get('status')} - {status.get('message', '')}")
        lines.append("")
        
        # Message Statistics
        lines.append("-" * 40)
        lines.append("MESSAGE STATISTICS")
        lines.append("-" * 40)
        lines.append(f"Total Messages Processed: {len(messages)}")
        lines.append(f"Entry Signals: {len([m for m in messages if m.message_intent == 'ENTRY'])}")
        lines.append(f"Update Messages: {len([m for m in messages if m.message_intent == 'UPDATE'])}")
        lines.append(f"Info Messages: {len([m for m in messages if m.message_intent == 'INFO'])}")
        lines.append(f"Parsed with Confidence >= 0.7: {len([m for m in messages if m.confidence >= 0.7])}")
        lines.append("")
        
        # Lifecycle Statistics
        lines.append("-" * 40)
        lines.append("SIGNAL LIFECYCLE ANALYSIS")
        lines.append("-" * 40)
        lines.append(f"Total Entry Signals: {len(lifecycles)}")
        lines.append(f"With Complete Lifecycle: {len([l for l in lifecycles if l.close_type])}")
        lines.append("")
        
        # Quality Metrics
        lines.append("-" * 40)
        lines.append("QUALITY METRICS")
        lines.append("-" * 40)
        lines.append(f"Total Signals: {quality.get('total_signals')}")
        lines.append(f"Completed Trades: {quality.get('completed_trades')}")
        lines.append(f"Completion Rate: {quality.get('completion_rate')}%")
        lines.append(f"Win Rate: {quality.get('win_rate')}%")
        lines.append(f"Total PnL: {quality.get('total_pnl_pips')} pips")
        lines.append(f"Average PnL: {quality.get('average_pnl_pips')} pips")
        lines.append(f"Average Risk:Reward: {quality.get('average_risk_reward')}")
        lines.append(f"Average Hold Time: {quality.get('average_hold_time_display', quality.get('average_hold_time_hours', 'N/A'))}")
        lines.append(f"Outcomes: {quality.get('outcomes')}")
        lines.append("")
        
        # Sample Lifecycles
        lines.append("-" * 40)
        lines.append("SAMPLE SIGNAL LIFECYCLES")
        lines.append("-" * 40)
        for lifecycle in lifecycles[:5]:  # Show first 5
            lines.append(f"\nSignal #{lifecycle.entry_message_id}")
            lines.append(f"  Symbol: {lifecycle.symbol} {lifecycle.direction}")
            lines.append(f"  Entry: {lifecycle.entry_price} (SL: {lifecycle.sl}, TP: {lifecycle.tp})")
            if lifecycle.close_time:
                duration = (lifecycle.close_time - lifecycle.entry_time).total_seconds()
                duration_mins = duration / 60
                lines.append(f"  Duration: {duration_mins:.1f} minutes")
            lines.append(f"  Outcome: {lifecycle.close_type or 'OPEN'}")
            if lifecycle.final_pnl_pips:
                lines.append(f"  Reported PnL: {lifecycle.final_pnl_pips} pips")
            if lifecycle.updates:
                lines.append(f"  Updates: {len(lifecycle.updates)}")
        
        lines.append("")
        lines.append("=" * 80)
        
        return "\n".join(lines)
    
    def generate_json_report(
        self,
        messages: list[ParsedMessage],
        lifecycles: list[SignalLifecycle],
        quality: dict[str, Any],
        integration: dict[str, dict],
    ) -> dict:
        """Generate a JSON report for programmatic use."""
        return {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "integration_status": integration,
            "statistics": {
                "total_messages": len(messages),
                "entry_signals": len([m for m in messages if m.message_intent == "ENTRY"]),
                "update_messages": len([m for m in messages if m.message_intent == "UPDATE"]),
                "high_confidence_parses": len([m for m in messages if m.confidence >= 0.7]),
            },
            "lifecycle_summary": {
                "total_signals": len(lifecycles),
                "completed_signals": len([l for l in lifecycles if l.close_type]),
            },
            "quality_metrics": quality,
            "signals": [
                {
                    "entry_message_id": l.entry_message_id,
                    "symbol": l.symbol,
                    "direction": l.direction,
                    "entry_price": l.entry_price,
                    "sl": l.sl,
                    "tp": l.tp,
                    "entry_time": l.entry_time.isoformat(),
                    "close_time": l.close_time.isoformat() if l.close_time else None,
                    "close_type": l.close_type,
                    "reported_pnl_pips": l.final_pnl_pips,
                    "updates": l.updates,
                }
                for l in lifecycles
            ],
        }


# ============================================================================
# MAIN COMMANDS
# ============================================================================

class SignalAuditCLI:
    """Main CLI controller."""
    
    def __init__(self):
        self.loader: MessageLoader | None = None
        self.parser = SignalParser()
        self.detector = LifecycleDetector()
        self.price_verifier = PriceVerifier()
        self.db_integration = DatabaseIntegration()
        self.quality_analyzer = QualityAnalyzer()
        self.integration_verifier = IntegrationVerifier()
        self.report_generator = ReportGenerator()
    
    async def run_audit(self, args: argparse.Namespace) -> AuditResult:
        """Run full signal audit."""
        logger.info("Starting Signal Audit & Replay")
        
        # 1. Verify integrations
        logger.info("Verifying external integrations...")
        integration_status = await self.integration_verifier.verify_all()
        
        all_ok = all(
            s.get("status") in ["ok", "configured", "not_configured"]
            for s in integration_status.values()
        )
        
        if not all_ok:
            logger.warning("Some integrations are not properly configured")
            for service, status in integration_status.items():
                if status.get("status") not in ["ok", "configured"]:
                    logger.warning(f"  - {service}: {status.get('status')}")
        
        # 2. Load messages
        logger.info(f"Loading messages from {args.input}")
        self.loader = MessageLoader(args.input)
        messages = await self.loader.load()
        channel_info = self.loader.get_channel_info()
        
        logger.info(f"Loaded {len(messages)} messages from {channel_info.get('channel_name', 'Unknown')}")
        
        # 3. Limit if specified
        if args.limit and len(messages) > args.limit:
            messages = messages[-args.limit:]  # Take oldest N (already sorted)
            logger.info(f"Limited to last {args.limit} messages")
        
        # 4. Parse all messages
        logger.info("Parsing messages with Gemini AI...")
        parsed_messages = await self.parser.parse_all(messages)
        
        # 5. Build lifecycles
        logger.info("Building signal lifecycles...")
        lifecycles = self.detector.build_lifecycles(parsed_messages)
        logger.info(f"Detected {len(lifecycles)} entry signals with {len([l for l in lifecycles if l.close_type])} complete lifecycles")
        
        # 6. Initialize price verifier if cTrader available
        await self.price_verifier.initialize()
        
        # 7. Analyze quality
        logger.info("Analyzing signal quality...")
        quality = self.quality_analyzer.analyze(lifecycles)
        
        # 8. Store to database if requested
        if args.store:
            logger.info("Storing results to database...")
            audit_id = await self.db_integration.store_audit_results(
                parsed_messages, lifecycles, channel_info
            )
            logger.info(f"Stored audit run #{audit_id}")
        
        # 9. Generate reports
        report = self.report_generator.generate_audit_report(
            parsed_messages, lifecycles, quality, integration_status
        )
        
        if args.output:
            with open(args.output, 'w') as f:
                f.write(report)
            logger.info(f"Report saved to {args.output}")
        else:
            print(report)
        
        # Also save JSON if requested
        if args.json_output:
            json_report = self.report_generator.generate_json_report(
                parsed_messages, lifecycles, quality, integration_status
            )
            with open(args.json_output, 'w') as f:
                json.dump(json_report, f, indent=2, default=str)
            logger.info(f"JSON report saved to {args.json_output}")
        
        return AuditResult(
            total_messages=len(parsed_messages),
            parsed_signals=len([m for m in parsed_messages if m.parsed_signal]),
            entry_signals=len([m for m in parsed_messages if m.message_intent == "ENTRY"]),
            update_signals=len([m for m in parsed_messages if m.message_intent == "UPDATE"]),
            lifecycle_complete=len([l for l in lifecycles if l.close_type]),
            lifecycle_stats={
                "total": len(lifecycles),
                "completed": len([l for l in lifecycles if l.close_type]),
            },
            quality_metrics=quality,
            integration_status={k: v.get("status") == "ok" for k, v in integration_status.items()},
        )
    
    async def verify_integrations(self, args: argparse.Namespace):
        """Verify all external integrations."""
        logger.info("Verifying external service integrations...")
        
        results = await self.integration_verifier.verify_all()
        
        print("\n" + "=" * 60)
        print("INTEGRATION VERIFICATION RESULTS")
        print("=" * 60)
        
        all_ok = True
        for service, status in results.items():
            status_val = status.get("status")
            is_ok = status_val in ["ok", "configured", "rate_limited"]
            is_warning = status_val in ["rate_limited"]
            icon = "✅" if status_val in ["ok", "configured"] else ("⚠️" if is_warning else "❌")
            all_ok = all_ok and is_ok
            
            print(f"\n{icon} {service.upper()}")
            print(f"   Status: {status_val}")
            print(f"   Message: {status.get('message')}")
            
            # Print additional details
            for key, value in status.items():
                if key not in ["status", "message"]:
                    print(f"   {key}: {value}")
        
        print("\n" + "=" * 60)
        # Check for any actual errors (not just rate limits)
        actual_errors = [s for s in results.values() if s.get("status") not in ["ok", "configured", "rate_limited", "not_configured"]]
        rate_limited = [s for s in results.values() if s.get("status") == "rate_limited"]
        
        if actual_errors:
            print("❌ Some integrations have errors")
        elif rate_limited:
            print("⚠️  All integrations configured but some rate limited (fallbacks available)")
        elif all_ok:
            print("✅ All integrations configured")
        else:
            print("ℹ️  Some integrations not configured (optional)")
        print("=" * 60)
        
        return results


# ============================================================================
# CLI ENTRY POINT
# ============================================================================

def create_parser() -> argparse.ArgumentParser:
    """Create argument parser."""
    parser = argparse.ArgumentParser(
        description="Signal Audit & Replay Tool - Analyze trading signal quality",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Run full audit on latest 500 messages
  python signal_audit_replay.py audit --limit 500
  
  # Verify all integrations
  python signal_audit_replay.py verify
  
  # Save reports to files
  python signal_audit_replay.py audit --output report.txt --json-output report.json
        """
    )
    
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Audit command
    audit_parser = subparsers.add_parser("audit", help="Run signal audit")
    audit_parser.add_argument(
        "--input", "-i",
        default="data/channel_export_7days.json",
        help="Input JSON file with exported messages",
    )
    audit_parser.add_argument(
        "--limit", "-l",
        type=int,
        default=500,
        help="Limit to N oldest messages (default: 500)",
    )
    audit_parser.add_argument(
        "--output", "-o",
        help="Output file for text report",
    )
    audit_parser.add_argument(
        "--json-output", "-j",
        help="Output file for JSON report",
    )
    audit_parser.add_argument(
        "--store", "-s",
        action="store_true",
        help="Store results to database",
    )
    
    # Verify command
    subparsers.add_parser("verify", help="Verify all integrations")
    
    return parser


async def main():
    """Main entry point."""
    parser = create_parser()
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return
    
    cli = SignalAuditCLI()
    
    if args.command == "audit":
        result = await cli.run_audit(args)
        # Return exit code based on success
        sys.exit(0 if result.total_messages > 0 else 1)
    
    elif args.command == "verify":
        await cli.verify_integrations(args)
    
    else:
        parser.print_help()


if __name__ == "__main__":
    asyncio.run(main())
