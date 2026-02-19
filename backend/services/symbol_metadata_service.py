"""
Centralized Symbol Metadata Service

Eliminates redundancy by providing a single source of truth for all symbol specifications.
- Fetches symbol data from broker (via cTrader/MetaAPI clients)
- Caches in PostgreSQL SymbolInfo table
- Provides typed access to all symbol properties
- Handles currency conversion and quote currency extraction

This service replaces scattered hardcoded values and heuristics across:
  - pip_calculator.py
  - minimum_order_calculator.py
  - symbol_normalizer.py
"""

import logging
from typing import Optional, Dict, List
from dataclasses import dataclass
from datetime import datetime, timezone
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.session import AsyncSessionLocal
from backend.models.db import SymbolInfo, Account, BrokerAccountInfo

logger = logging.getLogger(__name__)


@dataclass
class SymbolMetadata:
    """Immutable symbol metadata - single source of truth."""
    
    # Identity
    symbol: str  # Canonical symbol (e.g., "EURUSD", "XAUUSD")
    broker_symbol: Optional[str]  # Broker-specific name (e.g., "XAUUSD.m")
    
    # Core Specifications
    description: str  # Human-readable (e.g., "Euro vs US Dollar")
    category: str  # 'forex', 'metals', 'indices', 'commodities', 'energy'
    quote_currency: str  # Currency this symbol is quoted in (USD, EUR, JPY, etc.)
    
    # Pip & Price
    digits: int  # Decimal places (5 for forex, 2 for gold)
    pip_size: float  # 0.0001 for forex, 0.01 for gold, etc.
    tick_size: Optional[float]  # Minimum price change
    
    # Volume Constraints (from broker)
    min_volume: float  # Minimum lot size (0.01 for most)
    max_volume: float  # Maximum lot size (100 for most)
    volume_step: float  # Increment (0.01 for most)
    
    # Contract Size
    contract_size: float  # Units per lot (100,000 for forex, 100 for gold, etc.)
    
    # Costs
    spread_pips: Optional[float]  # Typical spread (e.g., 1.1 for EURUSD)
    commission_per_lot: Optional[float]  # Commission (e.g., $3 for Razor, $0 for Standard)
    
    # Trading Hours
    is_tradeable: bool
    trading_sessions: Optional[List[Dict]]  # [{start: "00:00", end: "23:59"}, ...]
    
    # Metadata
    last_updated: datetime
    
    def to_dict(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "symbol": self.symbol,
            "broker_symbol": self.broker_symbol,
            "description": self.description,
            "category": self.category,
            "quote_currency": self.quote_currency,
            "digits": self.digits,
            "pip_size": self.pip_size,
            "tick_size": self.tick_size,
            "min_volume": self.min_volume,
            "max_volume": self.max_volume,
            "volume_step": self.volume_step,
            "contract_size": self.contract_size,
            "spread_pips": self.spread_pips,
            "commission_per_lot": self.commission_per_lot,
            "is_tradeable": self.is_tradeable,
            "trading_sessions": self.trading_sessions,
            "last_updated": self.last_updated.isoformat(),
        }


class SymbolMetadataService:
    """
    Centralized service for managing symbol specifications.
    
    Replaces:
      - _auto_detect_pip_size() - Now fetches from SymbolInfo
      - _auto_detect_contract_size() - Now fetches from SymbolInfo
      - _extract_quote_currency() - Now fetches from SymbolInfo
      - Hardcoded fallback rates - Now cached in database
    
    Usage:
      service = SymbolMetadataService()
      metadata = await service.get_metadata("XAUUSD", account_id=123)
      print(metadata.pip_size, metadata.contract_size, metadata.quote_currency)
    """
    
    def __init__(self):
        """Initialize service with Pepperstone defaults."""
        self.pepperstone_defaults = self._get_pepperstone_defaults()
    
    async def get_metadata(
        self,
        symbol: str,
        account_id: int,
        force_refresh: bool = False
    ) -> SymbolMetadata:
        """
        Get symbol metadata, preferring database cache over broker fetch.
        
        Args:
            symbol: Trading symbol (e.g., "EURUSD", "XAUUSD")
            account_id: Account ID for account-specific settings
            force_refresh: If True, fetch from broker even if cached
        
        Returns:
            SymbolMetadata object
        
        Raises:
            ValueError: If symbol not found in cache and broker fetch fails
        """
        symbol_upper = symbol.upper()
        
        # 1. Try database cache first
        async with AsyncSessionLocal() as db:
            cached = await self._fetch_from_cache(db, symbol_upper, account_id)
            if cached and not force_refresh:
                logger.debug(f"Using cached metadata for {symbol_upper}")
                return cached
        
        # 2. If not cached, use Pepperstone defaults
        # Note: In production, you'd fetch from broker here instead
        # For now, we use intelligent defaults based on symbol
        logger.warning(
            f"No cached metadata for {symbol_upper}, using Pepperstone defaults. "
            f"Run broker_symbol_sync to fetch fresh data."
        )
        return self._get_default_metadata(symbol_upper)
    
    async def _fetch_from_cache(
        self,
        db: AsyncSession,
        symbol: str,
        account_id: int
    ) -> Optional[SymbolMetadata]:
        """Fetch symbol metadata from database cache."""
        stmt = select(SymbolInfo).where(
            and_(
                SymbolInfo.account_id == account_id,
                SymbolInfo.symbol == symbol
            )
        )
        result = await db.execute(stmt)
        symbol_info = result.scalar_one_or_none()
        
        if not symbol_info:
            return None
        
        return SymbolMetadata(
            symbol=symbol_info.symbol,
            broker_symbol=symbol_info.broker_symbol,
            description=symbol_info.description or "",
            category=symbol_info.category or "unknown",
            quote_currency=symbol_info.quote_currency or self._extract_quote_currency_from_symbol(symbol),
            digits=symbol_info.digits,
            pip_size=symbol_info.pip_size,
            tick_size=symbol_info.tick_size,
            min_volume=symbol_info.min_volume,
            max_volume=symbol_info.max_volume,
            volume_step=symbol_info.volume_step,
            contract_size=symbol_info.contract_size,
            spread_pips=symbol_info.typical_spread_pips,
            commission_per_lot=symbol_info.commission_per_lot,
            is_tradeable=symbol_info.is_tradeable,
            trading_sessions=symbol_info.trading_sessions,
            last_updated=symbol_info.last_updated,
        )
    
    def _get_default_metadata(self, symbol: str) -> SymbolMetadata:
        """
        Get Pepperstone default metadata for a symbol.
        
        Uses intelligent heuristics based on symbol name, but these
        should be overridden with broker-fetched values ASAP.
        """
        symbol = symbol.upper()
        
        # Check if we have predefined defaults
        if symbol in self.pepperstone_defaults:
            default = self.pepperstone_defaults[symbol].copy()
            return SymbolMetadata(
                symbol=default["symbol"],
                broker_symbol=default.get("broker_symbol"),
                description=default.get("description", ""),
                category=default.get("category", "forex"),
                quote_currency=default["quote_currency"],
                digits=default["digits"],
                pip_size=default["pip_size"],
                tick_size=default.get("tick_size"),
                min_volume=default["min_volume"],
                max_volume=default["max_volume"],
                volume_step=default["volume_step"],
                contract_size=default["contract_size"],
                spread_pips=default.get("spread_pips"),
                commission_per_lot=default.get("commission_per_lot", 0.0),
                is_tradeable=True,
                trading_sessions=None,
                last_updated=datetime.now(timezone.utc),
            )
        
        # Fallback: Intelligent heuristics (but log warning!)
        logger.warning(f"Using fallback heuristics for {symbol} - no Pepperstone default found")
        
        return SymbolMetadata(
            symbol=symbol,
            broker_symbol=None,
            description="",
            category=self._detect_category(symbol),
            quote_currency=self._extract_quote_currency_from_symbol(symbol),
            digits=self._auto_detect_digits(symbol),
            pip_size=self._auto_detect_pip_size(symbol),
            tick_size=None,
            min_volume=0.01,
            max_volume=100.0,
            volume_step=0.01,
            contract_size=self._auto_detect_contract_size(symbol),
            spread_pips=None,
            commission_per_lot=0.0,
            is_tradeable=True,
            trading_sessions=None,
            last_updated=datetime.now(timezone.utc),
        )
    
    # ── Intelligent Heuristics (Fallback Only) ──────────────────────
    
    def _auto_detect_pip_size(self, symbol: str) -> float:
        """Fallback: auto-detect pip size if not in cache."""
        symbol = symbol.upper()
        
        # JPY pairs use 2 decimals (0.01)
        if "JPY" in symbol:
            return 0.01
        
        # Precious metals
        if "XAU" in symbol or "GOLD" in symbol:
            return 0.01
        if "XAG" in symbol or "SILVER" in symbol:
            return 0.001
        
        # Indices
        if any(idx in symbol for idx in ["US30", "NAS100", "SPX500", "DOW30"]):
            return 1.0
        
        # Default forex (5 decimals)
        return 0.0001
    
    def _auto_detect_contract_size(self, symbol: str) -> float:
        """Fallback: auto-detect contract size if not in cache."""
        symbol = symbol.upper()
        
        if "XAU" in symbol or "GOLD" in symbol:
            return 100.0  # 100 oz per lot
        if "XAG" in symbol or "SILVER" in symbol:
            return 5000.0  # 5000 oz per lot
        if any(oil in symbol for oil in ["WTI", "BRENT", "OIL"]):
            return 100.0  # 100 barrels per lot
        if any(idx in symbol for idx in ["US30", "NAS100", "SPX500", "DOW30"]):
            return 10.0
        
        # Default forex standard lot
        return 100000.0
    
    def _auto_detect_digits(self, symbol: str) -> int:
        """Fallback: auto-detect decimal places if not in cache."""
        symbol = symbol.upper()
        
        # JPY pairs use 2 decimals
        if "JPY" in symbol:
            return 2
        
        # Gold uses 2 decimals
        if "XAU" in symbol or "GOLD" in symbol:
            return 2
        
        # Default forex uses 5 decimals
        return 5
    
    def _detect_category(self, symbol: str) -> str:
        """Detect symbol category from name."""
        symbol = symbol.upper()
        
        if "XAU" in symbol or "XAG" in symbol:
            return "metals"
        if any(oil in symbol for oil in ["WTI", "BRENT", "OIL"]):
            return "energy"
        if any(idx in symbol for idx in ["US30", "NAS100", "SPX", "DAX", "FTSE"]):
            return "indices"
        
        return "forex"
    
    def _extract_quote_currency_from_symbol(self, symbol: str) -> str:
        """
        Extract quote currency from symbol name.
        
        This is a fallback - should be fetched from broker and cached!
        """
        symbol = symbol.upper()
        
        # Precious metals
        if symbol.startswith("XAU"):
            return "USD"
        if symbol.startswith("XAG"):
            return "USD"
        
        # Indices
        if symbol in ["US30", "US100", "US500", "SPX500", "NAS100", "DOW30"]:
            return "USD"
        if symbol in ["UK100", "FTSE"]:
            return "GBP"
        if symbol in ["GER30", "DAX30", "EU50"]:
            return "EUR"
        if symbol in ["JPN225", "NIKKEI"]:
            return "JPY"
        
        # Standard forex pairs (last 3 chars)
        if len(symbol) >= 3:
            return symbol[-3:]
        
        logger.warning(f"Could not extract quote currency from {symbol}, defaulting to USD")
        return "USD"
    
    @staticmethod
    def _get_pepperstone_defaults() -> Dict[str, dict]:
        """
        Pepperstone Standard account defaults.
        
        These should be fetched from the broker API and cached in database.
        This is a hardcoded fallback for development/demo purposes only.
        """
        return {
            # Major Forex Pairs
            "EURUSD": {
                "symbol": "EURUSD",
                "description": "Euro vs US Dollar",
                "category": "forex",
                "quote_currency": "USD",
                "digits": 5,
                "pip_size": 0.0001,
                "tick_size": 0.00001,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 100000.0,
                "spread_pips": 1.1,
                "commission_per_lot": 0.0,
            },
            "GBPUSD": {
                "symbol": "GBPUSD",
                "description": "British Pound vs US Dollar",
                "category": "forex",
                "quote_currency": "USD",
                "digits": 5,
                "pip_size": 0.0001,
                "tick_size": 0.00001,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 100000.0,
                "spread_pips": 1.9,
                "commission_per_lot": 0.0,
            },
            "USDJPY": {
                "symbol": "USDJPY",
                "description": "US Dollar vs Japanese Yen",
                "category": "forex",
                "quote_currency": "JPY",
                "digits": 3,
                "pip_size": 0.01,
                "tick_size": 0.001,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 100000.0,
                "spread_pips": 1.3,
                "commission_per_lot": 0.0,
            },
            
            # Precious Metals
            "XAUUSD": {
                "symbol": "XAUUSD",
                "description": "Gold vs US Dollar",
                "category": "metals",
                "quote_currency": "USD",
                "digits": 2,
                "pip_size": 0.01,
                "tick_size": 0.01,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 100.0,  # 100 oz per lot
                "spread_pips": 0.4,
                "commission_per_lot": 0.0,
            },
            "XAGUSD": {
                "symbol": "XAGUSD",
                "description": "Silver vs US Dollar",
                "category": "metals",
                "quote_currency": "USD",
                "digits": 3,
                "pip_size": 0.001,
                "tick_size": 0.001,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 5000.0,  # 5000 oz per lot
                "spread_pips": 0.03,
                "commission_per_lot": 0.0,
            },
            
            # Indices
            "US30": {
                "symbol": "US30",
                "description": "US 30 Index",
                "category": "indices",
                "quote_currency": "USD",
                "digits": 1,
                "pip_size": 1.0,
                "tick_size": 1.0,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 10.0,
                "spread_pips": 1.0,
                "commission_per_lot": 0.0,
            },
            "NAS100": {
                "symbol": "NAS100",
                "description": "NASDAQ 100 Index",
                "category": "indices",
                "quote_currency": "USD",
                "digits": 1,
                "pip_size": 1.0,
                "tick_size": 1.0,
                "min_volume": 0.01,
                "max_volume": 100.0,
                "volume_step": 0.01,
                "contract_size": 10.0,
                "spread_pips": 1.0,
                "commission_per_lot": 0.0,
            },
        }
    
    async def cache_symbol_metadata(
        self,
        account_id: int,
        metadata: SymbolMetadata
    ) -> None:
        """
        Cache symbol metadata in database.
        
        Called by BrokerSymbolSync after fetching from broker.
        """
        async with AsyncSessionLocal() as db:
            # Check if symbol already exists
            stmt = select(SymbolInfo).where(
                and_(
                    SymbolInfo.account_id == account_id,
                    SymbolInfo.symbol == metadata.symbol
                )
            )
            result = await db.execute(stmt)
            existing = result.scalar_one_or_none()
            
            if existing:
                # Update existing record
                existing.description = metadata.description
                existing.category = metadata.category
                existing.quote_currency = metadata.quote_currency
                existing.digits = metadata.digits
                existing.pip_size = metadata.pip_size
                existing.tick_size = metadata.tick_size
                existing.min_volume = metadata.min_volume
                existing.max_volume = metadata.max_volume
                existing.volume_step = metadata.volume_step
                existing.contract_size = metadata.contract_size
                existing.typical_spread_pips = metadata.spread_pips
                existing.commission_per_lot = metadata.commission_per_lot
                existing.is_tradeable = metadata.is_tradeable
                existing.trading_sessions = metadata.trading_sessions
                existing.last_updated = datetime.now(timezone.utc)
                logger.info(f"Updated cached metadata for {metadata.symbol}")
            else:
                # Create new record
                symbol_info = SymbolInfo(
                    account_id=account_id,
                    symbol=metadata.symbol,
                    broker_symbol=metadata.broker_symbol,
                    description=metadata.description,
                    category=metadata.category,
                    quote_currency=metadata.quote_currency,
                    digits=metadata.digits,
                    pip_size=metadata.pip_size,
                    tick_size=metadata.tick_size,
                    min_volume=metadata.min_volume,
                    max_volume=metadata.max_volume,
                    volume_step=metadata.volume_step,
                    contract_size=metadata.contract_size,
                    typical_spread_pips=metadata.spread_pips,
                    commission_per_lot=metadata.commission_per_lot,
                    is_tradeable=metadata.is_tradeable,
                    trading_sessions=metadata.trading_sessions,
                )
                db.add(symbol_info)
                logger.info(f"Cached new metadata for {metadata.symbol}")
            
            await db.commit()
