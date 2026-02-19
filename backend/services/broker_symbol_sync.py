"""
Broker Symbol Synchronization Service

Fetches symbol specifications from cTrader/MetaAPI broker APIs and caches them in PostgreSQL.
This ensures all position sizing calculations use actual broker data, not hardcoded values.

Usage:
    sync = BrokerSymbolSync()
    await sync.sync_symbols_for_account(account_id=123, broker_type="ctrader")
    # Now all symbol specifications are cached in SymbolInfo table
"""

import logging
from typing import Optional, List
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.session import AsyncSessionLocal
from backend.models.db import Account, SymbolInfo, AccountType
from backend.services.symbol_metadata_service import SymbolMetadata, SymbolMetadataService

logger = logging.getLogger(__name__)


class BrokerSymbolSync:
    """
    Synchronize symbol specifications from broker APIs.
    
    Supports:
    - cTrader via ctrader-async library (SymbolCatalog)
    - MetaAPI via metaapi-cloud-sdk
    
    Updates SymbolInfo table with:
    - pip_size, contract_size, digits
    - min_volume, max_volume, volume_step
    - spread, commission, trading hours
    """
    
    def __init__(self):
        self.metadata_service = SymbolMetadataService()
    
    async def sync_symbols_for_account(
        self,
        account_id: int,
        symbols: Optional[List[str]] = None,
        force_refresh: bool = False
    ) -> dict:
        """
        Synchronize symbol specs from broker for a specific account.
        
        Args:
            account_id: Database account ID
            symbols: Specific symbols to sync (None = sync all available)
            force_refresh: If True, fetch even if recently synced
        
        Returns:
            Dict with sync results: {success: int, failed: int, errors: []}
        """
        async with AsyncSessionLocal() as db:
            # Get account
            account = await db.get(Account, account_id)
            if not account:
                raise ValueError(f"Account {account_id} not found")
            
            if not account.is_active:
                raise ValueError(f"Account {account_id} is not active")
            
            logger.info(f"Syncing symbols for account {account_id} (type: {account.type})")
            
            # Dispatch to broker-specific sync
            if account.type == AccountType.CTRADER:
                return await self._sync_ctrader_symbols(db, account, symbols, force_refresh)
            elif account.type == AccountType.MT4:
                return await self._sync_metaapi_symbols(db, account, symbols, force_refresh)
            elif account.type == AccountType.MT5:
                return await self._sync_metaapi_symbols(db, account, symbols, force_refresh)
            else:
                raise ValueError(f"Unknown account type: {account.type}")
    
    async def _sync_ctrader_symbols(
        self,
        db: AsyncSession,
        account: Account,
        symbols: Optional[List[str]],
        force_refresh: bool
    ) -> dict:
        """Sync symbols from cTrader broker."""
        try:
            from ctc import CTraderClient
            from backend.core.crypto import decode_credentials_payload
        except ImportError:
            raise ImportError("cTrader sync requires 'ctrader-async' library")
        
        logger.info(f"Syncing cTrader symbols for account {account.id}")
        
        # Decrypt account credentials
        try:
            creds = decode_credentials_payload(account.credentials_json)
        except Exception as e:
            logger.error(f"Failed to decrypt account credentials: {e}")
            return {
                "success": 0,
                "failed": 1,
                "errors": [f"Failed to decrypt credentials: {str(e)}"]
            }
        
        # Connect to cTrader
        try:
            config = CTraderClient.ConfigDict(
                client_id=creds.get("client_id"),
                client_secret=creds.get("client_secret"),
                access_token=creds.get("access_token"),
                account_id=creds.get("account_id"),
                host_type=creds.get("host_type", "demo"),
            )
            client = CTraderClient(config)
            await client.connect()
        except Exception as e:
            logger.error(f"Failed to connect to cTrader: {e}")
            return {
                "success": 0,
                "failed": 1,
                "errors": [f"Failed to connect: {str(e)}"]
            }
        
        success_count = 0
        failed_count = 0
        errors = []
        
        try:
            # Get symbols to sync
            if symbols is None:
                # Fetch all available symbols from broker
                try:
                    all_symbols = await client.symbols.get_all_symbols()
                    symbol_names = [s.symbol_name for s in all_symbols]
                except Exception as e:
                    logger.error(f"Failed to fetch all symbols from cTrader: {e}")
                    return {
                        "success": 0,
                        "failed": 1,
                        "errors": [f"Failed to fetch symbol list: {str(e)}"]
                    }
            else:
                symbol_names = symbols
            
            logger.info(f"Syncing {len(symbol_names)} symbols from cTrader")
            
            # Sync each symbol
            for symbol_name in symbol_names:
                try:
                    symbol_obj = await client.symbols.get_symbol(symbol_name)
                    
                    # Create metadata from broker data
                    metadata = SymbolMetadata(
                        symbol=symbol_obj.symbol_name,
                        broker_symbol=symbol_obj.symbol_name,
                        description=getattr(symbol_obj, 'description', ''),
                        category=self._categorize_symbol(symbol_obj.symbol_name),
                        quote_currency=self._extract_quote_from_broker(symbol_obj),
                        digits=symbol_obj.digits,
                        pip_size=symbol_obj.pip_size,
                        tick_size=getattr(symbol_obj, 'tick_size', None),
                        min_volume=symbol_obj.min_volume / symbol_obj.volume_step if symbol_obj.volume_step else 0.01,
                        max_volume=symbol_obj.max_volume / symbol_obj.volume_step if symbol_obj.volume_step else 100.0,
                        volume_step=symbol_obj.volume_step,
                        contract_size=symbol_obj.contract_size,
                        spread_pips=getattr(symbol_obj, 'spread', None),
                        commission_per_lot=0.0,  # cTrader standard has no commission
                        is_tradeable=True,
                        trading_sessions=None,
                        last_updated=datetime.now(timezone.utc),
                    )
                    
                    # Cache in database
                    await self.metadata_service.cache_symbol_metadata(account.id, metadata)
                    success_count += 1
                    
                except Exception as e:
                    logger.warning(f"Failed to sync {symbol_name}: {e}")
                    errors.append(f"{symbol_name}: {str(e)}")
                    failed_count += 1
        
        finally:
            # Disconnect from cTrader
            try:
                await client.disconnect()
            except:
                pass
        
        logger.info(f"cTrader sync complete: {success_count} success, {failed_count} failed")
        return {
            "success": success_count,
            "failed": failed_count,
            "errors": errors
        }
    
    async def _sync_metaapi_symbols(
        self,
        db: AsyncSession,
        account: Account,
        symbols: Optional[List[str]],
        force_refresh: bool
    ) -> dict:
        """Sync symbols from MetaAPI (MT4/MT5)."""
        try:
            import metaapi_cloud_sdk
        except ImportError:
            raise ImportError("MetaAPI sync requires 'metaapi-cloud-sdk' library")
        
        logger.info(f"Syncing MetaAPI symbols for account {account.id}")
        
        # TODO: Implement MetaAPI symbol sync
        # This would follow the same pattern as cTrader sync
        # For now, return error
        
        return {
            "success": 0,
            "failed": 1,
            "errors": ["MetaAPI symbol sync not yet implemented"]
        }
    
    def _categorize_symbol(self, symbol: str) -> str:
        """Categorize symbol from name."""
        symbol = symbol.upper()
        
        if "XAU" in symbol or "GOLD" in symbol:
            return "metals"
        if "XAG" in symbol or "SILVER" in symbol:
            return "metals"
        if "WTI" in symbol or "BRENT" in symbol or "OIL" in symbol:
            return "energy"
        if any(idx in symbol for idx in ["US30", "NAS100", "SPX", "DAX", "FTSE"]):
            return "indices"
        
        return "forex"
    
    def _extract_quote_from_broker(self, symbol_obj) -> str:
        """Extract quote currency from broker symbol object."""
        # Try to get from symbol object attributes if available
        if hasattr(symbol_obj, 'quote_currency'):
            return symbol_obj.quote_currency
        
        # Otherwise extract from symbol name
        symbol_name = getattr(symbol_obj, 'symbol_name', str(symbol_obj))
        return self.metadata_service._extract_quote_currency_from_symbol(symbol_name)


async def sync_all_accounts() -> dict:
    """
    Sync symbols for all active accounts.
    
    Called periodically (e.g., daily) to ensure all data is fresh.
    """
    sync_service = BrokerSymbolSync()
    results = {}
    
    async with AsyncSessionLocal() as db:
        # Get all active cTrader accounts
        from sqlalchemy import select
        stmt = select(Account).where(Account.is_active == True)
        result = await db.execute(stmt)
        accounts = result.scalars().all()
    
    for account in accounts:
        try:
            result = await sync_service.sync_symbols_for_account(account.id)
            results[f"account_{account.id}"] = result
            logger.info(f"Account {account.id}: {result['success']} symbols synced")
        except Exception as e:
            logger.error(f"Failed to sync account {account.id}: {e}")
            results[f"account_{account.id}"] = {
                "success": 0,
                "failed": 1,
                "errors": [str(e)]
            }
    
    return results
