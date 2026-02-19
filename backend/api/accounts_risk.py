"""
Account Risk Settings API

Endpoints for managing risk preferences per account.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from backend.api.deps import require_auth
from backend.models.db import Account
from backend.models.session import get_db
from backend.api.ws import ws_manager
from backend.schemas.ws_events import WSEventType

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/accounts", tags=["accounts"])


class RiskSettingsUpdate(BaseModel):
    """Request model for updating account risk settings."""
    risk_per_trade_usd: Optional[float] = Field(None, ge=0.1, description="Risk per trade in USD")
    risk_per_trade_percent: Optional[float] = Field(None, ge=0.1, le=100, description="Risk per trade as % of balance")
    max_daily_risk_usd: Optional[float] = Field(None, ge=0, description="Maximum daily risk in USD")
    max_concurrent_trades: Optional[int] = Field(None, ge=1, le=50, description="Max concurrent open trades")
    use_dynamic_sizing: Optional[bool] = Field(None, description="Enable dynamic position sizing")
    leverage: Optional[int] = Field(None, ge=1, le=1000, description="Account leverage")


@router.patch("/{account_id}/risk-settings")
async def update_risk_settings(
    account_id: int,
    settings: RiskSettingsUpdate,
    _user: dict = Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """
    Update risk management settings for an account.
    
    This allows users to configure:
    - Default risk per trade (in USD or %)
    - Maximum daily risk threshold
    - Maximum concurrent trades
    - Dynamic position sizing toggle
    - Account leverage
    
    The settings are persisted to the database and broadcast via WebSocket
    for real-time UI updates.
    """
    try:
        # Fetch account
        result = await db.execute(
            select(Account).where(Account.id == account_id)
        )
        account = result.scalar_one_or_none()
        
        if not account:
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        
        # Update fields (only if provided)
        updated_fields = []
        
        if settings.risk_per_trade_usd is not None:
            account.risk_per_trade_usd = settings.risk_per_trade_usd
            updated_fields.append("risk_per_trade_usd")
        
        if settings.risk_per_trade_percent is not None:
            account.risk_per_trade_percent = settings.risk_per_trade_percent
            updated_fields.append("risk_per_trade_percent")
        
        if settings.max_daily_risk_usd is not None:
            account.max_daily_risk_usd = settings.max_daily_risk_usd
            updated_fields.append("max_daily_risk_usd")
        
        if settings.max_concurrent_trades is not None:
            account.max_concurrent_trades = settings.max_concurrent_trades
            updated_fields.append("max_concurrent_trades")
        
        if settings.use_dynamic_sizing is not None:
            account.use_dynamic_sizing = settings.use_dynamic_sizing
            updated_fields.append("use_dynamic_sizing")
        
        if settings.leverage is not None:
            account.leverage = settings.leverage
            updated_fields.append("leverage")
        
        # Commit changes
        await db.commit()
        await db.refresh(account)
        
        logger.info(f"Updated risk settings for account {account_id}: {updated_fields}")
        
        # Broadcast update via WebSocket
        await ws_manager.broadcast(
            WSEventType.RISK_UPDATE,
            {
                "account_id": account_id,
                "risk_per_trade_usd": account.risk_per_trade_usd,
                "risk_per_trade_percent": account.risk_per_trade_percent,
                "max_daily_risk_usd": account.max_daily_risk_usd,
                "max_concurrent_trades": account.max_concurrent_trades,
                "use_dynamic_sizing": account.use_dynamic_sizing,
                "leverage": account.leverage,
            }
        )
        
        return {
            "success": True,
            "message": f"Risk settings updated successfully",
            "updated_fields": updated_fields,
            "data": {
                "id": account.id,
                "label": account.label,
                "risk_per_trade_usd": account.risk_per_trade_usd,
                "risk_per_trade_percent": account.risk_per_trade_percent,
                "max_daily_risk_usd": account.max_daily_risk_usd,
                "max_concurrent_trades": account.max_concurrent_trades,
                "use_dynamic_sizing": account.use_dynamic_sizing,
                "leverage": account.leverage,
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to update risk settings for account {account_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{account_id}/risk-settings")
async def get_risk_settings(
    account_id: int,
    _user: dict = Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """
    Get current risk management settings for an account.
    """
    try:
        result = await db.execute(
            select(Account).where(Account.id == account_id)
        )
        account = result.scalar_one_or_none()
        
        if not account:
            raise HTTPException(status_code=404, detail=f"Account {account_id} not found")
        
        return {
            "success": True,
            "data": {
                "id": account.id,
                "label": account.label,
                "balance": account.balance,
                "currency": account.currency,
                "leverage": account.leverage,
                "risk_per_trade_usd": account.risk_per_trade_usd,
                "risk_per_trade_percent": account.risk_per_trade_percent,
                "max_daily_risk_usd": account.max_daily_risk_usd,
                "max_concurrent_trades": account.max_concurrent_trades,
                "use_dynamic_sizing": account.use_dynamic_sizing,
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to fetch risk settings for account {account_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))
