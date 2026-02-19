"""
Message processing pipeline with MANDATORY Vertex AI Lifecycle Management.

Telegram message → SignalLifecycleManager → DB Signal record → WS broadcast

This module enforces deterministic signal lifecycle tracking using
Google Vertex AI Gemini with persistent context across messages.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.ws import ws_manager
from backend.core.config import settings
from backend.models.db import Channel, Signal, SignalStatus
from backend.models.session import AsyncSessionLocal
from backend.schemas.ws_events import WSEventType

# MANDATORY Vertex AI Lifecycle Manager
from backend.services.signal_lifecycle_manager import (
    SignalLifecycleManager,
    initialize_signal_state,
    find_parent_signal_id,
)
from backend.schemas.signal_lifecycle import SignalIntent, SignalPhase

# Single-symbol filtering
from backend.services.signal_filter import get_signal_filter

logger = logging.getLogger(__name__)

# Global lifecycle manager instance (initialized on first use)
_lifecycle_manager: SignalLifecycleManager | None = None


def _get_lifecycle_manager() -> SignalLifecycleManager:
    """Get or initialize the mandatory lifecycle manager."""
    global _lifecycle_manager
    if _lifecycle_manager is None:
        _lifecycle_manager = SignalLifecycleManager(window_size=10)
    return _lifecycle_manager


async def handle_telegram_message(payload: dict[str, Any]) -> None:
    """
    Process an incoming Telegram message through the full pipeline.
    
    Uses MANDATORY Vertex AI for deterministic lifecycle management.
    
    In single-symbol mode, only processes signals for the configured symbol.
    Signals for other symbols are automatically skipped.
    
    Args:
        payload: Dict with keys:
            - channel_id: int
            - channel_name: str
            - message_id: int
            - text: str
            - is_edit: bool
            - timestamp: str (ISO)
            - reply_to_message_id: int (optional)
    """
    text = payload.get("text", "").strip()
    if not text:
        return
    
    # Check single-symbol filter
    signal_filter = get_signal_filter()
    should_process, skip_reason = signal_filter.should_process_signal(text)
    
    if not should_process:
        signal_filter.log_skip_reason(skip_reason, text)
        return
    
    channel_id = payload.get("channel_id")
    channel_name = payload.get("channel_name", "")
    is_edit = payload.get("is_edit", False)
    telegram_message_id = payload.get("message_id")
    reply_to_message_id = payload.get("reply_to_message_id")
    edited_at_raw = payload.get("edited_at")
    
    edited_at = None
    if edited_at_raw:
        try:
            edited_at = datetime.fromisoformat(edited_at_raw.replace("Z", "+00:00"))
        except ValueError:
            edited_at = None
    
    logger.info("Processing message from %s (edit=%s): %s", channel_name, is_edit, text[:100])
    
    async with AsyncSessionLocal() as db:
        try:
            # 1. Look up channel in DB
            db_channel = None
            if channel_id:
                result = await db.execute(
                    select(Channel).where(Channel.tg_channel_id == str(channel_id))
                )
                db_channel = result.scalar_one_or_none()
            
            db_channel_id = db_channel.id if db_channel else None
            
            # Update channel name if changed
            if db_channel and channel_name and db_channel.name != channel_name:
                db_channel.name = channel_name
            
            # Update last_signal_at
            if db_channel:
                db_channel.last_signal_at = datetime.now(timezone.utc)
            
            # 2. MANDATORY Vertex AI Lifecycle Analysis
            timestamp = payload.get("timestamp")
            if timestamp:
                timestamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            else:
                timestamp = datetime.now(timezone.utc)
            
            current_message = {
                "message_id": telegram_message_id,
                "timestamp": timestamp,
                "text": text,
                "is_edit": is_edit,
                "reply_to_message_id": reply_to_message_id,
            }
            
            try:
                lifecycle_manager = _get_lifecycle_manager()
                lifecycle = await lifecycle_manager.process_message(
                    current_message=current_message,
                    channel_id=db_channel_id,
                    db=db,
                )
            except ValueError as e:
                # Vertex AI not configured - this is a CRITICAL error
                logger.error("MANDATORY Vertex AI not configured: %s", str(e))
                # Still store the signal but mark as failed
                await _store_failed_signal(
                    db=db,
                    channel_id=db_channel_id,
                    channel_name=channel_name,
                    text=text,
                    telegram_message_id=telegram_message_id,
                    reply_to_message_id=reply_to_message_id,
                    is_edit=is_edit,
                    edited_at=edited_at,
                    error_message=f"Vertex AI mandatory but not configured: {str(e)}",
                )
                return
            except RuntimeError as e:
                # Vertex AI call failed
                logger.error("Vertex AI analysis failed: %s", str(e))
                await _store_failed_signal(
                    db=db,
                    channel_id=db_channel_id,
                    channel_name=channel_name,
                    text=text,
                    telegram_message_id=telegram_message_id,
                    reply_to_message_id=reply_to_message_id,
                    is_edit=is_edit,
                    edited_at=edited_at,
                    error_message=f"Vertex AI analysis failed: {str(e)}",
                )
                return
            
            # 3. Map lifecycle data to parsed signal format
            parsed = {
                "symbol": lifecycle.symbol,
                "direction": lifecycle.direction,
                "entry": lifecycle.entry_price,
                "sl": lifecycle.stop_loss,
                "tp1": lifecycle.take_profit_1,
                "tp2": lifecycle.take_profit_2,
                "tp3": lifecycle.take_profit_3,
                "order_type": lifecycle.order_type or "MARKET",
                "confidence": lifecycle.confidence,
                "raw_text": text,
                # Lifecycle-specific fields
                "intent": lifecycle.intent.value,
                "phase": lifecycle.phase.value,
                "is_new_signal": lifecycle.is_new_signal,
                "update_type": lifecycle.update_type.value if lifecycle.update_type else None,
                "close_reason": lifecycle.close_reason.value if lifecycle.close_reason else None,
                "close_price": lifecycle.close_price,
                "pnl_pips": lifecycle.pnl_pips,
                "pnl_percent": lifecycle.pnl_percent,
                "pnl_amount": lifecycle.pnl_amount,
                "is_partial_close": lifecycle.is_partial_close,
                "running_count": lifecycle.running_count,
            }
            
            # 4. Determine parent signal for updates
            parent_signal_id = None
            if not lifecycle.is_new_signal:
                parent_signal_id = await find_parent_signal_id(
                    lifecycle=lifecycle,
                    channel_id=db_channel_id,
                    db=db,
                )
            
            # 5. Determine signal status based on lifecycle analysis
            status, error_message = _determine_signal_status(lifecycle, parsed)
            
            # 6. Store signal in DB
            signal = Signal(
                channel_id=db_channel_id,
                channel_name=channel_name,
                received_at=datetime.now(timezone.utc),
                raw_text=text,
                parsed_json=json.dumps(parsed) if parsed.get("symbol") else None,
                telegram_message_id=telegram_message_id,
                telegram_reply_to_message_id=reply_to_message_id,
                is_edit=bool(is_edit),
                edited_at=edited_at,
                message_intent=lifecycle.intent.value,
                update_type=lifecycle.update_type.value if lifecycle.update_type else None,
                parent_signal_id=parent_signal_id,
                correlation_note=lifecycle.correlation_note,
                lifecycle_phase=lifecycle.phase.value,
                status=status,
                confidence=lifecycle.confidence,
                error_message=error_message,
            )
            db.add(signal)
            await db.flush()
            await db.refresh(signal)
            
            # 7. Initialize signal state for new ENTRY signals
            if lifecycle.is_new_signal and lifecycle.phase == SignalPhase.ENTRY:
                await initialize_signal_state(signal, lifecycle, db)
            
            await db.commit()
            
            logger.info(
                "Signal #%d stored: intent=%s phase=%s symbol=%s dir=%s status=%s conf=%.2f parent=%s",
                signal.id,
                lifecycle.intent.value,
                lifecycle.phase.value,
                parsed.get("symbol"),
                parsed.get("direction"),
                status.value,
                lifecycle.confidence,
                parent_signal_id,
            )
            
            # 8. Broadcast to WebSocket clients
            await _broadcast_signal(signal, parsed, status, lifecycle)
            
            # 9. If parsed and ready, optionally dispatch to Trade Manager
            if (
                status == SignalStatus.PARSED and 
                settings.AUTO_EXECUTE_SIGNALS and 
                lifecycle.intent == SignalIntent.ENTRY
            ):
                await _dispatch_to_trade_manager(signal.id, parsed, db)
        
        except Exception:
            logger.exception("Error processing Telegram message")
            await db.rollback()


def _determine_signal_status(
    lifecycle: SignalLifecycleContext,
    parsed: dict,
) -> tuple[SignalStatus, str | None]:
    """
    Determine the signal status based on lifecycle analysis.
    
    Returns:
        Tuple of (status, error_message)
    """
    confidence = lifecycle.confidence
    
    # Low confidence or unknown intent
    if lifecycle.intent == SignalIntent.UNKNOWN or confidence < 0.5:
        return SignalStatus.SKIPPED, f"Low confidence ({confidence:.2f}) or unknown intent"
    
    # Updates, modifications, and closes don't trigger new trades
    if lifecycle.intent in (SignalIntent.UPDATE, SignalIntent.MODIFY, SignalIntent.CLOSE):
        return (
            SignalStatus.SKIPPED,
            f"{lifecycle.intent.value} message - no trade execution (parent: {lifecycle.parent_message_id or 'unknown'})"
        )
    
    # Cancellations
    if lifecycle.intent == SignalIntent.CANCEL:
        return SignalStatus.SKIPPED, "Signal cancelled"
    
    # Informational messages
    if lifecycle.intent == SignalIntent.INFO:
        return SignalStatus.SKIPPED, "Informational message - not a trading signal"
    
    # Entry signals must have required fields
    if lifecycle.intent == SignalIntent.ENTRY:
        if not parsed.get("symbol") or not parsed.get("direction"):
            return SignalStatus.SKIPPED, "Missing symbol or direction"
        
        if confidence < 0.7:
            return SignalStatus.PENDING, None  # Needs review
        
        return SignalStatus.PARSED, None
    
    # Default fallback
    return SignalStatus.RECEIVED, None


async def _store_failed_signal(
    db: AsyncSession,
    channel_id: int | None,
    channel_name: str,
    text: str,
    telegram_message_id: int,
    reply_to_message_id: int | None,
    is_edit: bool,
    edited_at: datetime | None,
    error_message: str,
) -> None:
    """Store a signal that failed Vertex AI processing."""
    signal = Signal(
        channel_id=channel_id,
        channel_name=channel_name,
        received_at=datetime.now(timezone.utc),
        raw_text=text,
        telegram_message_id=telegram_message_id,
        telegram_reply_to_message_id=reply_to_message_id,
        is_edit=bool(is_edit),
        edited_at=edited_at,
        status=SignalStatus.FAILED,
        error_message=error_message,
    )
    db.add(signal)
    await db.commit()
    
    # Broadcast failure
    await ws_manager.broadcast(WSEventType.ERROR, {
        "message": error_message,
        "signal_id": signal.id,
        "channel_name": channel_name,
    })


async def _broadcast_signal(
    signal: Signal,
    parsed: dict,
    status: SignalStatus,
    lifecycle: SignalLifecycleContext,
) -> None:
    """Broadcast signal to WebSocket clients."""
    signal_data = {
        "id": signal.id,
        "channel_id": signal.channel_id,
        "channel_name": signal.channel_name,
        "received_at": signal.received_at.isoformat(),
        "raw_text": signal.raw_text,
        "parsed_json": parsed if parsed.get("symbol") else None,
        "telegram_message_id": signal.telegram_message_id,
        "telegram_reply_to_message_id": signal.telegram_reply_to_message_id,
        "is_edit": signal.is_edit,
        "message_intent": signal.message_intent,
        "update_type": signal.update_type,
        "parent_signal_id": signal.parent_signal_id,
        "correlation_note": signal.correlation_note,
        "lifecycle_phase": signal.lifecycle_phase,
        "status": status.value,
        "confidence": signal.confidence,
        "error_message": signal.error_message,
        # Lifecycle-specific broadcast fields
        "phase": lifecycle.phase.value,
        "intent": lifecycle.intent.value,
        "is_new_signal": lifecycle.is_new_signal,
        "close_reason": lifecycle.close_reason.value if lifecycle.close_reason else None,
        "pnl_pips": lifecycle.pnl_pips,
    }
    
    await ws_manager.broadcast(WSEventType.SIGNAL_RECEIVED, signal_data)
    
    if status == SignalStatus.PARSED:
        await ws_manager.broadcast(WSEventType.SIGNAL_PARSED, signal_data)
    
    # Broadcast lifecycle-specific events
    if lifecycle.phase == SignalPhase.CLOSED:
        await ws_manager.broadcast("signal_closed", {
            **signal_data,
            "close_reason": lifecycle.close_reason.value if lifecycle.close_reason else "UNKNOWN",
            "pnl_pips": lifecycle.pnl_pips,
        })
    elif lifecycle.phase == SignalPhase.MODIFIED:
        await ws_manager.broadcast("signal_modified", {
            **signal_data,
            "update_type": lifecycle.update_type.value if lifecycle.update_type else "OTHER",
            "new_sl": lifecycle.new_stop_loss,
            "new_tp1": lifecycle.new_take_profit_1,
        })


async def _dispatch_to_trade_manager(
    signal_id: int,
    parsed: dict,
    db: AsyncSession,
) -> None:
    """Send a parsed signal to the Trade Manager for execution."""
    from backend.services.trade_manager import process_signal
    
    try:
        trade_ids = await process_signal(signal_id, parsed)
        if trade_ids:
            logger.info("Signal #%d executed → trades: %s", signal_id, trade_ids)
        else:
            logger.info("Signal #%d dispatched but no trades created", signal_id)
    except Exception:
        logger.exception("Trade manager failed for signal #%d", signal_id)


# Legacy function for backward compatibility - redirects to new implementation
async def handle_new_message(payload: dict[str, Any]) -> None:
    """Legacy alias for handle_telegram_message."""
    await handle_telegram_message(payload)
