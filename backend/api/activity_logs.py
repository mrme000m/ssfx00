"""
Activity logs router — /activity-logs

Returns a unified timeline of signal, trade, and account events.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Account, Signal, SignalStatus, Trade, TradeStatus
from backend.models.session import get_db
from backend.schemas.api import (
    ActivityLogOut,
    ActivityLogSource,
    ActivityLogStatus,
)

router = APIRouter(prefix="/activity-logs", tags=["activity-logs"], dependencies=[Depends(require_auth)])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _to_iso(value: datetime | None) -> str:
    if not value:
        return _now_iso()
    return value.isoformat()


@router.get("", response_model=list[ActivityLogOut])
async def list_activity_logs(
    status: ActivityLogStatus | None = Query(None, description="Filter: executed, skipped, error, info"),
    source: ActivityLogSource = Query(ActivityLogSource.ALL, description="Filter: all, signal, trade, account"),
    account_id: int | None = Query(None, description="Optional account filter"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
) -> list[ActivityLogOut]:
    """
    Unified activity logs across signal/trade/account events.

    Phase 1 implementation uses existing persisted tables only.
    """
    logs: list[dict[str, Any]] = []
    raw_status = status.value if status else ""
    raw_source = source.value

    fetch_signal = raw_source in {"all", "signal"}
    fetch_trade = raw_source in {"all", "trade"}
    fetch_account = raw_source in {"all", "account"}

    fetch_window = min(max(limit + offset, 20), 500)

    if fetch_signal:
        signal_stmt = select(Signal).order_by(Signal.received_at.desc()).limit(fetch_window)
        if account_id is not None:
            signal_stmt = signal_stmt.where(Signal.channel_id == account_id)
        signal_rows = (await db.execute(signal_stmt)).scalars().all()
        logs.extend(_signal_logs(signal_rows))

    if fetch_trade:
        trade_stmt = (
            select(Trade, Account.label)
            .outerjoin(Account, Trade.account_id == Account.id)
            .order_by(Trade.open_time.desc().nullslast(), Trade.id.desc())
            .limit(fetch_window)
        )
        if account_id is not None:
            trade_stmt = trade_stmt.where(Trade.account_id == account_id)
        trade_rows = (await db.execute(trade_stmt)).all()
        logs.extend(_trade_logs(trade_rows))

    if fetch_account:
        account_stmt = select(Account).order_by(Account.created_at.desc()).limit(fetch_window)
        if account_id is not None:
            account_stmt = account_stmt.where(Account.id == account_id)
        account_rows = (await db.execute(account_stmt)).scalars().all()
        logs.extend(_account_logs(account_rows))

    # Unified ordering
    logs.sort(key=lambda item: item.get("timestamp", ""), reverse=True)

    if raw_status:
        logs = [item for item in logs if item.get("status") == raw_status]

    return logs[offset:offset + limit]


def _signal_logs(signals: list[Signal]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for signal in signals:
        mapped_status = _map_signal_status(signal.status)
        out.append(
            {
                "id": f"signal-{signal.id}",
                "source": "signal",
                "event_type": "signal_received",
                "timestamp": _to_iso(signal.received_at),
                "status": mapped_status,
                "message": (signal.raw_text or "").replace("\n", " ").strip()[:220] or "(empty signal)",
                "account_id": None,
                "account_label": signal.channel_name or "Telegram Channel",
                "signal_id": signal.id,
                "trade_id": None,
                "symbol": None,
                "direction": None,
            }
        )
    return out


def _trade_logs(trades_with_accounts: list[tuple[Trade, str | None]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for trade, account_label in trades_with_accounts:
        open_status = _map_trade_status(trade.status)
        out.append(
            {
                "id": f"trade-open-{trade.id}",
                "source": "trade",
                "event_type": "trade_opened",
                "timestamp": _to_iso(trade.open_time),
                "status": open_status,
                "message": f"{trade.symbol} {trade.direction} opened (vol={trade.volume})",
                "account_id": trade.account_id,
                "account_label": account_label or (f"Account #{trade.account_id}" if trade.account_id else "Unknown Account"),
                "signal_id": trade.signal_id,
                "trade_id": trade.id,
                "symbol": trade.symbol,
                "direction": trade.direction,
            }
        )

        if trade.close_time:
            close_status = "executed" if trade.status == TradeStatus.CLOSED else _map_trade_status(trade.status)
            close_message = f"{trade.symbol} {trade.direction} closed"
            if trade.pnl is not None:
                close_message += f" (pnl={trade.pnl:.2f})"
            out.append(
                {
                    "id": f"trade-close-{trade.id}",
                    "source": "trade",
                    "event_type": "trade_closed",
                    "timestamp": _to_iso(trade.close_time),
                    "status": close_status,
                    "message": close_message,
                    "account_id": trade.account_id,
                    "account_label": account_label or (f"Account #{trade.account_id}" if trade.account_id else "Unknown Account"),
                    "signal_id": trade.signal_id,
                    "trade_id": trade.id,
                    "symbol": trade.symbol,
                    "direction": trade.direction,
                }
            )
    return out


def _account_logs(accounts: list[Account]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for account in accounts:
        status_label = "Active" if account.is_active else "Inactive"
        balance_part = f", balance={account.balance:.2f}" if account.balance is not None else ""
        out.append(
            {
                "id": f"account-{account.id}",
                "source": "account",
                "event_type": "account_seen",
                "timestamp": _to_iso(account.created_at),
                "status": "info",
                "message": f"{status_label} account detected: {account.label}{balance_part}",
                "account_id": account.id,
                "account_label": account.label,
                "signal_id": None,
                "trade_id": None,
                "symbol": None,
                "direction": None,
            }
        )
    return out


def _map_signal_status(value: SignalStatus | str | None) -> str:
    raw = value.value if isinstance(value, SignalStatus) else str(value or "").upper()
    if raw == "EXECUTED":
        return "executed"
    if raw == "SKIPPED":
        return "skipped"
    if raw == "FAILED":
        return "error"
    return "info"


def _map_trade_status(value: TradeStatus | str | None) -> str:
    raw = value.value if isinstance(value, TradeStatus) else str(value or "").upper()
    if raw in {"OPEN", "CLOSED"}:
        return "executed"
    if raw in {"ERROR", "CANCELLED"}:
        return "error"
    return "info"
