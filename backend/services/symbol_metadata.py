"""
Symbol Metadata Service - Single Source of Truth for Symbol Information

This service provides a unified interface for fetching and caching symbol metadata
from brokers. It eliminates hardcoded heuristics by always fetching from the broker
first and caching in the database for subsequent lookups.

Key Features:
1. Fetches symbol specs from connected brokers (cTrader, MT4/MT5)
2. Caches symbol info in PostgreSQL (SymbolInfo table)
3. Provides fallback to minimal defaults only when broker is unavailable
4. Single source of truth for pip_size, contract_size, quote_currency, etc.

Usage:
    from backend.services.symbol_metadata import SymbolMetadataService
    
    service = SymbolMetadataService()
    
    # Get symbol metadata (fetches from broker if not cached)
    metadata = await service.get_symbol_metadata("EURUSD", account_id=1)
    
    # Access properties
    pip_size = metadata.pip_size
    contract_size = metadata.contract_size
    quote_currency = metadata.quote_currency
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from sqlalchemy import select, and_, delete
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.db import SymbolInfo, Account, AccountType
from backend.models.session import AsyncSessionLocal
from backend.services.ctrader_executor import ctrader_manager
from backend.services.mt_executor import metaapi_manager
from backend.services.symbol_normalizer import normalize_symbol

logger = logging.getLogger(__name__)


@dataclass
class SymbolMetadata:
    """
    Complete symbol metadata from broker.
    
    This is the single source of truth for all symbol properties.
    All values are fetched from the broker, not hardcoded.
    """
    symbol: str                          # Canonical symbol name (e.g., "EURUSD")
    broker_symbol: Optional[str] = None  # Broker-specific name (e.g., "EURUSD.m")
    
    # Core specifications (from broker)
    pip_size: float = 0.0001             # Price change per pip (e.g., 0.0001 for EURUSD)
    pip_value: Optional[float] = None    # Value of 1 pip in account currency
    contract_size: float = 100000.0      # Units per lot (e.g., 100,000 for forex)
    digits: int = 5                      # Decimal places in price
    
    # Volume constraints (from broker)
    min_volume: float = 0.01             # Minimum lot size
    max_volume: float = 100.0            # Maximum lot size
    volume_step: float = 0.01            # Lot size increment
    
    # Pricing
    tick_size: Optional[float] = None    # Minimum price change
    tick_value: Optional[float] = None   # Value of 1 tick
    typical_spread_pips: Optional[float] = None
    
    # Classification
    category: str = "forex"              # forex, metals, indices, commodities, crypto
    quote_currency: str = "USD"          # Quote currency (extracted from symbol)
    base_currency: Optional[str] = None  # Base currency (for forex pairs)
    
    # Trading status
    is_tradeable: bool = True
    commission_per_lot: float = 0.0
    
    # Metadata
    description: Optional[str] = None
    last_updated: Optional[datetime] = None
    
    # Source tracking
    source: str = "unknown"              # "broker", "cache", "fallback"
    account_id: Optional[int] = None
    
    # Warnings
    warnings: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "symbol": self.symbol,
            "broker_symbol": self.broker_symbol,
            "pip_size": self.pip_size,
            "pip_value": self.pip_value,
            "contract_size": self.contract_size,
            "digits": self.digits,
            "min_volume": self.min_volume,
            "max_volume": self.max_volume,
            "volume_step": self.volume_step,
            "tick_size": self.tick_size,
            "tick_value": self.tick_value,
            "typical_spread_pips": self.typical_spread_pips,
            "category": self.category,
            "quote_currency": self.quote_currency,
            "base_currency": self.base_currency,
            "is_tradeable": self.is_tradeable,
            "commission_per_lot": self.commission_per_lot,
            "description": self.description,
            "last_updated": self.last_updated.isoformat() if self.last_updated else None,
            "source": self.source,
            "account_id": self.account_id,
            "warnings": self.warnings,
        }
    
    def calculate_pip_value_per_lot(self, account_currency: str = "USD") -> float:
        """
        Calculate pip value per standard lot.
        
        Formula: pip_value = pip_size × contract_size
        Then convert to account currency if needed.
        
        This is a simplified calculation. For accurate pip values,
        use the PipValueCalculator which handles currency conversion.
        """
        base_pip_value = self.pip_size * self.contract_size
        
        # If quote currency matches account currency, no conversion needed
        if self.quote_currency == account_currency:
            return base_pip_value
        
        # Otherwise, conversion is needed (handled by PipValueCalculator)
        return base_pip_value


class SymbolMetadataService:
    """
    Unified service for fetching and caching symbol metadata.
    
    This service ensures that symbol values are NEVER hardcoded but always
    fetched from the broker and cached in PostgreSQL.
    
    Priority:
    1. Broker (live data) - most accurate
    2. Database cache (SymbolInfo table) - persisted broker data
    3. Minimal fallback - only when broker unavailable
    """
    
    # Category detection patterns (used only for fallback classification)
    CATEGORY_PATTERNS = {
        "metals": ["XAU", "XAG", "XPT", "XPD", "GOLD", "SILVER", "PLATINUM", "PALLADIUM"],
        "indices": ["US30", "US100", "US500", "SPX", "NAS", "DOW", "DAX", "FTSE", "NIKKEI", "JP225", "UK100", "DE40", "GER", "USTEC"],
        "commodities": ["OIL", "WTI", "BRENT", "USOIL", "UKOIL", "NATGAS", "NGAS"],
        "crypto": ["BTC", "ETH", "XRP", "LTC", "BTCUSD", "ETHUSD"],
    }
    
    def __init__(self):
        self._cache: Dict[str, SymbolMetadata] = {}
    
    async def get_symbol_metadata(
        self,
        symbol: str,
        account_id: int,
        force_refresh: bool = False,
    ) -> SymbolMetadata:
        """
        Get symbol metadata for a specific account.
        
        Args:
            symbol: Trading symbol (will be normalized)
            account_id: Account ID to fetch specs for
            force_refresh: Force fetch from broker even if cached
            
        Returns:
            SymbolMetadata with all symbol properties
        """
        # Normalize symbol
        normalized_symbol = normalize_symbol(symbol)
        cache_key = f"{account_id}:{normalized_symbol}"
        
        # Check in-memory cache (for current session)
        if not force_refresh and cache_key in self._cache:
            logger.debug(f"Using in-memory cache for {normalized_symbol}")
            return self._cache[cache_key]
        
        # Try database cache
        if not force_refresh:
            cached = await self._get_from_database(account_id, normalized_symbol)
            if cached:
                cached.source = "cache"
                self._cache[cache_key] = cached
                logger.info(f"Using database cache for {normalized_symbol}")
                return cached
        
        # Try to fetch from broker
        broker_data = await self._fetch_from_broker(account_id, normalized_symbol)
        if broker_data:
            # Save to database
            await self._save_to_database(account_id, broker_data)
            broker_data.source = "broker"
            self._cache[cache_key] = broker_data
            logger.info(f"Fetched {normalized_symbol} from broker and cached")
            return broker_data
        
        # Fallback to minimal defaults
        logger.warning(f"Broker unavailable for {normalized_symbol}, using minimal fallback")
        fallback = self._create_fallback_metadata(normalized_symbol, account_id)
        self._cache[cache_key] = fallback
        return fallback
    
    async def refresh_symbol_metadata(
        self,
        symbol: str,
        account_id: int,
    ) -> SymbolMetadata:
        """
        Force refresh symbol metadata from broker.
        
        This should be called periodically to keep cache up-to-date.
        """
        return await self.get_symbol_metadata(symbol, account_id, force_refresh=True)
    
    async def batch_refresh_symbols(
        self,
        symbols: List[str],
        account_id: int,
    ) -> Dict[str, SymbolMetadata]:
        """
        Refresh metadata for multiple symbols.
        
        Efficient for syncing all symbols for an account.
        """
        results = {}
        for symbol in symbols:
            try:
                results[symbol] = await self.refresh_symbol_metadata(symbol, account_id)
            except Exception as e:
                logger.error(f"Failed to refresh {symbol}: {e}")
                results[symbol] = self._create_fallback_metadata(symbol, account_id)
        return results
    
    async def get_pip_size(self, symbol: str, account_id: int) -> float:
        """Get pip size for a symbol (convenience method)."""
        metadata = await self.get_symbol_metadata(symbol, account_id)
        return metadata.pip_size
    
    async def get_contract_size(self, symbol: str, account_id: int) -> float:
        """Get contract size for a symbol (convenience method)."""
        metadata = await self.get_symbol_metadata(symbol, account_id)
        return metadata.contract_size
    
    async def get_quote_currency(self, symbol: str, account_id: int) -> str:
        """Get quote currency for a symbol (convenience method)."""
        metadata = await self.get_symbol_metadata(symbol, account_id)
        return metadata.quote_currency
    
    async def get_volume_constraints(
        self,
        symbol: str,
        account_id: int,
    ) -> Dict[str, float]:
        """Get min/max/step volume constraints for a symbol."""
        metadata = await self.get_symbol_metadata(symbol, account_id)
        return {
            "min_volume": metadata.min_volume,
            "max_volume": metadata.max_volume,
            "volume_step": metadata.volume_step,
        }
    
    # ========================================================================
    # PRIVATE METHODS
    # ========================================================================
    
    async def _get_from_database(
        self,
        account_id: int,
        symbol: str,
    ) -> Optional[SymbolMetadata]:
        """Fetch symbol metadata from database cache."""
        async with AsyncSessionLocal() as db:
            stmt = select(SymbolInfo).where(
                and_(
                    SymbolInfo.account_id == account_id,
                    SymbolInfo.symbol == symbol.upper(),
                )
            )
            result = await db.execute(stmt)
            db_info = result.scalar_one_or_none()
            
            if not db_info:
                return None
            
            # Check if cache is stale (older than 24 hours)
            if db_info.last_updated:
                age = datetime.now(timezone.utc) - db_info.last_updated
                if age.total_seconds() > 86400:  # 24 hours
                    logger.info(f"Cached data for {symbol} is stale ({age.total_seconds()/3600:.1f} hours old)")
                    return None
            
            return SymbolMetadata(
                symbol=db_info.symbol,
                broker_symbol=db_info.broker_symbol,
                pip_size=db_info.pip_size,
                pip_value=db_info.pip_value,
                contract_size=db_info.contract_size,
                digits=db_info.digits,
                min_volume=db_info.min_volume,
                max_volume=db_info.max_volume,
                volume_step=db_info.volume_step,
                tick_size=db_info.tick_size,
                tick_value=db_info.tick_value,
                typical_spread_pips=db_info.typical_spread_pips,
                category=db_info.category or "forex",
                quote_currency=self._extract_quote_currency(db_info.symbol, db_info.category),
                is_tradeable=db_info.is_tradeable,
                commission_per_lot=db_info.commission_per_lot or 0.0,
                description=db_info.description,
                last_updated=db_info.last_updated,
                account_id=account_id,
            )
    
    async def _fetch_from_broker(
        self,
        account_id: int,
        symbol: str,
    ) -> Optional[SymbolMetadata]:
        """Fetch symbol metadata from connected broker."""
        async with AsyncSessionLocal() as db:
            # Get account
            account = await db.get(Account, account_id)
            if not account:
                logger.error(f"Account {account_id} not found")
                return None
            
            # Get appropriate executor
            executor = None
            if account.type == AccountType.CTRADER:
                executor = ctrader_manager.get_executor(account_id)
            elif account.type in (AccountType.MT4, AccountType.MT5):
                executor = metaapi_manager.get_executor(account_id)
            
            if not executor or not getattr(executor, 'connected', False):
                logger.warning(f"No connected executor for account {account_id}")
                return None
            
            try:
                # Fetch symbol info from broker
                broker_info = await executor.get_symbol_info(symbol)
                if not broker_info:
                    logger.warning(f"Symbol {symbol} not found on broker")
                    return None
                
                # Extract and normalize broker data
                return self._parse_broker_info(symbol, broker_info, account_id)
                
            except Exception as e:
                logger.error(f"Error fetching {symbol} from broker: {e}")
                return None
    
    def _parse_broker_info(
        self,
        symbol: str,
        broker_info: Dict[str, Any],
        account_id: int,
    ) -> SymbolMetadata:
        """Parse broker-specific symbol info into standardized format."""
        
        # Determine category
        category = self._detect_category(symbol)
        
        # Extract quote currency
        quote_currency = self._extract_quote_currency(symbol, category)
        
        # Parse broker-specific fields
        # cTrader format
        pip_size = broker_info.get("pip_size") or broker_info.get("pipSize", 0.0001)
        contract_size = broker_info.get("contract_size_units") or broker_info.get("lot_size") or broker_info.get("contractSize", 100000.0)
        digits = broker_info.get("digits", 5)
        
        # Volume constraints
        min_volume = broker_info.get("min_lots") or broker_info.get("min_volume", 0.01)
        max_volume = broker_info.get("max_lots") or broker_info.get("max_volume", 100.0)
        volume_step = broker_info.get("step_lots") or broker_info.get("volume_step") or broker_info.get("lot_step", 0.01)
        
        return SymbolMetadata(
            symbol=symbol.upper(),
            broker_symbol=broker_info.get("symbol") or broker_info.get("broker_symbol"),
            pip_size=float(pip_size),
            pip_value=broker_info.get("pip_value"),
            contract_size=float(contract_size),
            digits=int(digits),
            min_volume=float(min_volume),
            max_volume=float(max_volume),
            volume_step=float(volume_step),
            tick_size=broker_info.get("tick_size"),
            tick_value=broker_info.get("tick_value"),
            typical_spread_pips=broker_info.get("typical_spread_pips"),
            category=category,
            quote_currency=quote_currency,
            is_tradeable=broker_info.get("is_tradeable", True),
            commission_per_lot=broker_info.get("commission_per_lot", 0.0),
            description=broker_info.get("description"),
            last_updated=datetime.now(timezone.utc),
            account_id=account_id,
        )
    
    async def _save_to_database(
        self,
        account_id: int,
        metadata: SymbolMetadata,
    ) -> bool:
        """Save symbol metadata to database cache."""
        try:
            async with AsyncSessionLocal() as db:
                # Check if record exists
                stmt = select(SymbolInfo).where(
                    and_(
                        SymbolInfo.account_id == account_id,
                        SymbolInfo.symbol == metadata.symbol,
                    )
                )
                result = await db.execute(stmt)
                existing = result.scalar_one_or_none()
                
                if existing:
                    # Update existing record
                    existing.broker_symbol = metadata.broker_symbol
                    existing.pip_size = metadata.pip_size
                    existing.pip_value = metadata.pip_value
                    existing.contract_size = metadata.contract_size
                    existing.digits = metadata.digits
                    existing.min_volume = metadata.min_volume
                    existing.max_volume = metadata.max_volume
                    existing.volume_step = metadata.volume_step
                    existing.tick_size = metadata.tick_size
                    existing.tick_value = metadata.tick_value
                    existing.typical_spread_pips = metadata.typical_spread_pips
                    existing.category = metadata.category
                    existing.is_tradeable = metadata.is_tradeable
                    existing.commission_per_lot = metadata.commission_per_lot
                    existing.description = metadata.description
                    existing.last_updated = datetime.now(timezone.utc)
                else:
                    # Create new record
                    new_record = SymbolInfo(
                        account_id=account_id,
                        symbol=metadata.symbol,
                        broker_symbol=metadata.broker_symbol,
                        pip_size=metadata.pip_size,
                        pip_value=metadata.pip_value,
                        contract_size=metadata.contract_size,
                        digits=metadata.digits,
                        min_volume=metadata.min_volume,
                        max_volume=metadata.max_volume,
                        volume_step=metadata.volume_step,
                        tick_size=metadata.tick_size,
                        tick_value=metadata.tick_value,
                        typical_spread_pips=metadata.typical_spread_pips,
                        category=metadata.category,
                        is_tradeable=metadata.is_tradeable,
                        commission_per_lot=metadata.commission_per_lot,
                        description=metadata.description,
                    )
                    db.add(new_record)
                
                await db.commit()
                logger.info(f"Saved {metadata.symbol} metadata to database")
                return True
                
        except Exception as e:
            logger.error(f"Failed to save {metadata.symbol} to database: {e}")
            return False
    
    def _create_fallback_metadata(
        self,
        symbol: str,
        account_id: int,
    ) -> SymbolMetadata:
        """
        Create minimal fallback metadata when broker is unavailable.
        
        This should ONLY be used when broker connection is not possible.
        These values are rough estimates and should be replaced with
        actual broker data as soon as possible.
        """
        symbol = symbol.upper()
        category = self._detect_category(symbol)
        quote_currency = self._extract_quote_currency(symbol, category)
        
        warnings = [
            "Using fallback values - broker data unavailable",
            "Sync with broker for accurate symbol specifications",
        ]
        
        # Minimal fallback values based on category
        if category == "metals":
            if "XAU" in symbol or "GOLD" in symbol:
                return SymbolMetadata(
                    symbol=symbol,
                    pip_size=0.01,
                    contract_size=100.0,
                    digits=2,
                    min_volume=0.01,
                    max_volume=100.0,
                    volume_step=0.01,
                    category=category,
                    quote_currency="USD",
                    account_id=account_id,
                    source="fallback",
                    warnings=warnings,
                )
            elif "XAG" in symbol or "SILVER" in symbol:
                return SymbolMetadata(
                    symbol=symbol,
                    pip_size=0.001,
                    contract_size=5000.0,
                    digits=3,
                    min_volume=0.01,
                    max_volume=100.0,
                    volume_step=0.01,
                    category=category,
                    quote_currency="USD",
                    account_id=account_id,
                    source="fallback",
                    warnings=warnings,
                )
        
        elif category == "indices":
            return SymbolMetadata(
                symbol=symbol,
                pip_size=1.0,
                contract_size=10.0,
                digits=1,
                min_volume=0.01,
                max_volume=100.0,
                volume_step=0.01,
                category=category,
                quote_currency=quote_currency,
                account_id=account_id,
                source="fallback",
                warnings=warnings,
            )
        
        elif category == "commodities":
            return SymbolMetadata(
                symbol=symbol,
                pip_size=0.01,
                contract_size=100.0,
                digits=2,
                min_volume=0.01,
                max_volume=100.0,
                volume_step=0.01,
                category=category,
                quote_currency="USD",
                account_id=account_id,
                source="fallback",
                warnings=warnings,
            )
        
        elif category == "crypto":
            return SymbolMetadata(
                symbol=symbol,
                pip_size=0.01,
                contract_size=1.0,
                digits=2,
                min_volume=0.01,
                max_volume=100.0,
                volume_step=0.01,
                category=category,
                quote_currency="USD",
                account_id=account_id,
                source="fallback",
                warnings=warnings,
            )
        
        # JPY pairs
        if "JPY" in symbol:
            return SymbolMetadata(
                symbol=symbol,
                pip_size=0.01,
                contract_size=100000.0,
                digits=3,
                min_volume=0.01,
                max_volume=100.0,
                volume_step=0.01,
                category="forex",
                quote_currency="JPY",
                account_id=account_id,
                source="fallback",
                warnings=warnings,
            )
        
        # Default forex
        return SymbolMetadata(
            symbol=symbol,
            pip_size=0.0001,
            contract_size=100000.0,
            digits=5,
            min_volume=0.01,
            max_volume=100.0,
            volume_step=0.01,
            category="forex",
            quote_currency=quote_currency,
            account_id=account_id,
            source="fallback",
            warnings=warnings,
        )
    
    def _detect_category(self, symbol: str) -> str:
        """Detect symbol category from symbol name."""
        symbol_upper = symbol.upper()
        
        for category, patterns in self.CATEGORY_PATTERNS.items():
            if any(pattern in symbol_upper for pattern in patterns):
                return category
        
        return "forex"
    
    def _extract_quote_currency(self, symbol: str, category: str = None) -> str:
        """
        Extract quote currency from symbol name.
        
        This is used for fallback scenarios. When broker data is available,
        the quote currency should be determined from the broker.
        """
        symbol = symbol.upper()
        
        # Metals
        if symbol.startswith("XAU") or "GOLD" in symbol:
            return "USD"
        if symbol.startswith("XAG") or "SILVER" in symbol:
            return "USD"
        if symbol.startswith("XPT"):
            return "USD"
        if symbol.startswith("XPD"):
            return "USD"
        
        # US Indices
        if any(idx in symbol for idx in ["US30", "US100", "US500", "SPX", "NAS", "DOW", "USTEC"]):
            return "USD"
        
        # UK Indices
        if any(idx in symbol for idx in ["UK100", "FTSE"]):
            return "GBP"
        
        # German Indices
        if any(idx in symbol for idx in ["DAX", "DE40", "GER40", "DE30"]):
            return "EUR"
        
        # Japan Indices
        if any(idx in symbol for idx in ["NIKKEI", "JP225", "JPN225"]):
            return "JPY"
        
        # Commodities
        if any(c in symbol for c in ["OIL", "WTI", "BRENT", "USOIL"]):
            return "USD"
        if "UKOIL" in symbol:
            return "USD"
        if "NATGAS" in symbol or "NGAS" in symbol:
            return "USD"
        
        # Crypto
        if "BTC" in symbol or "ETH" in symbol:
            return "USD"
        
        # Standard forex pairs (last 3 characters)
        if len(symbol) == 6 and symbol.isalpha():
            return symbol[-3:]
        
        # JPY pairs (any length)
        if "JPY" in symbol:
            return "JPY"
        
        # Default
        return "USD"
    
    async def clear_cache(self, account_id: Optional[int] = None):
        """Clear in-memory cache."""
        if account_id:
            # Clear only for specific account
            keys_to_remove = [k for k in self._cache if k.startswith(f"{account_id}:")]
            for key in keys_to_remove:
                del self._cache[key]
        else:
            # Clear all
            self._cache.clear()
    
    async def clear_database_cache(
        self,
        account_id: int,
        symbol: Optional[str] = None,
    ):
        """Clear database cache for an account."""
        async with AsyncSessionLocal() as db:
            if symbol:
                stmt = delete(SymbolInfo).where(
                    and_(
                        SymbolInfo.account_id == account_id,
                        SymbolInfo.symbol == symbol.upper(),
                    )
                )
            else:
                stmt = delete(SymbolInfo).where(SymbolInfo.account_id == account_id)
            
            await db.execute(stmt)
            await db.commit()
            logger.info(f"Cleared database cache for account {account_id}")


# Singleton instance
_symbol_metadata_service: Optional[SymbolMetadataService] = None


def get_symbol_metadata_service() -> SymbolMetadataService:
    """Get the singleton SymbolMetadataService instance."""
    global _symbol_metadata_service
    if _symbol_metadata_service is None:
        _symbol_metadata_service = SymbolMetadataService()
    return _symbol_metadata_service
