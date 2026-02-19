"""
Broker Sync Scheduler

Periodic scheduler for synchronizing broker account and symbol information.
Runs background tasks to keep account info and symbol specs up to date.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, Optional

from backend.models.session import AsyncSessionLocal
from backend.services.broker_sync_service import BrokerSyncService
from backend.services.ctrader_executor import ctrader_manager

logger = logging.getLogger(__name__)


class BrokerSyncScheduler:
    """Scheduler for periodic broker synchronization tasks."""
    
    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._sync_interval = 6 * 60 * 60  # 6 hours in seconds
        
    async def start(self):
        """Start the scheduler."""
        if self._running:
            logger.warning("Broker sync scheduler is already running")
            return
            
        self._running = True
        self._task = asyncio.create_task(self._run_scheduler())
        logger.info("Broker sync scheduler started")
        
    async def stop(self):
        """Stop the scheduler."""
        if not self._running:
            return
            
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Broker sync scheduler stopped")
        
    async def _run_scheduler(self):
        """Main scheduler loop."""
        while self._running:
            try:
                await self._sync_all_accounts()
                # Sleep for the interval, but check _running periodically
                for _ in range(self._sync_interval):
                    if not self._running:
                        break
                    await asyncio.sleep(1)
            except asyncio.CancelledError:
                logger.info("Scheduler task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in scheduler loop: {e}")
                # Wait a bit before retrying
                await asyncio.sleep(60)
                
    async def _sync_all_accounts(self):
        """Sync all active cTrader accounts."""
        logger.info("Starting periodic broker sync for all accounts")
        
        async with AsyncSessionLocal() as db:
            sync_service = BrokerSyncService(db)
            
            # Get all active cTrader accounts
            from sqlalchemy import select
            from backend.models.db import Account, AccountType
            
            result = await db.execute(
                select(Account).where(
                    Account.type == AccountType.CTRADER,
                    Account.is_active == True
                )
            )
            accounts = result.scalars().all()
            
            if not accounts:
                logger.debug("No active cTrader accounts to sync")
                return
                
            sync_results = []
            
            for account in accounts:
                try:
                    # Get executor for this account
                    executor = ctrader_manager.get_executor(account.id)
                    if not executor or not executor.connected:
                        logger.debug(f"Account {account.id} ({account.label}) not connected, skipping sync")
                        continue
                        
                    # Sync account info and symbol specs
                    account_info, symbol_infos = await sync_service.sync_from_ctrader(
                        account.id, executor
                    )
                    
                    sync_results.append({
                        "account_id": account.id,
                        "account_label": account.label,
                        "status": "success",
                        "symbols_synced": len(symbol_infos),
                        "last_sync": datetime.now(timezone.utc).isoformat()
                    })
                    
                    logger.info(
                        f"Synced account {account.id} ({account.label}): "
                        f"{len(symbol_infos)} symbols updated"
                    )
                    
                except Exception as e:
                    logger.error(f"Failed to sync account {account.id}: {e}")
                    sync_results.append({
                        "account_id": account.id,
                        "account_label": account.label,
                        "status": "error",
                        "error": str(e),
                        "last_sync": datetime.now(timezone.utc).isoformat()
                    })
                    
            # Log summary
            successful = sum(1 for r in sync_results if r["status"] == "success")
            total = len(sync_results)
            
            logger.info(
                f"Broker sync completed: {successful}/{total} accounts synced successfully"
            )
            
            # Store sync results in system config for monitoring
            await self._store_sync_results(sync_results)
            
    async def _store_sync_results(self, results: list):
        """Store sync results in SystemConfig for monitoring."""
        try:
            async with AsyncSessionLocal() as db:
                from sqlalchemy import select
                from backend.models.db import SystemConfig
                
                # Update or create sync status record
                result = await db.execute(
                    select(SystemConfig).where(SystemConfig.key == "broker_sync_status")
                )
                config = result.scalar_one_or_none()
                
                if not config:
                    config = SystemConfig(key="broker_sync_status")
                    db.add(config)
                    
                config.value = {
                    "last_sync": datetime.now(timezone.utc).isoformat(),
                    "results": results
                }
                config.updated_at = datetime.now(timezone.utc)
                
                await db.commit()
                
        except Exception as e:
            logger.error(f"Failed to store sync results: {e}")
            
    async def sync_account_now(self, account_id: int) -> Dict:
        """Manually trigger sync for a specific account."""
        logger.info(f"Manual sync triggered for account {account_id}")
        
        async with AsyncSessionLocal() as db:
            sync_service = BrokerSyncService(db)
            
            # Get executor for this account
            executor = ctrader_manager.get_executor(account_id)
            if not executor or not executor.connected:
                raise ValueError(f"Account {account_id} is not connected")
                
            # Sync account info and symbol specs
            account_info, symbol_infos = await sync_service.sync_from_ctrader(
                account_id, executor
            )
            
            result = {
                "account_id": account_id,
                "status": "success",
                "symbols_synced": len(symbol_infos),
                "account_info": {
                    "balance": account_info.balance,
                    "equity": account_info.equity,
                    "margin": account_info.margin,
                    "free_margin": account_info.free_margin,
                    "margin_level": account_info.margin_level,
                    "leverage": account_info.leverage,
                    "currency": account_info.currency
                },
                "last_sync": datetime.now(timezone.utc).isoformat()
            }
            
            logger.info(
                f"Manual sync completed for account {account_id}: "
                f"{len(symbol_infos)} symbols updated"
            )
            
            return result


# Global scheduler instance
broker_sync_scheduler = BrokerSyncScheduler()