"""
Base executor manager for broker integrations.

Provides common infrastructure for managing multiple executor instances
(one per trading account), reducing code duplication between cTrader and MetaAPI.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, Generic, TypeVar

logger = logging.getLogger(__name__)

# Generic type for the executor class (CTraderExecutor, MetaApiExecutor, etc.)
TExecutor = TypeVar("TExecutor")


class BaseExecutorManager(ABC, Generic[TExecutor]):
    """
    Abstract base class for broker executor managers.
    
    Manages a registry of executor instances keyed by database account ID.
    Subclasses must implement executor creation logic.
    """

    def __init__(self) -> None:
        self._executors: dict[int, TExecutor] = {}

    @abstractmethod
    async def _create_executor(
        self,
        account_db_id: int,
        credentials: dict[str, Any],
    ) -> TExecutor:
        """
        Create and initialize a new executor instance.
        
        Args:
            account_db_id: Database ID of the account
            credentials: Broker-specific credentials dictionary
            
        Returns:
            Initialized executor instance (not yet started)
        """
        raise NotImplementedError

    @abstractmethod
    def _get_executor_name(self) -> str:
        """Return the name of this executor type for logging (e.g., 'cTrader', 'MetaAPI')."""
        raise NotImplementedError

    async def start_account(
        self,
        account_db_id: int,
        credentials: dict[str, Any],
    ) -> None:
        """
        Start an executor for the given account.
        
        If an executor already exists for this account, does nothing.
        Creates a new executor, starts it, and registers it in the pool.
        
        Args:
            account_db_id: Database ID of the account
            credentials: Broker-specific credentials
        """
        if account_db_id in self._executors:
            logger.debug(
                "%s executor already running for account %d",
                self._get_executor_name(),
                account_db_id,
            )
            return

        logger.info(
            "Starting %s executor for account %d...",
            self._get_executor_name(),
            account_db_id,
        )

        try:
            executor = await self._create_executor(account_db_id, credentials)
            await executor.start()  # type: ignore
            self._executors[account_db_id] = executor
            logger.info(
                "✅ %s executor started for account %d",
                self._get_executor_name(),
                account_db_id,
            )
        except Exception as e:
            logger.error(
                "Failed to start %s executor for account %d: %s",
                self._get_executor_name(),
                account_db_id,
                e,
                exc_info=True,
            )
            raise

    async def stop_account(self, account_db_id: int) -> None:
        """
        Stop and remove the executor for the given account.
        
        If no executor exists, does nothing.
        
        Args:
            account_db_id: Database ID of the account
        """
        executor = self._executors.pop(account_db_id, None)
        if executor:
            logger.info(
                "Stopping %s executor for account %d...",
                self._get_executor_name(),
                account_db_id,
            )
            try:
                await executor.stop()  # type: ignore
                logger.info(
                    "✅ %s executor stopped for account %d",
                    self._get_executor_name(),
                    account_db_id,
                )
            except Exception as e:
                logger.error(
                    "Error stopping %s executor for account %d: %s",
                    self._get_executor_name(),
                    account_db_id,
                    e,
                    exc_info=True,
                )
        else:
            logger.debug(
                "No %s executor to stop for account %d",
                self._get_executor_name(),
                account_db_id,
            )

    async def stop_all(self) -> None:
        """Stop all active executors and clear the registry."""
        account_ids = list(self._executors.keys())
        logger.info(
            "Stopping all %s executors (%d active)...",
            self._get_executor_name(),
            len(account_ids),
        )

        for account_id in account_ids:
            await self.stop_account(account_id)

        logger.info(
            "✅ All %s executors stopped",
            self._get_executor_name(),
        )

    def get_executor(self, account_db_id: int) -> TExecutor | None:
        """
        Get the executor instance for a specific account.
        
        Args:
            account_db_id: Database ID of the account
            
        Returns:
            Executor instance if exists, None otherwise
        """
        return self._executors.get(account_db_id)

    @property
    def active_accounts(self) -> list[int]:
        """
        Get list of account IDs with active (connected) executors.
        
        Returns:
            List of database account IDs
        """
        return [
            aid
            for aid, ex in self._executors.items()
            if hasattr(ex, "connected") and ex.connected  # type: ignore
        ]

    @property
    def executor_count(self) -> int:
        """Get the number of registered executors."""
        return len(self._executors)

    def is_account_active(self, account_db_id: int) -> bool:
        """
        Check if an account has an active executor.
        
        Args:
            account_db_id: Database ID of the account
            
        Returns:
            True if executor exists and is connected
        """
        executor = self._executors.get(account_db_id)
        if not executor:
            return False
        return hasattr(executor, "connected") and executor.connected  # type: ignore
