"""
Broker Data Synchronization Service

Syncs account information and symbol specifications from brokers to database.
This ensures we have accurate data for calculating minimum order volumes,
pip values, and leverage for risk management.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.db import Account, BrokerAccountInfo, SymbolInfo

if TYPE_CHECKING:
    from backend.services.ctrader_executor import CTraderExecutor

logger = logging.getLogger(__name__)


# Pepperstone Standard Account Defaults (from Perplexity research)
PEPPERSTONE_DEFAULTS = {
    "standard": {
        "min_lot_size": 0.01,  # 0.01 lots = 1,000 units minimum
        "max_lot_size": 100.0,  # 100 lots per trade max
        "lot_step": 0.01,       # 0.01 lot increments
        "commission_per_lot": 0.0,  # Standard account: commission-free
        "account_type": "Standard",
        "leverage": 100,  # Typical retail leverage (30-500 range)
    },
    "razor": {
        "min_lot_size": 0.01,
        "max_lot_size": 100.0,
        "lot_step": 0.01,
        "commission_per_lot": 3.0,  # $3.00 per side per lot
        "account_type": "Razor",
        "leverage": 100,
    }
}

# Default symbol specifications (Pepperstone Standard)
DEFAULT_SYMBOL_SPECS = {
    "EURUSD": {
        "description": "Euro vs US Dollar",
        "digits": 5,
        "pip_size": 0.0001,
        "contract_size": 100000.0,
        "min_volume": 0.01,
        "max_volume": 100.0,
        "volume_step": 0.01,
        "typical_spread_pips": 1.1,  # Average spread from Perplexity
        "category": "forex",
    },
    "GBPUSD": {
        "description": "British Pound vs US Dollar",
        "digits": 5,
        "pip_size": 0.0001,
        "contract_size": 100000.0,
        "min_volume": 0.01,
        "max_volume": 100.0,
        "volume_step": 0.01,
        "typical_spread_pips": 1.5,
        "category": "forex",
    },
    "XAUUSD": {
        "description": "Gold vs US Dollar",
        "digits": 2,
        "pip_size": 0.01,
        "contract_size": 100.0,  # 100 oz per lot
        "min_volume": 0.01,
        "max_volume": 100.0,
        "volume_step": 0.01,
        "typical_spread_pips": 2.0,
        "category": "metals",
    },
    "USDJPY": {
        "description": "US Dollar vs Japanese Yen",
        "digits": 3,
        "pip_size": 0.01,
        "contract_size": 100000.0,
        "min_volume": 0.01,
        "max_volume": 100.0,
        "volume_step": 0.01,
        "typical_spread_pips": 1.2,
        "category": "forex",
    },
}


class BrokerSyncService:
    """Service to sync broker data to database for persistent access."""
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def sync_account_info(
        self,
        account_id: int,
        balance: float | None = None,
        equity: float | None = None,
        margin: float | None = None,
        free_margin: float | None = None,
        margin_level: float | None = None,
        leverage: int | None = None,
        currency: str | None = None,
        account_type: str = "Standard",
    ) -> BrokerAccountInfo:
        """
        Sync account information from broker to database.
        
        Args:
            account_id: Database account ID
            balance: Account balance
            equity: Account equity
            margin: Used margin
            free_margin: Available margin
            margin_level: Margin level percentage
            leverage: Account leverage (e.g., 100 for 1:100)
            currency: Account currency (USD, EUR, GBP, CHF)
            account_type: Account type (Standard, Razor, etc.)
        
        Returns:
            BrokerAccountInfo record
        """
        # Check if account info exists
        stmt = select(BrokerAccountInfo).where(BrokerAccountInfo.account_id == account_id)
        result = await self.db.execute(stmt)
        account_info = result.scalar_one_or_none()
        
        # Get defaults for account type
        defaults = PEPPERSTONE_DEFAULTS.get(account_type.lower(), PEPPERSTONE_DEFAULTS["standard"])
        
        if account_info:
            # Update existing record
            if balance is not None:
                account_info.balance = balance
            if equity is not None:
                account_info.equity = equity
            if margin is not None:
                account_info.margin = margin
            if free_margin is not None:
                account_info.free_margin = free_margin
            if margin_level is not None:
                account_info.margin_level = margin_level
            if leverage is not None:
                account_info.leverage = leverage
            if currency is not None:
                account_info.currency = currency
            
            account_info.account_type = account_type
            account_info.last_synced_at = datetime.now(timezone.utc)
            
            logger.info(f"Updated account info for account {account_id}: Balance={balance}, Equity={equity}, Leverage={leverage}")
        else:
            # Create new record with defaults
            account_info = BrokerAccountInfo(
                account_id=account_id,
                balance=balance,
                equity=equity,
                margin=margin,
                free_margin=free_margin,
                margin_level=margin_level,
                leverage=leverage or defaults["leverage"],
                currency=currency or "USD",
                account_type=account_type,
                max_lot_size=defaults["max_lot_size"],
                min_lot_size=defaults["min_lot_size"],
                lot_step=defaults["lot_step"],
                commission_per_lot=defaults["commission_per_lot"],
                last_synced_at=datetime.now(timezone.utc),
            )
            self.db.add(account_info)
            
            logger.info(f"Created account info for account {account_id} with defaults: {account_type}")
        
        await self.db.commit()
        await self.db.refresh(account_info)
        
        return account_info
    
    async def sync_symbol_info(
        self,
        account_id: int,
        symbol: str,
        description: str | None = None,
        digits: int | None = None,
        pip_size: float | None = None,
        pip_value: float | None = None,
        min_volume: float | None = None,
        max_volume: float | None = None,
        volume_step: float | None = None,
        contract_size: float | None = None,
        tick_size: float | None = None,
        tick_value: float | None = None,
        typical_spread_pips: float | None = None,
        commission_per_lot: float | None = None,
        category: str | None = None,
        trading_sessions: list | None = None,
        is_tradeable: bool = True,
    ) -> SymbolInfo:
        """
        Sync symbol specifications from broker to database.
        
        Uses Pepperstone defaults as fallback for missing data.
        """
        # Check if symbol info exists
        stmt = select(SymbolInfo).where(
            SymbolInfo.account_id == account_id,
            SymbolInfo.symbol == symbol
        )
        result = await self.db.execute(stmt)
        symbol_info = result.scalar_one_or_none()
        
        # Get defaults for this symbol
        defaults = DEFAULT_SYMBOL_SPECS.get(symbol, DEFAULT_SYMBOL_SPECS.get("EURUSD", {}))
        
        if symbol_info:
            # Update existing record
            if description is not None:
                symbol_info.description = description
            if digits is not None:
                symbol_info.digits = digits
            if pip_size is not None:
                symbol_info.pip_size = pip_size
            if pip_value is not None:
                symbol_info.pip_value = pip_value
            if min_volume is not None:
                symbol_info.min_volume = min_volume
            if max_volume is not None:
                symbol_info.max_volume = max_volume
            if volume_step is not None:
                symbol_info.volume_step = volume_step
            if contract_size is not None:
                symbol_info.contract_size = contract_size
            if tick_size is not None:
                symbol_info.tick_size = tick_size
            if tick_value is not None:
                symbol_info.tick_value = tick_value
            if typical_spread_pips is not None:
                symbol_info.typical_spread_pips = typical_spread_pips
            if commission_per_lot is not None:
                symbol_info.commission_per_lot = commission_per_lot
            if category is not None:
                symbol_info.category = category
            if trading_sessions is not None:
                symbol_info.trading_sessions = trading_sessions
            
            symbol_info.is_tradeable = is_tradeable
            symbol_info.last_updated = datetime.now(timezone.utc)
            
            logger.debug(f"Updated symbol info for {symbol} on account {account_id}")
        else:
            # Create new record with defaults
            from backend.services.pip_calculator import PipValueCalculator
            tpc = PipValueCalculator()
            heuristic_contract = tpc._auto_detect_contract_size(symbol)
            # Use heuristic to avoid 100k defaults for non-forex
            final_contract = contract_size or defaults.get("contract_size", 100000.0)
            if final_contract == 100000.0 and heuristic_contract != final_contract:
                 final_contract = heuristic_contract
                 
            symbol_info = SymbolInfo(
                account_id=account_id,
                symbol=symbol,
                description=description or defaults.get("description", symbol),
                digits=digits or defaults.get("digits", 5),
                pip_size=pip_size or defaults.get("pip_size", tpc._auto_detect_pip_size(symbol)),
                pip_value=pip_value,
                min_volume=min_volume or defaults.get("min_volume", 0.01),
                max_volume=max_volume or defaults.get("max_volume", 100.0),
                volume_step=volume_step or defaults.get("volume_step", 0.01),
                contract_size=final_contract,
                tick_size=tick_size,
                tick_value=tick_value,
                typical_spread_pips=typical_spread_pips or defaults.get("typical_spread_pips", 1.0),
                commission_per_lot=commission_per_lot or 0.0,
                category=category or defaults.get("category", "forex"),
                trading_sessions=trading_sessions,
                is_tradeable=is_tradeable,
            )
            self.db.add(symbol_info)
            
            logger.info(f"Created symbol info for {symbol} on account {account_id} with defaults")
        
        await self.db.commit()
        await self.db.refresh(symbol_info)
        
        return symbol_info
    
    async def sync_from_ctrader(
        self,
        account_id: int,
        executor: CTraderExecutor,
    ) -> tuple[BrokerAccountInfo, list[SymbolInfo]]:
        """
        Sync account and symbol information from cTrader executor.
        
        Args:
            account_id: Database account ID
            executor: Connected cTrader executor instance
        
        Returns:
            Tuple of (account_info, list of symbol_infos)
        """
        if not executor.connected:
            raise ValueError("cTrader executor not connected")
        
        # Get the underlying client
        client = executor.get_client()
        
        # Sync account info
        account_data = await client.account.get_account_info()
        
        account_info = await self.sync_account_info(
            account_id=account_id,
            balance=account_data.balance,
            equity=account_data.equity,
            margin=account_data.margin,
            free_margin=account_data.free_margin,
            margin_level=account_data.margin_level,
            leverage=account_data.leverage,
            currency=account_data.currency,
            account_type="Standard",  # Default, can be detected from credentials
        )
        
        # Sync commonly traded symbols
        common_symbols = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "AUDUSD", "USDCAD", "NZDUSD"]
        symbol_infos = []
        
        for symbol_name in common_symbols:
            try:
                symbol = await client.symbols.get_symbol(symbol_name)
                
                symbol_info = await self.sync_symbol_info(
                    account_id=account_id,
                    symbol=symbol.symbol_name,
                    description=getattr(symbol, 'description', None),
                    digits=symbol.digits,
                    pip_size=symbol.pip_size,
                    min_volume=symbol.protocol_volume_to_lots(symbol.min_volume),
                    max_volume=symbol.protocol_volume_to_lots(symbol.max_volume),
                    volume_step=symbol.protocol_volume_to_lots(symbol.volume_step) if hasattr(symbol, 'volume_step') else 0.01,
                    contract_size=getattr(symbol, 'contract_size', 100000.0),
                )
                
                symbol_infos.append(symbol_info)
            except Exception as e:
                logger.warning(f"Failed to sync symbol {symbol_name}: {e}")
                continue
        
        logger.info(f"Synced {len(symbol_infos)} symbols for account {account_id}")
        
        return account_info, symbol_infos
    
    async def get_account_info(self, account_id: int) -> BrokerAccountInfo | None:
        """Get cached account info from database."""
        stmt = select(BrokerAccountInfo).where(BrokerAccountInfo.account_id == account_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_symbol_info(self, account_id: int, symbol: str) -> SymbolInfo | None:
        """Get cached symbol info from database."""
        stmt = select(SymbolInfo).where(
            SymbolInfo.account_id == account_id,
            SymbolInfo.symbol == symbol
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def get_all_symbols(self, account_id: int) -> list[SymbolInfo]:
        """Get all cached symbols for an account."""
        stmt = select(SymbolInfo).where(SymbolInfo.account_id == account_id)
        result = await self.db.execute(stmt)
        return list(result.scalars().all())
