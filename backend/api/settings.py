"""
Settings API endpoints - /settings

Provides endpoints for managing system settings stored in SystemConfig table.
Includes notification preferences, general settings, and system status.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.core.config import settings
from backend.models.db import SystemConfig
from backend.models.session import AsyncSessionLocal
from backend.services.notification_service import (
    notification_service,
    NotificationType,
    NotificationPriority,
    NotificationMessage,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/settings", tags=["settings"])


# ── Pydantic Models ───────────────────────────────────────────────────


class GeneralSettings(BaseModel):
    """General application settings."""
    auto_parse_signals: bool = True
    auto_execute_signals: bool = False
    enable_sound_notifications: bool = True
    dashboard_refresh_rate: int = 5  # seconds
    timezone: str = "UTC"


class RiskSettings(BaseModel):
    """Global risk management settings."""
    max_risk_percent: float = Field(default=2.0, ge=0.1, le=100.0)
    max_daily_drawdown_percent: float = Field(default=5.0, ge=0.1, le=100.0)
    max_concurrent_trades: int = Field(default=10, ge=1, le=100)
    default_lot_multiplier: float = Field(default=1.0, ge=0.1, le=10.0)


class NotificationPreferences(BaseModel):
    """Notification preference settings."""
    notify_signal_received: bool = True
    notify_signal_parsed: bool = False
    notify_trade_opened: bool = True
    notify_trade_closed: bool = True
    notify_trade_modified: bool = False
    notify_execution_error: bool = True
    notify_system_alert: bool = True
    notify_daily_summary: bool = False


class NotificationConfig(BaseModel):
    """Notification channel configuration."""
    telegram_bot_enabled: bool = False
    telegram_bot_token_set: bool = False
    telegram_user_id_set: bool = False
    discord_enabled: bool = False
    discord_webhook_set: bool = False


class SettingsResponse(BaseModel):
    """Complete settings response."""
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    risk: RiskSettings = Field(default_factory=RiskSettings)
    notifications: NotificationPreferences = Field(default_factory=NotificationPreferences)
    notification_config: NotificationConfig = Field(default_factory=NotificationConfig)


class SettingsUpdateRequest(BaseModel):
    """Request body for updating settings."""
    general: Optional[GeneralSettings] = None
    risk: Optional[RiskSettings] = None
    notifications: Optional[NotificationPreferences] = None


class SystemStatusResponse(BaseModel):
    """System health and status response."""
    # Backend status
    status: str  # "ok" | "degraded" | "error"
    version: str
    uptime_seconds: Optional[float] = None
    
    # Database
    database: dict[str, Any]
    
    # External APIs
    telegram: dict[str, Any]
    ctrader: dict[str, Any]
    metaapi: dict[str, Any]
    gemini: dict[str, Any]
    
    # Notifications
    notifications: dict[str, Any]
    
    # WebSocket
    ws_clients: int


class TestNotificationRequest(BaseModel):
    """Request to send a test notification."""
    channel: str = "telegram"  # "telegram" | "discord" | "all"


# ── Helper Functions ───────────────────────────────────────────────────


async def get_setting(db: AsyncSession, key: str, default: Any = None) -> Any:
    """Get a setting value from SystemConfig."""
    result = await db.execute(
        select(SystemConfig).where(SystemConfig.key == key)
    )
    config = result.scalar_one_or_none()
    if config:
        return config.value
    return default


async def set_setting(db: AsyncSession, key: str, value: Any) -> None:
    """Set a setting value in SystemConfig."""
    result = await db.execute(
        select(SystemConfig).where(SystemConfig.key == key)
    )
    config = result.scalar_one_or_none()
    
    if config:
        config.value = value
        config.updated_at = datetime.now(timezone.utc)
    else:
        config = SystemConfig(key=key, value=value)
        db.add(config)
    
    await db.commit()


async def get_all_settings(db: AsyncSession) -> dict[str, Any]:
    """Get all settings from SystemConfig as a dictionary."""
    result = await db.execute(select(SystemConfig))
    configs = result.scalars().all()
    return {config.key: config.value for config in configs}


# ── Endpoints ───────────────────────────────────────────────────────────


@router.get("", response_model=SettingsResponse)
async def get_settings(_user=Depends(require_auth)):
    """
    Get all system settings.
    
    Returns general settings, risk settings, and notification preferences.
    """
    async with AsyncSessionLocal() as db:
        all_settings = await get_all_settings(db)
    
    # Parse general settings
    general_data = all_settings.get("general", {})
    general = GeneralSettings(
        auto_parse_signals=general_data.get("auto_parse_signals", settings.AUTO_PARSE_SIGNALS),
        auto_execute_signals=general_data.get("auto_execute_signals", settings.AUTO_EXECUTE_SIGNALS),
        enable_sound_notifications=general_data.get("enable_sound_notifications", True),
        dashboard_refresh_rate=general_data.get("dashboard_refresh_rate", 5),
        timezone=general_data.get("timezone", "UTC"),
    )
    
    # Parse risk settings
    risk_data = all_settings.get("risk", {})
    risk = RiskSettings(
        max_risk_percent=risk_data.get("max_risk_percent", settings.MAX_RISK_PERCENT),
        max_daily_drawdown_percent=risk_data.get("max_daily_drawdown_percent", settings.MAX_DAILY_DRAWDOWN_PERCENT),
        max_concurrent_trades=risk_data.get("max_concurrent_trades", settings.MAX_CONCURRENT_TRADES),
        default_lot_multiplier=risk_data.get("default_lot_multiplier", 1.0),
    )
    
    # Parse notification preferences
    notif_data = all_settings.get("notifications", {})
    notifications = NotificationPreferences(
        notify_signal_received=notif_data.get("notify_signal_received", True),
        notify_signal_parsed=notif_data.get("notify_signal_parsed", False),
        notify_trade_opened=notif_data.get("notify_trade_opened", True),
        notify_trade_closed=notif_data.get("notify_trade_closed", True),
        notify_trade_modified=notif_data.get("notify_trade_modified", False),
        notify_execution_error=notif_data.get("notify_execution_error", True),
        notify_system_alert=notif_data.get("notify_system_alert", True),
        notify_daily_summary=notif_data.get("notify_daily_summary", False),
    )
    
    # Update notification service preferences
    notification_service.update_preferences(notifications.model_dump())
    
    # Notification config (from environment)
    notification_config = NotificationConfig(
        telegram_bot_enabled=bool(settings.ADMIN_TG_BOT_TOKEN and settings.ADMIN_TG_USER_ID),
        telegram_bot_token_set=bool(settings.ADMIN_TG_BOT_TOKEN),
        telegram_user_id_set=bool(settings.ADMIN_TG_USER_ID),
        discord_enabled=bool(settings.DISCORD_WEBHOOK_URL),
        discord_webhook_set=bool(settings.DISCORD_WEBHOOK_URL),
    )
    
    return SettingsResponse(
        general=general,
        risk=risk,
        notifications=notifications,
        notification_config=notification_config,
    )


@router.put("", response_model=SettingsResponse)
async def update_settings(
    request: SettingsUpdateRequest,
    _user=Depends(require_auth),
):
    """
    Update system settings.
    
    Only provided fields will be updated. Others remain unchanged.
    """
    async with AsyncSessionLocal() as db:
        # Get current settings
        all_settings = await get_all_settings(db)
        
        # Update general settings
        if request.general:
            general_data = all_settings.get("general", {})
            general_data.update(request.general.model_dump(exclude_unset=True))
            await set_setting(db, "general", general_data)
        
        # Update risk settings
        if request.risk:
            risk_data = all_settings.get("risk", {})
            risk_data.update(request.risk.model_dump(exclude_unset=True))
            await set_setting(db, "risk", risk_data)
        
        # Update notification preferences
        if request.notifications:
            notif_data = all_settings.get("notifications", {})
            notif_data.update(request.notifications.model_dump(exclude_unset=True))
            await set_setting(db, "notifications", notif_data)
            
            # Update notification service preferences
            notification_service.update_preferences(notif_data)
        
        # Reload settings
        all_settings = await get_all_settings(db)
    
    # Return updated settings
    return await get_settings(_user)


@router.get("/status", response_model=SystemStatusResponse)
async def get_system_status(_user=Depends(require_auth)):
    """
    Get comprehensive system status.
    
    Includes health of all components: database, Telegram, brokers, AI, notifications.
    """
    from sqlalchemy import text
    from backend.models.session import engine
    from backend.services.telegram_listener import telegram_service
    from backend.services.ctrader_executor import ctrader_manager
    from backend.services.mt_executor import metaapi_manager
    from backend.api.ws import ws_manager
    
    # Check database
    db_status = "offline"
    db_info = {}
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version(), current_database()"))
            version, db_name = result.one()
            db_info = {"version": version.split(",")[0], "database": db_name}
            db_status = "online"
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        db_status = "error"
        db_info = {"error": str(e)}
    
    # Get executor counts
    ctrader_count = 0
    metaapi_count = 0
    try:
        ctrader_count = len(getattr(ctrader_manager, "_executors", {}))
    except Exception:
        pass
    try:
        metaapi_count = len(getattr(metaapi_manager, "_executors", {}))
    except Exception:
        pass
    
    # Determine overall status
    status = "ok"
    if db_status == "error":
        status = "error"
    elif not telegram_service.connected:
        status = "degraded"
    
    return SystemStatusResponse(
        status=status,
        version="1.0.0",
        database={
            "type": "postgresql",
            "status": db_status,
            "info": db_info,
        },
        telegram={
            "connected": telegram_service.connected,
            "status": "connected" if telegram_service.connected else "disconnected",
            "api_configured": bool(settings.TG_API_ID and settings.TG_API_HASH),
            "session_available": bool(settings.TG_SESSION_STRING),
        },
        ctrader={
            "connected": ctrader_count > 0,
            "status": "connected" if ctrader_count > 0 else "disconnected",
            "accounts": ctrader_count,
        },
        metaapi={
            "connected": metaapi_count > 0,
            "status": "connected" if metaapi_count > 0 else "disconnected",
            "accounts": metaapi_count,
        },
        gemini={
            "configured": bool(settings.GEMINI_API_KEY),
            "status": "configured" if settings.GEMINI_API_KEY else "not_configured",
        },
        notifications=notification_service.get_status(),
        ws_clients=ws_manager.active_count,
    )


@router.post("/test-notification")
async def send_test_notification(
    request: TestNotificationRequest,
    _user=Depends(require_auth),
):
    """
    Send a test notification.
    
    Tests the notification configuration by sending a test message.
    """
    if not notification_service.is_enabled:
        raise HTTPException(
            status_code=400,
            detail="No notification channels configured. Set ADMIN_TG_BOT_TOKEN and ADMIN_TG_USER_ID for Telegram, or DISCORD_WEBHOOK_URL for Discord."
        )
    
    notification = NotificationMessage(
        type=NotificationType.SYSTEM_ALERT,
        title="Test Notification",
        message="This is a test notification from TG Copier Pro. If you received this, your notification settings are working correctly!",
        priority=NotificationPriority.NORMAL,
    )
    
    results = {"telegram": None, "discord": None}
    
    if request.channel in ("telegram", "all") and notification_service.is_telegram_configured:
        results["telegram"] = await notification_service._send_telegram(notification)
    
    if request.channel in ("discord", "all") and notification_service.is_discord_configured:
        results["discord"] = await notification_service._send_discord(notification)
    
    success = any(v is True for v in results.values())
    
    return {
        "success": success,
        "results": results,
        "message": "Test notification sent successfully" if success else "Failed to send test notification",
    }


@router.get("/notification-status")
async def get_notification_status(_user=Depends(require_auth)):
    """
    Get detailed notification service status.
    
    Returns configuration status and preferences for all notification channels.
    """
    return notification_service.get_status()


@router.post("/notification-preferences")
async def update_notification_preferences(
    preferences: NotificationPreferences,
    _user=Depends(require_auth),
):
    """
    Update notification preferences.
    
    Updates which event types trigger notifications.
    """
    async with AsyncSessionLocal() as db:
        await set_setting(db, "notifications", preferences.model_dump())
    
    # Update notification service
    notification_service.update_preferences(preferences.model_dump())
    
    return {
        "success": True,
        "message": "Notification preferences updated",
        "preferences": preferences,
    }
