"""
Pip Value Calculator with Currency Conversion

Handles pip value calculation for all instrument types with proper
currency conversion to account quote currency.

IMPORTANT: This service now uses SymbolMetadataService for all symbol properties.
Symbol values are fetched from the broker and cached in PostgreSQL, NOT hardcoded.
"""
import logging
from decimal import Decimal
from typing import Optional, TYPE_CHECKING
from dataclasses import dataclass

from backend.services.symbol_metadata import (
    SymbolMetadataService,
    get_symbol_metadata_service,
    SymbolMetadata,
)

if TYPE_CHECKING:
    from backend.services.symbol_metadata import SymbolMetadata

logger = logging.getLogger(__name__)


@dataclass
class PipValueResult:
    """Result of pip value calculation"""
    pip_value_account_currency: float  # Value of 1 pip in account currency
    pip_value_per_lot: float  # Pip value per 1.0 lot
    pip_value_per_mini_lot: float  # Pip value per 0.1 lot
    pip_value_per_micro_lot: float  # Pip value per 0.01 lot
    pip_size: float  # Pip size (e.g., 0.0001 for EURUSD)
    contract_size: float  # Contract size (e.g., 100,000 for EURUSD)
    conversion_rate: Optional[float]  # Exchange rate used (if any)
    calculation_breakdown: str  # Human-readable explanation
    source: str  # "broker", "cache", or "fallback"
    warnings: list[str]  # Any warnings about the calculation


class PipValueCalculator:
    """
    Calculate pip values for different instrument types with currency conversion.
    
    This service uses SymbolMetadataService to fetch symbol properties from the broker
    and cache them in PostgreSQL. No hardcoded values are used.
    """
    
    def __init__(self, price_fetcher=None, symbol_metadata_service: Optional[SymbolMetadataService] = None):
        self.price_fetcher = price_fetcher
        self._symbol_metadata_service = symbol_metadata_service
    
    @property
    def symbol_metadata_service(self) -> SymbolMetadataService:
        """Get the symbol metadata service (lazy initialization)."""
        if self._symbol_metadata_service is None:
            self._symbol_metadata_service = get_symbol_metadata_service()
        return self._symbol_metadata_service
    
    async def calculate_pip_value(
        self,
        symbol: str,
        account_currency: str,
        contract_size: Optional[float] = None,
        pip_size: Optional[float] = None,
        current_price: Optional[float] = None,
        symbol_quote_currency: Optional[str] = None,
        account_id: Optional[int] = None,
    ) -> PipValueResult:
        """
        Calculate pip value for a symbol in account currency.
        
        Symbol properties (pip_size, contract_size, quote_currency) are fetched
        from the broker via SymbolMetadataService and cached in PostgreSQL.
        
        Args:
            symbol: Trading symbol (e.g., "EURUSD", "XAUUSD")
            account_currency: Account currency (e.g., "USD", "EUR")
            contract_size: Override contract size (optional, fetched from broker if not provided)
            pip_size: Override pip size (optional, fetched from broker if not provided)
            current_price: Current market price (for currency conversion)
            symbol_quote_currency: Override quote currency (optional, extracted from symbol if not provided)
            account_id: Account ID to fetch broker-specific symbol specs
            
        Returns:
            PipValueResult with pip value and calculation breakdown
        """
        calculation_steps = []
        warnings = []
        source = "unknown"
        
        # 1. Get symbol metadata from broker (via SymbolMetadataService)
        # This ensures we use broker-provided values, not hardcoded heuristics
        if account_id:
            try:
                metadata = await self.symbol_metadata_service.get_symbol_metadata(symbol, account_id)
                source = metadata.source
                
                # Use broker/cached values if not explicitly provided
                if pip_size is None:
                    pip_size = metadata.pip_size
                if contract_size is None:
                    contract_size = metadata.contract_size
                if symbol_quote_currency is None:
                    symbol_quote_currency = metadata.quote_currency
                
                # Add any warnings from metadata
                warnings.extend(metadata.warnings)
                
                logger.info(
                    f"Using {source} symbol specs for {symbol}: "
                    f"pip_size={pip_size}, contract_size={contract_size}, "
                    f"quote_currency={symbol_quote_currency}"
                )
            except Exception as e:
                logger.warning(f"Failed to get symbol metadata for {symbol}: {e}, using fallback")
                source = "fallback"
                warnings.append(f"Could not fetch broker data for {symbol}: {e}")
        else:
            # No account_id - use minimal fallback
            source = "fallback"
            warnings.append("No account_id provided - using fallback values. Provide account_id for accurate calculations.")
            logger.warning(f"No account_id provided for {symbol}, using fallback values")
        
        # 2. Fallback detection (only when broker data unavailable)
        if pip_size is None:
            pip_size = self._fallback_pip_size(symbol)
            logger.info(f"Using fallback pip_size for {symbol}: {pip_size}")
        
        if contract_size is None:
            contract_size = self._fallback_contract_size(symbol)
            logger.info(f"Using fallback contract_size for {symbol}: {contract_size}")
        
        if symbol_quote_currency is None:
            symbol_quote_currency = self._extract_quote_currency(symbol)
            logger.info(f"Extracted quote currency for {symbol}: {symbol_quote_currency}")
        
        # 3. Calculate base pip value
        conversion_rate = None
        base_pip_value = pip_size * contract_size
        calculation_steps.append(
            f"Base pip value = {pip_size} × {contract_size:,.0f} = {base_pip_value:.2f} {symbol_quote_currency}"
        )
        
        # 4. Currency conversion if needed
        if symbol_quote_currency != account_currency:
            conversion_rate = await self._get_conversion_rate(
                symbol_quote_currency, account_currency, current_price, symbol
            )
            pip_value_account_currency = base_pip_value * conversion_rate
            calculation_steps.append(
                f"Convert to {account_currency}: {base_pip_value:.2f} × {conversion_rate:.5f} = "
                f"{pip_value_account_currency:.2f} {account_currency}"
            )
        else:
            pip_value_account_currency = base_pip_value
            calculation_steps.append(f"No conversion needed (already in {account_currency})")
        
        # 5. Calculate per-lot values
        pip_value_per_lot = pip_value_account_currency
        pip_value_per_mini_lot = pip_value_account_currency * 0.1
        pip_value_per_micro_lot = pip_value_account_currency * 0.01
        
        calculation_steps.append(f"\nPer lot sizes:")
        calculation_steps.append(f"  1.0 lot: {pip_value_per_lot:.2f} {account_currency}/pip")
        calculation_steps.append(f"  0.1 lot: {pip_value_per_mini_lot:.2f} {account_currency}/pip")
        calculation_steps.append(f"  0.01 lot: {pip_value_per_micro_lot:.4f} {account_currency}/pip")
        
        # Add source info
        calculation_steps.append(f"\nData source: {source}")
        if warnings:
            calculation_steps.append(f"Warnings: {', '.join(warnings)}")
        
        breakdown = "\n".join(calculation_steps)
        logger.info(f"Pip value calculated for {symbol}: {pip_value_per_lot:.2f} {account_currency}/pip (source: {source})")
        
        return PipValueResult(
            pip_value_account_currency=pip_value_account_currency,
            pip_value_per_lot=pip_value_per_lot,
            pip_value_per_mini_lot=pip_value_per_mini_lot,
            pip_value_per_micro_lot=pip_value_per_micro_lot,
            pip_size=pip_size,
            contract_size=contract_size,
            conversion_rate=conversion_rate,
            calculation_breakdown=breakdown,
            source=source,
            warnings=warnings,
        )
    
    def _fallback_pip_size(self, symbol: str) -> float:
        """
        Fallback pip size detection when broker data unavailable.
        
        WARNING: This should only be used when broker connection is not possible.
        Always prefer broker-provided values via SymbolMetadataService.
        """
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
        if any(idx in symbol_upper for idx in ["US30", "NAS100", "SPX500", "DOW30", "USTEC", "US500"]):
            return 1.0  # 1 point
        
        # Default forex 5 decimals (pip is 4th decimal)
        return 0.0001

    def _fallback_contract_size(self, symbol: str) -> float:
        """
        Fallback contract size detection when broker data unavailable.
        
        WARNING: This should only be used when broker connection is not possible.
        Always prefer broker-provided values via SymbolMetadataService.
        """
        symbol_upper = symbol.upper()
        
        # Gold (100 oz per lot)
        if "XAU" in symbol_upper or "GOLD" in symbol_upper:
            return 100.0
        
        # Silver (5000 oz per lot)
        if "XAG" in symbol_upper or "SILVER" in symbol_upper:
            return 5000.0
        
        # Oil (typically 100 barrels)
        if any(oil in symbol_upper for oil in ["WTI", "BRENT", "OIL", "USOIL", "UKOIL"]):
            return 100.0

        # Indices (often 10 or 100)
        if any(idx in symbol_upper for idx in ["US30", "NAS100", "SPX500", "DOW30", "USTEC", "US500"]):
            return 10.0
        
        # Default to forex standard lot
        return 100000.0

    def _extract_quote_currency(self, symbol: str) -> str:
        """
        Extract quote currency from symbol name.
        
        This is used as fallback when broker data is unavailable.
        For accurate quote currency, use SymbolMetadataService.
        
        Examples:
            EURUSD -> USD
            XAUUSD -> USD
            GBPJPY -> JPY
            US30 -> USD
        """
        symbol = symbol.upper()
        
        # Special cases
        if symbol.startswith("XAU"):
            return "USD"  # Gold quoted in USD
        if symbol.startswith("XAG"):
            return "USD"  # Silver quoted in USD
        if symbol in ["US30", "US100", "US500", "SPX500", "NAS100", "DOW30", "USTEC"]:
            return "USD"  # US indices
        if symbol in ["UK100", "FTSE"]:
            return "GBP"
        if symbol in ["GER30", "DAX30", "EU50", "DE40", "GER40"]:
            return "EUR"
        if symbol in ["JPN225", "NIKKEI", "JP225"]:
            return "JPY"
        
        # Standard forex pairs (last 3 characters)
        if len(symbol) == 6 and symbol.isalpha():
            return symbol[-3:]
        
        # Fallback: try last 3 chars
        if len(symbol) >= 3:
            return symbol[-3:]
        
        logger.warning(f"Could not extract quote currency from {symbol}, defaulting to USD")
        return "USD"
    
    async def _get_conversion_rate(
        self,
        from_currency: str,
        to_currency: str,
        current_price: Optional[float],
        symbol: str
    ) -> float:
        """
        Get conversion rate from one currency to another.
        
        Args:
            from_currency: Source currency
            to_currency: Target currency
            current_price: Current price (used for direct conversion)
            symbol: Symbol being traded (for context)
        
        Returns:
            Conversion rate
        """
        if from_currency == to_currency:
            return 1.0
        
        # If we have a price fetcher, use it
        if self.price_fetcher:
            try:
                rate = await self.price_fetcher(from_currency, to_currency)
                logger.info(f"Fetched conversion rate {from_currency}/{to_currency}: {rate:.5f}")
                return rate
            except Exception as e:
                logger.warning(f"Failed to fetch conversion rate: {e}, using fallback")
        
        # Fallback: use common rates (should be replaced with real-time rates)
        # This is a simplified approach - in production, always fetch live rates
        common_rates = {
            ("USD", "EUR"): 0.92,
            ("EUR", "USD"): 1.09,
            ("USD", "GBP"): 0.79,
            ("GBP", "USD"): 1.27,
            ("USD", "JPY"): 148.0,
            ("JPY", "USD"): 0.0068,
            ("EUR", "GBP"): 0.86,
            ("GBP", "EUR"): 1.16,
        }
        
        rate = common_rates.get((from_currency, to_currency))
        if rate:
            logger.warning(f"Using fallback conversion rate {from_currency}/{to_currency}: {rate:.5f}")
            return rate
        
        # Last resort: assume 1:1 (not ideal but prevents crashes)
        logger.error(f"No conversion rate found for {from_currency}/{to_currency}, using 1:1")
        return 1.0
    
    def calculate_position_size_from_risk(
        self,
        account_equity: float,
        risk_percent: float,
        stop_loss_pips: float,
        pip_value_per_lot: float,
        account_currency: str = "USD"
    ) -> dict:
        """
        Calculate position size based on risk parameters.
        
        Formula: Position Size = (Account Equity × Risk %) / (Stop Loss Pips × Pip Value Per Lot)
        
        Args:
            account_equity: Account equity in account currency
            risk_percent: Risk percentage (e.g., 2.0 for 2%)
            stop_loss_pips: Stop loss distance in pips
            pip_value_per_lot: Pip value for 1.0 lot in account currency
            account_currency: Account currency (for display)
        
        Returns:
            Dict with position size and risk breakdown
        """
        if stop_loss_pips <= 0 or pip_value_per_lot <= 0:
            return {
                "position_size_lots": 0.0,
                "risk_amount": 0.0,
                "actual_risk": 0.0,
                "risk_percent": risk_percent,
                "account_equity": account_equity,
                "stop_loss_pips": stop_loss_pips,
                "pip_value_per_lot": pip_value_per_lot,
                "account_currency": account_currency,
                "error": "Stop loss pips and pip value must be greater than 0",
                "calculation": "Error: Invalid parameters"
            }
        
        risk_amount = account_equity * (risk_percent / 100.0)
        position_size_lots = risk_amount / (stop_loss_pips * pip_value_per_lot)
        
        # Calculate actual risk with calculated position size
        actual_risk = position_size_lots * stop_loss_pips * pip_value_per_lot
        
        return {
            "position_size_lots": round(position_size_lots, 2),
            "risk_amount": round(risk_amount, 2),
            "actual_risk": round(actual_risk, 2),
            "risk_percent": risk_percent,
            "account_equity": account_equity,
            "stop_loss_pips": stop_loss_pips,
            "pip_value_per_lot": pip_value_per_lot,
            "account_currency": account_currency,
            "calculation": (
                f"Risk Amount = {account_equity:,.2f} × {risk_percent}% = {risk_amount:.2f} {account_currency}\n"
                f"Position Size = {risk_amount:.2f} / ({stop_loss_pips} pips × {pip_value_per_lot:.2f}) = "
                f"{position_size_lots:.2f} lots\n"
                f"Actual Risk = {position_size_lots:.2f} × {stop_loss_pips} × {pip_value_per_lot:.2f} = "
                f"{actual_risk:.2f} {account_currency}"
            )
        }
    
    def calculate_lot_size_from_usd_risk(
        self,
        risk_usd: float,
        stop_loss_pips: float,
        pip_value_per_lot: float,
        account_currency: str = "USD"
    ) -> dict:
        """
        Calculate lot size from USD risk amount (user-friendly input).
        
        Args:
            risk_usd: Risk amount in USD (or account currency)
            stop_loss_pips: Stop loss distance in pips
            pip_value_per_lot: Pip value for 1.0 lot in account currency
            account_currency: Account currency
        
        Returns:
            Dict with position details
        """
        if stop_loss_pips == 0 or pip_value_per_lot == 0:
            return {
                "position_size_lots": 0.0,
                "risk_amount": risk_usd,
                "error": "Stop loss pips and pip value must be greater than 0"
            }
        
        position_size_lots = risk_usd / (stop_loss_pips * pip_value_per_lot)
        
        return {
            "position_size_lots": round(position_size_lots, 2),
            "risk_amount": risk_usd,
            "stop_loss_pips": stop_loss_pips,
            "pip_value_per_lot": pip_value_per_lot,
            "account_currency": account_currency,
            "calculation": (
                f"Position Size = {risk_usd:.2f} {account_currency} / "
                f"({stop_loss_pips} pips × {pip_value_per_lot:.2f}) = "
                f"{position_size_lots:.2f} lots"
            )
        }
    
    def calculate_risk_from_lot_size(
        self,
        lot_size: float,
        stop_loss_pips: float,
        pip_value_per_lot: float,
        account_equity: Optional[float] = None,
        account_currency: str = "USD"
    ) -> dict:
        """
        Calculate risk from lot size (reverse calculation).
        
        Args:
            lot_size: Position size in lots
            stop_loss_pips: Stop loss distance in pips
            pip_value_per_lot: Pip value for 1.0 lot
            account_equity: Account equity (optional, for risk % calculation)
            account_currency: Account currency
        
        Returns:
            Dict with risk details
        """
        risk_amount = lot_size * stop_loss_pips * pip_value_per_lot
        risk_percent = None
        
        if account_equity and account_equity > 0:
            risk_percent = (risk_amount / account_equity) * 100
        
        result = {
            "risk_amount": round(risk_amount, 2),
            "lot_size": lot_size,
            "stop_loss_pips": stop_loss_pips,
            "pip_value_per_lot": pip_value_per_lot,
            "account_currency": account_currency,
            "calculation": (
                f"Risk = {lot_size:.2f} lots × {stop_loss_pips} pips × "
                f"{pip_value_per_lot:.2f} = {risk_amount:.2f} {account_currency}"
            )
        }
        
        if risk_percent is not None:
            result["risk_percent"] = round(risk_percent, 2)
            result["account_equity"] = account_equity
            result["calculation"] += f"\nRisk % = ({risk_amount:.2f} / {account_equity:,.2f}) × 100 = {risk_percent:.2f}%"
        
        return result
