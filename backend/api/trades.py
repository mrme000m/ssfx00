"""
Trades router — /trades
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Trade, TradeStatus
from backend.models.session import get_db
from backend.schemas.api import TradeOut, TradeCloseRequest

router = APIRouter(prefix="/trades", tags=["trades"], dependencies=[Depends(require_auth)])


@router.get("", response_model=list[TradeOut])
async def list_trades(
    status: str | None = Query(None, description="Filter: open, closed, error"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    q = select(Trade).order_by(Trade.open_time.desc().nullslast())
    if status:
        q = q.where(Trade.status == status.upper())
    q = q.offset(offset).limit(limit)
    result = await db.execute(q)
    return result.scalars().all()


@router.post("/{trade_id}/close", response_model=TradeOut)
async def close_trade_endpoint(
    trade_id: int,
    body: TradeCloseRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Manually close (or partially close) a trade."""
    trade = await db.get(Trade, trade_id)
    if not trade:
        raise HTTPException(status_code=404, detail="Trade not found")
    if trade.status != TradeStatus.OPEN:
        raise HTTPException(status_code=400, detail="Trade is not open")

    from backend.services.trade_manager import close_trade

    volume = body.volume if body else None
    result = await close_trade(trade_id, volume)

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Close failed"))

    await db.refresh(trade)
    return trade
