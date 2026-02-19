"""
SQLAlchemy ORM models for TG Copier Pro.

Tables:
  - channels      Telegram channels being monitored
  - accounts      Broker accounts (cTrader / MT4 / MT5)
  - routing_rules Channel → Account mapping
  - signals       Raw + parsed signal messages
  - trades        Execution records linked to signals
  - system_config Runtime key-value configuration
"""

from __future__ import annotations

import enum
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    """Shared base for all models."""
    pass


# ── Enums ────────────────────────────────────────────


class AccountType(str, enum.Enum):
    CTRADER = "ctrader"
    MT4 = "mt4"
    MT5 = "mt5"


class SignalStatus(str, enum.Enum):
    RECEIVED = "RECEIVED"
    PARSED = "PARSED"
    PENDING = "PENDING"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


class TradeStatus(str, enum.Enum):
    PENDING = "PENDING"
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    ERROR = "ERROR"
    CANCELLED = "CANCELLED"


# ── Channel ──────────────────────────────────────────


class Channel(Base):
    __tablename__ = "channels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    tg_channel_id = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(255), nullable=False, default="")
    is_enabled = Column(Boolean, default=True, nullable=False)
    lot_multiplier = Column(Float, default=1.0, nullable=False)
    symbol_filter = Column(Text, default="", nullable=False)  # comma-separated or JSON
    cooldown_min = Column(Integer, default=0, nullable=False)
    last_signal_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # relationships
    routing_rules = relationship("RoutingRule", back_populates="channel", cascade="all, delete-orphan")
    signals = relationship("Signal", back_populates="channel", cascade="all, delete-orphan")


# ── Account ──────────────────────────────────────────


class Account(Base):
    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    type = Column(Enum(AccountType), nullable=False)
    label = Column(String(255), nullable=False, default="")
    credentials_json = Column(Text, nullable=False, default="{}")  # Fernet-encrypted
    is_active = Column(Boolean, default=True, nullable=False)

    # Live account snapshot (updated periodically)
    balance = Column(Float, nullable=True)
    equity = Column(Float, nullable=True)
    margin = Column(Float, nullable=True)
    free_margin = Column(Float, nullable=True)
    currency = Column(String(10), nullable=True, default="USD")
    leverage = Column(Integer, nullable=True, default=50)

    # Risk Management Settings
    risk_per_trade_usd = Column(Float, nullable=True, default=2.0)
    risk_per_trade_percent = Column(Float, nullable=True, default=2.0)
    max_daily_risk_usd = Column(Float, nullable=True)
    max_concurrent_trades = Column(Integer, nullable=True, default=5)
    use_dynamic_sizing = Column(Boolean, default=False, nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # relationships
    routing_rules = relationship("RoutingRule", back_populates="account", cascade="all, delete-orphan")
    trades = relationship("Trade", back_populates="account", cascade="all, delete-orphan")
    symbol_info = relationship("SymbolInfo", back_populates="account", cascade="all, delete-orphan")
    broker_info = relationship("BrokerAccountInfo", back_populates="account", uselist=False, cascade="all, delete-orphan")


# ── RoutingRule ──────────────────────────────────────


class RoutingRule(Base):
    __tablename__ = "routing_rules"

    id = Column(Integer, primary_key=True, autoincrement=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    lot_multiplier_override = Column(Float, nullable=True)
    is_enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # relationships
    channel = relationship("Channel", back_populates="routing_rules")
    account = relationship("Account", back_populates="routing_rules")


# ── Signal ───────────────────────────────────────────


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="SET NULL"), nullable=True)
    channel_name = Column(String(255), default="", nullable=False)
    received_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    raw_text = Column(Text, nullable=False, default="")
    parsed_json = Column(Text, nullable=True)  # JSON string
    telegram_message_id = Column(Integer, nullable=True, index=True)
    telegram_reply_to_message_id = Column(Integer, nullable=True)
    is_edit = Column(Boolean, nullable=False, default=False)
    edited_at = Column(DateTime(timezone=True), nullable=True)
    message_intent = Column(String(16), nullable=False, default="ENTRY")
    update_type = Column(String(32), nullable=True)
    parent_signal_id = Column(Integer, ForeignKey("signals.id", ondelete="SET NULL"), nullable=True)
    correlation_note = Column(Text, nullable=True)
    lifecycle_phase = Column(String(16), nullable=True, index=True)  # ENTRY, ACTIVE, MODIFIED, CLOSED, INVALIDATED
    context_state_json = Column(Text, nullable=True)  # Persistent SignalContextState JSON
    status = Column(Enum(SignalStatus), default=SignalStatus.RECEIVED, nullable=False)
    confidence = Column(Float, nullable=True)
    error_message = Column(Text, nullable=True)

    # relationships
    channel = relationship("Channel", back_populates="signals")
    trades = relationship("Trade", back_populates="signal", cascade="all, delete-orphan")


# ── Trade ────────────────────────────────────────────


class Trade(Base):
    __tablename__ = "trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(Integer, ForeignKey("signals.id", ondelete="SET NULL"), nullable=True)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    symbol = Column(String(32), nullable=False, default="")
    direction = Column(String(10), nullable=False, default="")  # BUY / SELL
    volume = Column(Float, nullable=False, default=0.0)
    entry_price = Column(Float, nullable=True)
    exit_price = Column(Float, nullable=True)
    stop_loss = Column(Float, nullable=True)
    take_profit = Column(Float, nullable=True)
    broker_position_id = Column(String(128), nullable=True)
    open_time = Column(DateTime(timezone=True), nullable=True)
    close_time = Column(DateTime(timezone=True), nullable=True)
    pnl = Column(Float, nullable=True)
    status = Column(Enum(TradeStatus), default=TradeStatus.OPEN, nullable=False)
    comment = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)

    # relationships
    signal = relationship("Signal", back_populates="trades")
    account = relationship("Account", back_populates="trades")


# ── SystemConfig ─────────────────────────────────────


class SystemConfig(Base):
    __tablename__ = "system_config"

    key = Column(String(255), primary_key=True, nullable=False)
    value = Column(JSON, default={}, nullable=False)  # Use JSON type for PostgreSQL/SQLite compatibility
    updated_at = Column(DateTime(timezone=True), nullable=True, onupdate=lambda: datetime.now(timezone.utc))

# ── ActivityLog ──────────────────────────────────────


class BrokerAccountInfo(Base):
    """Persistent storage of broker account specifications and real-time data."""
    
    __tablename__ = "broker_account_info"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    
    # Real-time Account Data (synced from broker)
    balance = Column(Float, nullable=True)
    equity = Column(Float, nullable=True)
    margin = Column(Float, nullable=True)
    free_margin = Column(Float, nullable=True)
    margin_level = Column(Float, nullable=True)  # Percentage
    
    # Account Specifications (from broker)
    leverage = Column(Integer, nullable=True, default=100)  # Pepperstone retail: typically 30-500
    currency = Column(String(10), nullable=True, default="USD")  # USD, EUR, GBP, CHF
    
    # Trading Limits (Pepperstone Standard defaults)
    max_lot_size = Column(Float, nullable=False, default=100.0)  # Pepperstone: 100 lots max per trade
    min_lot_size = Column(Float, nullable=False, default=0.01)   # Pepperstone: 0.01 lots (micro lot)
    lot_step = Column(Float, nullable=False, default=0.01)       # Volume increment: 0.01 lots
    
    # Account Type Info
    account_type = Column(String(50), nullable=True, default="Standard")  # Standard, Razor, etc.
    commission_per_lot = Column(Float, nullable=True, default=0.0)  # Standard: $0, Razor: $3.00 per side
    
    # Sync Metadata
    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    account = relationship("Account", back_populates="broker_info")


class SymbolInfo(Base):
    """Stored broker-specific symbol specifications with Pepperstone defaults."""

    __tablename__ = "symbol_info"

    id = Column(Integer, primary_key=True, autoincrement=True)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    symbol = Column(String(32), nullable=False, index=True)  # Canonical name (e.g. "XAUUSD")
    broker_symbol = Column(String(64), nullable=True)     # Actual broker-specific name (e.g. "XAUUSD.m")
    
    # Core Specifications
    description = Column(String(255), nullable=True)  # "Euro vs US Dollar"
    category = Column(String(50), nullable=True)  # 'forex', 'metals', 'indices', 'commodities'
    quote_currency = Column(String(10), nullable=False, default="USD")  # Currency this symbol quotes in
    digits = Column(Integer, nullable=False, default=5)  # 5 for forex, 2 for XAUUSD
    pip_size = Column(Float, nullable=False, default=0.0001)  # 0.0001 for forex, 0.01 for gold
    pip_value = Column(Float, nullable=True)  # Value of 1 pip in account currency
    
    # Volume Constraints (Pepperstone Standard defaults)
    min_volume = Column(Float, nullable=False, default=0.01)  # 0.01 lots = 1,000 units
    max_volume = Column(Float, nullable=False, default=100.0)  # 100 lots max per trade
    volume_step = Column(Float, nullable=False, default=0.01)  # 0.01 lot increments
    
    # Contract Specifications
    contract_size = Column(Float, nullable=True)  # Standard lot = 100,000 units (but null if unknown)
    tick_size = Column(Float, nullable=True)  # Minimum price change
    tick_value = Column(Float, nullable=True)  # Value of 1 tick in account currency
    
    # Spread & Commission (Pepperstone Standard defaults)
    typical_spread_pips = Column(Float, nullable=True, default=1.1)  # EURUSD: ~1.1 pips
    commission_per_lot = Column(Float, nullable=True, default=0.0)  # Standard: $0, Razor: $3.00
    
    # Trading Hours & Status
    trading_sessions = Column(JSON, nullable=True)  # Array of {start, end} times
    is_tradeable = Column(Boolean, nullable=False, default=True)
    
    # Metadata
    last_updated = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    account = relationship("Account", back_populates="symbol_info")


class ActivityLog(Base):
    """Activity log for audit trail and monitoring."""

    __tablename__ = "activity_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(50), nullable=False)  # 'signal', 'trade', 'account'
    event_type = Column(String(100), nullable=False)  # 'signal_received', 'trade_opened', etc.
    timestamp = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))
    status = Column(String(50), nullable=False)  # 'executed', 'skipped', 'error', 'info'
    message = Column(Text, nullable=False)
    
    # Optional references
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    signal_id = Column(Integer, ForeignKey("signals.id", ondelete="SET NULL"), nullable=True)
    trade_id = Column(Integer, ForeignKey("trades.id", ondelete="SET NULL"), nullable=True)
    
    # Trading context
    symbol = Column(String(50), nullable=True)
    direction = Column(String(10), nullable=True)  # 'BUY', 'SELL'
    
    # JSON extra_data (renamed from metadata to avoid SQLAlchemy conflict)
    extra_data = Column(JSON, nullable=True)
    
    # Relationships
    account = relationship("Account", foreign_keys=[account_id])
    signal = relationship("Signal", foreign_keys=[signal_id])
    trade = relationship("Trade", foreign_keys=[trade_id])
