"""
Risk Profile API

Endpoints for calculating minimum viable order sizes and risk profiles for symbols.
Helps users understand what they can actually trade with their account size.
"""
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.session import get_db
from backend.services.minimum_order_calculator import MinimumOrderCalculator

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/risk-profile", tags=["risk-profile"])


class MinimumOrderRequest(BaseModel):
    """Request for minimum order calculation."""
    symbol: str = Field(..., example="XAUUSD")
    account_id: Optional[int] = Field(None, description="DB account id to load persisted broker metadata", example=1)
    account_balance_usd: Optional[float] = Field(None, gt=0, example=100.0)
    leverage: Optional[int] = Field(None, gt=0, example=50)
    pip_size: Optional[float] = Field(None, example=0.01)
    contract_size: Optional[float] = Field(None, example=100.0)
    current_price: float = Field(..., gt=0, example=2500.0)
    broker_min_volume: Optional[float] = Field(default=None, example=0.01)
    broker_volume_step: Optional[float] = Field(default=None, example=0.01)
    account_currency: Optional[str] = Field(default=None, example="USD")


class RiskProfileRequest(BaseModel):
    """Request for full risk profile (risk ladder)."""
    symbol: str = Field(..., example="EURUSD")
    account_id: Optional[int] = Field(None, description="DB account id to load persisted broker metadata", example=1)
    account_balance_usd: Optional[float] = Field(None, gt=0, example=100.0)
    leverage: Optional[int] = Field(None, gt=0, example=50)
    pip_size: Optional[float] = Field(None, example=0.0001)
    contract_size: Optional[float] = Field(None, example=100000.0)
    current_price: float = Field(..., gt=0, example=1.1000)
    broker_min_volume: Optional[float] = Field(default=None, example=0.01)
    broker_volume_step: Optional[float] = Field(default=None, example=0.01)


async def _resolve_account_inputs(
    db: AsyncSession,
    account_id: int,
    account_balance_usd: Optional[float],
    account_currency: Optional[str],
) -> tuple[float, str]:
    from backend.models.db import Account

    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")

    resolved_balance = account_balance_usd
    if resolved_balance is None:
        # Prefer equity, then balance, otherwise require explicit input
        candidate = account.equity or account.balance
        if candidate is not None:
            resolved_balance = float(candidate)

    if not resolved_balance or resolved_balance <= 0:
        raise HTTPException(
            status_code=400,
            detail="account_balance_usd is required (or account must have balance/equity persisted)",
        )

    resolved_currency = (account_currency or account.currency or "USD")
    return resolved_balance, resolved_currency


@router.post("/minimum-order")
async def calculate_minimum_order(
    request: MinimumOrderRequest,
    _user: dict = Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """
    Calculate the minimum viable order size for a symbol.
    
    This helps users with small accounts understand:
    - What's the smallest position they can open
    - How much margin is required
    - What's the minimum risk exposure
    - Whether the symbol is tradeable with their account size
    
    Example: $100 account, XAUUSD
    - Min broker size: 0.01 lots (1 oz gold)
    - At $2500/oz with 50:1 leverage: $50 margin required
    - With 50 pip SL: $5 risk
    - Verdict: Tradeable, but uses 50% margin and 5% risk at minimum
    """
    try:
        calculator = MinimumOrderCalculator()

        account_balance_usd = request.account_balance_usd
        account_currency = request.account_currency
        if request.account_id is not None:
            account_balance_usd, account_currency = await _resolve_account_inputs(
                db,
                request.account_id,
                request.account_balance_usd,
                request.account_currency,
            )
        if account_balance_usd is None:
            raise HTTPException(status_code=400, detail="account_balance_usd is required")
        leverage = int(request.leverage or 30)
        
        # Auto-detect pip size and contract size if not provided
        pip_size = request.pip_size or _detect_pip_size(request.symbol)
        contract_size = request.contract_size or _detect_contract_size(request.symbol)
        
        result = await calculator.calculate_minimum_order(
            symbol=request.symbol,
            account_balance_usd=float(account_balance_usd),
            leverage=leverage,
            pip_size=pip_size,
            contract_size=contract_size,
            current_price=request.current_price,
            broker_min_volume=float(request.broker_min_volume or 0.01),
            broker_volume_step=float(request.broker_volume_step or 0.01),
            account_currency=str(account_currency or "USD"),
            account_id=request.account_id,
        )
        
        return {
            "success": True,
            "data": result.to_dict(),
        }
        
    except Exception as e:
        logger.error(f"Failed to calculate minimum order: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/risk-ladder")
async def get_risk_ladder(
    request: RiskProfileRequest,
    _user: dict = Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """
    Get a full risk ladder showing multiple position sizes from minimum to safe maximum.
    
    Returns a table of:
    - Lot sizes from minimum broker size up to 10% account risk
    - USD risk for each level
    - Margin required
    - Risk as % of account
    
    This helps users visualize safe scaling from minimum ($1 risk) to their max ($10 risk).
    
    Example for $100 account:
    - 0.01 lots = $1 risk (1% risk, safe)
    - 0.05 lots = $5 risk (5% risk, moderate)
    - 0.10 lots = $10 risk (10% risk, aggressive)
    """
    try:
        calculator = MinimumOrderCalculator()

        account_balance_usd = request.account_balance_usd
        if request.account_id is not None:
            account_balance_usd, _account_currency_unused = await _resolve_account_inputs(
                db,
                request.account_id,
                request.account_balance_usd,
                None,
            )
        if account_balance_usd is None:
            raise HTTPException(status_code=400, detail="account_balance_usd is required")

        leverage = int(request.leverage or 30)
        
        # Auto-detect pip size and contract size if not provided
        pip_size = request.pip_size or _detect_pip_size(request.symbol)
        contract_size = request.contract_size or _detect_contract_size(request.symbol)
        
        result = await calculator.get_symbol_risk_profile(
            symbol=request.symbol,
            account_balance_usd=float(account_balance_usd),
            leverage=leverage,
            pip_size=pip_size,
            contract_size=contract_size,
            current_price=request.current_price,
            broker_min_volume=float(request.broker_min_volume or 0.01),
            broker_volume_step=float(request.broker_volume_step or 0.01),
            account_id=request.account_id,
        )
        
        return {
            "success": True,
            "data": result,
        }
        
    except Exception as e:
        logger.error(f"Failed to get risk ladder: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/presets/{account_size}")
async def get_risk_presets(
    account_size: int,
    _user: dict = Depends(require_auth),
):
    """
    Get recommended risk presets for common account sizes.
    
    Presets are conservative and designed for beginners:
    - $100 account: $1-5 risk per trade (1-5%)
    - $500 account: $5-15 risk per trade (1-3%)
    - $1000 account: $10-30 risk per trade (1-3%)
    - $5000+ account: $50-150 risk per trade (1-3%)
    
    Args:
        account_size: Account balance in USD
    """
    presets = {
        100: {
            "account_size": 100,
            "min_risk_usd": 1.0,
            "recommended_risk_usd": 2.0,
            "max_risk_usd": 5.0,
            "min_risk_percent": 1.0,
            "recommended_risk_percent": 2.0,
            "max_risk_percent": 5.0,
            "warning": "Small account. Start with minimum positions and avoid expensive symbols like XAUUSD.",
        },
        500: {
            "account_size": 500,
            "min_risk_usd": 5.0,
            "recommended_risk_usd": 10.0,
            "max_risk_usd": 15.0,
            "min_risk_percent": 1.0,
            "recommended_risk_percent": 2.0,
            "max_risk_percent": 3.0,
            "warning": "Moderate account. You can trade most symbols with proper sizing.",
        },
        1000: {
            "account_size": 1000,
            "min_risk_usd": 10.0,
            "recommended_risk_usd": 20.0,
            "max_risk_usd": 30.0,
            "min_risk_percent": 1.0,
            "recommended_risk_percent": 2.0,
            "max_risk_percent": 3.0,
            "warning": "Good account size. Focus on consistent risk management.",
        },
        5000: {
            "account_size": 5000,
            "min_risk_usd": 50.0,
            "recommended_risk_usd": 100.0,
            "max_risk_usd": 150.0,
            "min_risk_percent": 1.0,
            "recommended_risk_percent": 2.0,
            "max_risk_percent": 3.0,
            "warning": "Professional account size. All symbols tradeable.",
        },
    }
    
    # Find closest preset
    closest = min(presets.keys(), key=lambda x: abs(x - account_size))
    
    if account_size < 100:
        return {
            "success": True,
            "data": {
                "account_size": account_size,
                "warning": "Account too small for safe trading. Minimum recommended: $100",
                "recommendation": "Consider demo trading or funding to at least $100",
            }
        }
    
    preset = presets[closest].copy()
    
    # Scale if not exact match
    if account_size != closest:
        scale_factor = account_size / closest
        preset["account_size"] = account_size
        preset["min_risk_usd"] = round(preset["min_risk_usd"] * scale_factor, 2)
        preset["recommended_risk_usd"] = round(preset["recommended_risk_usd"] * scale_factor, 2)
        preset["max_risk_usd"] = round(preset["max_risk_usd"] * scale_factor, 2)
    
    return {
        "success": True,
        "data": preset,
    }


def _detect_pip_size(symbol: str) -> float:
    """Auto-detect pip size based on symbol."""
    symbol_upper = symbol.upper()
    
    # JPY pairs use 2 decimals (0.01)
    if "JPY" in symbol_upper:
        return 0.01
    
    # Gold, silver, oil use different pip sizes
    if "XAU" in symbol_upper or "GOLD" in symbol_upper:
        return 0.01  # $0.01 per pip
    
    if "XAG" in symbol_upper or "SILVER" in symbol_upper:
        return 0.001  # $0.001 per pip
    
    # Indices vary widely
    if any(idx in symbol_upper for idx in ["US30", "NAS100", "SPX500"]):
        return 1.0  # 1 point
    
    # Default forex 5 decimals
    return 0.0001


def _detect_contract_size(symbol: str) -> float:
    """Auto-detect contract size based on symbol."""
    symbol_upper = symbol.upper()
    
    # Forex standard lot
    if any(curr in symbol_upper for curr in ["EUR", "GBP", "USD", "JPY", "CHF", "AUD", "NZD", "CAD"]):
        return 100000.0
    
    # Gold (100 oz per lot)
    if "XAU" in symbol_upper or "GOLD" in symbol_upper:
        return 100.0
    
    # Silver (5000 oz per lot)
    if "XAG" in symbol_upper or "SILVER" in symbol_upper:
        return 5000.0
    
    # Oil (typically 100 barrels)
    if "WTI" in symbol_upper or "BRENT" in symbol_upper:
        return 100.0
    
    # Default to forex
    return 100000.0
