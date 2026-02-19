"""
Pydantic request / response schemas.

Shapes are designed to match the frontend's TypeScript types
(frontend/src/types/index.ts) and the
API client (src/services/api.ts).
"""

from __future__ import annotations

from datetime import datetime
import enum
from typing import Any

from pydantic import BaseModel, Field


# ── Auth ─────────────────────────────────────────────


class LoginRequest(BaseModel):
    """Login credentials for JWT authentication."""
    username: str = Field(..., description="Admin username", example="admin")
    password: str = Field(..., description="Admin password", example="yourpassword")
    
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "username": "admin",
                    "password": "securepassword123"
                }
            ]
        }
    }


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ── Channel ──────────────────────────────────────────


class ChannelCreate(BaseModel):
    tg_channel_id: str
    name: str = ""
    is_enabled: bool = True
    lot_multiplier: float = 1.0
    symbol_filter: str = ""
    cooldown_min: int = 0


class ChannelUpdate(BaseModel):
    name: str | None = None
    is_enabled: bool | None = None
    lot_multiplier: float | None = None
    symbol_filter: str | None = None
    cooldown_min: int | None = None


class ChannelOut(BaseModel):
    id: int
    tg_channel_id: str
    name: str
    is_enabled: bool
    lot_multiplier: float
    symbol_filter: str
    cooldown_min: int
    last_signal_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Account ──────────────────────────────────────────


class AccountCreate(BaseModel):
    """Create a new trading account."""
    type: str = Field(..., description="Broker type: ctrader, mt4, or mt5", example="ctrader")
    label: str = Field("", description="Human-readable account label", example="My cTrader Demo")
    credentials: dict[str, Any] = Field(
        default_factory=dict, 
        description="Broker-specific credentials (encrypted on storage)",
        example={
            "client_id": "your_client_id",
            "client_secret": "your_client_secret",
            "access_token": "your_access_token",
            "account_id": "12345678",
            "host_type": "demo"
        }
    )
    is_active: bool = Field(True, description="Activate account immediately")
    
    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "type": "ctrader",
                    "label": "My cTrader Demo",
                    "credentials": {
                        "client_id": "7_5az7pj935owsss8kgokcco84wc8osk0g0gksow0ow4s4ocwwgc",
                        "client_secret": "49pj935owsss8kgokcco84wc8osk0g0gksow0ow4s4ocwwgc",
                        "access_token": "Ct7pj935owsss8kgokcco84wc8osk0g0gksow0ow4s4ocwwgc",
                        "account_id": "12345678",
                        "host_type": "demo"
                    },
                    "is_active": True
                }
            ]
        }
    }


class AccountUpdate(BaseModel):
    label: str | None = None
    credentials: dict[str, Any] | None = None
    is_active: bool | None = None


class AccountOut(BaseModel):
    id: int
    type: str
    label: str
    is_active: bool
    balance: float | None = None
    equity: float | None = None
    margin: float | None = None
    free_margin: float | None = None
    currency: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Routing Rule ─────────────────────────────────────


class RoutingRuleCreate(BaseModel):
    channel_id: int
    account_id: int
    lot_multiplier_override: float | None = None
    is_enabled: bool = True


class RoutingRuleOut(BaseModel):
    id: int
    channel_id: int
    account_id: int
    lot_multiplier_override: float | None = None
    is_enabled: bool
    created_at: datetime

    # Joined info (optional enrichment)
    channel_name: str | None = None
    account_label: str | None = None

    model_config = {"from_attributes": True}


# ── Signal ───────────────────────────────────────────


class SignalOut(BaseModel):
    id: int
    channel_id: int | None = None
    channel_name: str = ""
    received_at: datetime
    raw_text: str = ""
    telegram_message_id: int | None = None
    telegram_reply_to_message_id: int | None = None
    is_edit: bool = False
    edited_at: datetime | None = None
    message_intent: str | None = None
    update_type: str | None = None
    parent_signal_id: int | None = None
    correlation_note: str | None = None
    parsed_json: dict[str, Any] | None = None
    status: str
    confidence: float | None = None
    error_message: str | None = None

    model_config = {"from_attributes": True}


class SignalExecuteRequest(BaseModel):
    """Body for POST /signals/{id}/execute (manual execution)."""
    account_id: int | None = None  # optional target account
    overrides: dict[str, Any] | None = None


# ── Trade ────────────────────────────────────────────


class TradeOut(BaseModel):
    id: int
    signal_id: int | None = None
    account_id: int | None = None
    symbol: str
    direction: str
    volume: float
    entry_price: float | None = None
    exit_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    broker_position_id: str | None = None
    open_time: datetime | None = None
    close_time: datetime | None = None
    pnl: float | None = None
    status: str
    comment: str | None = None
    error_message: str | None = None

    model_config = {"from_attributes": True}


class TradeCloseRequest(BaseModel):
    volume: float | None = None  # None = full close


class ExecutionOrderRequest(BaseModel):
    symbol: str
    direction: str  # BUY | SELL
    volume: float
    order_type: str = "MARKET"  # MARKET | LIMIT | STOP | STOP_LIMIT
    entry_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    comment: str = ""
    time_in_force: str | None = None
    expiration: str | None = None  # ISO datetime
    advanced_options: dict[str, Any] = Field(default_factory=dict)


class ExecutionOrderModifyRequest(BaseModel):
    limit_price: float | None = None
    stop_price: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    time_in_force: str | None = None
    expiration: str | None = None  # ISO datetime
    advanced_options: dict[str, Any] = Field(default_factory=dict)


class ExecutionPositionCloseRequest(BaseModel):
    volume: float | None = None


class PriceQuoteOut(BaseModel):
    symbol: str
    bid: float | None = None
    ask: float | None = None
    last: float | None = None
    spread: float | None = None
    account_id: int
    account_db_id: int
    timestamp: str
    error: str | None = None


# ── Dashboard ────────────────────────────────────────


class DashboardStats(BaseModel):
    total_trades: int = 0
    win_rate: float = 0.0
    total_pnl: float = 0.0
    net_pnl: float = 0.0
    active_trades: int = 0
    total_signals: int = 0
    executed_signals: int = 0
    failed_signals: int = 0


# ── Telegram Session ─────────────────────────────────


class TelegramSessionStartRequest(BaseModel):
    phone: str
    api_id: str
    api_hash: str


class TelegramSessionStartResponse(BaseModel):
    session_id: str


class TelegramSessionVerifyRequest(BaseModel):
    session_id: str
    code: str


class TelegramSession2FARequest(BaseModel):
    password: str


class TelegramStatusResponse(BaseModel):
    connected: bool
    phone: str | None = None


# ── WebSocket Events ─────────────────────────────────


class WSMessage(BaseModel):
    type: str
    data: dict[str, Any] = Field(default_factory=dict)
    timestamp: str = ""


# ── Activity Logs ───────────────────────────────────


class ActivityLogStatus(str, enum.Enum):
    EXECUTED = "executed"
    SKIPPED = "skipped"
    ERROR = "error"
    INFO = "info"


class ActivityLogSource(str, enum.Enum):
    ALL = "all"
    SIGNAL = "signal"
    TRADE = "trade"
    ACCOUNT = "account"


class ActivityLogEventType(str, enum.Enum):
    SIGNAL_RECEIVED = "signal_received"
    TRADE_OPENED = "trade_opened"
    TRADE_CLOSED = "trade_closed"
    ACCOUNT_SEEN = "account_seen"


class ActivityLogOut(BaseModel):
    id: str
    source: ActivityLogSource
    event_type: ActivityLogEventType
    timestamp: datetime
    status: ActivityLogStatus
    message: str

    account_id: int | None = None
    account_label: str | None = None
    signal_id: int | None = None
    trade_id: int | None = None
    symbol: str | None = None
    direction: str | None = None
