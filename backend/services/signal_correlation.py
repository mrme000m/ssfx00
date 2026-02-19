"""
Signal correlation helpers for Telegram update messages.

Phase 1 goals:
- Classify incoming messages as ENTRY / UPDATE / INFO
- Correlate UPDATE messages to prior signals using deterministic keys first
- Return unresolved safely when no deterministic parent exists
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.db import Signal

ENTRY_KEYWORDS_RE = re.compile(r"\b(BUY|SELL|LONG|SHORT)\b", re.IGNORECASE)
ENTRY_FORMAT_RE = re.compile(r"\b(LIMIT|STOP|NOW|MARKET|ENTRY|SL|TP)\b", re.IGNORECASE)
UPDATE_RE = re.compile(
    r"\b(CLOSE|CLOSED|HALF|PARTIAL|TP\s*HIT|SL\s*HIT|MOVE\s*SL|BREAKEVEN|BREAK EVEN|RUNNING|BOOK|SECURE|MODIFY|CANCEL|INVALID)\b",
    re.IGNORECASE,
)


@dataclass(slots=True)
class CorrelationResult:
    parent_signal_id: int | None
    resolved: bool
    note: str
    update_type: str | None


def classify_message_intent(text: str) -> tuple[str, str | None]:
    """
    Return (intent, update_type).

    Intent values:
      - ENTRY: message likely opens a new trade signal
      - UPDATE: message updates/closes an existing signal
      - INFO: everything else
    """
    cleaned = (text or "").strip()
    if not cleaned:
        return "INFO", None

    if UPDATE_RE.search(cleaned):
        return "UPDATE", _derive_update_type(cleaned)

    if ENTRY_KEYWORDS_RE.search(cleaned) and ENTRY_FORMAT_RE.search(cleaned):
        return "ENTRY", None

    return "INFO", None


async def correlate_update_signal(db: AsyncSession, signal: Signal) -> CorrelationResult:
    """
    Correlate UPDATE signal to a parent signal using deterministic-first rules.

    Rule order:
      1) Explicit Telegram reply linkage (reply_to_message_id)
      2) Telegram edit linkage (same telegram_message_id, prior record)
      3) Unresolved (safe fallback)
    """
    if not signal.channel_id:
        return CorrelationResult(None, False, "No channel_id available for correlation", signal.update_type)

    # 1) Reply linkage is deterministic
    if signal.telegram_reply_to_message_id:
        parent = await _find_parent_by_message_id(
            db,
            channel_id=signal.channel_id,
            telegram_message_id=signal.telegram_reply_to_message_id,
            exclude_signal_id=signal.id,
        )
        if parent:
            return CorrelationResult(
                parent_signal_id=parent.id,
                resolved=True,
                note=f"Resolved via reply_to_message_id={signal.telegram_reply_to_message_id}",
                update_type=signal.update_type,
            )

    # 2) Edit linkage is deterministic
    if signal.telegram_message_id:
        parent = await _find_parent_by_edit_chain(
            db,
            channel_id=signal.channel_id,
            telegram_message_id=signal.telegram_message_id,
            exclude_signal_id=signal.id,
        )
        if parent:
            return CorrelationResult(
                parent_signal_id=parent.id,
                resolved=True,
                note=f"Resolved via edit chain for telegram_message_id={signal.telegram_message_id}",
                update_type=signal.update_type,
            )

    return CorrelationResult(
        parent_signal_id=None,
        resolved=False,
        note="Unresolved update: no deterministic reply/edit parent match",
        update_type=signal.update_type,
    )


async def _find_parent_by_message_id(
    db: AsyncSession,
    *,
    channel_id: int,
    telegram_message_id: int,
    exclude_signal_id: int | None,
) -> Signal | None:
    stmt = (
        select(Signal)
        .where(Signal.channel_id == channel_id)
        .where(Signal.telegram_message_id == telegram_message_id)
        .order_by(Signal.received_at.desc())
        .limit(1)
    )
    if exclude_signal_id:
        stmt = stmt.where(Signal.id != exclude_signal_id)

    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def _find_parent_by_edit_chain(
    db: AsyncSession,
    *,
    channel_id: int,
    telegram_message_id: int,
    exclude_signal_id: int | None,
) -> Signal | None:
    stmt = (
        select(Signal)
        .where(Signal.channel_id == channel_id)
        .where(Signal.telegram_message_id == telegram_message_id)
        .where(Signal.message_intent == "ENTRY")
        .order_by(Signal.received_at.desc())
        .limit(1)
    )
    if exclude_signal_id:
        stmt = stmt.where(Signal.id != exclude_signal_id)

    result = await db.execute(stmt)
    return result.scalar_one_or_none()


def _derive_update_type(text: str) -> str:
    upper = text.upper()
    if re.search(r"\b(MOVE\s*SL|BREAKEVEN|BREAK EVEN)\b", upper):
        return "MOVE_SL"
    if re.search(r"\b(HALF|PARTIAL)\b", upper) and re.search(r"\bCLOSE\b", upper):
        return "CLOSE_PARTIAL"
    if re.search(r"\b(TP\s*HIT|SL\s*HIT|FULL\s*CLOSE|CLOSED)\b", upper):
        return "CLOSE_FULL"
    if re.search(r"\b(CANCEL|INVALID)\b", upper):
        return "CANCEL"
    return "UPDATE"
