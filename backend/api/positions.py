"""
Positions API endpoints.

Provides real-time position data and reconciliation for active trading accounts.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.api.ws import ws_manager
from backend.models.db import Account
from backend.models.session import get_db
from backend.schemas.ws_events import WSEventType
from backend.services.ctrader_executor import ctrader_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/positions", tags=["positions"], dependencies=[Depends(require_auth)])


@router.get("/{account_id}")
async def get_account_positions(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Get all open positions for a specific account.
    
    Fetches real-time position data directly from the broker.
    """
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    if not account.is_active:
        raise HTTPException(status_code=400, detail="Account is not active")
    
    positions = []
    
    if account.type.value == "ctrader":
        executor = ctrader_manager.get_executor(account_id)
        if not executor or not executor.connected:
            raise HTTPException(status_code=503, detail="cTrader executor not connected")
        
        try:
            positions = await executor.get_positions()
        except Exception as e:
            logger.error(f"Failed to fetch positions for account {account_id}: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to fetch positions: {str(e)}")
    
    elif account.type.value in ("mt4", "mt5"):
        # TODO: Implement MetaAPI position fetching
        raise HTTPException(status_code=501, detail="MT4/MT5 position fetching not yet implemented")
    
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported broker type: {account.type.value}")
    
    return {
        "account_id": account_id,
        "account_label": account.label,
        "broker_type": account.type.value,
        "positions": positions,
        "count": len(positions),
    }


@router.post("/{account_id}/reconcile")
async def reconcile_account_positions(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Reconcile account positions with broker state.
    
    Fetches latest positions from broker and broadcasts updates via WebSocket.
    Use this to sync UI state after connection issues or manual broker changes.
    """
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    if not account.is_active:
        raise HTTPException(status_code=400, detail="Account is not active")
    
    reconciled_data = {
        "account_id": account_id,
        "positions": [],
        "account_info": None,
    }
    
    if account.type.value == "ctrader":
        executor = ctrader_manager.get_executor(account_id)
        if not executor or not executor.connected:
            raise HTTPException(status_code=503, detail="cTrader executor not connected")
        
        try:
            # Fetch fresh positions and account info
            positions = await executor.get_positions()
            account_info = await executor.get_account_info()
            
            reconciled_data["positions"] = positions
            reconciled_data["account_info"] = account_info
            
            # Update account record with latest balance/equity
            account.balance = account_info.get("balance")
            account.equity = account_info.get("equity")
            account.margin = account_info.get("margin")
            account.free_margin = account_info.get("free_margin")
            if account_info.get("currency"):
                account.currency = account_info.get("currency")
            await db.commit()
            
            # Broadcast reconciliation event
            await ws_manager.broadcast(WSEventType.POSITIONS_RECONCILED, {
                "account_id": account_id,
                "account_db_id": account_id,
                "positions": positions,
                "account_info": account_info,
                "positions_count": len(positions),
                "timestamp": account_info.get("timestamp"),
            })
            
            logger.info(f"Reconciled {len(positions)} positions for account {account_id}")
            
        except Exception as e:
            logger.error(f"Failed to reconcile account {account_id}: {e}")
            raise HTTPException(status_code=500, detail=f"Reconciliation failed: {str(e)}")
    
    elif account.type.value in ("mt4", "mt5"):
        raise HTTPException(status_code=501, detail="MT4/MT5 reconciliation not yet implemented")
    
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported broker type: {account.type.value}")
    
    return reconciled_data


@router.get("/{account_id}/info")
async def get_account_info(
    account_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Get real-time account information (balance, equity, margin, etc.).
    """
    result = await db.execute(select(Account).where(Account.id == account_id))
    account = result.scalar_one_or_none()
    
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    if not account.is_active:
        raise HTTPException(status_code=400, detail="Account is not active")
    
    if account.type.value == "ctrader":
        executor = ctrader_manager.get_executor(account_id)
        if not executor or not executor.connected:
            raise HTTPException(status_code=503, detail="cTrader executor not connected")
        
        try:
            account_info = await executor.get_account_info()
            
            # Update DB cache
            account.balance = account_info.get("balance")
            account.equity = account_info.get("equity")
            account.margin = account_info.get("margin")
            account.free_margin = account_info.get("free_margin")
            if account_info.get("currency"):
                account.currency = account_info.get("currency")
            await db.commit()
            
            return account_info
            
        except Exception as e:
            logger.error(f"Failed to fetch account info for {account_id}: {e}")
            raise HTTPException(status_code=500, detail=f"Failed to fetch account info: {str(e)}")
    
    elif account.type.value in ("mt4", "mt5"):
        raise HTTPException(status_code=501, detail="MT4/MT5 account info not yet implemented")
    
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported broker type: {account.type.value}")
