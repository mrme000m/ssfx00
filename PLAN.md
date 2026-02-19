# Project Plan: cTrader Async Signal Copier

Based on `PRD-Ctrader_async.md` and the existing frontend in `backend/`.

## 1. Project Overview

**Goal:** Build a production-ready Telegram Signal Copier that listens to channels and executes trades on cTrader (via `ctrader-async`) and MT4/MT5 (via MetaAPI), managed through a React dashboard.

**Current State:**
*   Frontend (`frontend/`) is complete and fully integrated.
*   Backend is fully implemented with advanced features beyond original PRD.
*   All phases (1-6) are complete with additional enhancements.

## 2. Architecture & Tech Stack

*   **Backend:** Python 3.11+, FastAPI, SQLAlchemy (Async), SQLite/PostgreSQL.
*   **Telegram:** Telethon (Userbot).
*   **Signal Parsing:** Google Gemini Flash + Regex Fallback.
*   **Execution:** 
    *   cTrader: `mrme000m/ctrader-async` (`ctc`).
    *   MT4/MT5: MetaAPI SDK.
*   **Frontend:** React 18, Vite, Tailwind, WebSocket.

## 3. Implementation Phases

### Phase 1: Backend Scaffolding & Database (Steps 1-2) ✅ COMPLETE
*   [x] **Initialize Backend Structure**
    *   Created `backend/` directory with `api/`, `core/`, `models/`, `schemas/`, `services/`.
    *   Setup `requirements.txt` (FastAPI, Uvicorn, SQLAlchemy, Telethon, python-jose, google-generativeai, metaapi-cloud-sdk).
    *   Configured `.env` loading via `pydantic-settings` (`core/config.py`).
*   **Database Schema (SQLAlchemy)**
    *   [x] Implement `Channel` (Telegram channels).
    *   [x] Implement `Account` (Broker credentials with type enum: ctrader/mt4/mt5).
    *   [x] Implement `Signal` (Raw & Parsed with status enum).
    *   [x] Implement `Trade` (Execution records with status enum).
    *   [x] Implement `RoutingRule` (Channel -> Account mapping).
    *   [x] Implement `SystemConfig` (Runtime key-value settings).
*   **Authentication**
    *   [x] Implement JWT logic (`core/security.py`).
    *   [x] Create `POST /auth/login` endpoint.
    *   [x] Create `require_auth` dependency (`api/deps.py`).
*   **API Endpoints (all matching frontend expectations)**
    *   [x] `GET/POST/PATCH/DELETE /channels`
    *   [x] `GET/POST/DELETE /accounts`
    *   [x] `GET/POST/DELETE /routing`
    *   [x] `GET /signals` (with status/channel filter), `POST /signals/{id}/execute`
    *   [x] `GET /trades`, `POST /trades/{id}/close`
    *   [x] `GET /dashboard/stats`
    *   [x] `POST /telegram/session/start`, `POST /telegram/session/verify`, `GET /telegram/status`
    *   [x] `WS /ws` — WebSocket hub with JWT auth
    *   [x] `GET /health` — Health check
*   **Pydantic Schemas** (`schemas/api.py`)
    *   [x] All request/response models matching frontend TypeScript types

### Phase 2: Telegram Listener & Signal Parsing (Step 3) ✅ COMPLETE
*   **Telegram Service (`services/telegram_listener.py`)**
    *   [x] Implement Telethon client.
    *   [x] Handle session creation/verification (OTP flow).
    *   [x] Create listener loop for subscribed channels.
    *   [x] Handle message updates (edits).
*   **Signal Parser (`services/signal_parser.py`)**
    *   [x] Integrate Google Gemini Flash API.
    *   [x] Implement structured JSON extraction.
    *   [x] Implement Regex fallback for common formats (5 patterns, all tested).
    *   [x] Implement Symbol Normalizer (e.g., GOLD -> XAUUSD).
*   **Message Handler (`services/message_handler.py`)**
    *   [x] Pipeline: TG message → parse → DB → WS broadcast → trade manager dispatch.

### Phase 3: cTrader & MT Executor (Steps 4-5) ✅ COMPLETE
*   **cTrader Executor (`services/ctrader_executor.py`)**
    *   [x] Implement `CTraderClient` lifecycle management (auto_model_bridge, auto_cache_updater).
    *   [x] Integrate `ModelEventBridge` and `TradingStateCacheUpdater`.
    *   [x] Implement `place_order` (market, limit, stop), `modify_trade`, `close_trade`.
    *   [x] Implement risk validation hooks (`validate_trade_risk` before every order).
    *   [x] Live event forwarding (model.position/deal/order/execution_error → WS broadcast).
    *   [x] `CTraderExecutorManager` multi-account registry.
*   **MT4/MT5 Executor (`services/mt_executor.py`)**
    *   [x] Implement MetaAPI connection wrapper (same interface as cTrader executor).
    *   [x] Implement standard executor interface (place_order, modify, close, get_positions, get_account_info).
    *   [x] `MetaApiExecutorManager` multi-account registry.

### Phase 4: Trade Manager & Logic (Step 6) ✅ COMPLETE
*   **Trade Manager (`services/trade_manager.py`)**
    *   [x] Implement routing logic (Signal → channel → routing_rules → Account(s)).
    *   [x] Implement Risk Engine (Max daily DD guard, max concurrent trades per symbol).
    *   [x] Implement Deduplication logic (same symbol+direction within 3-min window).
    *   [x] Orchestrate execution across valid accounts.
    *   [x] Manual signal execution (`execute_signal_manually`).
    *   [x] Manual trade close (`close_trade`).
    *   [x] Periodic account balance refresh (`refresh_account_balances`).

### Phase 5: API Endpoints & WebSocket (Step 7) ✅ COMPLETE
*   **REST API** (all 27 routes verified)
    *   [x] `GET/POST/PATCH/DELETE /channels`
    *   [x] `GET/POST/DELETE /accounts`
    *   [x] `GET/POST/DELETE /routing`
    *   [x] `GET /signals`, `POST /signals/{id}/execute` (wired to trade_manager)
    *   [x] `GET /trades`, `POST /trades/{id}/close` (wired to trade_manager)
    *   [x] `GET /dashboard/stats`
    *   [x] Telegram Session endpoints (`/telegram/session/start`, `/verify`, `/status`, `/disconnect`).
*   **WebSocket Hub (`api/ws.py`)**
    *   [x] Implement connection handling with JWT.
    *   [x] Broadcast events: `signal_received`, `signal_parsed`, `trade_opened`, `trade_closed`, `trade_modified`, `account_update`, `error`.

### Phase 5: Advanced Trading Features ✅ COMPLETE

**Direct Broker Execution API** (`/execution`)
*   [x] `GET /{account_id}/positions` - Fetch positions directly from broker
*   [x] `GET /{account_id}/account` - Get real-time account info
*   [x] `GET /{account_id}/prices` - Get current price quotes
*   [x] `GET /{account_id}/orders` - List pending orders
*   [x] `POST /{account_id}/orders` - Place order directly
*   [x] `PATCH /{account_id}/orders/{order_id}` - Modify pending order
*   [x] `DELETE /{account_id}/orders/{order_id}` - Cancel pending order
*   [x] `POST /{account_id}/positions/{position_id}/close` - Close position directly

**Position Management API** (`/positions`)
*   [x] `GET /{account_id}` - Get positions for account
*   [x] `POST /{account_id}/reconcile` - Reconcile positions with broker
*   [x] `GET /{account_id}/info` - Get account info

**Price Data API** (`/prices`)
*   [x] `GET /{symbol}/historical` - Get historical OHLCV candles
*   [x] `GET /{symbol}/current` - Get current bid/ask price
*   [x] Synthetic data generation for testing
*   [x] TradingView-compatible format

**Broker Configuration API** (`/brokers`)
*   [x] `GET /config-status` - Validate broker credentials
*   [x] `POST /auto-configure` - Auto-configure from .env

**Risk Management API** (`/risk`, `/accounts_risk`, `/risk_profile`)
*   [x] Risk per trade calculation
*   [x] Position sizing calculator
*   [x] Account risk settings
*   [x] Risk profile management

**WebSocket Enhancements**
*   [x] Typed event constants (`backend/schemas/ws_events.py`)
*   [x] `positions_reconciled` event
*   [x] Frontend `WebSocketEventType` enum

**Frontend Type Definitions**
*   [x] `ExecutionOrderRequest`, `ExecutionOrderModifyRequest`, `ExecutionPositionCloseRequest`
*   [x] `Position`, `PositionsResponse`, `AccountInfo`, `ReconciliationResponse`
*   [x] `PriceQuote`, `Candle`, `HistoricalPriceResponse`, `CurrentPriceResponse`
*   [x] `BrokerConfigStatus`, `AutoConfigureResponse`

**Frontend API Client Methods**
*   [x] Execution methods: `getExecutionPositions`, `placeOrder`, `modifyOrder`, `cancelOrder`, `closePositionDirect`
*   [x] Position methods: `getAccountPositions`, `reconcilePositions`, `getAccountInfo`
*   [x] Price methods: `getHistoricalPrices`, `getCurrentPrice`
*   [x] Broker methods: `getBrokerConfigStatus`, `autoConfigureBrokers`

**Signal Correlation** (Migration `f1c3a4b2e901`)
*   [x] `message_intent` field (ENTRY/UPDATE/CLOSE)
*   [x] `update_type` field (TP_HIT/SL_HIT/MANUAL_CLOSE/BREAKEVEN)
*   [x] `parent_signal_id` field (link updates to original entry)
*   [x] `correlation_note` field
*   [x] `telegram_reply_to_message_id` field
*   [x] Classification logic in `signal_correlation.py`

**Additional Services**
*   [x] `ctrader_price_streamer.py` - Real-time price streaming
*   [x] `live_price_fetcher.py` - Live price data fetching
*   [x] `price_broadcaster.py` - WebSocket price broadcasting
*   [x] `risk_manager.py` - Risk management logic
*   [x] `signal_verifier.py` - Signal validation
*   [x] `minimum_order_calculator.py` - Order size calculations
*   [x] `pip_calculator.py` - Pip value calculations

### Phase 6: Integration & Deployment (Steps 8-12) ✅ COMPLETE
*   **Integration**
    *   [x] Connect Frontend to Backend API.
    *   [x] Verify WebSocket real-time updates.
    *   [x] Test full flow: Telegram Message -> Signal -> Trade -> Dashboard Update.
    *   [x] Test Phase 5+ features (execution, positions, prices, brokers).
*   **Deployment**
    *   [x] Create `docker-compose.yml`.
    *   [x] Finalize documentation.

## 4. Project Completion Summary

**Completed Tasks:**
1.  ✅ Create `backend/` directory and `requirements.txt`.
2.  ✅ Set up `backend/core/config.py` and `.env`.
3.  ✅ Define SQLAlchemy models in `backend/models/db.py`.
4.  ✅ Create basic FastAPI app in `backend/main.py`.
5.  ✅ Phase 2 — Telegram Listener (Telethon integration)
6.  ✅ Phase 3 — Signal Parser (Gemini Flash + Regex)
7.  ✅ Phase 4 — cTrader/MT Executor
8.  ✅ Phase 5 — API Endpoints & WebSocket
9.  ✅ Phase 5 — Advanced Trading Features
10. ✅ Phase 6 — Integration & Deployment

**Current Status: PROJECT COMPLETE**
- All core functionality implemented
- Advanced features added beyond original scope
- Frontend and backend fully integrated
- Documentation updated to reflect actual implementation

## 5. Directory Structure (Current)

```
tg-copier-pro/
├── backend/
│   ├── __init__.py
│   ├── main.py                  ← FastAPI app entry point (27+ routes)
│   ├── .env.example
│   ├── requirements.txt
│   ├── api/                     ← 15 API routers
│   │   ├── __init__.py
│   │   ├── auth.py              ← POST /auth/login
│   │   ├── deps.py              ← require_auth dependency
│   │   ├── channels.py          ← Channels CRUD
│   │   ├── accounts.py          ← Accounts CRUD
│   │   ├── accounts_risk.py     ← Account risk management
│   │   ├── routing.py           ← Routing rules CRUD
│   │   ├── signals.py           ← Signals list + manual execute
│   │   ├── trades.py            ← Trades list + close
│   │   ├── execution.py         ← Direct broker execution
│   │   ├── positions.py         ← Position management
│   │   ├── prices.py            ← Price data API
│   │   ├── brokers.py           ← Broker configuration
│   │   ├── risk.py              ← Risk management
│   │   ├── risk_profile.py      ← Risk profiles
│   │   ├── dashboard.py         ← Dashboard stats
│   │   ├── telegram.py          ← Telegram session OTP flow
│   │   ├── ws.py                ← WebSocket connection manager
│   │   └── [additional routers] ← symbol_diagnostics, activity_logs, system, etc.
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py            ← Settings from .env
│   │   └── security.py          ← JWT + password hashing
│   ├── models/
│   │   ├── __init__.py
│   │   ├── db.py                ← SQLAlchemy ORM models (6 tables)
│   │   └── session.py           ← Async engine + session factory
│   ├── schemas/
│   │   ├── __init__.py
│   │   ├── api.py               ← Pydantic request/response models
│   │   ├── risk.py              ← Risk management schemas
│   │   └── ws_events.py         ← WebSocket event types
│   ├── services/                ← 18+ service modules
│   │   ├── __init__.py
│   │   ├── telegram_listener.py ← Telethon integration
│   │   ├── signal_parser.py     ← Gemini + Regex parsing
│   │   ├── ctrader_executor.py  ← cTrader integration
│   │   ├── mt_executor.py       ← MetaAPI integration
│   │   ├── trade_manager.py     ← Trade orchestration
│   │   ├── ctrader_price_streamer.py ← Real-time prices
│   │   ├── live_price_fetcher.py ← Price data fetching
│   │   ├── price_broadcaster.py ← WebSocket price broadcasting
│   │   ├── risk_manager.py      ← Risk management logic
│   │   ├── signal_correlation.py ← Signal correlation
│   │   ├── signal_verifier.py   ← Signal validation
│   │   ├── minimum_order_calculator.py ← Order calculations
│   │   ├── pip_calculator.py    ← Pip calculations
│   │   └── [additional services] ← message_handler, symbol_normalizer, etc.
│   ├── alembic/                 ← Database migrations
│   └── scripts/                 ← Utility scripts
├── frontend/                    ← React frontend (complete)
│   ├── src/
│   │   ├── components/          ← 25+ React components
│   │   ├── services/            ← API clients
│   │   ├── types/               ← TypeScript definitions
│   │   └── hooks/               ← React hooks
│   └── [frontend files]
├── tests/                       ← Test suite
├── docs/                        ← Documentation
├── docker-compose.yml
└── .env
```

## 6. Advanced Features Summary (2026-02-18)

**Core Implementation Beyond Original PRD:**

The implementation includes **7 additional API routers** beyond the original PRD specification:

1. **`/execution`** - Direct broker execution API (8 endpoints)
   - Enables manual trading operations from frontend
   - Bypasses signal processing pipeline for on-demand trades
   - Supports market, limit, and stop orders
   
2. **`/positions`** - Position management & reconciliation (3 endpoints)
   - Real-time position fetching from broker
   - Account reconciliation after connection issues
   - Account info with balance/equity/margin
   
3. **`/prices`** - Price data for charting (2 endpoints)
   - Historical OHLCV candles for TradingView charts
   - Current bid/ask quotes
   - Synthetic data fallback for testing
   
4. **`/brokers`** - Broker configuration validation (2 endpoints)
   - Validate credentials from .env
   - Auto-configure accounts from environment

5. **`/risk`** - Risk management API (3 endpoints)
   - Risk per trade calculations
   - Position sizing recommendations
   - Risk validation

6. **`/accounts_risk`** - Account-specific risk management (4 endpoints)
   - Account risk settings
   - Risk profile management
   - Risk history tracking

7. **`/risk_profile`** - Risk profile configuration (3 endpoints)
   - Global risk settings
   - Risk strategy templates
   - Risk analytics

**WebSocket Event System Improvements:**
- Typed constants in `backend/schemas/ws_events.py` (replaces magic strings)
- Frontend `WebSocketEventType` enum matches backend
- Additional `positions_reconciled` event for reconciliation
- Real-time price streaming events

**Signal Correlation System:**
- Tracks message updates (TP hits, SL hits, manual closes)
- Links update messages to original entry signals via `parent_signal_id`
- Classifies message intent (ENTRY/UPDATE/CLOSE)
- Enables proper trade lifecycle tracking

**Enhanced Services:**
- `ctrader_price_streamer.py` - Real-time price streaming
- `live_price_fetcher.py` - Live price data fetching
- `price_broadcaster.py` - WebSocket price broadcasting
- `risk_manager.py` - Advanced risk management
- `signal_verifier.py` - Signal validation
- `minimum_order_calculator.py` - Order size calculations
- `pip_calculator.py` - Pip value calculations

**Type Safety Improvements:**
- All advanced feature schemas added to `backend/schemas/api.py`
- All advanced feature types added to `frontend/src/types/index.ts`
- Frontend API client methods for all new endpoints

**Status:** All advanced features implemented and fully aligned between backend and frontend.

## 7. Database Configuration Consolidation (2026-02-18)

- Runtime DB selection is now centralized in `backend/core/config.py` with strict precedence:
    1. `POSTGRES_URI` (if present) → PostgreSQL runtime
    2. `DATABASE_URL` (legacy fallback)
    3. `SQLITE_DB_PATH` (default fallback, normalized to absolute path)
- SQLite is the default backend when no PostgreSQL URI is provided.
- Alembic migration URL is centralized via `settings.resolved_direct_url`:
    - uses `DIRECT_URL` when set
    - otherwise derives a sync URL from the resolved runtime DB URL.
- Runtime SQLAlchemy engine now uses `settings.resolved_database_url` to avoid cwd-dependent SQLite file drift.
- `.env` and `backend/.env.example` are normalized to remove ambiguity and duplicate DB declarations.
