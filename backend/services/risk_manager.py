"""
Risk Manager Service - Advanced Position Sizing and Risk Validation.

Implements proper position sizing based on account balance, risk percentage,
and stop loss distance. Integrates with cTrader's risk API for margin validation.

IMPORTANT: This service uses SymbolMetadataService for all symbol properties.
Symbol values are fetched from the broker and cached in PostgreSQL, NOT hardcoded.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Optional, TYPE_CHECKING

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.db import Account, Trade, TradeStatus, AccountType
from backend.schemas.risk import (
    RiskCalculationMethod,
    PositionSizeRequest,
    PositionSizeResponse,
    RiskValidationRequest,
    RiskValidationResponse,
    AccountRiskStatus,
)
from backend.services.ctrader_executor import ctrader_manager
from backend.services.mt_executor import metaapi_manager
from backend.services.pip_calculator import PipValueCalculator
from backend.services.symbol_metadata import (
    SymbolMetadataService,
    get_symbol_metadata_service,
    SymbolMetadata,
)

if TYPE_CHECKING:
    from backend.services.symbol_metadata import SymbolMetadata

logger = logging.getLogger(__name__)


class RiskManager:
    """
    Centralized risk management and position sizing.
    
    Calculates lot sizes based on:
    - Account balance and risk percentage
    - Stop loss distance in pips
    - Symbol pip value (from broker via SymbolMetadataService)
    - Broker-provided margin requirements
    
    All symbol properties are fetched from the broker and cached in PostgreSQL.
    """
    
    def __init__(self, db: AsyncSession, account: Account, symbol_metadata_service: Optional[SymbolMetadataService] = None):
        self.db = db
        self.account = account
        self._executor = self._get_executor()
        self._symbol_metadata_service = symbol_metadata_service
        # PipValueCalculator will use our symbol_metadata_service
        self._pip_calculator = PipValueCalculator(symbol_metadata_service=symbol_metadata_service)
    
    @property
    def symbol_metadata_service(self) -> SymbolMetadataService:
        """Get the symbol metadata service (lazy initialization)."""
        if self._symbol_metadata_service is None:
            self._symbol_metadata_service = get_symbol_metadata_service()
        return self._symbol_metadata_service
    
    def _get_executor(self):
        """Get the appropriate executor for this account."""
        if self.account.type == AccountType.CTRADER:
            return ctrader_manager.get_executor(self.account.id)
        elif self.account.type in (AccountType.MT4, AccountType.MT5):
            return metaapi_manager.get_executor(self.account.id)
        return None
    
    async def calculate_position_size(
        self,
        symbol: str,
        direction: str,
        entry_price: float,
        stop_loss: float,
        risk_percent: float = 2.0,
        method: RiskCalculationMethod = RiskCalculationMethod.PERCENT_BALANCE,
    ) -> PositionSizeResponse:
        """
        Calculate optimal position size based on risk parameters.
        
        Symbol properties (pip_size, contract_size, min/max volume) are fetched
        from the broker via SymbolMetadataService and cached in PostgreSQL.
        
        Args:
            symbol: Trading symbol
            direction: BUY or SELL
            entry_price: Entry price
            stop_loss: Stop loss price
            risk_percent: % of account to risk (default: 2%)
            method: Position sizing method
            
        Returns:
            PositionSizeResponse with calculated lot size and metrics
        """
        warnings: list[str] = []
        
        # Get account info
        if not self._executor or not self._executor.connected:
            return self._create_error_response(
                "Executor not connected",
                symbol,
                method
            )
        
        try:
            account_info = await self._executor.get_account_info()
            equity = account_info.get("equity", 0)
            free_margin = account_info.get("free_margin", 0)
            currency = account_info.get("currency", "USD")
            
            if equity <= 0:
                return self._create_error_response(
                    "Invalid account equity",
                    symbol,
                    method
                )
        except Exception as e:
            logger.exception(f"Failed to get account info: {e}")
            return self._create_error_response(
                f"Failed to get account info: {e}",
                symbol,
                method
            )
        
        # Get symbol metadata from broker (via SymbolMetadataService)
        # This ensures we use broker-provided values, not hardcoded heuristics
        try:
            metadata = await self.symbol_metadata_service.get_symbol_metadata(
                symbol, self.account.id
            )
            
            pip_size = metadata.pip_size
            contract_size = metadata.contract_size
            min_lot = metadata.min_volume
            max_lot = metadata.max_volume
            step_lot = metadata.volume_step
            
            # Add any warnings from metadata
            warnings.extend(metadata.warnings)
            
            logger.info(
                f"Using {metadata.source} symbol specs for {symbol}: "
                f"pip_size={pip_size}, contract_size={contract_size}, "
                f"min_lot={min_lot}, max_lot={max_lot}"
            )
            
        except Exception as e:
            logger.exception(f"Failed to get symbol metadata: {e}")
            return self._create_error_response(
                f"Failed to get symbol metadata: {e}",
                symbol,
                method
            )
        
        # Calculate pip value properly using PipValueCalculator
        # It will use SymbolMetadataService internally
        try:
            pip_res = await self._pip_calculator.calculate_pip_value(
                symbol=symbol,
                account_currency=currency,
                contract_size=contract_size,
                pip_size=pip_size,
                current_price=entry_price,
                account_id=self.account.id
            )
            pip_value_per_standard_lot = pip_res.pip_value_per_lot
            pip_size = pip_res.pip_size
            contract_size = pip_res.contract_size
            
            # Add any warnings from pip calculation
            warnings.extend(pip_res.warnings)
            
        except Exception as e:
            logger.warning(f"Failed to calculate accurate pip value for {symbol}: {e}")
            pip_value_per_standard_lot = 10.0
            warnings.append(f"Using fallback pip value: {e}")
        
        # Calculate stop loss distance in pips
        sl_distance_price = abs(entry_price - stop_loss)
        sl_distance_pips = sl_distance_price / pip_size
        
        if sl_distance_pips < 1:
            warnings.append(f"Stop loss very tight ({sl_distance_pips:.1f} pips)")
        
        # Calculate position size based on method
        if method == RiskCalculationMethod.FIXED_LOT:
            # Use default lot size (from config or signal)
            recommended_lot = 0.01
            risk_amount = recommended_lot * pip_value_per_standard_lot * sl_distance_pips
            
        elif method == RiskCalculationMethod.PERCENT_BALANCE:
            # Position Size = (Account Equity × Risk %) / (SL Pips × Pip Value)
            risk_amount = equity * (risk_percent / 100.0)
            pip_value_per_lot = pip_value_per_standard_lot  # For 1.0 lot
            
            if sl_distance_pips > 0 and pip_value_per_lot > 0:
                recommended_lot = risk_amount / (sl_distance_pips * pip_value_per_lot)
            else:
                recommended_lot = 0.01
                warnings.append("Could not calculate position size - using minimum")
            
        elif method == RiskCalculationMethod.KELLY_CRITERION:
            # Kelly: f* = (b*p - q) / b
            # Requires win rate and reward/risk ratio from config
            # For now, fall back to percent balance
            warnings.append("Kelly Criterion not yet implemented - using percent balance")
            risk_amount = equity * (risk_percent / 100.0)
            recommended_lot = risk_amount / (sl_distance_pips * pip_value_per_standard_lot)
            
        else:  # FIXED_DOLLAR
            # Fixed dollar amount risked
            risk_amount = 100.0  # Default $100 risk
            recommended_lot = risk_amount / (sl_distance_pips * pip_value_per_standard_lot)
        
        # Round to step size and apply constraints
        recommended_lot = self._round_to_step(recommended_lot, step_lot)
        recommended_lot = max(min_lot, min(recommended_lot, max_lot))
        
        # Calculate margin requirement
        try:
            margin_info = await self._executor.get_expected_margin(symbol, recommended_lot)
            margin_required = margin_info.get("margin", 0)
        except Exception as e:
            logger.warning(f"Failed to get margin requirement: {e}")
            # Estimate margin (using real contract size and price)
            position_value = entry_price * recommended_lot * contract_size
            leverage = account_info.get("leverage", 50)
            margin_required = position_value / leverage if leverage > 0 else position_value
        
        # Validate margin
        margin_sufficient = margin_required <= free_margin
        if not margin_sufficient:
            warnings.append(
                f"Insufficient margin: need ${margin_required:.2f}, have ${free_margin:.2f}"
            )
            # Reduce lot size to fit available margin
            if free_margin > 0 and margin_required > 0:
                scale_factor = free_margin / margin_required * 0.95  # 95% to leave buffer
                recommended_lot = recommended_lot * scale_factor
                recommended_lot = self._round_to_step(recommended_lot, step_lot)
                recommended_lot = max(min_lot, min(recommended_lot, max_lot))
                warnings.append(f"Reduced lot size to {recommended_lot:.2f} to fit margin")
        
        # Recalculate risk amount with final lot size
        final_risk_amount = recommended_lot * pip_value_per_standard_lot * sl_distance_pips
        final_risk_percent = (final_risk_amount / equity * 100) if equity > 0 else 0
        
        # Position value and leverage
        position_value = entry_price * recommended_lot * contract_size
        leverage_used = position_value / margin_required if margin_required > 0 else 0
        
        # Validation
        is_valid = margin_sufficient and recommended_lot >= min_lot
        
        return PositionSizeResponse(
            recommended_lot_size=round(recommended_lot, 2),
            max_lot_size=max_lot,
            min_lot_size=min_lot,
            risk_amount_usd=round(final_risk_amount, 2),
            risk_percent=round(final_risk_percent, 2),
            margin_required=round(margin_required, 2),
            margin_percent=round((margin_required / free_margin * 100) if free_margin > 0 else 0, 2),
            position_value=round(position_value, 2),
            leverage_used=round(leverage_used, 2),
            pip_value=pip_value_per_standard_lot,
            stop_loss_pips=round(sl_distance_pips, 1),
            is_valid=is_valid,
            warnings=warnings,
            method=method,
        )
    
    async def validate_trade_risk(
        self,
        symbol: str,
        direction: str,
        lot_size: float,
        entry_price: float,
        stop_loss: Optional[float] = None,
        take_profit: Optional[float] = None,
        max_risk_percent: float = 2.0,
        max_daily_dd_percent: float = 5.0,
        max_concurrent: int = 10,
        dedup_window_min: int = 3,
    ) -> RiskValidationResponse:
        """
        Validate if a trade meets all risk criteria.
        
        Checks:
        - Margin sufficiency
        - Risk percentage limits
        - Daily drawdown limits
        - Concurrent trade limits
        - Deduplication window
        
        Returns:
            RiskValidationResponse with validation results
        """
        warnings: list[str] = []
        errors: list[str] = []
        
        # 1. Get account info
        if not self._executor or not self._executor.connected:
            errors.append("Executor not connected")
            return self._create_validation_error(errors)
        
        try:
            account_info = await self._executor.get_account_info()
            equity = account_info.get("equity", 0)
            free_margin = account_info.get("free_margin", 0)
            margin_used = account_info.get("margin", 0)
            balance = account_info.get("balance", 0)
        except Exception as e:
            errors.append(f"Failed to get account info: {e}")
            return self._create_validation_error(errors)
        
        # 2. Check margin requirement
        try:
            margin_info = await self._executor.get_expected_margin(symbol, lot_size)
            margin_required = margin_info.get("margin", 0)
        except Exception as e:
            warnings.append(f"Could not get margin requirement: {e}")
            margin_required = 0
        
        margin_sufficient = margin_required <= free_margin
        if not margin_sufficient:
            errors.append(
                f"Insufficient margin: need ${margin_required:.2f}, have ${free_margin:.2f}"
            )
        
        margin_level_after = 0
        if margin_used + margin_required > 0:
            margin_level_after = equity / (margin_used + margin_required) * 100
        
        # 3. Check risk percentage (if stop loss provided)
        risk_amount = None
        risk_percent = None
        risk_acceptable = True
        
        if stop_loss and entry_price:
            try:
                # Get symbol metadata from SymbolMetadataService
                metadata = await self.symbol_metadata_service.get_symbol_metadata(
                    symbol, self.account.id
                )
                pip_size = metadata.pip_size
                sl_pips = abs(entry_price - stop_loss) / pip_size
                
                # Calculate pip value
                pip_res = await self._pip_calculator.calculate_pip_value(
                    symbol=symbol,
                    account_currency=account_info.get("currency", "USD"),
                    current_price=entry_price,
                    account_id=self.account.id
                )
                pip_value_per_lot = pip_res.pip_value_per_lot
                
                risk_amount = lot_size * pip_value_per_lot * sl_pips
                risk_percent = (risk_amount / equity * 100) if equity > 0 else 0
                
                risk_acceptable = risk_percent <= max_risk_percent
                if not risk_acceptable:
                    errors.append(
                        f"Risk too high: {risk_percent:.2f}% > {max_risk_percent}% limit"
                    )
            except Exception as e:
                warnings.append(f"Could not calculate risk: {e}")
        
        # 4. Check daily drawdown
        daily_drawdown_ok = await self._check_daily_drawdown(max_daily_dd_percent)
        current_dd = await self._get_current_daily_drawdown_percent()
        
        if not daily_drawdown_ok:
            errors.append(
                f"Daily drawdown limit exceeded: {current_dd:.2f}% >= {max_daily_dd_percent}%"
            )
        
        # 5. Check concurrent trades
        open_trades = await self._get_open_trade_count()
        concurrent_ok = open_trades < max_concurrent
        
        if not concurrent_ok:
            errors.append(
                f"Max concurrent trades reached: {open_trades} >= {max_concurrent}"
            )
        
        # 6. Check deduplication
        dedup_ok = True
        if dedup_window_min > 0:
            dedup_ok = not await self._is_duplicate(symbol, direction, dedup_window_min)
            if not dedup_ok:
                warnings.append(
                    f"Duplicate signal: {symbol} {direction} within {dedup_window_min} min"
                )
        
        # Overall validation
        valid = (
            margin_sufficient
            and risk_acceptable
            and daily_drawdown_ok
            and concurrent_ok
            and not errors
        )
        
        return RiskValidationResponse(
            valid=valid,
            risk_amount_usd=risk_amount,
            risk_percent=risk_percent,
            margin_required=round(margin_required, 2),
            margin_available=round(free_margin, 2),
            margin_level_after_trade=round(margin_level_after, 2) if margin_level_after else None,
            margin_sufficient=margin_sufficient,
            risk_acceptable=risk_acceptable,
            daily_drawdown_ok=daily_drawdown_ok,
            concurrent_trades_ok=concurrent_ok,
            dedup_ok=dedup_ok,
            warnings=warnings,
            errors=errors,
            current_open_trades=open_trades,
            current_daily_drawdown_percent=round(current_dd, 2),
            max_concurrent_limit=max_concurrent,
        )
    
    async def get_account_risk_status(self) -> AccountRiskStatus:
        """Get current risk status for the account."""
        if not self._executor or not self._executor.connected:
            raise RuntimeError("Executor not connected")
        
        account_info = await self._executor.get_account_info()
        balance = account_info.get("balance", 0)
        equity = account_info.get("equity", 0)
        margin_used = account_info.get("margin", 0)
        free_margin = account_info.get("free_margin", 0)
        margin_level = account_info.get("margin_level", 0)
        
        # Risk limits (from config or account settings)
        max_risk_percent = 2.0  # TODO: Get from account risk config
        max_daily_dd_percent = 5.0
        
        max_risk_per_trade_usd = equity * (max_risk_percent / 100)
        max_daily_loss_usd = balance * (max_daily_dd_percent / 100)
        
        # Current exposure
        open_trades = await self._get_open_trade_count()
        daily_pnl = await self._get_daily_pnl()
        daily_dd_percent = await self._get_current_daily_drawdown_percent()
        
        # Trading status
        can_trade = True
        reason = None
        
        if daily_dd_percent >= max_daily_dd_percent:
            can_trade = False
            reason = f"Daily drawdown limit exceeded ({daily_dd_percent:.2f}%)"
        elif margin_level < 100:
            can_trade = False
            reason = f"Margin level too low ({margin_level:.0f}%)"
        
        return AccountRiskStatus(
            account_id=self.account.id,
            account_label=self.account.label,
            balance=balance,
            equity=equity,
            margin_used=margin_used,
            free_margin=free_margin,
            margin_level=margin_level,
            max_risk_per_trade_usd=round(max_risk_per_trade_usd, 2),
            max_daily_loss_usd=round(max_daily_loss_usd, 2),
            open_trades_count=open_trades,
            daily_pnl=round(daily_pnl, 2),
            daily_drawdown_percent=round(daily_dd_percent, 2),
            can_trade=can_trade,
            reason_if_blocked=reason,
        )
    
    # Helper methods
    
    def _round_to_step(self, value: float, step: float) -> float:
        """Round value to nearest step increment."""
        if step <= 0:
            return value
        return round(value / step) * step
    
    def _create_error_response(
        self,
        error: str,
        symbol: str,
        method: RiskCalculationMethod,
    ) -> PositionSizeResponse:
        """Create error response for position size calculation."""
        return PositionSizeResponse(
            recommended_lot_size=0.01,
            max_lot_size=100.0,
            min_lot_size=0.01,
            risk_amount_usd=0,
            risk_percent=0,
            margin_required=0,
            margin_percent=0,
            position_value=0,
            leverage_used=0,
            pip_value=0,
            stop_loss_pips=0,
            is_valid=False,
            warnings=[error],
            method=method,
        )
    
    def _create_validation_error(self, errors: list[str]) -> RiskValidationResponse:
        """Create error response for validation."""
        return RiskValidationResponse(
            valid=False,
            margin_required=0,
            margin_available=0,
            margin_sufficient=False,
            risk_acceptable=False,
            daily_drawdown_ok=False,
            concurrent_trades_ok=False,
            dedup_ok=False,
            errors=errors,
            warnings=[],
            current_open_trades=0,
            current_daily_drawdown_percent=0,
            max_concurrent_limit=10,
        )
    
    async def _check_daily_drawdown(self, max_percent: float) -> bool:
        """Check if daily drawdown is within limits."""
        dd_percent = await self._get_current_daily_drawdown_percent()
        return dd_percent < max_percent
    
    async def _get_current_daily_drawdown_percent(self) -> float:
        """Get current daily drawdown as percentage of balance."""
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        
        result = await self.db.execute(
            select(func.sum(Trade.pnl)).where(
                and_(
                    Trade.account_id == self.account.id,
                    Trade.close_time >= today_start,
                    Trade.pnl < 0,
                )
            )
        )
        total_loss = abs(result.scalar() or 0)
        
        balance = self.account.balance or 1
        return (total_loss / balance * 100) if balance > 0 else 0
    
    async def _get_daily_pnl(self) -> float:
        """Get total PnL for today."""
        today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        
        result = await self.db.execute(
            select(func.sum(Trade.pnl)).where(
                and_(
                    Trade.account_id == self.account.id,
                    Trade.close_time >= today_start,
                )
            )
        )
        return result.scalar() or 0
    
    async def _get_open_trade_count(self) -> int:
        """Get count of currently open trades."""
        result = await self.db.execute(
            select(func.count(Trade.id)).where(
                and_(
                    Trade.account_id == self.account.id,
                    Trade.status == TradeStatus.OPEN,
                )
            )
        )
        return result.scalar() or 0
    
    async def _is_duplicate(
        self,
        symbol: str,
        direction: str,
        window_minutes: int,
    ) -> bool:
        """Check if duplicate signal within time window."""
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
        
        result = await self.db.execute(
            select(func.count(Trade.id)).where(
                and_(
                    Trade.account_id == self.account.id,
                    Trade.symbol == symbol,
                    Trade.direction == direction,
                    Trade.status == TradeStatus.OPEN,
                    Trade.open_time >= cutoff,
                )
            )
        )
        return (result.scalar() or 0) > 0
