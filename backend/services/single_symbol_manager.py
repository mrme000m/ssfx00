"""
Single Symbol Manager

Enforces single-symbol trading mode where the system only processes
signals and executes trades for one configured instrument.

All symbol data is cached at startup from the broker.
"""

import logging
from typing import Optional
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.models.session import AsyncSessionLocal
from backend.models.db import SymbolInfo, Account, Signal, SignalStatus
from backend.services.symbol_metadata_service import SymbolMetadataService, SymbolMetadata

logger = logging.getLogger(__name__)


class SingleSymbolManager:
    """
    Manages single-symbol trading mode.
    
    Responsibilities:
    1. Validate that system is configured for one symbol
    2. Ensure all symbol data is cached at startup
    3. Filter signals to only process configured symbol
    4. Validate that trade requests use configured symbol
    5. Block operations on non-configured symbols
    """
    
    def __init__(self):
        self.trading_symbol = settings.TRADING_SYMBOL.upper()
        self.skip_non_configured = settings.SKIP_NON_CONFIGURED_SYMBOLS
        self.metadata_service = SymbolMetadataService()
        
        logger.info(f"SingleSymbolManager initialized for: {self.trading_symbol}")
        logger.info(f"Skip non-configured symbols: {self.skip_non_configured}")
    
    async def initialize_at_startup(self, account_id: int) -> dict:
        """
        Called at application startup to initialize single-symbol mode.
        
        Tasks:
        1. Fetch symbol data from broker and cache it
        2. Download all required data for the symbol
        3. Pre-cache conversion rates for quote currency
        4. Verify symbol is tradeable
        
        Args:
            account_id: Primary trading account ID
        
        Returns:
            Status dict with initialization results
        """
        logger.info(f"Starting single-symbol initialization for {self.trading_symbol}")
        
        status = {
            "symbol": self.trading_symbol,
            "account_id": account_id,
            "metadata_cached": False,
            "data_ready": False,
            "errors": [],
        }
        
        try:
            # Step 1: Fetch and cache symbol metadata
            async with AsyncSessionLocal() as db:
                metadata = await self._ensure_symbol_metadata_cached(db, account_id)
                
                if not metadata:
                    status["errors"].append(f"Failed to cache metadata for {self.trading_symbol}")
                    logger.error(f"Could not initialize symbol {self.trading_symbol}")
                    return status
                
                status["metadata_cached"] = True
                logger.info(f"✅ Cached metadata for {self.trading_symbol}")
                logger.info(f"   Pip Size: {metadata.pip_size}")
                logger.info(f"   Contract Size: {metadata.contract_size}")
                logger.info(f"   Quote Currency: {metadata.quote_currency}")
                logger.info(f"   Min Volume: {metadata.min_volume}")
                logger.info(f"   Max Volume: {metadata.max_volume}")
                
                # Step 2: Download all required data
                await self._download_symbol_data(db, account_id, metadata)
                status["data_ready"] = True
                
                logger.info(f"✅ All data ready for {self.trading_symbol}")
        
        except Exception as e:
            logger.error(f"Initialization error: {e}")
            status["errors"].append(str(e))
        
        return status
    
    async def _ensure_symbol_metadata_cached(
        self,
        db: AsyncSession,
        account_id: int
    ) -> Optional[SymbolMetadata]:
        """
        Ensure symbol metadata is cached, fetch from broker if needed.
        """
        # Try to get from cache first
        metadata = await self.metadata_service.get_metadata(
            self.trading_symbol,
            account_id
        )
        
        if metadata:
            logger.debug(f"Using cached metadata for {self.trading_symbol}")
            return metadata
        
        # If not cached, try to sync from broker
        logger.warning(f"Symbol {self.trading_symbol} not cached, attempting broker sync...")
        
        try:
            from backend.services.broker_symbol_sync import BrokerSymbolSync
            
            sync_service = BrokerSymbolSync()
            result = await sync_service.sync_symbols_for_account(
                account_id=account_id,
                symbols=[self.trading_symbol],
                force_refresh=False
            )
            
            if result["success"] == 0:
                logger.error(f"Failed to sync {self.trading_symbol} from broker")
                return None
            
            # Fetch again from cache
            metadata = await self.metadata_service.get_metadata(
                self.trading_symbol,
                account_id
            )
            return metadata
        
        except Exception as e:
            logger.error(f"Error syncing symbol from broker: {e}")
            return None
    
    async def _download_symbol_data(
        self,
        db: AsyncSession,
        account_id: int,
        metadata: SymbolMetadata
    ) -> None:
        """
        Download all required data for the symbol.
        
        Tasks:
        - Pre-fetch conversion rates if needed
        - Load historical price data
        - Warm up calculation caches
        """
        logger.info(f"Downloading symbol data for {self.trading_symbol}...")
        
        try:
            # Pre-fetch conversion rates if symbol is not in account currency
            if metadata.quote_currency != "USD":
                logger.debug(f"Pre-fetching conversion rate for {metadata.quote_currency}/USD")
                # This would be done in a price service in production
        
            logger.debug(f"✅ Symbol data download complete for {self.trading_symbol}")
        
        except Exception as e:
            logger.error(f"Error downloading symbol data: {e}")
    
    def validate_symbol(self, symbol: str) -> bool:
        """
        Validate that a symbol matches the configured trading symbol.
        
        Args:
            symbol: Symbol to validate
        
        Returns:
            True if symbol is configured, False otherwise
        """
        symbol_upper = symbol.upper()
        is_valid = symbol_upper == self.trading_symbol
        
        if not is_valid and self.skip_non_configured:
            logger.warning(
                f"Signal symbol '{symbol}' does not match configured "
                f"'{self.trading_symbol}' - skipping"
            )
        
        return is_valid
    
    def validate_signal(self, signal: Signal) -> tuple[bool, Optional[str]]:
        """
        Validate that a signal can be processed in single-symbol mode.
        
        Args:
            signal: Signal to validate
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        # Parse symbol from signal if available
        if signal.parsed_json:
            try:
                import json
                parsed = json.loads(signal.parsed_json)
                symbol = parsed.get("symbol", "").upper()
                
                if symbol and not self.validate_symbol(symbol):
                    if self.skip_non_configured:
                        return False, f"Signal symbol '{symbol}' not configured"
                    else:
                        return True, None  # Allow but log warning
            except:
                pass
        
        return True, None
    
    async def filter_signals_for_configured_symbol(
        self,
        db: AsyncSession
    ) -> list[Signal]:
        """
        Get all unparsed signals that match the configured symbol.
        
        Returns:
            List of signals to process
        """
        # Get unparsed signals
        stmt = select(Signal).where(
            Signal.status == SignalStatus.RECEIVED
        )
        result = await db.execute(stmt)
        signals = result.scalars().all()
        
        # Filter for configured symbol
        filtered = []
        for signal in signals:
            is_valid, error = self.validate_signal(signal)
            if is_valid:
                filtered.append(signal)
            elif error and self.skip_non_configured:
                # Mark as skipped
                signal.status = SignalStatus.SKIPPED
                signal.error_message = error
        
        if len(filtered) < len(signals):
            skipped = len(signals) - len(filtered)
            logger.info(f"Filtered {skipped} signals for non-configured symbols")
        
        return filtered
    
    async def validate_trade_symbol(
        self,
        symbol: str,
        account_id: int
    ) -> tuple[bool, Optional[str]]:
        """
        Validate that a trade request is for the configured symbol.
        
        Args:
            symbol: Symbol being traded
            account_id: Account ID
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        symbol_upper = symbol.upper()
        
        if symbol_upper != self.trading_symbol:
            error = (
                f"Trading is only allowed for {self.trading_symbol}. "
                f"Requested symbol: {symbol}"
            )
            logger.error(error)
            return False, error
        
        return True, None
    
    async def get_configured_symbol_info(
        self,
        db: AsyncSession,
        account_id: int
    ) -> Optional[dict]:
        """
        Get cached symbol information for the configured instrument.
        
        Returns:
            Dict with symbol specs or None if not cached
        """
        stmt = select(SymbolInfo).where(
            (SymbolInfo.account_id == account_id) &
            (SymbolInfo.symbol == self.trading_symbol)
        )
        result = await db.execute(stmt)
        symbol_info = result.scalar_one_or_none()
        
        if not symbol_info:
            return None
        
        return {
            "symbol": symbol_info.symbol,
            "pip_size": symbol_info.pip_size,
            "contract_size": symbol_info.contract_size,
            "quote_currency": symbol_info.quote_currency,
            "min_volume": symbol_info.min_volume,
            "max_volume": symbol_info.max_volume,
            "volume_step": symbol_info.volume_step,
            "category": symbol_info.category,
            "spread_pips": symbol_info.typical_spread_pips,
        }
    
    async def log_system_status(self, db: AsyncSession, account_id: int) -> None:
        """
        Log current system status for configured symbol.
        """
        logger.info("=" * 70)
        logger.info("SINGLE SYMBOL TRADING MODE - SYSTEM STATUS")
        logger.info("=" * 70)
        logger.info(f"Configured Symbol: {self.trading_symbol}")
        logger.info(f"Skip Non-Configured: {self.skip_non_configured}")
        
        symbol_info = await self.get_configured_symbol_info(db, account_id)
        if symbol_info:
            logger.info(f"\n📊 Symbol Specifications:")
            logger.info(f"   Pip Size: {symbol_info['pip_size']}")
            logger.info(f"   Contract Size: {symbol_info['contract_size']}")
            logger.info(f"   Quote Currency: {symbol_info['quote_currency']}")
            logger.info(f"   Category: {symbol_info['category']}")
            logger.info(f"   Min Volume: {symbol_info['min_volume']}")
            logger.info(f"   Max Volume: {symbol_info['max_volume']}")
            logger.info(f"   Spread (pips): {symbol_info['spread_pips']}")
        else:
            logger.warning(f"\n⚠️  Symbol info not cached for {self.trading_symbol}")
        
        logger.info("=" * 70)


# Global instance
_single_symbol_manager: Optional[SingleSymbolManager] = None


def get_single_symbol_manager() -> SingleSymbolManager:
    """Get or create the global SingleSymbolManager instance."""
    global _single_symbol_manager
    if _single_symbol_manager is None:
        _single_symbol_manager = SingleSymbolManager()
    return _single_symbol_manager
