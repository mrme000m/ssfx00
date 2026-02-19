"""
Dashboard stats router — /dashboard
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Signal, SignalStatus, Trade, TradeStatus
from backend.models.session import get_db
from backend.schemas.api import DashboardStats

router = APIRouter(prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(require_auth)])


@router.get("/stats", response_model=DashboardStats)
async def get_dashboard_stats(
    period: str | None = Query(None, description="7d, 30d, all"),
    db: AsyncSession = Depends(get_db),
):
    # Total trades
    total_trades_q = await db.execute(select(func.count(Trade.id)))
    total_trades = total_trades_q.scalar() or 0

    # Active (open) trades
    active_q = await db.execute(
        select(func.count(Trade.id)).where(Trade.status == TradeStatus.OPEN)
    )
    active_trades = active_q.scalar() or 0

    # Closed trades with P&L
    closed_q = await db.execute(
        select(Trade).where(Trade.status == TradeStatus.CLOSED)
    )
    closed_trades = closed_q.scalars().all()

    total_pnl = sum(t.pnl or 0 for t in closed_trades)
    winning = [t for t in closed_trades if (t.pnl or 0) > 0]
    win_rate = (len(winning) / len(closed_trades) * 100) if closed_trades else 0.0

    # Signals
    total_signals_q = await db.execute(select(func.count(Signal.id)))
    total_signals = total_signals_q.scalar() or 0

    executed_signals_q = await db.execute(
        select(func.count(Signal.id)).where(Signal.status == SignalStatus.EXECUTED)
    )
    executed_signals = executed_signals_q.scalar() or 0

    failed_signals_q = await db.execute(
        select(func.count(Signal.id)).where(Signal.status == SignalStatus.FAILED)
    )
    failed_signals = failed_signals_q.scalar() or 0

    return DashboardStats(
        total_trades=total_trades,
        win_rate=round(win_rate, 1),
        total_pnl=round(total_pnl, 2),
        net_pnl=round(total_pnl, 2),  # TODO: subtract commissions/fees
        active_trades=active_trades,
        total_signals=total_signals,
        executed_signals=executed_signals,
        failed_signals=failed_signals,
    )
