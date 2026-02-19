"""
TG Copier Pro — FastAPI application entry point.

Run with:
    uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.security import HTTPBearer

from backend.core.config import settings
from backend.services.broker_sync_scheduler import broker_sync_scheduler
from backend.core.crypto import decode_credentials_payload, encrypt_credentials
from backend.core.security import decode_access_token
from backend.models.session import init_db, AsyncSessionLocal

# Routers
from backend.api.auth import router as auth_router
from backend.api.channels import router as channels_router
from backend.api.accounts import router as accounts_router
from backend.api.accounts_risk import router as accounts_risk_router
from backend.api.routing import router as routing_router
from backend.api.signals import router as signals_router
from backend.api.trades import router as trades_router
from backend.api.positions import router as positions_router
from backend.api.prices import router as prices_router
from backend.api.execution import router as execution_router
from backend.api.symbol_diagnostics import router as symbol_diagnostics_router
from backend.api.dashboard import router as dashboard_router
from backend.api.telegram import router as telegram_router
from backend.api.brokers import router as brokers_router
from backend.api.broker_sync import router as broker_sync_router
from backend.api.risk import router as risk_router
from backend.api.position_calculator import router as calculator_router
from backend.api.risk_profile import router as risk_profile_router
from backend.api.activity_logs import router as activity_logs_router
from backend.api.system import router as system_router
from backend.api.settings import router as settings_router
from backend.api.symbol_sync import router as symbol_sync_router
from backend.api.ws import ws_manager

# Services
from backend.services.telegram_listener import telegram_service
from backend.services.notification_service import notification_service, init_notification_service, shutdown_notification_service
from backend.services.message_handler import handle_telegram_message
from backend.services.ctrader_executor import ctrader_manager
from backend.services.mt_executor import metaapi_manager
from backend.services.trade_manager import refresh_account_balances, sync_symbol_info
from backend.services.startup_initializer import run_startup
from backend.services.single_symbol_manager import get_single_symbol_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)


# ── Lifespan ─────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown hook."""
    logger.info("Starting TG Copier Pro backend …")
    await init_db()
    logger.info("Database tables ready.")
    
    # Run single-symbol startup initialization
    logger.info("\n" + "=" * 70)
    logger.info("SINGLE SYMBOL MODE INITIALIZATION")
    logger.info("=" * 70)
    startup_status = await run_startup()
    if not startup_status.get("success"):
        logger.error("⚠️  Startup initialization incomplete - some features may not work")
        if startup_status.get("errors"):
            for error in startup_status["errors"]:
                logger.error(f"   - {error}")
    logger.info("=" * 70 + "\n")
    
    # Auto-configure brokers from .env
    from backend.services.broker_config import auto_configure_brokers
    broker_results = await auto_configure_brokers()
    for broker, result in broker_results.items():
        if result["configured"]:
            logger.info("✅ %s", result["message"])
        elif result["message"]:
            logger.debug("ℹ️  %s: %s", broker, result["message"])

    # Start Telegram listener (connects if creds are configured)
    await telegram_service.start(on_message=handle_telegram_message)
    if telegram_service.connected:
        # Load subscribed channels from DB
        await _sync_channel_subscriptions()
        # Update channel names from Telegram
        await _update_channel_names()
        logger.info("Telegram listener active.")
    else:
        logger.info("Telegram listener not authenticated — use /telegram/session/start to connect.")

    # Start broker executors for active accounts
    await _start_broker_executors()

    # Initialize notification service
    await init_notification_service()
    logger.info("Notification service initialized.")

    # Start live price broadcasting
    await _start_price_broadcasting()

    # Launch periodic account balance refresh
    balance_task = asyncio.create_task(_balance_refresh_loop())

    # Start broker sync scheduler (syncs account/symbol info every 6 hours)
    await broker_sync_scheduler.start()
    logger.info("Broker sync scheduler started (auto-sync every 6 hours).")

    yield

    # Shutdown
    balance_task.cancel()
    await broker_sync_scheduler.stop()
    
    # Stop price broadcasting
    await _stop_price_broadcasting()
    
    # Shutdown notification service
    await shutdown_notification_service()
    
    await telegram_service.stop()
    await ctrader_manager.stop_all()
    await metaapi_manager.stop_all()
    logger.info("Shutting down …")


# ── App ──────────────────────────────────────────────

app = FastAPI(
    title="TG Copier Pro API",
    version="1.0.0",
    description="""
## Telegram Signal Copier - Professional Trading Automation

Automated trading system that listens to Telegram channels for trading signals 
and executes trades on cTrader, MT4, and MT5 platforms.

### Features

* 📱 **Telegram Integration** - Monitor multiple channels simultaneously
* 🤖 **AI-Powered Parsing** - Google Gemini + regex fallback for signal extraction  
* 📊 **Multi-Broker Support** - cTrader, MetaTrader 4/5 (MT4/MT5 coming soon)
* ⚡ **Real-time Updates** - WebSocket streaming for live trade updates
* 🛡️ **Risk Management** - Position sizing, daily drawdown limits, concurrent trade limits
* 📈 **Position Calculator** - Calculate lot sizes based on risk percentage
* 🔄 **Signal Replay** - Historical signal analysis and verification

### Authentication

Most endpoints require JWT authentication. Get your token from `/auth/login` and include it in requests:

```
Authorization: Bearer <your-token>
```

For WebSocket connections, append token as query parameter: `/ws?token=<your-token>`

### Getting Started

1. Login with `/auth/login` to get JWT token
2. Configure Telegram session via `/telegram/session/start`
3. Add trading accounts via `/accounts`
4. Add Telegram channels via `/channels`
5. Create routing rules via `/routing` to map channels to accounts
6. Monitor signals, trades, and performance via dashboard endpoints

### Support

- Documentation: https://github.com/yourusername/tg-copier-pro
- Issues: https://github.com/yourusername/tg-copier-pro/issues
    """,
    lifespan=lifespan,
    contact={
        "name": "TG Copier Pro Support",
        "email": "support@example.com",
    },
    license_info={
        "name": "MIT License",
        "url": "https://opensource.org/licenses/MIT",
    },
    swagger_ui_parameters={
        "persistAuthorization": True,
        "displayRequestDuration": True,
        "filter": True,
        "tryItOutEnabled": True,
    },
    openapi_tags=[
        {
            "name": "auth",
            "description": "Authentication endpoints - Login and JWT token management",
        },
        {
            "name": "accounts",
            "description": "Trading account management - cTrader, MT4, MT5 broker accounts",
        },
        {
            "name": "channels",
            "description": "Telegram channel management - Monitor signal sources",
        },
        {
            "name": "routing",
            "description": "Routing rules - Map channels to trading accounts",
        },
        {
            "name": "signals",
            "description": "Signal management - View, parse, execute, and replay trading signals",
        },
        {
            "name": "trades",
            "description": "Trade execution and monitoring - View and close active trades",
        },
        {
            "name": "positions",
            "description": "Position management - Real-time positions from broker accounts",
        },
        {
            "name": "execution",
            "description": "Direct broker execution - Low-level trading operations",
        },
        {
            "name": "risk",
            "description": "Risk management - Position sizing and risk validation",
        },
        {
            "name": "risk-profile",
            "description": "Risk profiles and presets - Pre-configured risk settings",
        },
        {
            "name": "Position Calculator",
            "description": "Position size calculator - Calculate lots from risk parameters",
        },
        {
            "name": "prices",
            "description": "Price data - Historical and current market prices",
        },
        {
            "name": "telegram",
            "description": "Telegram integration - Session management and channel search",
        },
        {
            "name": "dashboard",
            "description": "Dashboard statistics - Overview of system performance",
        },
        {
            "name": "brokers",
            "description": "Broker configuration - Auto-configure broker connections",
        },
        {
            "name": "activity-logs",
            "description": "Activity logs - System audit trail and user actions",
        },
        {
            "name": "system",
            "description": "System utilities - Health checks, database operations",
        },
        {
            "name": "settings",
            "description": "Settings management - General, risk, and notification preferences",
        },
    ],
)

# CORS – allow configured origins (frontend dev server)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Ensure unhandled errors return JSON (and still receive CORS headers)."""
    logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
    # Keep payload small; don't leak secrets.
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal Server Error",
            "path": str(request.url.path),
        },
    )

# Register REST routers
app.include_router(auth_router)
app.include_router(channels_router)
app.include_router(accounts_router)
app.include_router(accounts_risk_router)
app.include_router(routing_router)
app.include_router(signals_router)
app.include_router(trades_router)
app.include_router(positions_router)
app.include_router(prices_router)
app.include_router(execution_router)
app.include_router(symbol_diagnostics_router)
app.include_router(dashboard_router)
app.include_router(telegram_router)
app.include_router(brokers_router)
app.include_router(broker_sync_router)
app.include_router(symbol_sync_router)
app.include_router(risk_router)
app.include_router(calculator_router)
app.include_router(risk_profile_router)
app.include_router(system_router)
app.include_router(settings_router)
app.include_router(activity_logs_router)


# ── WebSocket endpoint ───────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    """
    Real-time event stream for the frontend.
    Accepts optional ?token=<jwt> for authentication.
    """
    # Optional JWT validation
    token = ws.query_params.get("token")
    if token:
        payload = decode_access_token(token)
        if payload is None:
            await ws.close(code=4001, reason="Invalid token")
            return

    await ws_manager.connect(ws)
    try:
        # Keep connection alive; read client messages if needed
        while True:
            data = await ws.receive_text()
            # Client can send pings or commands; for now just ignore
            logger.debug("WS received: %s", data[:200])
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)


# ── Health check ─────────────────────────────────────

@app.get("/health", tags=["system"])
async def health_check():
    """
    Comprehensive health check endpoint.
    Returns backend status, database info, and external API connectivity.
    """
    from sqlalchemy import text
    from backend.models.session import engine
    
    # Check database connectivity (PostgreSQL only)
    db_status = "offline"
    db_type = "postgresql"
    db_info = None
    
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version(), current_database()"))
            version, db_name = result.one()
            db_info = {"version": version.split(",")[0], "database": db_name}
            db_status = "online"
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        db_status = "error"
    
    # Check external API connections
    # Get executor counts safely
    ctrader_count = 0
    metaapi_count = 0
    try:
        ctrader_count = len(getattr(ctrader_manager, "_executors", {}))
    except Exception:
        ctrader_count = 0
    try:
        metaapi_count = len(getattr(metaapi_manager, "_executors", {}))
    except Exception:
        metaapi_count = 0
    
    external_apis = {
        "telegram": {
            "connected": telegram_service.connected,
            "status": "connected" if telegram_service.connected else "disconnected",
            "required": True,
        },
        "ctrader": {
            "connected": ctrader_count > 0,
            "status": "connected" if ctrader_count > 0 else "disconnected",
            "accounts": ctrader_count,
            "required": False,
        },
        "metaapi": {
            "connected": metaapi_count > 0,
            "status": "connected" if metaapi_count > 0 else "disconnected",
            "accounts": metaapi_count,
            "required": False,
        },
        "gemini": {
            "configured": bool(settings.GEMINI_API_KEY),
            "status": "configured" if settings.GEMINI_API_KEY else "not_configured",
            "required": True,
        },
    }
    
    # Notification service status
    notification_status = notification_service.get_status()
    
    return {
        "status": "ok",
        "version": "0.1.0",
        "ws_clients": ws_manager.active_count,
        "database": {
            "type": db_type,
            "status": db_status,
            "info": db_info,
        },
        "external_apis": external_apis,
        "notifications": notification_status,
        "telegram_connected": telegram_service.connected,  # Backwards compatibility
    }


# ── Helpers ──────────────────────────────────────────

async def _update_channel_names() -> None:
    """Fetch real channel names from Telegram for better UI display."""
    from backend.services.telegram_listener import telegram_service
    from sqlalchemy import select
    from backend.models.db import Channel
    
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Channel))
        channels = result.scalars().all()
        
        for channel in channels:
            # Skip if already has a proper name
            if not channel.name.startswith("Channel "):
                continue
                
            try:
                entity = await telegram_service._client.get_entity(int(channel.tg_channel_id))
                if hasattr(entity, 'title'):
                    channel.name = entity.title
                    logger.info(f"Updated channel {channel.tg_channel_id} name: {channel.name}")
            except Exception as e:
                logger.debug(f"Could not fetch name for channel {channel.tg_channel_id}: {e}")
        
        await db.commit()


async def _sync_channel_subscriptions() -> None:
    """
    Sync channels from TG_CHANNELS env var to DB, then subscribe to all enabled channels.
    This allows channels to be defined in .env without manual database entry.
    """
    from sqlalchemy import select
    from backend.models.db import Channel

    async with AsyncSessionLocal() as db:
        # Get channels from .env (TG_CHANNELS)
        env_channels = settings.get_telegram_channels()
        
        if env_channels:
            logger.info("Found %d channel(s) in TG_CHANNELS: %s", len(env_channels), env_channels)
            
            # Add any new channels from .env to database
            for channel_id in env_channels:
                # Check if channel already exists
                result = await db.execute(
                    select(Channel).where(Channel.tg_channel_id == channel_id)
                )
                existing = result.scalar_one_or_none()
                
                if not existing:
                    # Create new channel entry
                    new_channel = Channel(
                        tg_channel_id=channel_id,
                        name=f"Channel {channel_id}",  # Will be updated when first message arrives
                        is_enabled=True,
                    )
                    db.add(new_channel)
                    logger.info("Added new channel from TG_CHANNELS: %s", channel_id)
                elif not existing.is_enabled:
                    # Enable if it was disabled
                    existing.is_enabled = True
                    logger.info("Re-enabled channel from TG_CHANNELS: %s", channel_id)
            
            await db.commit()
        
        # Load all enabled channels from DB (includes both .env and manually added ones)
        result = await db.execute(
            select(Channel.tg_channel_id).where(Channel.is_enabled == True)  # noqa: E712
        )
        channel_ids = [row[0] for row in result.all()]
    
    await telegram_service.subscribe_channels(channel_ids)
    logger.info("Synced %d channel subscriptions from DB.", len(channel_ids))


async def _start_broker_executors() -> None:
    """Start executor instances for all active broker accounts in the DB."""
    from sqlalchemy import select
    from backend.models.db import Account, AccountType

    account_credentials: dict[int, dict[str, Any]] = {}
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Account).where(Account.is_active == True))  # noqa: E712
        accounts = list(result.scalars().all())
        for acct in accounts:
            credentials, encrypted = decode_credentials_payload(acct.credentials_json or "")
            if not encrypted:
                acct.credentials_json = encrypt_credentials(credentials)
            account_credentials[acct.id] = credentials
        await db.commit()

    for acct in accounts:
        creds = account_credentials.get(acct.id, {})
        try:
            if acct.type == AccountType.CTRADER:
                await ctrader_manager.start_account(acct.id, creds)
                logger.info("Started cTrader executor for account %d (%s).", acct.id, acct.label)
                # Sync symbol info from broker once connected
                asyncio.create_task(sync_symbol_info(acct.id))
            elif acct.type in (AccountType.MT4, AccountType.MT5):
                await metaapi_manager.start_account(acct.id, creds)
                logger.info("Started MetaAPI executor for account %d (%s).", acct.id, acct.label)
                # Sync symbol info from broker once connected
                asyncio.create_task(sync_symbol_info(acct.id))

        except Exception as e:
            # Check if it's a credentials error - if so, deactivate the account
            if "Missing cTrader credentials" in str(e) or "Missing MetaAPI credentials" in str(e):
                logger.warning(
                    "Deactivating account %d (%s) due to missing credentials: %s",
                    acct.id, acct.label, str(e)
                )
                async with AsyncSessionLocal() as db:
                    # Re-fetch the account to attach to the new session
                    result = await db.execute(select(Account).where(Account.id == acct.id))
                    acct_to_deactivate = result.scalar_one()
                    acct_to_deactivate.is_active = False
                    await db.commit()
                    logger.info("Deactivated account %d (%s) due to missing credentials", acct.id, acct.label)
            else:
                logger.exception("Failed to start executor for account %d (%s)", acct.id, acct.label)


async def _balance_refresh_loop() -> None:
    """Periodically refresh account balances (every 60s)."""
    while True:
        try:
            await asyncio.sleep(60)
            await refresh_account_balances()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Error in balance refresh loop")


async def _start_price_broadcasting() -> None:
    """Initialize and start live price broadcasting."""
    from backend.services.live_price_fetcher import live_price_fetcher
    from backend.services.price_broadcaster import start_price_broadcasting, subscribe_to_symbol
    from backend.services.ctrader_price_streamer import ctrader_price_streamer
    from backend.models.db import Account, AccountType
    from sqlalchemy import select
    
    try:
        logger.info("Initializing live price broadcasting...")
        
        # Get first active account for price fetching
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Account).where(Account.is_active == True).limit(1)  # noqa: E712
            )
            account = result.scalar_one_or_none()
            
            if account:
                logger.info(f"Initializing price fetcher with account: {account.label}")
                
                if account.type == AccountType.CTRADER:
                    await live_price_fetcher.initialize(ctrader_account_id=account.id)
                    
                    # Start the event-driven price streamer for cTrader
                    # This provides real-time price updates via WebSocket
                    await ctrader_price_streamer.start()
                    logger.info("cTrader price streamer started")
                    
                elif account.type in (AccountType.MT4, AccountType.MT5):
                    await live_price_fetcher.initialize(metaapi_account_id=account.id)
                
                # Subscribe to common symbols
                common_symbols = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "XAGUSD"]
                for symbol in common_symbols:
                    await subscribe_to_symbol(symbol)
                    logger.info(f"Subscribed to {symbol} for live prices")
                
                # Start price broadcasting (polling fallback)
                await start_price_broadcasting()
                logger.info("✅ Price broadcasting started")
            else:
                logger.warning("No active accounts found - price broadcasting disabled")
                
    except Exception as e:
        logger.error(f"Failed to initialize price services: {e}")
        logger.warning("Continuing without live price updates")


async def _stop_price_broadcasting() -> None:
    """Stop price broadcasting service."""
    from backend.services.price_broadcaster import stop_price_broadcasting
    from backend.services.ctrader_price_streamer import ctrader_price_streamer
    
    try:
        await stop_price_broadcasting()
        logger.info("✅ Price broadcasting stopped")
    except Exception as e:
        logger.error(f"Error stopping price broadcaster: {e}")
    
    # Stop the event-driven price streamer
    try:
        await ctrader_price_streamer.stop()
        logger.info("✅ cTrader price streamer stopped")
    except Exception as e:
        logger.error(f"Error stopping price streamer: {e}")
