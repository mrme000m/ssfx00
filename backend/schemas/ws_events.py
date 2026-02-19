"""
WebSocket Event Type Constants

Centralized event type definitions to ensure consistency between
backend broadcast calls and frontend WebSocket handlers.

Usage:
    from backend.schemas.ws_events import WSEventType
    
    await ws_manager.broadcast(WSEventType.SIGNAL_RECEIVED, payload)
"""

from enum import Enum


class WSEventType(str, Enum):
    """WebSocket event types for real-time updates."""
    
    # Core PRD Events (Phase 1-4)
    SIGNAL_RECEIVED = "signal_received"
    SIGNAL_PARSED = "signal_parsed"
    SIGNAL_UPDATED = "signal_updated"
    TRADE_OPENED = "trade_opened"
    TRADE_CLOSED = "trade_closed"
    TRADE_MODIFIED = "trade_modified"
    ACCOUNT_UPDATE = "account_update"
    ERROR = "error"
    
    # Phase 5+ Enhancements
    POSITIONS_RECONCILED = "positions_reconciled"
    PRICE_UPDATE = "price_update"
    RISK_UPDATE = "risk_update"
    
    # System Events
    PING = "ping"
    PONG = "pong"


# Event payload type hints (for documentation)
EVENT_PAYLOADS = {
    WSEventType.SIGNAL_RECEIVED: {
        "signal_id": int,
        "channel_id": int,
        "raw_text": str,
        "received_at": str,
    },
    WSEventType.SIGNAL_PARSED: {
        "signal_id": int,
        "status": str,
        "parsed_data": dict,
        "confidence": float,
    },
    WSEventType.SIGNAL_UPDATED: {
        "id": int,
        "channel_id": int | None,
        "status": str,
        "parsed_json": dict | None,
        "error_message": str | None,
        "confidence": float | None,
        "channel_name": str,
        "raw_text": str,
        "received_at": str | None,
    },
    WSEventType.TRADE_OPENED: {
        "trade_id": int,
        "signal_id": int,
        "account_id": int,
        "symbol": str,
        "direction": str,
        "volume": float,
        "entry_price": float,
    },
    WSEventType.TRADE_CLOSED: {
        "trade_id": int,
        "account_id": int,
        "pnl": float,
        "close_time": str,
    },
    WSEventType.TRADE_MODIFIED: {
        "trade_id": int,
        "account_id": int,
        "stop_loss": float,
        "take_profit": float,
    },
    WSEventType.ACCOUNT_UPDATE: {
        "account_id": int,
        "balance": float,
        "equity": float,
        "margin": float,
        "free_margin": float,
    },
    WSEventType.ERROR: {
        "message": str,
        "error_type": str,
        "context": dict,
    },
    WSEventType.POSITIONS_RECONCILED: {
        "account_id": int,
        "positions": list,
        "account_info": dict,
        "positions_count": int,
    },
    WSEventType.PRICE_UPDATE: {
        "symbol": str,
        "bid": float,
        "ask": float,
        "timestamp": str,
    },
    WSEventType.RISK_UPDATE: {
        "account_id": int,
        "risk_per_trade_usd": float,
        "risk_per_trade_percent": float,
        "use_dynamic_sizing": bool,
    },
}
