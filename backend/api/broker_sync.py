"""
Broker Sync API Endpoints

Endpoints for syncing and retrieving broker account and symbol information.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.session import get_db
from backend.services.broker_sync_service import BrokerSyncService
from backend.services.ctrader_executor import ctrader_manager

router = APIRouter(prefix="/broker-sync", tags=["broker-sync"])


@router.post(
    "/accounts/{account_id}/sync",
    summary="Sync Account Info from Broker",
    description="""
    Fetch and cache account information from the connected broker.
    
    Syncs:
    - Balance, equity, margin
    - Leverage and currency
    - Trading limits (min/max lot size)
    
    This data is used for accurate position sizing and risk calculations.
    """,
)
async def sync_account_info(
    account_id: int,
    _user=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Sync account info from broker to database."""
    sync_service = BrokerSyncService(db)
    
    # Get executor for this account
    executor = ctrader_manager.get_executor(account_id)
    if not executor or not executor.connected:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Account {account_id} is not connected. Start the account first."
        )
    
    try:
        account_info, symbol_infos = await sync_service.sync_from_ctrader(account_id, executor)
        
        return {
            "success": True,
            "message": f"Synced account info and {len(symbol_infos)} symbols",
            "data": {
                "account_info": {
                    "balance": account_info.balance,
                    "equity": account_info.equity,
                    "leverage": account_info.leverage,
                    "currency": account_info.currency,
                    "last_synced_at": account_info.last_synced_at.isoformat() if account_info.last_synced_at else None,
                },
                "symbols_synced": len(symbol_infos),
            },
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to sync account info: {str(e)}"
        )


@router.get(
    "/accounts/{account_id}/info",
    summary="Get Cached Account Info",
    description="Retrieve cached broker account information from database.",
)
async def get_account_info(
    account_id: int,
    _user=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """Get cached account info."""
    sync_service = BrokerSyncService(db)
    account_info = await sync_service.get_account_info(account_id)
    
    if not account_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No cached account info for account {account_id}. Sync first."
        )
    
    return {
        "balance": account_info.balance,
        "equity": account_info.equity,
        "margin": account_info.margin,
        "free_margin": account_info.free_margin,
        "margin_level": account_info.margin_level,
        "leverage": account_info.leverage,
        "currency": account_info.currency,
        "account_type": account_info.account_type,
        "max_lot_size": account_info.max_lot_size,
        "min_lot_size": account_info.min_lot_size,
        "lot_step": account_info.lot_step,
        "commission_per_lot": account_info.commission_per_lot,
        "last_synced_at": account_info.last_synced_at.isoformat() if account_info.last_synced_at else None,
    }


@router.get(
    "/accounts/{account_id}/symbols",
    summary="Get Cached Symbol Info",
    description="Retrieve all cached symbol specifications for an account.",
)
async def get_symbols(
    account_id: int,
    _user=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """Get all cached symbols for an account."""
    sync_service = BrokerSyncService(db)
    symbols = await sync_service.get_all_symbols(account_id)
    
    return {
        "symbols": [
            {
                "symbol": s.symbol,
                "description": s.description,
                "digits": s.digits,
                "pip_size": s.pip_size,
                "min_volume": s.min_volume,
                "max_volume": s.max_volume,
                "volume_step": s.volume_step,
                "contract_size": s.contract_size,
                "typical_spread_pips": s.typical_spread_pips,
                "category": s.category,
                "is_tradeable": s.is_tradeable,
                "last_updated": s.last_updated.isoformat() if s.last_updated else None,
            }
            for s in symbols
        ],
        "total": len(symbols),
    }


@router.get(
    "/accounts/{account_id}/symbols/{symbol}",
    summary="Get Specific Symbol Info",
    description="Retrieve cached specifications for a specific symbol.",
)
async def get_symbol(
    account_id: int,
    symbol: str,
    _user=Depends(require_auth),
    db: AsyncSession = Depends(get_db),
):
    """Get cached symbol info."""
    sync_service = BrokerSyncService(db)
    symbol_info = await sync_service.get_symbol_info(account_id, symbol.upper())
    
    if not symbol_info:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No cached info for symbol {symbol}. Sync account first."
        )
    
    return {
        "symbol": symbol_info.symbol,
        "description": symbol_info.description,
        "digits": symbol_info.digits,
        "pip_size": symbol_info.pip_size,
        "pip_value": symbol_info.pip_value,
        "min_volume": symbol_info.min_volume,
        "max_volume": symbol_info.max_volume,
        "volume_step": symbol_info.volume_step,
        "contract_size": symbol_info.contract_size,
        "tick_size": symbol_info.tick_size,
        "tick_value": symbol_info.tick_value,
        "typical_spread_pips": symbol_info.typical_spread_pips,
        "commission_per_lot": symbol_info.commission_per_lot,
        "category": symbol_info.category,
        "trading_sessions": symbol_info.trading_sessions,
        "is_tradeable": symbol_info.is_tradeable,
        "last_updated": symbol_info.last_updated.isoformat() if symbol_info.last_updated else None,
    }
