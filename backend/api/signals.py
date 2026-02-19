"""
Signals router — /signals
"""

from __future__ import annotations

import json
import logging
from uuid import uuid4
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Channel, Signal, SignalStatus
from backend.models.session import get_db
from backend.schemas.api import SignalOut, SignalExecuteRequest
from backend.services import signal_parser
from backend.services.signal_replay import SignalReplayEngine
from backend.services.signal_verifier import SignalVerifier

router = APIRouter(prefix="/signals", tags=["signals"], dependencies=[Depends(require_auth)])
logger = logging.getLogger(__name__)


def _signal_to_out(s: Signal, fallback_channel_name: str | None = None) -> SignalOut:
    """Convert a Signal ORM object to the response schema."""
    parsed: dict[str, Any] | None = None
    if s.parsed_json:
        try:
            parsed = json.loads(s.parsed_json)
        except (json.JSONDecodeError, TypeError):
            parsed = None
    channel_name = (s.channel_name or "").strip() or (fallback_channel_name or "")
    return SignalOut(
        id=s.id,
        channel_id=s.channel_id,
        channel_name=channel_name,
        received_at=s.received_at,
        raw_text=s.raw_text,
        telegram_message_id=s.telegram_message_id,
        telegram_reply_to_message_id=s.telegram_reply_to_message_id,
        is_edit=s.is_edit,
        edited_at=s.edited_at,
        message_intent=s.message_intent,
        update_type=s.update_type,
        parent_signal_id=s.parent_signal_id,
        correlation_note=s.correlation_note,
        parsed_json=parsed,
        status=s.status.value if isinstance(s.status, SignalStatus) else str(s.status),
        confidence=s.confidence,
        error_message=s.error_message,
    )


@router.get("", 
    response_model=list[SignalOut],
    summary="List Trading Signals",
    description="""
    Retrieve trading signals with optional filtering.
    
    Signals are automatically parsed from Telegram messages using AI (Gemini) or regex patterns.
    
    **Filters:**
    - `status`: RECEIVED, PARSED, PENDING, EXECUTED, FAILED, SKIPPED
    - `channel`: Filter by channel_id
    - `limit`: Maximum results (1-500, default: 50)
    - `offset`: Pagination offset
    """,
)
async def list_signals(
    status: str | None = Query(None, description="Filter by status: RECEIVED, PARSED, PENDING, EXECUTED, FAILED, SKIPPED"),
    channel: str | None = Query(None, description="Filter by channel_id"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    q = (
        select(Signal, Channel.name)
        .outerjoin(Channel, Signal.channel_id == Channel.id)
        .order_by(Signal.received_at.desc())
    )
    if status:
        q = q.where(Signal.status == status)
    if channel:
        q = q.where(Signal.channel_id == int(channel))
    q = q.offset(offset).limit(limit)
    result = await db.execute(q)
    return [_signal_to_out(signal, channel_name) for signal, channel_name in result.all()]


@router.post("/{signal_id}/execute")
async def execute_signal(
    signal_id: int,
    body: SignalExecuteRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Manually execute a pending/failed signal."""
    trace_id = f"exec-{signal_id}-{uuid4().hex[:8]}"
    signal = await db.get(Signal, signal_id)
    if not signal:
        logger.warning("[EXEC_TRACE %s] signal not found", trace_id)
        raise HTTPException(status_code=404, detail="Signal not found")

    from backend.services.trade_manager import execute_signal_manually

    account_id = body.account_id if body else None
    overrides = body.overrides if body else None
    logger.info(
        "[EXEC_TRACE %s] manual execute request received signal_id=%s account_id=%s overrides=%s status=%s",
        trace_id,
        signal_id,
        account_id,
        json.dumps(overrides, default=str) if overrides else None,
        signal.status.value if isinstance(signal.status, SignalStatus) else signal.status,
    )
    result = await execute_signal_manually(signal_id, account_id, overrides, trace_id=trace_id)
    logger.info(
        "[EXEC_TRACE %s] manual execute result success=%s keys=%s error=%s",
        trace_id,
        result.get("success"),
        sorted(result.keys()),
        result.get("error"),
    )

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Execution failed"))

    # Re-read signal to get updated status
    await db.refresh(signal)
    return _signal_to_out(signal)


@router.post("/{signal_id}/preview")
async def preview_signal(
    signal_id: int,
    body: SignalExecuteRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Preview routed execution plan for a parsed signal without placing trades."""
    from backend.services.trade_manager import preview_signal_execution

    account_id = body.account_id if body else None
    overrides = body.overrides if body else None
    
    result = await preview_signal_execution(signal_id, account_id, overrides)
    if not result.get("success"):
        detail = result.get("error", "Preview failed")
        status_code = 404 if detail == "Signal not found" else 400
        raise HTTPException(status_code=status_code, detail=detail)

    return result


@router.post("/parse-batch")
async def parse_batch_signals(
    background_tasks: BackgroundTasks,
    batch_size: int = Query(50, ge=1, le=500, description="Number of signals to parse"),
    db: AsyncSession = Depends(get_db),
):
    """
    Trigger batch parsing of pending signals using Gemini AI.
    Parses signals in the background and returns immediately.
    """
    # Count pending signals
    result = await db.execute(
        select(func.count(Signal.id)).where(Signal.status == SignalStatus.PENDING)
    )
    pending_count = result.scalar()
    
    if pending_count == 0:
        return {
            "message": "No pending signals to parse",
            "pending_count": 0,
        }
    
    # Trigger background task
    background_tasks.add_task(
        _parse_signals_background,
        batch_size=min(batch_size, pending_count)
    )
    
    return {
        "message": f"Parsing started for up to {batch_size} signals",
        "pending_count": pending_count,
        "batch_size": min(batch_size, pending_count),
    }


@router.get("/stats")
async def get_signal_stats(
    days: int = Query(7, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    """Get signal statistics for the last N days."""
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days + 1)
    
    # Count by status
    result = await db.execute(
        select(Signal.status, func.count(Signal.id))
        .where(Signal.received_at >= cutoff_date)
        .group_by(Signal.status)
    )
    
    stats_by_status = {str(status.value if isinstance(status, SignalStatus) else status): count for status, count in result.all()}
    
    # Total signals
    result = await db.execute(
        select(func.count(Signal.id))
        .where(Signal.received_at >= cutoff_date)
    )
    total = result.scalar()
    
    # Average confidence for parsed signals
    result = await db.execute(
        select(func.avg(Signal.confidence))
        .where(Signal.received_at >= cutoff_date)
        .where(Signal.status == SignalStatus.PARSED)
    )
    avg_confidence = result.scalar() or 0.0
    
    return {
        "days": days,
        "total_signals": total,
        "by_status": stats_by_status,
        "average_confidence": round(float(avg_confidence), 2),
    }


async def _parse_signals_background(batch_size: int):
    """Background task to parse signals with Gemini AI."""
    from backend.models.session import AsyncSessionLocal
    
    async with AsyncSessionLocal() as db:
        # Get pending signals
        result = await db.execute(
            select(Signal)
            .where(Signal.status == SignalStatus.PENDING)
            .order_by(Signal.received_at.desc())
            .limit(batch_size)
        )
        signals = result.scalars().all()
        
        for signal in signals:
            try:
                # Parse with Gemini
                parsed = await signal_parser.parse_signal(signal.raw_text)
                
                # Check if it's a valid trading signal
                if parsed.get("symbol") and parsed.get("direction"):
                    signal.status = SignalStatus.PARSED
                    signal.parsed_json = json.dumps(parsed)
                    signal.confidence = parsed.get("confidence", 0.0)
                    signal.error_message = None
                else:
                    # Not a trading signal (ad, announcement, etc.)
                    signal.status = SignalStatus.SKIPPED
                    signal.error_message = "Not a trading signal - missing symbol or direction"
                
            except Exception as e:
                signal.status = SignalStatus.FAILED
                signal.error_message = str(e)[:500]
            
            await db.commit()


@router.post("/replay/{signal_id}")
async def replay_signal(
    signal_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Replay a historical signal to verify its accuracy.
    
    Fetches high-resolution price data from the signal's publish time
    and simulates the trade to determine actual outcome.
    """
    signal = await db.get(Signal, signal_id)
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    
    replay_engine = SignalReplayEngine(db)
    result = await replay_engine.replay_signal(signal)
    
    return result


@router.post("/replay-batch")
async def replay_batch(
    background_tasks: BackgroundTasks,
    channel_id: int = Query(None, description="Filter by channel"),
    limit: int = Query(50, ge=1, le=500, description="Max signals to replay"),
    db: AsyncSession = Depends(get_db),
):
    """
    Replay multiple signals in batch to verify accuracy.
    
    Results are stored in the signal's verification metadata.
    """
    query = select(Signal).where(Signal.status == SignalStatus.PARSED)
    
    if channel_id:
        query = query.where(Signal.channel_id == channel_id)
    
    query = query.order_by(Signal.received_at.desc()).limit(limit)
    
    result = await db.execute(query)
    signals = result.scalars().all()
    
    if not signals:
        raise HTTPException(status_code=404, detail="No parsed signals found")
    
    # Start replay in background
    async def replay_batch_task():
        from backend.models.session import AsyncSessionLocal

        async with AsyncSessionLocal() as replay_db:
            replay_engine = SignalReplayEngine(replay_db)
            for s in signals:
                try:
                    signal = await replay_db.get(Signal, s.id)
                    if signal:
                        await replay_engine.replay_signal(signal)
                except Exception as e:
                    print(f"Error replaying signal {s.id}: {e}")
    
    background_tasks.add_task(replay_batch_task)
    
    return {
        "status": "replay_started",
        "signal_count": len(signals),
        "message": f"Started replaying {len(signals)} signals in background",
    }


@router.post("/verify/{signal_id}")
async def verify_signal_with_ai(
    signal_id: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Verify signal accuracy using Gemini AI.
    
    Compares parsed signal data against actual price movement
    and provides detailed analysis.
    """
    signal = await db.get(Signal, signal_id)
    if not signal:
        raise HTTPException(status_code=404, detail="Signal not found")
    
    verifier = SignalVerifier()
    verification = await verifier.verify_signal(signal)
    
    return verification


@router.get("/replay-stats")
async def get_replay_stats(
    channel_id: int = Query(None),
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
):
    """
    Get replay statistics for verified signals.
    
    Returns win rate, average profit/loss, and other metrics.
    """
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
    
    query = select(Signal).where(
        Signal.received_at >= cutoff_date,
        Signal.status == SignalStatus.PARSED,
    )
    
    if channel_id:
        query = query.where(Signal.channel_id == channel_id)
    
    result = await db.execute(query)
    signals = result.scalars().all()
    
    # Calculate statistics from replay data
    total = len(signals)
    verified = 0
    
    wins = 0
    losses = 0
    total_pips = 0.0
    
    for signal in signals:
        if not signal.parsed_json:
            continue

        try:
            data = json.loads(signal.parsed_json) if isinstance(signal.parsed_json, str) else signal.parsed_json
        except (json.JSONDecodeError, TypeError):
            continue

        if not isinstance(data, dict):
            continue

        replay = data.get("replay_result")
        if not isinstance(replay, dict):
            continue

        verified += 1

        if replay.get("hit_tp"):
            wins += 1
            total_pips += replay.get("profit_pips", 0)
        elif replay.get("hit_sl"):
            losses += 1
            total_pips += replay.get("loss_pips", 0)
    
    win_rate = (wins / verified * 100) if verified > 0 else 0
    avg_pips = (total_pips / verified) if verified > 0 else 0
    
    return {
        "total_signals": total,
        "verified_count": verified,
        "win_count": wins,
        "loss_count": losses,
        "win_rate": round(win_rate, 2),
        "avg_pips_per_trade": round(avg_pips, 2),
        "total_pips": round(total_pips, 2),
        "period_days": days,
    }
