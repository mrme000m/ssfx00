
You are a senior full-stack trading systems engineer. Build a complete, production-ready
**Telegram Signal Copier** that listens to Telegram channels for forex/crypto signals and
executes trades on cTrader (via the attached `ctrader-async` library) and/or MT4/MT5
(via MetaAPI REST), managed through a modern React web dashboard.

---

## CRITICAL: cTrader client library

The cTrader connector MUST use the `mrme000m/ctrader-async` library (package: `ctc`).
Do NOT use raw OpenApiPy, TCP sockets, or any other cTrader library.

### Installation
```bash
pip install git+https://github.com/mrme000m/ctrader-async.git
# or if pyproject.toml is local:
pip install -e ./libs/ctrader-async
```

### Client bootstrap (use this exact pattern)
```python
from ctc import CTraderClient, TradeSide, TimeInForce, OrderTriggerMethod
from ctc.utils.errors import CTraderError, AuthenticationError, RequestTimeoutError, InvalidRequestError
from ctc.config import ClientConfig
from ctc.utils import ModelEventBridge, TradingStateCacheUpdater

async with CTraderClient(
    client_id=settings.CTRADER_CLIENT_ID,
    client_secret=settings.CTRADER_CLIENT_SECRET,
    access_token=settings.CTRADER_ACCESS_TOKEN,
    account_id=int(settings.CTRADER_ACCOUNT_ID),
    host_type=settings.CTRADER_HOST_TYPE,   # "demo" or "live"
    config=ClientConfig(request_timeout=30.0)
) as client:
    bridge = ModelEventBridge(client.events, client.symbols, client.trading)
    bridge.enable()
    cache_updater = TradingStateCacheUpdater(client.events, client.trading)
    cache_updater.enable()
    ...
```

### Trading API (use EXACTLY these calls in `services/ctrader_executor.py`)

**Place market order:**
```python
position = await client.trading.place_market_order(
    symbol="EURUSD",
    side=TradeSide.BUY,      # or TradeSide.SELL
    volume=0.01,
    stop_loss=1.0900,
    take_profit=1.1100,
    comment="TG-COPIER signal #42"
)
# Returns: Position with .id, .symbol_name, .side, .volume, .entry_price, .stop_loss, .take_profit
```

**Place limit order:**
```python
order = await client.trading.place_limit_order(
    symbol="EURUSD",
    side=TradeSide.BUY,
    volume=0.01,
    price=1.0950,
    stop_loss=1.0900,
    take_profit=1.1100,
    time_in_force=TimeInForce.GOOD_TILL_CANCEL,
    comment="TG-COPIER limit #42"
)
# Returns: Order with .id, .limit_price
```

**Modify position SL/TP:**
```python
await client.trading.modify_position(
    position_id=position.id,
    stop_loss=1.0950,
    take_profit=1.1200
)
```

**Close position (full or partial):**
```python
await client.trading.close_position(position_id=position.id)             # full
await client.trading.close_position(position_id=position.id, volume=0.5) # partial
```

**Cancel pending order:**
```python
await client.trading.cancel_order(order_id=order.id)
```

**Get open positions:**
```python
positions = await client.trading.get_positions()
# list[Position]
```

**Get account info:**
```python
account = await client.account.get_info()
# .balance, .equity, .margin, .free_margin, .margin_level, .currency
```

**Risk validation before order:**
```python
validation = await client.risk.validate_trade_risk(
    symbol=signal.symbol,
    volume=computed_volume,
    side=signal.direction,
    max_risk_percent=settings.MAX_RISK_PERCENT
)
if not validation["valid"]:
    raise RuntimeError(validation["warnings"])
```

**Calculate margin pre-trade:**
```python
margin_info = await client.risk.get_expected_margin(symbol, volume)
# .margin, .formatted_margin, .buy_margin, .sell_margin
```

**Trade history:**
```python
summary = await client.history.get_performance_summary(days=30)
# .total_deals, .win_rate, .total_pnl, .net_pnl, .profit_factor ...
deals = await client.history.get_deals(days=7, max_rows=500)
```

**Live event hooks (for WebSocket push to frontend):**
```python
client.events.on("model.position", on_position_update)
client.events.on("model.deal", on_deal_closed)
client.events.on("model.order", on_order_update)
client.events.on("model.execution_error", on_exec_error)
```

**Symbol resolution:**
```python
symbol_info = await client.symbols.get_symbol("XAUUSD")
# .name, .digits, .pip_size, .lot_size_units
```

**Error handling (always wrap executor calls):**
```python
from ctc.utils.errors import (
    CTraderError, AuthenticationError,
    RequestTimeoutError, InvalidRequestError
)
try:
    position = await client.trading.place_market_order(...)
except InvalidRequestError as e:
    logger.error(f"Invalid order params: {e}")
except RequestTimeoutError:
    logger.error("cTrader timeout — retry")
except CTraderError as e:
    logger.error(f"cTrader error: {e}")
```

---

## STACK

### Backend
- Language: Python 3.11+
- Framework: FastAPI (async) - 40+ routes across 15+ routers
- Telegram client: Telethon (userbot — reads any channel without bot invitation)
- cTrader connector: `ctc` (mrme000m/ctrader-async) — as shown above
- MT4/MT5 connector: MetaAPI Python SDK (`metaapi-cloud-sdk`)
- Signal parser: Google Gemini Flash (`google-generativeai`) with regex fallback
- DB: SQLAlchemy (async) + SQLite (dev) / PostgreSQL (prod) - 6 tables with enhanced fields
- Auth: JWT (`python-jose`)
- Config: `.env` via `python-dotenv` with multi-DB support
- Advanced services: price streaming, risk management, signal correlation, position sizing

### Frontend
- React 19 + TypeScript + Vite
- Tailwind CSS 4 + shadcn/ui
- TanStack Query (React Query)
- Recharts (equity / P&L charts) + TradingView integration
- React Router v6
- 25+ components including Live Dashboard, Risk Management, Position Calculator, Signal Charts
- Real-time WebSocket integration with typed events
- Advanced features: signal replay, correlation tracking, risk profiles

---

## BACKEND MODULES

### `services/telegram_listener.py`
- Telethon userbot with API_ID + API_HASH + SESSION_STRING
- Subscribes to channel IDs stored in DB
- On new message: passes raw text to `signal_parser`
- Handles: text, forwarded messages, edited messages (SL/TP update)

### `services/signal_parser.py`
- Primary path: Gemini Flash structured extraction
  - Prompt returns JSON: `{ symbol, direction, entry, sl, tp1, tp2, tp3, order_type, raw_text, confidence }`
  - If `confidence < 0.7`: fall back to regex or flag as PENDING_REVIEW
- Regex fallback covers at minimum:
  - `XAUUSD BUY 1920 SL 1910 TP 1935`
  - `#EURUSD SELL NOW | SL: 1.0850 | TP1: 1.0800`
  - `GBPUSD Long @ 1.2650 – Stop: 1.2600 – Target: 1.2750`
- Symbol normalizer: GOLD→XAUUSD, US30→US30.cash, NAS100→USTEC, etc.
- Stores every raw message + parsed JSON in `signals` table

### `services/ctrader_executor.py`  ← USES ctc LIBRARY
- Manages one long-lived `CTraderClient` async context per configured account
- Enables `ModelEventBridge` + `TradingStateCacheUpdater` on connect
- Registers `client.events` listeners to push position/deal/order updates
  to the WebSocket hub
- Public interface (called by `trade_manager`):
  ```python
  async def place_order(signal: ParsedSignal, account: Account) -> TradeRecord
  async def modify_trade(trade_id: int, new_sl: float, new_tp: float)
  async def close_trade(trade_id: int, volume: float | None = None)
  async def get_positions(account_id: int) -> list[Position]
  async def get_account_info(account_id: int) -> AccountInfo
  ```
- Volume calculation: fixed lot OR `% of balance / pip-risk` formula
- Pre-trade risk gate: call `client.risk.validate_trade_risk(...)` before every order

### `services/mt_executor.py`
- MetaAPI Python SDK connection per MT4/MT5 account
- Same public interface as `ctrader_executor.py` for uniform routing

### `services/trade_manager.py`
- Receives `ParsedSignal` → looks up routing rules (channel → account list)
- Risk engine checks:
  - Max daily drawdown guard (stop trading if exceeded)
  - Max concurrent trades per symbol
  - Duplicate signal dedup (same symbol+direction within N minutes)
- Dispatches to correct executor(s)
- Writes `Trade` record to DB; updates on close/error

### `api/` — FastAPI routers (15+ routers, 40+ endpoints)
**Core APIs:**
- `POST /auth/login` → JWT
- `GET/POST/DELETE /channels` — manage Telegram channel subscriptions
- `GET/POST/DELETE /accounts` — manage broker account configs
- `GET/POST /routing` — channel → account routing rules
- `GET /signals` — paginated signal log (with status filter)
- `GET /trades` — open + closed trades
- `POST /trades/{id}/close` — manual close
- `GET /dashboard/stats` — summary: trades, win rate, P&L, drawdown
- `WS /ws` — push live events to frontend (new signal, trade opened/closed, account update)

**Advanced APIs (Phase 5):**
- `GET/POST/PATCH/DELETE /execution/{account_id}/orders` — Direct broker execution
- `GET /execution/{account_id}/positions` — Real-time positions
- `GET /execution/{account_id}/account` — Account info
- `GET /execution/{account_id}/prices` — Current quotes
- `POST /execution/{account_id}/positions/{id}/close` — Close position
- `GET/POST /positions/{account_id}` — Position management & reconciliation
- `GET /prices/{symbol}/historical` — Historical OHLCV data
- `GET /prices/{symbol}/current` — Current bid/ask
- `GET/POST /brokers/config-status` — Broker validation
- `GET/POST /risk/*` — Risk management (3 endpoints)
- `GET/POST /accounts_risk/*` — Account risk (4 endpoints)
- `GET/POST /risk_profile/*` — Risk profiles (3 endpoints)
- `GET /position_calculator/*` — Position sizing
- `GET /symbol_diagnostics/*` — Symbol diagnostics
- `GET /activity_logs/*` — Activity logging
- `GET /system/*` — System status

### `services/notifier.py`
- Telegram bot push to admin on: signal received, trade opened/closed, errors
- Optional Discord webhook

---

## FRONTEND PAGES (25+ Components)

### `/` — Dashboard
- Equity curve (Recharts + TradingView integration, 7d/30d/all toggle)
- Stat cards: Trades, Win Rate, P&L, Drawdown
- Recent signals feed with status badge (PARSED / EXECUTED / FAILED / SKIPPED)
- Live open positions table (updates via WebSocket)
- Real-time price widgets

### `/live-dashboard` — Live Dashboard
- Real-time signal charts
- Live price streaming
- Active position monitoring
- Trade execution visualization

### `/channels`
- Table: name, ID, status, last signal time, lot multiplier
- Add channel modal (enter username or ID)
- Per-channel: enable toggle, lot multiplier, symbol whitelist, cooldown
- Channel performance analytics

### `/accounts`
- List: cTrader badge vs MT4/5 badge, label, live balance/equity/P&L
- Add account modal: choose type → fill credentials
- Balance/equity polled via WS
- Account risk settings
- Broker configuration panel

### `/signals`
- Paginated table: Time | Channel | Raw | Parsed JSON | Status | Linked Trade
- Filter by status / channel / date
- "Execute manually" button for PENDING/FAILED signals
- Signal correlation tracking
- Signal replay functionality
- Signal chart visualization

### `/trades`
- Open + closed trades table
- Columns: Symbol | Dir | Entry | Exit | SL | TP | Lots | P&L | Duration | Account
- CSV export
- Trade correlation with signals
- Position size analysis

### `/risk-management` — Risk Management
- Risk per trade calculator
- Position sizing calculator
- Account risk settings
- Risk profile management
- Risk analytics dashboard

### `/settings`
- Telegram session flow (phone OTP in-browser via backend endpoint)
- Global risk: default lot, max daily DD %, max concurrent trades
- Notification config: admin TG ID, Discord webhook
- System configuration
- Broker auto-configuration

### Additional Components
- `SignalChart.tsx` — Signal visualization
- `LiveSignalChart.tsx` — Real-time signal charts
- `PositionSizeCalculator.tsx` — Position sizing tool
- `RiskControlCard.tsx` — Risk monitoring
- `SignalReplayPanel.tsx` — Historical signal replay
- `SystemStatusPanel.tsx` — System health monitoring
- `BrokerConfigPanel.tsx` — Broker configuration

---

## DB SCHEMA (SQLAlchemy async models)

```python
# channels: id, tg_channel_id, name, is_enabled, lot_multiplier, symbol_filter, cooldown_min
# accounts: id, type (ctrader|mt4|mt5), label, credentials_json (Fernet-encrypted), is_active
# routing_rules: id, channel_id FK, account_id FK, lot_multiplier_override, is_enabled
# signals: id, channel_id FK, received_at, raw_text, parsed_json, status, confidence
# trades: id, signal_id FK, account_id FK, symbol, direction, volume, entry, sl, tp,
#         broker_position_id, open_time, close_time, pnl, status (open|closed|error)
# system_config: key, value (for runtime settings)
```

---

## ENV VARIABLES

```ini
# Telegram (userbot)
TG_API_ID=
TG_API_HASH=
TG_SESSION_STRING=

# Gemini
GEMINI_API_KEY=

# cTrader (ctc library)
CTRADER_CLIENT_ID=
CTRADER_CLIENT_SECRET=
CTRADER_ACCESS_TOKEN=
CTRADER_ACCOUNT_ID=
CTRADER_HOST_TYPE=demo        # or live

# MetaAPI (MT4/5)
META_API_TOKEN=
META_API_ACCOUNT_ID=

# App
SECRET_KEY=
POSTGRES_URI=postgresql+asyncpg://...
DIRECT_URL=postgresql://...
ADMIN_TG_BOT_TOKEN=
ADMIN_TG_USER_ID=
MAX_RISK_PERCENT=2.0

# Frontend
VITE_API_BASE_URL=http://localhost:8000
```

---

## DIRECTORY STRUCTURE

```
tg-copier-pro/
├── backend/
│   ├── main.py
│   ├── api/
│   │   ├── auth.py
│   │   ├── channels.py
│   │   ├── accounts.py
│   │   ├── routing.py
│   │   ├── signals.py
│   │   ├── trades.py
│   │   ├── dashboard.py
│   │   └── ws.py
│   ├── services/
│   │   ├── telegram_listener.py
│   │   ├── signal_parser.py
│   │   ├── ctrader_executor.py   ← ctc library
│   │   ├── mt_executor.py
│   │   ├── trade_manager.py
│   │   └── notifier.py
│   ├── models/db.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   └── risk.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── pages/
│   │   ├── components/
│   │   ├── hooks/
│   │   └── api/
│   ├── package.json
│   └── vite.config.ts
├── libs/
│   └── ctrader-async/          ← git submodule or local copy
├── docker-compose.yml
└── .env.example
```

---

## BUILD ORDER

1. Backend scaffold — FastAPI app, DB models, JWT auth
2. Telegram listener — Telethon session + channel subscription loop
3. Signal parser — Gemini Flash + regex fallback + symbol normalizer
4. cTrader executor — `ctc` client lifecycle, order functions, event hooks
5. MT4/5 executor — MetaAPI SDK wrapper
6. Trade manager — routing + risk engine + DB writes
7. REST API routers + WebSocket hub
8. Frontend shell — Vite + React Router + auth page
9. Dashboard page — equity chart + stats + live positions
10. Channels, Accounts, Signal Log, Trade History pages
11. Settings page — Telegram session OTP flow
12. Docker-compose packaging

Start with Step 1 and generate complete, runnable production code for each step.
````


***

# Product Requirements Document (PRD)

## Overview

**Product:** TG Copier Pro
**Type:** Open-source, self-hosted trading automation server
**Purpose:** Parse Telegram forex/crypto signals and execute them on cTrader and MT4/MT5, with a real-time web dashboard for configuration and monitoring.[^1]

***

## Problem Statement

Retail traders copy trades manually from Telegram signal channels to their trading platforms. No production-quality, open-source, self-hosted solution exists that covers cTrader natively, supports MT4/5 simultaneously, and provides a full web dashboard — requiring traders to either pay for closed-source tools or write bespoke glue code.[^2][^3]

***

## Goals \& Success Metrics

| Goal | Metric |
| :-- | :-- |
| End-to-end signal execution | < 3 sec from Telegram message to cTrader order |
| Parse accuracy | ≥ 90% across common signal formats |
| cTrader native integration | Uses `ctc` (`ctrader-async`) library — no raw sockets |
| Multi-platform | cTrader + MT4 + MT5 from one instance |
| Web-only operation | Zero CLI needed after initial deploy |
| Reliability | < 0.1% missed signals under normal network |


***

## cTrader Integration Specification

The cTrader connector uses `mrme000m/ctrader-async` (`ctc`) exclusively.  Key library facts relevant to implementation:[^1]

- **Client init** — `CTraderClient(client_id, client_secret, access_token, account_id, host_type)` as async context manager[^1]
- **Event bridge** — `ModelEventBridge` + `TradingStateCacheUpdater` must be enabled on connect to keep position/order caches warm and emit stable domain events[^1]
- **Order placement** — `client.trading.place_market_order()`, `place_limit_order()` with full SL/TP/comment support[^1]
- **Advanced protection** — `relative_stop_loss`, `trailing_stop_loss`, `guaranteed_stop_loss`, `stop_trigger_method` fields available on `place_limit_order()`[^1]
- **Risk gate** — `client.risk.validate_trade_risk()` called before every order; `get_expected_margin()` for pre-trade sizing[^1]
- **Live events** — `client.events.on("model.position" | "model.deal" | "model.order" | "model.execution_error", handler)` for real-time WebSocket push to frontend [^1]
- **History** — `client.history.get_performance_summary(days=N)` and `get_deals()` power the Trade History page[^1]
- **Error types** — `InvalidRequestError`, `RequestTimeoutError`, `AuthenticationError`, `CTraderError` from `ctc.utils.errors`[^1]

***

## Feature Breakdown

### F1 — Telegram Listener

- Telethon userbot (reads public/private channels without bot invitation)
- Subscribes to channel list from DB; supports add/remove at runtime
- Handles text, forwarded messages, and **edited** messages (SL/TP update → `modify_position`)


### F2 — AI + Regex Signal Parser

- Primary: Gemini Flash returns structured JSON with `confidence` score
- Fallback: 5+ built-in regex patterns for common formats
- Symbol normalizer maps GOLD→XAUUSD, US30→US30.cash, NAS100→USTEC, etc.
- Every raw message + parsed result stored in DB for full audit trail


### F3 — cTrader Executor (`ctc` library)[^1]

- One persistent `CTraderClient` instance per configured account
- Full order lifecycle: market open → modify SL/TP → partial/full close → cancel pending
- Pre-trade risk validation via `client.risk.validate_trade_risk()`
- Live position/deal events forwarded to WebSocket hub for dashboard updates


### F4 — MT4/MT5 Executor (MetaAPI)

- MetaAPI Python SDK — cloud bridge, no local MT terminal required
- Identical `place_order / modify / close` interface as cTrader executor


### F5 — Risk \& Trade Manager

- Per-account: fixed lot or % balance with pip-risk sizing
- Guards: max daily drawdown, max concurrent trades per symbol, duplicate signal dedup
- Full trade lifecycle tracked in DB (open → modify → close → P\&L)


### F6 — Web Dashboard

- React 18 + Tailwind + shadcn/ui, real-time via WebSocket
- 6 pages: Dashboard, Channels, Accounts, Signal Log, Trade History, Settings


### F7 — Channel → Account Routing

- Many-to-many mapping: one channel can route to multiple accounts
- Per-route lot multiplier (e.g., 0.5× demo, 1× live)
- Enable/disable routes without deleting channel or account config


### F8 — Notifications

- Telegram bot push to admin: signal parsed, trade opened/closed, errors
- Optional Discord webhook

***

## Non-Functional Requirements

- **Self-hosted:** full stack via `docker-compose up`; no cloud dependency
- **Async-first:** all I/O uses `asyncio`; no blocking calls in hot paths
- **Secure:** credentials Fernet-encrypted at rest; JWT API auth; `.env` for secrets
- **Extensible:** adding a new broker = implement `BaseExecutor` interface (3 methods)
- **Observable:** structured logging, `/dashboard/stats` endpoint, WS live feed

***

## Out of Scope (v1)

- Broker-to-broker copy trading (non-signal-based)
- Mobile app / PWA
- Multi-tenant / SaaS mode
- Backtesting or strategy evaluation
- TradingView webhook ingestion (separate doc exists in the `ctc` library)[^1]

***

## System Architecture

```
Telegram Channels
       │
       ▼
Telethon Userbot Listener
       │  raw message
       ▼
Signal Parser  (Gemini Flash + Regex + Symbol Normalizer)
       │  ParsedSignal { symbol, direction, entry, sl, tp[], volume }
       ▼
Trade Manager  (routing rules + risk engine + dedup)
       │                          │
       ▼                          ▼
ctrader_executor.py          mt_executor.py
(ctc CTraderClient)          (MetaAPI SDK)
       │                          │
       ▼                          ▼
cTrader Live/Demo           MT4/MT5 Accounts
       │                          │
       └──────────┬───────────────┘
                  ▼
         SQLite / PostgreSQL
                  │
                  ▼
         FastAPI REST + WebSocket Hub
                  │
                  ▼
         React Web Dashboard
     (Dashboard / Channels / Accounts /
      Signal Log / Trade History / Settings)
```


***

## Suggested Repo

`tg-copier-pro` — MIT License — Python + TypeScript monorepo with `libs/ctrader-async` as a git submodule[^1]
<span style="display:none">[^4][^5][^6]</span>

<div align="center">⁂</div>

[^1]: repomix-output-mrme000m-ctrader-async.git.xml
