"""
Application configuration loaded from environment variables.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings
from pydantic import Field


def _default_env_file() -> str:
    """Resolve the repo-root .env (../.. from backend/core)."""
    root_dir = _repo_root()
    return str(root_dir / ".env")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _normalize_postgres_async_url(url: str) -> str:
    value = (url or "").strip()
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql+asyncpg://", 1)
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+asyncpg://", 1)
    return value


def _to_sync_db_url(url: str) -> str:
    value = (url or "").strip()
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql://", 1)
    if value.startswith("postgresql+asyncpg://"):
        return value.replace("postgresql+asyncpg://", "postgresql://", 1)
    return value


class Settings(BaseSettings):
    """Global application settings – sourced from .env or environment."""

    # ── App ──────────────────────────────────────
    SECRET_KEY: str = "change-me-to-a-long-random-string"
    DATABASE_URL: str = ""  # e.g., postgresql+asyncpg://user:password@localhost/dbname
    POSTGRES_URI: str = ""  # Preferred Postgres runtime URI if present (Supabase style)
    DIRECT_URL: str = ""  # For PostgreSQL migrations (non-pooled connection)
    ADMIN_USERNAME: str = "admin"
    ADMIN_PASSWORD: str = "changeme"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours
    ALGORITHM: str = "HS256"
    CREDENTIALS_ENCRYPTION_KEY: str = ""
    SQLITE_DEV_URL: str = "sqlite+aiosqlite:///./backend/dev.db"

    # ── Telegram (Telethon) ──────────────────────
    TG_API_ID: str = ""
    TG_API_HASH: str = ""
    TG_SESSION_STRING: str = ""
    TG_PHONE: str = ""  # optional: phone number for auto-login OTP flow
    TG_AUTO_LOGIN: bool = False  # if true and TG_PHONE is set, send OTP on startup when not authorized
    TG_CHANNELS: str = ""  # comma-separated list of channel IDs to monitor (e.g., "-1001661400724,-1002345678901")

    # ── Single Symbol Mode ──────────────────────────
    TRADING_SYMBOL: str = "EURUSD"  # Single instrument to trade (e.g., EURUSD, XAUUSD, US30)
    SKIP_NON_CONFIGURED_SYMBOLS: bool = True  # Ignore signals for symbols not matching TRADING_SYMBOL

    # ── Gemini ───────────────────────────────────
    GEMINI_API_KEY: str = ""
    AUTO_PARSE_SIGNALS: bool = True  # Auto-parse new signals (Gemini if configured, else regex)
    AUTO_EXECUTE_SIGNALS: bool = True  # Auto-execute parsed signals via Trade Manager

    # ── Vertex AI (service account JSON or API key) ─────────
    # Use this to run Gemini models via Vertex AI quotas instead of API-key Gemini.
    # Authentication methods:
    #   1. API Key (simpler): Set VERTEX_API_KEY
    #   2. Service Account: Set VERTEX_SERVICE_ACCOUNT_FILE (or GOOGLE_APPLICATION_CREDENTIALS)
    VERTEX_API_KEY: str = ""  # API key for Vertex AI (simpler auth)
    VERTEX_PROJECT_ID: str = ""
    VERTEX_LOCATION: str = ""  # e.g. us-central1
    VERTEX_MODEL: str = ""  # e.g. gemini-2.0-flash, gemini-2.5-flash-lite (set explicitly)
    VERTEX_SERVICE_ACCOUNT_FILE: str = ""  # Path to service-account key JSON (alternative to API key)

    # ── cTrader (ctc) ────────────────────────────
    CTRADER_CLIENT_ID: str = ""
    CTRADER_CLIENT_SECRET: str = ""
    CTRADER_ACCESS_TOKEN: str = ""
    CTRADER_ACCOUNT_ID: str = ""
    CTRADER_HOST_TYPE: str = "demo"

    # ── MetaAPI ──────────────────────────────────
    META_API_TOKEN: str = ""
    META_API_ACCOUNT_ID: str = ""

    # ── Risk ─────────────────────────────────────
    MAX_RISK_PERCENT: float = 2.0
    MAX_DAILY_DRAWDOWN_PERCENT: float = 5.0
    MAX_CONCURRENT_TRADES: int = 10

    # ── Notifications ────────────────────────────
    ADMIN_TG_BOT_TOKEN: str = ""
    ADMIN_TG_USER_ID: str = ""
    DISCORD_WEBHOOK_URL: str = ""

    # ── CORS ─────────────────────────────────────
    CORS_ORIGINS: list[str] = Field(
        default=["http://localhost:5173", "http://localhost:3000"]
    )

    model_config = {
        # Load env vars from repo-root .env by default.
        # Can be overridden via ENV_FILE=/path/to/.env
        "env_file": os.getenv("ENV_FILE", _default_env_file()),
        "env_file_encoding": "utf-8",
        "extra": "ignore",
    }

    def get_telegram_channels(self) -> list[str]:
        """Parse TG_CHANNELS into a list of channel IDs."""
        if not self.TG_CHANNELS:
            return []
        
        # Split by comma and clean up whitespace
        channels = [ch.strip() for ch in self.TG_CHANNELS.split(",") if ch.strip()]
        return channels

    def validate_telegram_config(self) -> list[str]:
        """Validate Telegram configuration and return list of warnings/errors."""
        warnings = []
        
        if not self.TG_API_ID or not self.TG_API_HASH:
            warnings.append("TG_API_ID and TG_API_HASH are required for Telegram integration")
        
        if self.TG_AUTO_LOGIN and not self.TG_PHONE:
            warnings.append("TG_AUTO_LOGIN is enabled but TG_PHONE is not set")
        
        if self.TG_AUTO_LOGIN and not self.TG_SESSION_STRING:
            warnings.append("TG_AUTO_LOGIN is enabled - OTP will be requested on startup for phone: " + self.TG_PHONE)
        
        # Validate channel IDs format
        channels = self.get_telegram_channels()
        if channels:
            invalid_channels = []
            for ch in channels:
                # Channel IDs should be numeric (can start with -)
                if not ch.lstrip('-').isdigit():
                    invalid_channels.append(ch)
            
            if invalid_channels:
                warnings.append(f"Invalid channel IDs in TG_CHANNELS: {', '.join(invalid_channels)}")
        
        return warnings

    def validate_notifications_config(self) -> list[str]:
        """Validate notification configuration and return list of warnings."""
        warnings = []
        
        if not self.ADMIN_TG_BOT_TOKEN:
            warnings.append("ADMIN_TG_BOT_TOKEN not set - admin notifications disabled")
        
        if not self.ADMIN_TG_USER_ID:
            warnings.append("ADMIN_TG_USER_ID not set - admin notifications disabled")
        
        return warnings
    
    def validate_vertex_ai_mandatory(self) -> tuple[bool, list[str]]:
        """
        Validate that Vertex AI is properly configured.
        
        Vertex AI is MANDATORY for signal lifecycle management.
        
        Returns:
            Tuple of (is_valid, list_of_errors)
        """
        errors = []
        
        project = (self.VERTEX_PROJECT_ID or "").strip()
        location = (self.VERTEX_LOCATION or "").strip()
        api_key = (self.VERTEX_API_KEY or "").strip()
        sa_file = (self.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        
        if not project:
            errors.append("VERTEX_PROJECT_ID is required (Vertex AI is MANDATORY)")
        
        if not location:
            errors.append("VERTEX_LOCATION is required (Vertex AI is MANDATORY)")
        
        if not api_key and not sa_file:
            errors.append(
                "Vertex AI authentication required: set either VERTEX_API_KEY "
                "or VERTEX_SERVICE_ACCOUNT_FILE (Vertex AI is MANDATORY)"
            )
        
        is_valid = len(errors) == 0 and bool(project and location and (api_key or sa_file))
        
        return is_valid, errors
    
    @property
    def vertex_ai_configured(self) -> bool:
        """Check if Vertex AI is properly configured."""
        is_valid, _ = self.validate_vertex_ai_mandatory()
        return is_valid

    def get_config_status(self) -> dict[str, dict[str, Any]]:
        """Get a summary of all configuration statuses."""
        return {
            "telegram": {
                "api_configured": bool(self.TG_API_ID and self.TG_API_HASH),
                "session_available": bool(self.TG_SESSION_STRING),
                "auto_login_enabled": self.TG_AUTO_LOGIN,
                "phone_set": bool(self.TG_PHONE),
                "warnings": self.validate_telegram_config(),
            },
            "notifications": {
                "bot_configured": bool(self.ADMIN_TG_BOT_TOKEN),
                "user_configured": bool(self.ADMIN_TG_USER_ID),
                "discord_configured": bool(self.DISCORD_WEBHOOK_URL),
                "warnings": self.validate_notifications_config(),
            },
            "ai": {
                "gemini_configured": bool(self.GEMINI_API_KEY),
                "vertex_configured": self.vertex_ai_configured,
                "vertex_api_key_configured": bool((self.VERTEX_API_KEY or "").strip()),
                "vertex_service_account_configured": bool(
                    (self.VERTEX_SERVICE_ACCOUNT_FILE or "").strip()
                    or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
                ),
                "vertex_errors": self.validate_vertex_ai_mandatory()[1],
            },
            "database": {
                "type": self.database_backend,
                "url_set": bool(self.resolved_database_url),
                "configured_runtime_url": self.resolved_database_url,
                "configured_migration_url": self.resolved_direct_url,
                "direct_url_set": bool(self.DIRECT_URL),
                "sqlite_dev_url": self.SQLITE_DEV_URL,
            },
        }

    @property
    def resolved_database_url(self) -> str:
        """
        Runtime DB URL with deterministic precedence:
        1) POSTGRES_URI (if present)
        2) DATABASE_URL (must point to PostgreSQL)
        3) SQLITE_DEV_URL as a dev-friendly fallback
        """
        postgres_candidate = (self.POSTGRES_URI or "").strip()
        if postgres_candidate:
            return _normalize_postgres_async_url(postgres_candidate)

        database_candidate = (self.DATABASE_URL or "").strip()
        if database_candidate.startswith(("postgresql://", "postgresql+asyncpg://", "postgres://")):
            return _normalize_postgres_async_url(database_candidate)

        sqlite_candidate = (self.SQLITE_DEV_URL or "").strip()
        if sqlite_candidate:
            return sqlite_candidate

        return ""

    @property
    def resolved_direct_url(self) -> str:
        """Migration URL for Alembic (sync driver)."""
        direct = (self.DIRECT_URL or "").strip()
        if direct:
            return _to_sync_db_url(direct)
        return _to_sync_db_url(self.resolved_database_url)

    @property
    def database_backend(self) -> str:
        url = (self.resolved_database_url or "").lower()
        if url.startswith("postgresql"):
            return "postgresql"
        if url.startswith("sqlite"):
            return "sqlite"
        return "unknown"

    @property
    def is_postgres(self) -> bool:
        return self.resolved_database_url.startswith("postgresql")

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")


# Singleton – import `settings` wherever needed
settings = Settings()

# Log configuration warnings on import
import logging
logger = logging.getLogger(__name__)

# Validate SECRET_KEY strength
if len(settings.SECRET_KEY) < 32:
    logger.error("❌ CRITICAL: SECRET_KEY must be at least 32 characters long (current: %d)", len(settings.SECRET_KEY))
    raise ValueError(
        f"SECRET_KEY is too weak ({len(settings.SECRET_KEY)} characters). "
        "Must be at least 32 characters for production security. "
        "Generate a strong key: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

if settings.SECRET_KEY == "change-me-to-a-long-random-string":
    logger.error("❌ CRITICAL: SECRET_KEY is set to default value - CHANGE IT!")
    raise ValueError(
        "SECRET_KEY must be changed from the default value. "
        "Generate a strong key: python -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

logger.info("✅ SECRET_KEY validated (%d characters)", len(settings.SECRET_KEY))

tg_warnings = settings.validate_telegram_config()
if tg_warnings:
    for warning in tg_warnings:
        logger.warning("Config: %s", warning)

notif_warnings = settings.validate_notifications_config()
if notif_warnings:
    for warning in notif_warnings:
        logger.warning("Config: %s", warning)

# Validate MANDATORY Vertex AI configuration
vertex_valid, vertex_errors = settings.validate_vertex_ai_mandatory()
if vertex_valid:
    logger.info("✅ Vertex AI configuration validated (mandatory)")
else:
    logger.error("❌ CRITICAL: Vertex AI is MANDATORY but not properly configured:")
    for error in vertex_errors:
        logger.error("   - %s", error)
    logger.error("Signal lifecycle management will FAIL until Vertex AI is configured.")
