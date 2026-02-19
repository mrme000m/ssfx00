"""
Broker Configuration API
"""
from fastapi import APIRouter, Depends

from backend.api.deps import require_auth
from backend.services.broker_config import validate_broker_config, auto_configure_brokers

router = APIRouter(prefix="/brokers", tags=["brokers"], dependencies=[Depends(require_auth)])


@router.get("/config-status")
async def get_broker_config_status():
    """
    Get broker configuration status from .env and database.
    
    Returns validation status for each broker type.
    """
    return await validate_broker_config()


@router.post("/auto-configure")
async def trigger_auto_configure():
    """
    Manually trigger auto-configuration of brokers from .env.
    
    Useful if credentials were updated in .env after startup.
    """
    results = await auto_configure_brokers()
    return {
        "success": any(r["configured"] for r in results.values()),
        "results": results,
    }
