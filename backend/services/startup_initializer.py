"""
Startup Initialization Service

Runs at application startup to:
1. Initialize single-symbol mode
2. Cache all symbol data from broker
3. Download and prepare all required data
4. Verify system is ready for trading
"""

import logging
from typing import Optional

from backend.core.config import settings
from backend.models.session import AsyncSessionLocal
from backend.models.db import Account, AccountType
from backend.services.single_symbol_manager import get_single_symbol_manager
from backend.services.broker_symbol_sync import BrokerSymbolSync

logger = logging.getLogger(__name__)


class StartupInitializer:
    """
    Initializes the application at startup.
    
    Steps:
    1. Verify configuration is valid
    2. Select primary trading account
    3. Initialize single-symbol mode
    4. Sync symbol data from broker
    5. Log system status
    """
    
    async def run_startup_sequence(self) -> dict:
        """
        Run complete startup initialization sequence.
        
        Returns:
            Status dict with initialization results
        """
        logger.info("=" * 70)
        logger.info("🚀 STARTING TELEGRAM SIGNAL COPIER - SINGLE SYMBOL MODE")
        logger.info("=" * 70)
        
        startup_status = {
            "success": False,
            "trading_symbol": settings.TRADING_SYMBOL,
            "account_selected": False,
            "symbol_initialized": False,
            "data_synced": False,
            "errors": [],
            "warnings": [],
        }
        
        try:
            # Step 1: Validate configuration
            logger.info("\n📋 Step 1: Validating Configuration...")
            await self._validate_configuration(startup_status)
            
            if startup_status["errors"]:
                logger.error("Configuration validation failed!")
                return startup_status
            
            # Step 2: Select primary trading account
            logger.info("\n📋 Step 2: Selecting Primary Trading Account...")
            account = await self._select_primary_account(startup_status)
            
            if not account:
                logger.error("No trading account found!")
                startup_status["errors"].append("No active trading account")
                return startup_status
            
            startup_status["account_selected"] = True
            startup_status["account_id"] = account.id
            startup_status["account_label"] = account.label
            
            logger.info(f"   ✅ Account: {account.label} (Type: {account.type.value})")
            
            # Step 3: Initialize single-symbol mode
            logger.info("\n📋 Step 3: Initializing Single-Symbol Mode...")
            single_symbol_mgr = get_single_symbol_manager()
            init_status = await single_symbol_mgr.initialize_at_startup(account.id)
            
            if not init_status.get("metadata_cached"):
                logger.error("Failed to cache symbol metadata!")
                startup_status["errors"].extend(init_status.get("errors", []))
                return startup_status
            
            startup_status["symbol_initialized"] = True
            
            # Step 4: Sync symbol data from broker
            logger.info("\n📋 Step 4: Syncing Symbol Data from Broker...")
            await self._sync_symbol_from_broker(account.id, startup_status)
            
            startup_status["data_synced"] = True
            
            # Step 5: Log system status
            logger.info("\n📋 Step 5: System Status...")
            async with AsyncSessionLocal() as db:
                await single_symbol_mgr.log_system_status(db, account.id)
            
            startup_status["success"] = True
            
            logger.info("\n" + "=" * 70)
            logger.info("✅ SYSTEM READY FOR TRADING")
            logger.info("=" * 70)
            logger.info(f"Trading Symbol: {startup_status['trading_symbol']}")
            logger.info(f"Account: {startup_status.get('account_label')}")
            logger.info("All symbol data cached and ready")
            logger.info("=" * 70 + "\n")
        
        except Exception as e:
            logger.error(f"Startup sequence failed: {e}")
            startup_status["errors"].append(str(e))
            import traceback
            logger.error(traceback.format_exc())
        
        return startup_status
    
    async def _validate_configuration(self, startup_status: dict) -> None:
        """Validate that configuration is correct."""
        # Check trading symbol is configured
        if not settings.TRADING_SYMBOL:
            startup_status["errors"].append("TRADING_SYMBOL not configured in .env")
        else:
            logger.info(f"   ✅ Trading Symbol: {settings.TRADING_SYMBOL}")
        
        # Check Telegram is configured
        if not settings.TG_API_ID or not settings.TG_API_HASH:
            startup_status["errors"].append("Telegram API credentials not configured")
        else:
            logger.info(f"   ✅ Telegram API configured")
        
        if not settings.TG_SESSION_STRING:
            startup_status["warnings"].append("TG_SESSION_STRING not set - will attempt auto-login")
            logger.warning("   ⚠️  No Telegram session string - auto-login may be required")
        else:
            logger.info(f"   ✅ Telegram session configured")
        
        # Check database is configured
        if not settings.POSTGRES_URI and not settings.SQLITE_DEV_URL:
            startup_status["errors"].append("Database not configured")
        else:
            logger.info(f"   ✅ Database configured")
        
        # Check at least one Telegram channel is configured
        if not settings.TG_CHANNELS:
            startup_status["warnings"].append(
                "No Telegram channels configured - no signals will be received"
            )
            logger.warning("   ⚠️  No channels configured (TG_CHANNELS)")
        else:
            logger.info(f"   ✅ Channels configured: {len(settings.TG_CHANNELS.split(','))}")
    
    async def _select_primary_account(self, startup_status: dict) -> Optional[Account]:
        """
        Select the primary trading account.
        
        Priority:
        1. cTrader account (if configured)
        2. First active account in database
        3. Create a placeholder account
        """
        async with AsyncSessionLocal() as db:
            # Try to find active account
            from sqlalchemy import select
            stmt = select(Account).where(Account.is_active == True)
            result = await db.execute(stmt)
            accounts = result.scalars().all()
            
            if not accounts:
                logger.warning("No active trading accounts found in database")
                return None
            
            # Prefer cTrader if available
            for account in accounts:
                if account.type == AccountType.CTRADER:
                    logger.info(f"   Found cTrader account: {account.label}")
                    return account
            
            # Fall back to first account
            logger.info(f"   Found {len(accounts)} account(s), using first: {accounts[0].label}")
            return accounts[0]
    
    async def _sync_symbol_from_broker(
        self,
        account_id: int,
        startup_status: dict
    ) -> None:
        """
        Sync symbol data from broker.
        """
        try:
            sync_service = BrokerSymbolSync()
            
            logger.info(f"   Syncing {settings.TRADING_SYMBOL} from broker...")
            
            result = await sync_service.sync_symbols_for_account(
                account_id=account_id,
                symbols=[settings.TRADING_SYMBOL],
                force_refresh=False
            )
            
            if result["success"] > 0:
                logger.info(f"   ✅ Successfully synced {result['success']} symbol(s)")
            else:
                logger.warning(f"   ⚠️  Failed to sync symbol (using cached defaults)")
                startup_status["warnings"].append(
                    f"Could not sync {settings.TRADING_SYMBOL} from broker - using defaults"
                )
        
        except Exception as e:
            logger.warning(f"   ⚠️  Symbol sync failed: {e}")
            logger.info("   Using cached metadata instead")
            startup_status["warnings"].append(f"Symbol sync error: {str(e)}")


async def run_startup() -> dict:
    """
    Convenience function to run startup initialization.
    
    Called from main.py lifespan context manager.
    """
    initializer = StartupInitializer()
    return await initializer.run_startup_sequence()
