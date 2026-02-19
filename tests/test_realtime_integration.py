"""
Test Real-Time Price Updates and Risk Settings Integration

Tests WebSocket integration, price broadcasting, and risk preference persistence.
"""
import pytest
import asyncio
from unittest.mock import Mock, AsyncMock, patch

from backend.services.price_broadcaster import PriceBroadcaster
from backend.api.ws import ConnectionManager
from backend.schemas.ws_events import WSEventType


class TestPriceBroadcaster:
    """Test price broadcasting functionality."""
    
    @pytest.mark.asyncio
    async def test_subscribe_symbol(self):
        """Test subscribing to symbol updates."""
        broadcaster = PriceBroadcaster(update_interval=0.1)
        
        broadcaster.subscribe("EURUSD")
        assert "EURUSD" in broadcaster.subscribed_symbols
        
        broadcaster.subscribe("eurusd")  # Case insensitive
        assert "EURUSD" in broadcaster.subscribed_symbols
        assert len(broadcaster.subscribed_symbols) == 1  # No duplicates
    
    @pytest.mark.asyncio
    async def test_unsubscribe_symbol(self):
        """Test unsubscribing from symbol updates."""
        broadcaster = PriceBroadcaster()
        
        broadcaster.subscribe("EURUSD")
        broadcaster.subscribe("GBPUSD")
        assert len(broadcaster.subscribed_symbols) == 2
        
        broadcaster.unsubscribe("EURUSD")
        assert "EURUSD" not in broadcaster.subscribed_symbols
        assert "GBPUSD" in broadcaster.subscribed_symbols
    
    @pytest.mark.asyncio
    async def test_price_change_detection(self):
        """Test price change threshold detection."""
        broadcaster = PriceBroadcaster()
        
        # First price - should trigger
        assert broadcaster._price_changed("EURUSD", {"bid": 1.1000, "ask": 1.1002})
        
        # Store price
        broadcaster.last_prices["EURUSD"] = {"bid": 1.1000, "ask": 1.1002}
        
        # Same price - should not trigger
        assert not broadcaster._price_changed("EURUSD", {"bid": 1.1000, "ask": 1.1002})
        
        # Change by 0.5 pips - should not trigger (threshold is 1 pip = 0.0001)
        # Use 0.00005 which is clearly less than 0.0001
        assert not broadcaster._price_changed("EURUSD", {"bid": 1.10005, "ask": 1.10025})
        
        # Change bid by 2 pips - should definitely trigger
        assert broadcaster._price_changed("EURUSD", {"bid": 1.1002, "ask": 1.1002})
        
        # Update last price
        broadcaster.last_prices["EURUSD"] = {"bid": 1.1002, "ask": 1.1002}
        
        # Change ask by 2 pips - should definitely trigger
        assert broadcaster._price_changed("EURUSD", {"bid": 1.1002, "ask": 1.1004})
    
    @pytest.mark.asyncio
    async def test_get_pip_threshold(self):
        """Test pip threshold calculation for different symbols."""
        broadcaster = PriceBroadcaster()
        
        assert broadcaster._get_pip_threshold("EURUSD") == 0.0001
        assert broadcaster._get_pip_threshold("USDJPY") == 0.01
        assert broadcaster._get_pip_threshold("XAUUSD") == 0.10
        assert broadcaster._get_pip_threshold("XAGUSD") == 0.01
    
    @pytest.mark.asyncio
    async def test_broadcaster_lifecycle(self):
        """Test start/stop broadcaster lifecycle."""
        broadcaster = PriceBroadcaster(update_interval=0.1)
        
        # Start
        await broadcaster.start()
        assert broadcaster._running
        assert broadcaster._task is not None
        
        # Stop
        await broadcaster.stop()
        assert not broadcaster._running
        
        # Should be safe to stop again
        await broadcaster.stop()


class TestWebSocketIntegration:
    """Test WebSocket connection manager."""
    
    @pytest.mark.asyncio
    async def test_connection_manager(self):
        """Test WebSocket connection management."""
        manager = ConnectionManager()
        
        # Mock WebSocket
        ws1 = Mock()
        ws1.accept = AsyncMock()
        ws1.send_text = AsyncMock()
        
        ws2 = Mock()
        ws2.accept = AsyncMock()
        ws2.send_text = AsyncMock()
        
        # Connect clients
        await manager.connect(ws1)
        assert manager.active_count == 1
        
        await manager.connect(ws2)
        assert manager.active_count == 2
        
        # Disconnect
        manager.disconnect(ws1)
        assert manager.active_count == 1
        
        manager.disconnect(ws2)
        assert manager.active_count == 0
    
    @pytest.mark.asyncio
    async def test_broadcast_message(self):
        """Test broadcasting to all connected clients."""
        manager = ConnectionManager()
        
        ws1 = Mock()
        ws1.accept = AsyncMock()
        ws1.send_text = AsyncMock()
        
        ws2 = Mock()
        ws2.accept = AsyncMock()
        ws2.send_text = AsyncMock()
        
        await manager.connect(ws1)
        await manager.connect(ws2)
        
        # Broadcast
        await manager.broadcast(
            WSEventType.PRICE_UPDATE,
            {"symbol": "EURUSD", "bid": 1.1000, "ask": 1.1002}
        )
        
        # Both should receive
        assert ws1.send_text.call_count == 1
        assert ws2.send_text.call_count == 1
        
        # Check message content
        import json
        message = json.loads(ws1.send_text.call_args[0][0])
        assert message["type"] == WSEventType.PRICE_UPDATE
        assert message["data"]["symbol"] == "EURUSD"
        assert "timestamp" in message
    
    @pytest.mark.asyncio
    async def test_broadcast_handles_disconnected_clients(self):
        """Test broadcast removes stale connections."""
        manager = ConnectionManager()
        
        ws_good = Mock()
        ws_good.accept = AsyncMock()
        ws_good.send_text = AsyncMock()
        
        ws_bad = Mock()
        ws_bad.accept = AsyncMock()
        ws_bad.send_text = AsyncMock(side_effect=Exception("Connection closed"))
        
        await manager.connect(ws_good)
        await manager.connect(ws_bad)
        assert manager.active_count == 2
        
        # Broadcast - should remove bad connection
        await manager.broadcast(WSEventType.PRICE_UPDATE, {"test": "data"})
        
        assert manager.active_count == 1
        assert ws_good in manager._connections
        assert ws_bad not in manager._connections


class TestRiskSettingsIntegration:
    """Test risk settings persistence and updates."""
    
    @pytest.mark.asyncio
    async def test_risk_update_event_payload(self):
        """Test risk update event has correct payload structure."""
        from backend.schemas.ws_events import EVENT_PAYLOADS
        
        payload_schema = EVENT_PAYLOADS[WSEventType.RISK_UPDATE]
        
        assert "account_id" in payload_schema
        assert "risk_per_trade_usd" in payload_schema
        assert "risk_per_trade_percent" in payload_schema
        assert "use_dynamic_sizing" in payload_schema
        
        # Type checks
        assert payload_schema["account_id"] == int
        assert payload_schema["risk_per_trade_usd"] == float
        assert payload_schema["use_dynamic_sizing"] == bool
    
    @pytest.mark.asyncio
    async def test_price_update_event_payload(self):
        """Test price update event has correct payload structure."""
        from backend.schemas.ws_events import EVENT_PAYLOADS
        
        payload_schema = EVENT_PAYLOADS[WSEventType.PRICE_UPDATE]
        
        assert "symbol" in payload_schema
        assert "bid" in payload_schema
        assert "ask" in payload_schema
        assert "timestamp" in payload_schema
        
        # Type checks
        assert payload_schema["symbol"] == str
        assert payload_schema["bid"] == float
        assert payload_schema["ask"] == float


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
