"""
WebSocket connection manager and event hub.

Broadcasts real-time events to all connected frontend clients.
Event types (matching frontend WebSocketEventType enum):
    signal_received, signal_parsed, signal_updated, trade_opened, trade_closed,
    trade_modified, account_update, positions_reconciled, error, connection_status

Additional backend event emitted for richer position streams:
        position_updated
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket

from backend.schemas.ws_events import WSEventType

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages active WebSocket connections and broadcasts events."""

    def __init__(self) -> None:
        self._connections: list[WebSocket] = []

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.append(ws)
        logger.info("WS client connected (%d total)", len(self._connections))

    def disconnect(self, ws: WebSocket) -> None:
        if ws in self._connections:
            self._connections.remove(ws)
        logger.info("WS client disconnected (%d total)", len(self._connections))

    async def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        """Send an event to every connected client."""
        message = json.dumps(
            {
                "type": event_type,
                "data": data,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        stale: list[WebSocket] = []
        for ws in self._connections:
            try:
                await ws.send_text(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.disconnect(ws)

    async def send_personal(self, ws: WebSocket, event_type: str, data: dict[str, Any]) -> None:
        message = json.dumps(
            {
                "type": event_type,
                "data": data,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )
        await ws.send_text(message)

    @property
    def active_count(self) -> int:
        return len(self._connections)


# Singleton used across the app
ws_manager = ConnectionManager()
