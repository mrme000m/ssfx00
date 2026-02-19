"""
Risk Management API Endpoints.

Provides endpoints for:
- Position size calculation
- Pre-trade risk validation
- Account risk status
- Risk configuration management
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Account
from backend.models.session import get_db
from backend.schemas.risk import (
    PositionSizeRequest,
    PositionSizeResponse,
    RiskValidationRequest,
    RiskValidationResponse,
    AccountRiskStatus,
    RiskCalculationMethod,
)
from backend.services.risk_manager import RiskManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/risk", tags=["risk"])


@router.post("/calculate-position-size", response_model=PositionSizeResponse)
async def calculate_position_size(
    request: PositionSizeRequest,
    db: AsyncSession = Depends(get_db),
    _user: dict = Depends(require_auth),
) -> PositionSizeResponse:
    """
    Calculate optimal position size based on risk parameters.
    
    Uses the formula:
    Position Size = (Account Equity × Risk %) / (Stop Loss Pips × Pip Value)
    
    Example request:
    ```json
    {
        "account_id": 1,
        "symbol": "EURUSD",
        "direction": "BUY",
        "entry_price": 1.1000,
        "stop_loss": 1.0950,
        "take_profit": 1.1100,
        "risk_percent_override": 2.0
    }
    ```
    """
    # Get account
    account = await db.get(Account, request.account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {request.account_id} not found"
        )
    
    if not account.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Account is not active"
        )
    
    # Create risk manager
    risk_manager = RiskManager(db, account)
    
    # Use risk percent override if provided
    risk_percent = request.risk_percent_override or 2.0
    
    # Calculate position size
    try:
        result = await risk_manager.calculate_position_size(
            symbol=request.symbol,
            direction=request.direction,
            entry_price=request.entry_price,
            stop_loss=request.stop_loss,
            risk_percent=risk_percent,
            method=RiskCalculationMethod.PERCENT_BALANCE,
        )
        return result
    except Exception as e:
        logger.exception(f"Failed to calculate position size: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to calculate position size: {str(e)}"
        )


@router.post("/validate-trade", response_model=RiskValidationResponse)
async def validate_trade(
    request: RiskValidationRequest,
    db: AsyncSession = Depends(get_db),
    _user: dict = Depends(require_auth),
) -> RiskValidationResponse:
    """
    Validate if a proposed trade meets all risk criteria.
    
    Checks:
    - Margin sufficiency
    - Risk percentage limits
    - Daily drawdown limits
    - Concurrent trade limits
    - Deduplication window
    
    Example request:
    ```json
    {
        "account_id": 1,
        "symbol": "XAUUSD",
        "direction": "BUY",
        "lot_size": 0.05,
        "entry_price": 2500.00,
        "stop_loss": 2480.00,
        "take_profit": 2550.00
    }
    ```
    """
    # Get account
    account = await db.get(Account, request.account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {request.account_id} not found"
        )
    
    # Create risk manager
    risk_manager = RiskManager(db, account)
    
    # Validate trade
    try:
        result = await risk_manager.validate_trade_risk(
            symbol=request.symbol,
            direction=request.direction,
            lot_size=request.lot_size,
            entry_price=request.entry_price,
            stop_loss=request.stop_loss,
            take_profit=request.take_profit,
        )
        return result
    except Exception as e:
        logger.exception(f"Failed to validate trade: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to validate trade: {str(e)}"
        )


@router.get("/account-status/{account_id}", response_model=AccountRiskStatus)
async def get_account_risk_status(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    _user: dict = Depends(require_auth),
) -> AccountRiskStatus:
    """
    Get current risk status for an account.
    
    Returns:
    - Current balance, equity, margin levels
    - Maximum risk per trade
    - Daily PnL and drawdown
    - Trading status (can trade or blocked)
    """
    # Get account
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} not found"
        )
    
    # Create risk manager
    risk_manager = RiskManager(db, account)
    
    # Get status
    try:
        status_data = await risk_manager.get_account_risk_status()
        return status_data
    except Exception as e:
        logger.exception(f"Failed to get account risk status: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get account risk status: {str(e)}"
        )


@router.get("/account-status", response_model=list[AccountRiskStatus])
async def get_all_accounts_risk_status(
    db: AsyncSession = Depends(get_db),
    _user: dict = Depends(require_auth),
) -> list[AccountRiskStatus]:
    """
    Get risk status for all active accounts.
    """
    # Get all active accounts
    result = await db.execute(
        select(Account).where(Account.is_active == True)  # noqa: E712
    )
    accounts = list(result.scalars().all())
    
    statuses: list[AccountRiskStatus] = []
    for account in accounts:
        try:
            risk_manager = RiskManager(db, account)
            status_data = await risk_manager.get_account_risk_status()
            statuses.append(status_data)
        except Exception as e:
            logger.warning(f"Failed to get status for account {account.id}: {e}")
            continue
    
    return statuses
