"""
Minimum Order Size Calculator

Calculates the absolute minimum viable order size for a symbol based on:
1. Broker minimum volume constraints
2. Margin requirements (account balance / leverage)
3. Pip value and minimum risk threshold
4. Practical risk limits (e.g., $1-10 USD minimum)

This helps users understand the floor for position sizing before scaling up.

IMPORTANT: This service uses SymbolMetadataService for all symbol properties.
Symbol values are fetched from the broker and cached in PostgreSQL, NOT hardcoded.
"""
import logging
from dataclasses import dataclass, field
from typing import Optional, List
from sqlalchemy import select, and_
from backend.models.session import AsyncSessionLocal
from backend.models.db import SymbolInfo, Account
from backend.services.pip_calculator import PipValueCalculator
from backend.services.symbol_metadata import (
    SymbolMetadataService,
    get_symbol_metadata_service,
    SymbolMetadata,
)

logger = logging.getLogger(__name__)


@dataclass
class MinimumOrderResult:
    """Result of minimum order calculation."""
    
    symbol: str
    min_lot_size: float  # Smallest tradeable lot size
    min_margin_required_usd: float  # Margin needed for min position
    min_risk_usd: float  # Risk in USD for min position with typical SL
    broker_min_volume: float  # Broker's minimum volume constraint
    recommended_min_risk_usd: float  # Practical minimum ($1-5)
    recommended_lot_size: float  # Lot size for recommended minimum
    pip_value_per_lot: float  # Value per pip for 1.0 lot
    typical_sl_pips: float  # Assumed stop loss distance
    pip_size: float  # Pip size (e.g., 0.0001)
    contract_size: float  # Contract size (e.g., 100,000)
    
    # Warnings
    is_tradeable: bool
    warnings: list[str] = field(default_factory=list)
    
    # Source tracking
    source: str = "unknown"  # "broker", "cache", "fallback"
    
    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "symbol": self.symbol,
            "min_lot_size": self.min_lot_size,
            "min_margin_required_usd": round(self.min_margin_required_usd, 2),
            "min_risk_usd": round(self.min_risk_usd, 2),
            "broker_min_volume": self.broker_min_volume,
            "recommended_min_risk_usd": round(self.recommended_min_risk_usd, 2),
            "recommended_lot_size": self.recommended_lot_size,
            "pip_value_per_lot": round(self.pip_value_per_lot, 4),
            "typical_sl_pips": self.typical_sl_pips,
            "pip_size": self.pip_size,
            "contract_size": self.contract_size,
            "is_tradeable": self.is_tradeable,
            "warnings": self.warnings,
            "source": self.source,
        }


class MinimumOrderCalculator:
    """
    Calculate minimum viable order sizes for symbols.
    
    This is crucial for users with small accounts ($100-$500) to understand
    what they can actually trade and what the minimum risk exposure is.
    
    Uses SymbolMetadataService to fetch symbol properties from broker.
    """
    
    # Typical stop loss distances by symbol category
    # These are reasonable defaults for planning purposes
    TYPICAL_SL_PIPS = {
        "forex": 20,      # 20 pips for forex
        "metals": 50,     # 50 pips for gold/silver
        "indices": 50,    # 50 pips for indices
        "commodities": 30,  # 30 pips for oil
        "crypto": 100,    # 100 pips for crypto
    }
    
    def __init__(self, symbol_metadata_service: Optional[SymbolMetadataService] = None):
        self._symbol_metadata_service = symbol_metadata_service
        # Initialize PipValueCalculator (it will use our symbol_metadata_service)
        self.pip_calculator = PipValueCalculator(
            symbol_metadata_service=symbol_metadata_service
        )
    
    @property
    def symbol_metadata_service(self) -> SymbolMetadataService:
        """Get the symbol metadata service (lazy initialization)."""
        if self._symbol_metadata_service is None:
            self._symbol_metadata_service = get_symbol_metadata_service()
        return self._symbol_metadata_service
    
    async def calculate_minimum_order(
        self,
        symbol: str,
        account_balance_usd: float,
        leverage: int = 100,
        pip_size: float = 0.0001,
        contract_size: float = 100000.0,
        current_price: float = 1.0,
        broker_min_volume: float = 0.01,
        broker_volume_step: float = 0.01,
        account_currency: str = "USD",
        account_id: Optional[int] = None,
    ) -> MinimumOrderResult:
        """
        Calculate the minimum viable order size for a symbol.
        
        Uses SymbolMetadataService to fetch broker-provided symbol specs.
        All values are fetched from broker and cached in PostgreSQL.
        
        Args:
            symbol: Trading symbol
            account_balance_usd: Account balance in account currency
            leverage: Account leverage (fetched from account if account_id provided)
            pip_size: Override pip size (fetched from broker if not provided)
            contract_size: Override contract size (fetched from broker if not provided)
            current_price: Current market price
            broker_min_volume: Override min volume (fetched from broker if not provided)
            broker_volume_step: Override volume step (fetched from broker if not provided)
            account_currency: Account currency
            account_id: Account ID for broker-specific specs
            
        Returns:
            MinimumOrderResult with minimum order details
        """
        warnings: List[str] = []
        source = "unknown"
        
        # 1. Get symbol metadata from broker (via SymbolMetadataService)
        if account_id:
            try:
                metadata = await self.symbol_metadata_service.get_symbol_metadata(symbol, account_id)
                source = metadata.source
                
                # Use broker-provided values (unless explicitly overridden)
                pip_size = pip_size if pip_size != 0.0001 else metadata.pip_size
                contract_size = contract_size if contract_size != 100000.0 else metadata.contract_size
                broker_min_volume = broker_min_volume if broker_min_volume != 0.01 else metadata.min_volume
                broker_volume_step = broker_volume_step if broker_volume_step != 0.01 else metadata.volume_step
                
                # Get typical SL from category
                typical_sl = self.TYPICAL_SL_PIPS.get(metadata.category, 30)
                
                # Add any warnings from metadata
                warnings.extend(metadata.warnings)
                
                logger.info(
                    f"Using {source} symbol specs for {symbol}: "
                    f"min_volume={broker_min_volume}, volume_step={broker_volume_step}"
                )
            except Exception as e:
                logger.warning(f"Failed to get symbol metadata for {symbol}: {e}")
                source = "fallback"
                warnings.append(f"Could not fetch broker data: {e}")
                typical_sl = 30  # Default fallback
        else:
            source = "fallback"
            warnings.append("No account_id provided - using fallback values")
            logger.warning(f"No account_id provided for {symbol}, using fallback values")
            typical_sl = 30
        
        # 2. Get account leverage from database if account_id provided
        if account_id:
            async with AsyncSessionLocal() as db:
                acc_stmt = select(Account).where(Account.id == account_id)
                acc_res = await db.execute(acc_stmt)
                acc = acc_res.scalar_one_or_none()
                if acc and acc.leverage:
                    leverage = acc.leverage
                    logger.debug(f"Using account leverage: {leverage}")
        
        # 3. Calculate pip value using PipValueCalculator
        # It will use SymbolMetadataService internally
        pip_calc_result = await self.pip_calculator.calculate_pip_value(
            symbol=symbol,
            account_currency=account_currency,
            contract_size=contract_size,
            pip_size=pip_size,
            current_price=current_price,
            account_id=account_id
        )
        
        pip_value_per_lot = pip_calc_result.pip_value_per_lot
        contract_size = pip_calc_result.contract_size
        pip_size = pip_calc_result.pip_size
        
        # 4. Minimum lot size from broker constraints
        min_lot_broker = max(broker_min_volume, broker_volume_step)
        
        # 5. Calculate margin required for minimum position
        position_value_min = min_lot_broker * contract_size * current_price
        margin_required_min = position_value_min / leverage
        
        # 6. Calculate risk for minimum position
        risk_min_usd = min_lot_broker * pip_value_per_lot * typical_sl
        
        # 7. Check if account can afford minimum position
        is_tradeable = margin_required_min <= (account_balance_usd * 0.8)  # Leave 20% buffer
        
        if not is_tradeable:
            warnings.append(
                f"Minimum position requires ${margin_required_min:.2f} margin, "
                f"but account only has ${account_balance_usd:.2f}"
            )
        
        # 8. Calculate recommended minimum ($1-5 risk)
        recommended_min_risk = 1.0  # Start at $1
        if risk_min_usd > 5.0:
            # Minimum broker size already risks >$5
            recommended_min_risk = risk_min_usd
            recommended_lot = min_lot_broker
            warnings.append(
                f"Minimum broker size ({min_lot_broker} lots) already risks "
                f"${risk_min_usd:.2f}, which exceeds typical $1-5 minimum"
            )
        else:
            # Calculate lot size for $1 risk
            recommended_lot = 1.0 / (pip_value_per_lot * typical_sl)
            
            # Round up to broker step
            recommended_lot = self._round_to_step(
                recommended_lot, 
                broker_volume_step,
                min_value=min_lot_broker
            )
            
            recommended_min_risk = recommended_lot * pip_value_per_lot * typical_sl
        
        # 9. Validate against account size
        if risk_min_usd > (account_balance_usd * 0.1):
            warnings.append(
                f"Minimum risk (${risk_min_usd:.2f}) exceeds 10% of account balance "
                f"(${account_balance_usd * 0.1:.2f}). This symbol may not be suitable for your account size."
            )
        
        return MinimumOrderResult(
            symbol=symbol,
            min_lot_size=min_lot_broker,
            min_margin_required_usd=margin_required_min,
            min_risk_usd=risk_min_usd,
            broker_min_volume=broker_min_volume,
            recommended_min_risk_usd=recommended_min_risk,
            recommended_lot_size=recommended_lot,
            pip_value_per_lot=pip_value_per_lot,
            typical_sl_pips=typical_sl,
            pip_size=pip_size,
            contract_size=contract_size,
            is_tradeable=is_tradeable,
            warnings=warnings,
            source=source,
        )
    
    def _round_to_step(
        self, 
        value: float, 
        step: float, 
        min_value: float = 0.0
    ) -> float:
        """Round value to nearest step, ensuring it's >= min_value."""
        import math
        rounded = math.ceil(value / step) * step
        return max(rounded, min_value)
    
    async def get_symbol_risk_profile(
        self,
        symbol: str,
        account_balance_usd: float,
        leverage: int,
        pip_size: float,
        contract_size: float,
        current_price: float,
        broker_min_volume: float,
        broker_volume_step: float,
        account_id: Optional[int] = None,
    ) -> dict:
        """
        Get a comprehensive risk profile for a symbol showing multiple risk levels.
        
        Uses SymbolMetadataService for broker-provided values.
        """
        min_order = await self.calculate_minimum_order(
            symbol=symbol,
            account_balance_usd=account_balance_usd,
            leverage=leverage,
            pip_size=pip_size,
            contract_size=contract_size,
            current_price=current_price,
            broker_min_volume=broker_min_volume,
            broker_volume_step=broker_volume_step,
            account_id=account_id,
        )

        
        # Generate risk ladder (minimum to 10% of account)
        max_safe_risk = account_balance_usd * 0.10  # 10% max
        
        risk_levels = []
        current_risk = min_order.recommended_min_risk_usd
        
        while current_risk <= max_safe_risk:
            lot_size = current_risk / (min_order.pip_value_per_lot * min_order.typical_sl_pips)
            lot_size = self._round_to_step(lot_size, broker_volume_step, broker_min_volume)
            
            actual_risk = lot_size * min_order.pip_value_per_lot * min_order.typical_sl_pips
            position_value = lot_size * min_order.contract_size * current_price
            margin_required = position_value / leverage
            risk_percent = (actual_risk / account_balance_usd) * 100
            
            risk_levels.append({
                "lot_size": round(lot_size, 2),
                "risk_usd": round(actual_risk, 2),
                "risk_percent": round(risk_percent, 2),
                "margin_required_usd": round(margin_required, 2),
                "margin_percent": round((margin_required / account_balance_usd) * 100, 2),
            })
            
            # Increment risk
            if current_risk < 1:
                current_risk += 0.5
            elif current_risk < 5:
                current_risk += 1
            elif current_risk < 10:
                current_risk += 2
            else:
                current_risk += 5
        
        return {
            "symbol": symbol,
            "account_balance_usd": account_balance_usd,
            "leverage": leverage,
            "minimum_order": min_order.to_dict(),
            "risk_levels": risk_levels,
            "source": min_order.source,
        }
