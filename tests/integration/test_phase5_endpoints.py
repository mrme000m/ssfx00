"""
Integration tests for Phase 5+ endpoints.

Tests the new API endpoints added beyond the original PRD:
- /execution (Direct Broker Execution API)
- /positions (Position Management API)
- /prices (Price Data API)
- /brokers (Broker Configuration API)

Run with:
    pytest tests/integration/test_phase5_endpoints.py
"""

import pytest
from httpx import AsyncClient
from backend.main import app
from backend.models.session import AsyncSessionLocal
from backend.models.db import Account, AccountType


@pytest.fixture
async def auth_headers():
    """Get authentication headers for API requests."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        response = await client.post("/auth/login", json={
            "username": "admin",
            "password": "changeme"
        })
        assert response.status_code == 200
        token = response.json()["access_token"]
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def test_account(auth_headers):
    """Create a test cTrader account."""
    async with AsyncClient(app=app, base_url="http://test") as client:
        account_data = {
            "type": "ctrader",
            "label": "Test Account",
            "is_active": True,
            "credentials": {
                "client_id": "test_client_id",
                "client_secret": "test_secret",
                "access_token": "test_token",
                "account_id": 12345678,
                "host_type": "demo"
            }
        }
        response = await client.post("/accounts", json=account_data, headers=auth_headers)
        assert response.status_code == 200
        return response.json()


class TestBrokersAPI:
    """Test /brokers endpoints."""

    @pytest.mark.asyncio
    async def test_get_broker_config_status(self, auth_headers):
        """Test GET /brokers/config-status."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/brokers/config-status", headers=auth_headers)
            assert response.status_code == 200
            
            data = response.json()
            assert "ctrader" in data or "metaapi" in data
            
            # Should have validation info
            for broker, info in data.items():
                assert "configured" in info
                assert "valid" in info

    @pytest.mark.asyncio
    async def test_auto_configure_brokers(self, auth_headers):
        """Test POST /brokers/auto-configure."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.post("/brokers/auto-configure", headers=auth_headers)
            assert response.status_code == 200
            
            data = response.json()
            assert "success" in data
            assert "results" in data


class TestPositionsAPI:
    """Test /positions endpoints."""

    @pytest.mark.asyncio
    async def test_get_positions_account_not_found(self, auth_headers):
        """Test GET /positions/{account_id} with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/positions/99999", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_positions_requires_auth(self):
        """Test GET /positions/{account_id} without authentication."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/positions/1")
            assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_reconcile_positions_account_not_found(self, auth_headers):
        """Test POST /positions/{account_id}/reconcile with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.post("/positions/99999/reconcile", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_account_info_not_found(self, auth_headers):
        """Test GET /positions/{account_id}/info with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/positions/99999/info", headers=auth_headers)
            assert response.status_code == 404


class TestPricesAPI:
    """Test /prices endpoints."""

    @pytest.mark.asyncio
    async def test_get_historical_prices_default_params(self, auth_headers):
        """Test GET /prices/{symbol}/historical with default parameters."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/prices/EURUSD/historical", headers=auth_headers)
            assert response.status_code == 200
            
            data = response.json()
            assert "symbol" in data
            assert "timeframe" in data
            assert "data" in data
            assert "synthetic" in data
            assert data["symbol"] == "EURUSD"
            
            # Should have candles
            candles = data["data"]
            assert isinstance(candles, list)
            assert len(candles) > 0
            
            # Each candle should have OHLCV
            candle = candles[0]
            assert "time" in candle
            assert "open" in candle
            assert "high" in candle
            assert "low" in candle
            assert "close" in candle
            assert "volume" in candle

    @pytest.mark.asyncio
    async def test_get_historical_prices_custom_timeframe(self, auth_headers):
        """Test GET /prices/{symbol}/historical with custom timeframe."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get(
                "/prices/GBPUSD/historical?timeframe=1h&count=50",
                headers=auth_headers
            )
            assert response.status_code == 200
            
            data = response.json()
            assert data["timeframe"] == "1h"
            assert len(data["data"]) <= 50

    @pytest.mark.asyncio
    async def test_get_historical_prices_invalid_timeframe(self, auth_headers):
        """Test GET /prices/{symbol}/historical with invalid timeframe."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get(
                "/prices/EURUSD/historical?timeframe=invalid",
                headers=auth_headers
            )
            assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_get_current_price(self, auth_headers):
        """Test GET /prices/{symbol}/current."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/prices/EURUSD/current", headers=auth_headers)
            # May be 503 if no executor connected, but shouldn't crash
            assert response.status_code in [200, 503]

    @pytest.mark.asyncio
    async def test_prices_require_auth(self):
        """Test /prices endpoints require authentication."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/prices/EURUSD/historical")
            assert response.status_code == 401


class TestExecutionAPI:
    """Test /execution endpoints."""

    @pytest.mark.asyncio
    async def test_get_execution_positions_account_not_found(self, auth_headers):
        """Test GET /execution/{account_id}/positions with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/execution/99999/positions", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_execution_account_info_not_found(self, auth_headers):
        """Test GET /execution/{account_id}/account with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/execution/99999/account", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_execution_prices_not_found(self, auth_headers):
        """Test GET /execution/{account_id}/prices with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/execution/99999/prices", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_get_pending_orders_not_found(self, auth_headers):
        """Test GET /execution/{account_id}/orders with invalid account."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            response = await client.get("/execution/99999/orders", headers=auth_headers)
            assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_place_order_validation(self, auth_headers, test_account):
        """Test POST /execution/{account_id}/orders with invalid data."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            # Missing required fields
            response = await client.post(
                f"/execution/{test_account['id']}/orders",
                json={},
                headers=auth_headers
            )
            # Should fail validation (422) or executor not connected (503)
            assert response.status_code in [422, 503]

    @pytest.mark.asyncio
    async def test_execution_endpoints_require_auth(self):
        """Test /execution endpoints require authentication."""
        async with AsyncClient(app=app, base_url="http://test") as client:
            endpoints = [
                "/execution/1/positions",
                "/execution/1/account",
                "/execution/1/prices",
                "/execution/1/orders"
            ]
            
            for endpoint in endpoints:
                response = await client.get(endpoint)
                assert response.status_code == 401, f"Endpoint {endpoint} should require auth"


class TestWebSocketEventConstants:
    """Test that WebSocket events use typed constants."""

    def test_ws_event_type_enum_exists(self):
        """Test WSEventType enum is defined."""
        from backend.schemas.ws_events import WSEventType
        
        # Should have all core events
        assert hasattr(WSEventType, 'SIGNAL_RECEIVED')
        assert hasattr(WSEventType, 'SIGNAL_PARSED')
        assert hasattr(WSEventType, 'TRADE_OPENED')
        assert hasattr(WSEventType, 'TRADE_CLOSED')
        assert hasattr(WSEventType, 'TRADE_MODIFIED')
        assert hasattr(WSEventType, 'ACCOUNT_UPDATE')
        assert hasattr(WSEventType, 'ERROR')
        assert hasattr(WSEventType, 'POSITIONS_RECONCILED')

    def test_ws_event_values(self):
        """Test WSEventType values match expected strings."""
        from backend.schemas.ws_events import WSEventType
        
        assert WSEventType.SIGNAL_RECEIVED == "signal_received"
        assert WSEventType.SIGNAL_PARSED == "signal_parsed"
        assert WSEventType.TRADE_OPENED == "trade_opened"
        assert WSEventType.TRADE_CLOSED == "trade_closed"
        assert WSEventType.TRADE_MODIFIED == "trade_modified"
        assert WSEventType.ACCOUNT_UPDATE == "account_update"
        assert WSEventType.ERROR == "error"
        assert WSEventType.POSITIONS_RECONCILED == "positions_reconciled"


class TestAPIAlignment:
    """Test backend-frontend API alignment."""

    @pytest.mark.asyncio
    async def test_all_phase5_endpoints_registered(self):
        """Test all Phase 5+ endpoints are registered in the app."""
        # Get all registered routes
        routes = []
        for route in app.routes:
            if hasattr(route, 'path') and hasattr(route, 'methods'):
                for method in route.methods:
                    routes.append((method, route.path))
        
        # Check critical Phase 5+ endpoints exist
        required_endpoints = [
            ("GET", "/brokers/config-status"),
            ("POST", "/brokers/auto-configure"),
            ("GET", "/positions/{account_id}"),
            ("POST", "/positions/{account_id}/reconcile"),
            ("GET", "/positions/{account_id}/info"),
            ("GET", "/prices/{symbol}/historical"),
            ("GET", "/prices/{symbol}/current"),
            ("GET", "/execution/{account_id}/positions"),
            ("GET", "/execution/{account_id}/account"),
            ("GET", "/execution/{account_id}/prices"),
            ("GET", "/execution/{account_id}/orders"),
            ("POST", "/execution/{account_id}/orders"),
            ("PATCH", "/execution/{account_id}/orders/{order_id}"),
            ("DELETE", "/execution/{account_id}/orders/{order_id}"),
            ("POST", "/execution/{account_id}/positions/{position_id}/close"),
        ]
        
        for method, path in required_endpoints:
            assert any(
                m == method and p == path 
                for m, p in routes
            ), f"Missing endpoint: {method} {path}"
