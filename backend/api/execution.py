"""
Advanced execution and realtime broker data APIs.

Provides direct broker-level actions for:
- Advanced order placement (market/limit/stop/stop-limit)
- Pending order management (list/modify/cancel)
- Realtime quotes
- Realtime positions and account snapshots
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Account, AccountType
from backend.models.session import get_db
from backend.schemas.api import (
    ExecutionOrderModifyRequest,
    ExecutionOrderRequest,
    ExecutionPositionCloseRequest,
    PriceQuoteOut,
)
from backend.services.ctrader_executor import ctrader_manager
from backend.services.mt_executor import metaapi_manager

router = APIRouter(prefix="/execution", tags=["execution"], dependencies=[Depends(require_auth)])


async def _get_account(db: AsyncSession, account_id: int) -> Account:
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    if not account.is_active:
        raise HTTPException(status_code=400, detail="Account is not active")
    return account


def _get_executor_for_account(account: Account) -> Any:
    if account.type == AccountType.CTRADER:
        return ctrader_manager.get_executor(account.id)
    if account.type in (AccountType.MT4, AccountType.MT5):
        return metaapi_manager.get_executor(account.id)
    return None


@router.get("/{account_id}/positions")
async def get_realtime_positions(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    positions = await executor.get_positions()
    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "positions": positions,
        "count": len(positions),
    }


@router.get("/{account_id}/account")
async def get_realtime_account_info(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    info = await executor.get_account_info()
    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "account": info,
    }


@router.get("/{account_id}/prices", response_model=list[PriceQuoteOut])
async def get_realtime_prices(
    account_id: int,
    symbols: str = Query(..., description="Comma-separated symbols (e.g. EURUSD,XAUUSD)"),
    db: AsyncSession = Depends(get_db),
):
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    symbol_list = [s.strip().upper() for s in symbols.split(",") if s.strip()]
    if not symbol_list:
        raise HTTPException(status_code=400, detail="At least one symbol is required")

    if not hasattr(executor, "get_quotes"):
        raise HTTPException(status_code=501, detail="Realtime prices are not supported by this executor")

    return await executor.get_quotes(symbol_list)


@router.get("/{account_id}/symbols/{symbol}")
async def get_symbol_metadata(
    account_id: int,
    symbol: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    if not hasattr(executor, "get_symbol_info"):
        raise HTTPException(status_code=501, detail="Symbol metadata is not supported by this executor")

    info = await executor.get_symbol_info(symbol.strip().upper())
    if not info:
        raise HTTPException(status_code=404, detail=f"Symbol not found: {symbol}")

    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "symbol": symbol.strip().upper(),
        "symbol_info": info,
    }


@router.get("/{account_id}/orders")
async def list_pending_orders(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    if not hasattr(executor, "get_orders"):
        raise HTTPException(status_code=501, detail="Order listing is not supported by this executor")

    orders = await executor.get_orders()
    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "orders": orders,
        "count": len(orders),
    }


@router.post("/{account_id}/orders")
async def place_advanced_order(
    account_id: int,
    body: ExecutionOrderRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    result = await executor.place_order(
        symbol=body.symbol,
        direction=body.direction,
        volume=body.volume,
        entry_price=body.entry_price,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        order_type=body.order_type,
        comment=body.comment,
        time_in_force=body.time_in_force,
        expiration=body.expiration,
        advanced_options=body.advanced_options,
    )

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Order placement failed"))

    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "result": result,
    }


@router.patch("/{account_id}/orders/{order_id}")
async def modify_pending_order(
    account_id: int,
    order_id: int,
    body: ExecutionOrderModifyRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    if not hasattr(executor, "modify_order"):
        raise HTTPException(status_code=501, detail="Order modification is not supported by this executor")

    result = await executor.modify_order(
        order_id,
        limit_price=body.limit_price,
        stop_price=body.stop_price,
        stop_loss=body.stop_loss,
        take_profit=body.take_profit,
        time_in_force=body.time_in_force,
        expiration=body.expiration,
        advanced_options=body.advanced_options,
    )

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Order modification failed"))

    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "result": result,
    }


@router.delete("/{account_id}/orders/{order_id}")
async def cancel_pending_order(
    account_id: int,
    order_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    if not hasattr(executor, "cancel_order"):
        raise HTTPException(status_code=501, detail="Order cancellation is not supported by this executor")

    result = await executor.cancel_order(order_id)
    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Order cancellation failed"))

    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "result": result,
    }


@router.post("/{account_id}/positions/{position_id}/close")
async def close_position_direct(
    account_id: int,
    position_id: int,
    body: ExecutionPositionCloseRequest | None = None,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await _get_account(db, account_id)
    executor = _get_executor_for_account(account)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    close_volume = body.volume if body else None
    result = await executor.close_trade(position_id, close_volume)

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "Close failed"))

    return {
        "account_id": account.id,
        "broker_type": account.type.value,
        "result": result,
    }
