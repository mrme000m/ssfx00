"""
System management endpoints - /system

Includes database reset, health checks, and maintenance operations.
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Depends, Header
from sqlalchemy import text

from backend.api.deps import require_auth
from backend.core.config import settings
from backend.models.session import engine, AsyncSessionLocal

router = APIRouter(prefix="/system", tags=["system"])


@router.post("/reset-database")
async def reset_database(
    confirm: str = Header(..., description="Must be 'RESET_CONFIRMED' to proceed"),
    _user=Depends(require_auth),
):
    """
    🔴 DANGER: Reset the entire database.
    
    This will:
    - Drop all tables
    - Recreate database schema
    - Delete all data (signals, trades, accounts, channels, routing rules)
    - NOT delete Telegram session files
    
    To use this endpoint, you must send a header:
    X-Confirm: RESET_CONFIRMED
    
    ⚠️  This action CANNOT be undone!
    """
    if confirm != "RESET_CONFIRMED":
        raise HTTPException(
            status_code=400,
            detail="Missing confirmation header. Send 'X-Confirm: RESET_CONFIRMED' to proceed."
        )
    
    try:
        # Drop all tables
        async with engine.begin() as conn:
            # Import all models to ensure metadata is complete
            from backend.models.db import Base
            
            # Drop all tables
            await conn.run_sync(Base.metadata.drop_all)
            
            # Recreate all tables
            await conn.run_sync(Base.metadata.create_all)
        
        return {
            "success": True,
            "message": "Database reset successfully",
            "timestamp": datetime.utcnow().isoformat(),
            "warning": "All data has been deleted. Telegram session files preserved.",
        }
    
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Database reset failed: {str(e)}."
        )


@router.post("/backup-database")
async def backup_database(_user=Depends(require_auth)):
    """
    Create a backup of the current database.
    
    NOTE: For PostgreSQL, please use pg_dump or provider-specific backup tools.
    """
    raise HTTPException(
        status_code=501,
        detail="Database backup via API is not supported for PostgreSQL. Please use pg_dump or your cloud provider's backup tools."
    )


@router.get("/database-info")
async def get_database_info(_user=Depends(require_auth)):
    """
    Get information about the database.
    
    Returns table counts.
    """
    async with AsyncSessionLocal() as db:
        # Get table counts
        from backend.models.db import Channel, Account, RoutingRule, Signal, Trade, SystemConfig
        
        tables = {
            "channels": Channel,
            "accounts": Account,
            "routing_rules": RoutingRule,
            "signals": Signal,
            "trades": Trade,
            "system_config": SystemConfig,
        }
        
        counts = {}
        for name, model in tables.items():
            result = await db.execute(text(f"SELECT COUNT(*) FROM {model.__tablename__}"))
            counts[name] = result.scalar()
        
        return {
            "database_url": settings.resolved_database_url.split("@")[-1] if "@" in settings.resolved_database_url else "hidden",
            "table_counts": counts,
            "total_records": sum(counts.values()),
            "type": "postgresql"
        }
