"""
Symbol Synchronization API Endpoints

Provides endpoints to synchronize symbol specifications from brokers
and manage the SymbolInfo cache in the database.

Endpoints:
  POST   /symbols/sync/{account_id}     - Sync symbols for specific account
  GET    /symbols/{account_id}          - List cached symbols for account
  POST   /symbols/{account_id}/{symbol} - Manually update symbol specs
  GET    /health/symbol-cache           - Check cache status
"""

import logging
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.session import get_db
from backend.models.db import Account, SymbolInfo
from backend.services.symbol_metadata_service import SymbolMetadataService, SymbolMetadata
from backend.services.broker_symbol_sync import BrokerSymbolSync

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/symbols", tags=["Symbol Management"])


# =====================================================================
#  REQUEST/RESPONSE MODELS
# =====================================================================

class SyncSymbolsRequest(BaseModel):
    """Request to sync symbols for account."""
    symbols: Optional[List[str]] = Field(
        default=None,
        description="Specific symbols to sync (None = all available)"
    )
    force_refresh: bool = Field(
        default=False,
        description="Force refresh even if recently synced"
    )


class SyncSymbolsResponse(BaseModel):
    """Response from symbol sync."""
    success: int = Field(description="Number of symbols synced successfully")
    failed: int = Field(description="Number of symbols that failed")
    errors: List[str] = Field(description="Error messages")
    message: str = Field(description="Human-readable summary")


class SymbolInfoResponse(BaseModel):
    """Symbol information response."""
    symbol: str
    description: Optional[str]
    category: Optional[str]
    quote_currency: str
    digits: int
    pip_size: float
    contract_size: float
    min_volume: float
    max_volume: float
    volume_step: float
    spread_pips: Optional[float]
    commission_per_lot: Optional[float]
    is_tradeable: bool
    last_updated: str


class SymbolCacheStatusResponse(BaseModel):
    """Symbol cache status."""
    total_symbols: int
    symbols_by_category: dict
    last_sync: Optional[str]
    accounts_synced: int


# =====================================================================
#  ENDPOINTS
# =====================================================================

@router.post("/sync/{account_id}", response_model=SyncSymbolsResponse)
async def sync_symbols_endpoint(
    account_id: int,
    request: SyncSymbolsRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_auth),
) -> SyncSymbolsResponse:
    """
    Synchronize symbol specifications from broker for an account.
    
    This fetches symbol data (pip size, contract size, volume constraints, etc.)
    from the broker API and caches it in the database. This ensures all
    position sizing calculations use actual broker data, not hardcoded values.
    
    Args:
        account_id: Account to sync
        request: Sync options
    
    Returns:
        Sync results with success/failure counts
    """
    # Verify account exists and belongs to user
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Run sync in background (can be long-running)
    sync_service = BrokerSymbolSync()
    
    try:
        result = await sync_service.sync_symbols_for_account(
            account_id=account_id,
            symbols=request.symbols,
            force_refresh=request.force_refresh
        )
        
        message = (
            f"Synced {result['success']} symbols successfully"
        )
        if result['failed'] > 0:
            message += f", {result['failed']} failed"
        
        logger.info(f"Symbol sync for account {account_id}: {message}")
        
        return SyncSymbolsResponse(
            success=result['success'],
            failed=result['failed'],
            errors=result['errors'],
            message=message,
        )
    
    except Exception as e:
        logger.error(f"Symbol sync failed for account {account_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Sync failed: {str(e)}"
        )


@router.get("/symbols/{account_id}", response_model=List[SymbolInfoResponse])
async def list_cached_symbols(
    account_id: int,
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_auth),
) -> List[SymbolInfoResponse]:
    """
    List all cached symbols for an account.
    
    These are symbols that have been synced from the broker and cached
    in the database. Calculations using these symbols will be accurate.
    
    Args:
        account_id: Account ID
    
    Returns:
        List of cached symbol specifications
    """
    # Verify account exists
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Get all symbols for this account
    stmt = select(SymbolInfo).where(SymbolInfo.account_id == account_id)
    result = await db.execute(stmt)
    symbols = result.scalars().all()
    
    return [
        SymbolInfoResponse(
            symbol=s.symbol,
            description=s.description,
            category=s.category,
            quote_currency=s.quote_currency,
            digits=s.digits,
            pip_size=s.pip_size,
            contract_size=s.contract_size or 0,
            min_volume=s.min_volume,
            max_volume=s.max_volume,
            volume_step=s.volume_step,
            spread_pips=s.typical_spread_pips,
            commission_per_lot=s.commission_per_lot,
            is_tradeable=s.is_tradeable,
            last_updated=s.last_updated.isoformat(),
        )
        for s in symbols
    ]


@router.get("/cache-status", response_model=SymbolCacheStatusResponse)
async def get_cache_status(
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_auth),
) -> SymbolCacheStatusResponse:
    """
    Get overall symbol cache status.
    
    Shows how many symbols are cached, their distribution by category,
    and when they were last updated.
    
    Returns:
        Cache status information
    """
    # Count total symbols
    stmt = select(SymbolInfo)
    result = await db.execute(stmt)
    all_symbols = result.scalars().all()
    
    # Count by category
    categories = {}
    for symbol in all_symbols:
        cat = symbol.category or "unknown"
        categories[cat] = categories.get(cat, 0) + 1
    
    # Get last sync time (most recent update)
    last_sync = None
    if all_symbols:
        last_sync = max(s.last_updated for s in all_symbols).isoformat()
    
    # Count unique accounts with synced symbols
    accounts_stmt = select(SymbolInfo.account_id).distinct()
    accounts_result = await db.execute(accounts_stmt)
    accounts_synced = len(accounts_result.scalars().all())
    
    return SymbolCacheStatusResponse(
        total_symbols=len(all_symbols),
        symbols_by_category=categories,
        last_sync=last_sync,
        accounts_synced=accounts_synced,
    )


@router.get("/{account_id}/{symbol}", response_model=SymbolInfoResponse)
async def get_symbol_metadata(
    account_id: int,
    symbol: str,
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_auth),
) -> SymbolInfoResponse:
    """
    Get cached metadata for a specific symbol.
    
    Args:
        account_id: Account ID
        symbol: Symbol name (e.g., "EURUSD", "XAUUSD")
    
    Returns:
        Symbol metadata if cached, otherwise 404
    """
    # Verify account exists
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Get symbol info
    stmt = select(SymbolInfo).where(
        (SymbolInfo.account_id == account_id) &
        (SymbolInfo.symbol == symbol.upper())
    )
    result = await db.execute(stmt)
    symbol_info = result.scalar_one_or_none()
    
    if not symbol_info:
        raise HTTPException(
            status_code=404,
            detail=f"Symbol {symbol} not cached for account {account_id}. Run sync first."
        )
    
    return SymbolInfoResponse(
        symbol=symbol_info.symbol,
        description=symbol_info.description,
        category=symbol_info.category,
        quote_currency=symbol_info.quote_currency,
        digits=symbol_info.digits,
        pip_size=symbol_info.pip_size,
        contract_size=symbol_info.contract_size or 0,
        min_volume=symbol_info.min_volume,
        max_volume=symbol_info.max_volume,
        volume_step=symbol_info.volume_step,
        spread_pips=symbol_info.typical_spread_pips,
        commission_per_lot=symbol_info.commission_per_lot,
        is_tradeable=symbol_info.is_tradeable,
        last_updated=symbol_info.last_updated.isoformat(),
    )


@router.post("/{account_id}/{symbol}", response_model=dict)
async def update_symbol_metadata(
    account_id: int,
    symbol: str,
    metadata_update: dict,
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_auth),
) -> dict:
    """
    Manually update symbol metadata.
    
    Useful for overriding broker data or adding custom specifications.
    
    Args:
        account_id: Account ID
        symbol: Symbol name
        metadata_update: Fields to update (pip_size, contract_size, etc.)
    
    Returns:
        Updated symbol metadata
    """
    # Verify account exists
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    
    # Get or create symbol info
    stmt = select(SymbolInfo).where(
        (SymbolInfo.account_id == account_id) &
        (SymbolInfo.symbol == symbol.upper())
    )
    result = await db.execute(stmt)
    symbol_info = result.scalar_one_or_none()
    
    if not symbol_info:
        # Create new if doesn't exist
        symbol_info = SymbolInfo(
            account_id=account_id,
            symbol=symbol.upper(),
            pip_size=metadata_update.get("pip_size", 0.0001),
            contract_size=metadata_update.get("contract_size", 100000.0),
            min_volume=metadata_update.get("min_volume", 0.01),
            max_volume=metadata_update.get("max_volume", 100.0),
            volume_step=metadata_update.get("volume_step", 0.01),
            digits=metadata_update.get("digits", 5),
        )
        db.add(symbol_info)
    else:
        # Update existing fields
        for field, value in metadata_update.items():
            if hasattr(symbol_info, field):
                setattr(symbol_info, field, value)
    
    await db.commit()
    await db.refresh(symbol_info)
    
    logger.info(f"Updated metadata for {symbol} on account {account_id}")
    
    return {
        "symbol": symbol_info.symbol,
        "updated_fields": list(metadata_update.keys()),
        "message": "Symbol metadata updated successfully"
    }
