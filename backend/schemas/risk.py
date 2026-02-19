"""
Risk Management Schemas for Trade Execution.

Defines request/response models for risk configuration and position sizing.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class RiskCalculationMethod(str, Enum):
    """Position sizing calculation method."""
    FIXED_LOT = "fixed_lot"  # Fixed lot size (current system)
    PERCENT_BALANCE = "percent_balance"  # % of balance risked per trade
    KELLY_CRITERION = "kelly_criterion"  # Kelly Criterion optimization
    FIXED_DOLLAR = "fixed_dollar"  # Fixed dollar amount per trade


class RiskConfigBase(BaseModel):
    """Base risk configuration (shared fields)."""
    
    # Per-trade risk limits
    max_risk_percent: float = Field(
        default=2.0,
        ge=0.1,
        le=10.0,
        description="Maximum risk per trade as % of account equity"
    )
    default_lot_size: float = Field(
        default=0.01,
        ge=0.01,
        le=100.0,
        description="Default lot size when using fixed lot method"
    )
    
    # Position sizing method
    position_sizing_method: RiskCalculationMethod = Field(
        default=RiskCalculationMethod.FIXED_LOT,
        description="Method for calculating position size"
    )
    
    # Account-level limits
    max_daily_drawdown_percent: float = Field(
        default=5.0,
        ge=1.0,
        le=50.0,
        description="Maximum daily drawdown as % of account balance"
    )
    max_concurrent_trades: int = Field(
        default=10,
        ge=1,
        le=100,
        description="Maximum concurrent open trades"
    )
    max_concurrent_per_symbol: int = Field(
        default=3,
        ge=1,
        le=20,
        description="Maximum concurrent trades per symbol"
    )
    
    # Deduplication
    dedup_window_minutes: int = Field(
        default=3,
        ge=0,
        le=60,
        description="Skip duplicate signals within this window (0 = disabled)"
    )
    
    # Advanced options
    use_trailing_stop: bool = Field(
        default=False,
        description="Enable trailing stop loss"
    )
    trailing_stop_pips: Optional[float] = Field(
        default=None,
        ge=1,
        description="Trailing stop distance in pips"
    )
    
    # Kelly Criterion parameters (only used if method = kelly_criterion)
    kelly_win_rate: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Historical win rate for Kelly Criterion (0.0-1.0)"
    )
    kelly_reward_risk_ratio: Optional[float] = Field(
        default=None,
        ge=0.1,
        description="Average reward/risk ratio for Kelly Criterion"
    )
    use_half_kelly: bool = Field(
        default=True,
        description="Use half Kelly for more conservative sizing"
    )


class RiskConfigCreate(RiskConfigBase):
    """Risk configuration for creation."""
    account_id: Optional[int] = Field(
        default=None,
        description="Account ID (None = global default)"
    )


class RiskConfigUpdate(BaseModel):
    """Risk configuration for updates (all fields optional)."""
    max_risk_percent: Optional[float] = Field(default=None, ge=0.1, le=10.0)
    default_lot_size: Optional[float] = Field(default=None, ge=0.01, le=100.0)
    position_sizing_method: Optional[RiskCalculationMethod] = None
    max_daily_drawdown_percent: Optional[float] = Field(default=None, ge=1.0, le=50.0)
    max_concurrent_trades: Optional[int] = Field(default=None, ge=1, le=100)
    max_concurrent_per_symbol: Optional[int] = Field(default=None, ge=1, le=20)
    dedup_window_minutes: Optional[int] = Field(default=None, ge=0, le=60)
    use_trailing_stop: Optional[bool] = None
    trailing_stop_pips: Optional[float] = Field(default=None, ge=1)
    kelly_win_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    kelly_reward_risk_ratio: Optional[float] = Field(default=None, ge=0.1)
    use_half_kelly: Optional[bool] = None


class RiskConfig(RiskConfigBase):
    """Risk configuration response."""
    id: int
    account_id: Optional[int] = None
    
    class Config:
        from_attributes = True


class PositionSizeRequest(BaseModel):
    """Request for position size calculation."""
    account_id: int
    symbol: str
    direction: str = Field(pattern="^(BUY|SELL)$")
    entry_price: float = Field(gt=0)
    stop_loss: float = Field(gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)
    
    # Override risk config for this calculation
    risk_percent_override: Optional[float] = Field(default=None, ge=0.1, le=10.0)


class PositionSizeResponse(BaseModel):
    """Response with calculated position size."""
    recommended_lot_size: float
    max_lot_size: float  # Based on symbol constraints
    min_lot_size: float
    
    # Risk metrics
    risk_amount_usd: float  # Dollar amount at risk with stop loss
    risk_percent: float  # % of account equity
    margin_required: float  # Margin needed for this position
    margin_percent: float  # % of free margin
    
    # Position details
    position_value: float  # Notional value
    leverage_used: float
    pip_value: float
    stop_loss_pips: float
    
    # Validation
    is_valid: bool
    warnings: list[str] = Field(default_factory=list)
    
    # Calculation method used
    method: RiskCalculationMethod


class RiskValidationRequest(BaseModel):
    """Request for pre-trade risk validation."""
    account_id: int
    symbol: str
    direction: str
    lot_size: float = Field(gt=0)
    entry_price: float = Field(gt=0)
    stop_loss: Optional[float] = Field(default=None, gt=0)
    take_profit: Optional[float] = Field(default=None, gt=0)


class RiskValidationResponse(BaseModel):
    """Response with risk validation results."""
    valid: bool
    
    # Risk metrics
    risk_amount_usd: Optional[float] = None
    risk_percent: Optional[float] = None
    margin_required: float
    margin_available: float
    margin_level_after_trade: Optional[float] = None
    
    # Limit checks
    margin_sufficient: bool
    risk_acceptable: bool
    daily_drawdown_ok: bool
    concurrent_trades_ok: bool
    dedup_ok: bool
    
    # Details
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    
    # Current state
    current_open_trades: int
    current_daily_drawdown_percent: float
    max_concurrent_limit: int


class AccountRiskStatus(BaseModel):
    """Current risk status for an account."""
    account_id: int
    account_label: str
    
    # Current metrics
    balance: float
    equity: float
    margin_used: float
    free_margin: float
    margin_level: float
    
    # Risk limits
    max_risk_per_trade_usd: float  # Based on configured risk %
    max_daily_loss_usd: float  # Based on daily DD %
    
    # Current exposure
    open_trades_count: int
    daily_pnl: float
    daily_drawdown_percent: float
    
    # Trading status
    can_trade: bool
    reason_if_blocked: Optional[str] = None


class PipValueRequest(BaseModel):
    """Request for pip value calculation."""
    symbol: str
    lot_size: float = Field(gt=0)
    account_currency: str = Field(default="USD")


class PipValueResponse(BaseModel):
    """Response with pip value calculation."""
    symbol: str
    lot_size: float
    pip_value_account_currency: float
    pip_size: float  # Minimum price movement
    base_currency: str
    quote_currency: str
