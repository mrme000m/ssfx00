"""
Position Size Calculator API

Provides endpoints for calculating position sizes with USD-first approach.
All calculations are reactive - changing any input recalculates all others.

IMPORTANT: All symbol properties are fetched from the broker via SymbolMetadataService
and cached in PostgreSQL. No hardcoded values are used.
"""
import logging
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.core.crypto import decode_credentials_payload, encrypt_credentials
from backend.models.session import get_db
from backend.models.db import Account
from backend.services.pip_calculator import PipValueCalculator, PipValueResult
from backend.services.price_data import PriceDataService
from backend.services.symbol_metadata import (
    SymbolMetadataService,
    get_symbol_metadata_service,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/calculator", tags=["Position Calculator"])

# Initialize services
# PipValueCalculator will use SymbolMetadataService internally
pip_calculator = PipValueCalculator()
price_service = PriceDataService()


# =====================================================================
#  REQUEST/RESPONSE MODELS
# =====================================================================

class CalculatePipValueRequest(BaseModel):
    """Request to calculate pip value for a symbol"""
    symbol: str = Field(..., description="Trading symbol (e.g., EURUSD, XAUUSD)")
    account_currency: str = Field(default="USD", description="Account currency")
    contract_size: Optional[float] = Field(default=None, description="Contract size (fetched from broker if not provided)")
    pip_size: Optional[float] = Field(default=None, description="Pip size (fetched from broker if not provided)")
    current_price: Optional[float] = Field(default=None, description="Current market price (fetched if not provided)")
    account_id: Optional[int] = Field(default=None, description="Account ID for broker-specific specs")


class CalculatePipValueResponse(BaseModel):
    """Pip value calculation result"""
    symbol: str
    pip_value_per_lot: float
    pip_value_per_mini_lot: float
    pip_value_per_micro_lot: float
    pip_size: float
    contract_size: float
    account_currency: str
    conversion_rate: Optional[float]
    calculation_breakdown: str
    source: str = Field(default="unknown", description="Data source: broker, cache, or fallback")
    warnings: List[str] = Field(default_factory=list, description="Any warnings about the calculation")


class CalculateFromRiskUSDRequest(BaseModel):
    """Calculate position size from USD risk amount"""
    symbol: str
    risk_usd: float = Field(..., description="Risk amount in USD (or account currency)")
    entry_price: float
    stop_loss_price: float
    account_currency: str = Field(default="USD")
    contract_size: Optional[float] = Field(default=None)
    account_id: Optional[int] = Field(default=None)


class CalculateFromLotSizeRequest(BaseModel):
    """Calculate risk from lot size"""
    symbol: str
    lot_size: float
    entry_price: float
    stop_loss_price: float
    account_equity: Optional[float] = Field(default=None, description="For risk % calculation")
    account_currency: str = Field(default="USD")
    contract_size: Optional[float] = Field(default=None)
    account_id: Optional[int] = Field(default=None)


class CalculateFromRiskPercentRequest(BaseModel):
    """Calculate position size from risk percentage"""
    symbol: str
    risk_percent: float = Field(..., description="Risk as percentage of equity")
    account_equity: float
    entry_price: float
    stop_loss_price: float
    account_currency: str = Field(default="USD")
    contract_size: Optional[float] = Field(default=None)
    account_id: Optional[int] = Field(default=None)


class PositionCalculationResponse(BaseModel):
    """Complete position calculation result"""
    symbol: str
    account_currency: str
    
    # Inputs
    entry_price: float
    stop_loss_price: float
    stop_loss_pips: float
    
    # Pip value
    pip_value_per_lot: float
    pip_size: float
    contract_size: float
    
    # Position sizing
    lot_size: float
    risk_usd: float
    risk_percent: Optional[float] = None
    
    # Margin
    margin_required: Optional[float] = None
    
    # Account info (if provided)
    account_equity: Optional[float] = None
    
    # Breakdown
    calculation_steps: str
    
    # Source tracking
    source: str = Field(default="unknown", description="Data source: broker, cache, or fallback")
    warnings: List[str] = Field(default_factory=list, description="Any warnings about the calculation")


# =====================================================================
#  ENDPOINTS
# =====================================================================

@router.post("/pip-value", response_model=CalculatePipValueResponse)
async def calculate_pip_value(
    request: CalculatePipValueRequest,
    _user: dict = Depends(require_auth)
):
    """
    Calculate pip value for a symbol.
    
    This is the foundation for all position sizing calculations.
    
    Symbol properties (pip_size, contract_size) are fetched from the broker
    via SymbolMetadataService and cached in PostgreSQL.
    """
    try:
        # Fetch current price if not provided
        current_price = request.current_price
        if current_price is None:
            try:
                price_data = await price_service.get_current_price(request.symbol)
                current_price = price_data.get("bid", 1.0)
            except Exception as e:
                logger.warning(f"Could not fetch price for {request.symbol}: {e}")
                current_price = 1.0
        
        # Calculate pip value
        # PipValueCalculator uses SymbolMetadataService internally
        result = await pip_calculator.calculate_pip_value(
            symbol=request.symbol,
            account_currency=request.account_currency,
            contract_size=request.contract_size,
            pip_size=request.pip_size,
            current_price=current_price,
            account_id=request.account_id
        )
        
        return CalculatePipValueResponse(
            symbol=request.symbol,
            pip_value_per_lot=result.pip_value_per_lot,
            pip_value_per_mini_lot=result.pip_value_per_mini_lot,
            pip_value_per_micro_lot=result.pip_value_per_micro_lot,
            pip_size=result.pip_size,
            contract_size=result.contract_size,
            account_currency=request.account_currency,
            conversion_rate=result.conversion_rate,
            calculation_breakdown=result.calculation_breakdown,
            source=result.source,
            warnings=result.warnings,
        )
        
    except Exception as e:
        logger.error(f"Error calculating pip value: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/from-risk-usd", response_model=PositionCalculationResponse)
async def calculate_from_risk_usd(
    request: CalculateFromRiskUSDRequest,
    _user: dict = Depends(require_auth)
):
    """
    Calculate position size from USD risk amount.
    
    **User-friendly approach**: "I want to risk $100 on this trade"
    
    Symbol properties are fetched from the broker via SymbolMetadataService.
    """
    try:
        # Calculate pip value (uses SymbolMetadataService internally)
        pip_value_result = await pip_calculator.calculate_pip_value(
            symbol=request.symbol,
            account_currency=request.account_currency,
            contract_size=request.contract_size,
            current_price=request.entry_price,
            account_id=request.account_id
        )
        
        # Calculate stop loss distance
        sl_distance_pips = abs(request.entry_price - request.stop_loss_price) / pip_value_result.pip_size
        
        # Calculate lot size from USD risk
        calc_result = pip_calculator.calculate_lot_size_from_usd_risk(
            risk_usd=request.risk_usd,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            account_currency=request.account_currency
        )
        
        return PositionCalculationResponse(
            symbol=request.symbol,
            account_currency=request.account_currency,
            entry_price=request.entry_price,
            stop_loss_price=request.stop_loss_price,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            pip_size=pip_value_result.pip_size,
            contract_size=pip_value_result.contract_size,
            lot_size=calc_result["position_size_lots"],
            risk_usd=request.risk_usd,
            calculation_steps=calc_result["calculation"],
            source=pip_value_result.source,
            warnings=pip_value_result.warnings,
        )
        
    except Exception as e:
        logger.error(f"Error calculating from risk USD: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/from-lot-size", response_model=PositionCalculationResponse)
async def calculate_from_lot_size(
    request: CalculateFromLotSizeRequest,
    _user: dict = Depends(require_auth)
):
    """
    Calculate risk from lot size.
    
    **Reverse calculation**: "If I trade 0.5 lots, how much am I risking?"
    
    Symbol properties are fetched from the broker via SymbolMetadataService.
    """
    try:
        # Calculate pip value (uses SymbolMetadataService internally)
        pip_value_result = await pip_calculator.calculate_pip_value(
            symbol=request.symbol,
            account_currency=request.account_currency,
            contract_size=request.contract_size,
            current_price=request.entry_price,
            account_id=request.account_id
        )
        
        # Calculate stop loss distance
        sl_distance_pips = abs(request.entry_price - request.stop_loss_price) / pip_value_result.pip_size
        
        # Calculate risk from lot size
        calc_result = pip_calculator.calculate_risk_from_lot_size(
            lot_size=request.lot_size,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            account_equity=request.account_equity,
            account_currency=request.account_currency
        )
        
        return PositionCalculationResponse(
            symbol=request.symbol,
            account_currency=request.account_currency,
            entry_price=request.entry_price,
            stop_loss_price=request.stop_loss_price,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            pip_size=pip_value_result.pip_size,
            contract_size=pip_value_result.contract_size,
            lot_size=request.lot_size,
            risk_usd=calc_result["risk_amount"],
            risk_percent=calc_result.get("risk_percent"),
            account_equity=request.account_equity,
            calculation_steps=calc_result["calculation"],
            source=pip_value_result.source,
            warnings=pip_value_result.warnings,
        )
        
    except Exception as e:
        logger.error(f"Error calculating from lot size: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/from-risk-percent", response_model=PositionCalculationResponse)
async def calculate_from_risk_percent(
    request: CalculateFromRiskPercentRequest,
    _user: dict = Depends(require_auth)
):
    """
    Calculate position size from risk percentage.
    
    **Professional approach**: "I want to risk 2% of my account"
    
    Symbol properties are fetched from the broker via SymbolMetadataService.
    """
    try:
        # Calculate pip value (uses SymbolMetadataService internally)
        pip_value_result = await pip_calculator.calculate_pip_value(
            symbol=request.symbol,
            account_currency=request.account_currency,
            contract_size=request.contract_size,
            current_price=request.entry_price,
            account_id=request.account_id
        )
        
        # Calculate stop loss distance
        sl_distance_pips = abs(request.entry_price - request.stop_loss_price) / pip_value_result.pip_size
        
        # Calculate position size
        calc_result = pip_calculator.calculate_position_size_from_risk(
            account_equity=request.account_equity,
            risk_percent=request.risk_percent,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            account_currency=request.account_currency
        )
        
        return PositionCalculationResponse(
            symbol=request.symbol,
            account_currency=request.account_currency,
            entry_price=request.entry_price,
            stop_loss_price=request.stop_loss_price,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            pip_size=pip_value_result.pip_size,
            contract_size=pip_value_result.contract_size,
            lot_size=calc_result["position_size_lots"],
            risk_usd=calc_result["risk_amount"],
            risk_percent=request.risk_percent,
            account_equity=request.account_equity,
            calculation_steps=calc_result["calculation"],
            source=pip_value_result.source,
            warnings=pip_value_result.warnings,
        )
        
    except Exception as e:
        logger.error(f"Error calculating from risk percent: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/account/{account_id}/defaults")
async def get_account_defaults(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    _user: dict = Depends(require_auth)
):
    """
    Get default calculation parameters for an account.
    
    Returns account equity, currency, and risk settings.
    """
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    credentials, encrypted = decode_credentials_payload(account.credentials_json or "")
    if not encrypted:
        account.credentials_json = encrypt_credentials(credentials)
    
    return {
        "account_id": account_id,
        "account_label": account.label,
        "account_currency": credentials.get("account_currency", "USD"),
        "account_equity": credentials.get("initial_balance", account.balance or 10000.0),
        "risk_percent": credentials.get("risk_percent", 2.0),
        "use_dynamic_sizing": credentials.get("use_dynamic_sizing", False),
        "balance": account.balance,
        "equity": account.equity,
    }


@router.post("/symbol/{symbol}/refresh")
async def refresh_symbol_metadata(
    symbol: str,
    account_id: int,
    _user: dict = Depends(require_auth)
):
    """
    Force refresh symbol metadata from the broker.
    
    This endpoint forces a fresh fetch of symbol properties from the broker,
    updating the cached values in PostgreSQL.
    """
    try:
        service = get_symbol_metadata_service()
        metadata = await service.refresh_symbol_metadata(symbol, account_id)
        
        return {
            "symbol": symbol,
            "account_id": account_id,
            "source": metadata.source,
            "pip_size": metadata.pip_size,
            "contract_size": metadata.contract_size,
            "min_volume": metadata.min_volume,
            "max_volume": metadata.max_volume,
            "volume_step": metadata.volume_step,
            "quote_currency": metadata.quote_currency,
            "category": metadata.category,
            "warnings": metadata.warnings,
        }
    except Exception as e:
        logger.error(f"Error refreshing symbol metadata: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/symbol/{symbol}/metadata")
async def get_symbol_metadata(
    symbol: str,
    account_id: int,
    _user: dict = Depends(require_auth)
):
    """
    Get cached symbol metadata.
    
    Returns the cached symbol properties from PostgreSQL.
    If not cached, fetches from the broker.
    """
    try:
        service = get_symbol_metadata_service()
        metadata = await service.get_symbol_metadata(symbol, account_id)
        
        return metadata.to_dict()
    except Exception as e:
        logger.error(f"Error getting symbol metadata: {e}")
        raise HTTPException(status_code=500, detail=str(e))
