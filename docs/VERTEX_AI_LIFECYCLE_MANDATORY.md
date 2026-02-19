# Vertex AI Signal Lifecycle Management (MANDATORY)

## Overview

The system now **REQUIRES** Google Vertex AI Gemini for all signal processing. This provides deterministic, context-aware lifecycle management for trading signals.

## Architecture

```
┌─────────────────┐     ┌─────────────────────────────┐     ┌─────────────────┐
│  Telegram Msg   │────→│ SignalLifecycleManager      │────→│  Signal Record  │
│  (current)      │     │ (Vertex AI MANDATORY)       │     │  (with state)   │
└─────────────────┘     └─────────────────────────────┘     └─────────────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │ Context Window (10) │◄── Last 10 messages
                    │   + State History   │    from signal start
                    └─────────────────────┘
                               │
                               ▼
                    ┌─────────────────────┐
                    │   Vertex AI Gemini  │
                    │  (Deterministic)    │
                    └─────────────────────┘
```

## Lifecycle State Machine

```
┌─────────┐     ┌─────────┐     ┌──────────┐     ┌────────┐
│  ENTRY  │────→│ ACTIVE  │────→│ MODIFIED │────→│ CLOSED │
└────┬────┘     └────┬────┘     └────┬─────┘     └────────┘
     │               │               │
     │               │               └────────────────────┐
     │               │                                    │
     └──────────────→│ INVALIDATED (terminal)             │
                     └────────────────────────────────────┘
```

### Phase Definitions

| Phase | Description | Transition Triggers |
|-------|-------------|---------------------|
| **ENTRY** | Initial signal posted, order not yet filled | Entry filled → ACTIVE, Cancelled → INVALIDATED |
| **ACTIVE** | Order filled, position is open | SL/TP adjusted → MODIFIED, Close → CLOSED |
| **MODIFIED** | SL/TP adjusted from original | Additional changes → MODIFIED, Final close → CLOSED |
| **CLOSED** | Position closed (terminal) | N/A |
| **INVALIDATED** | Signal cancelled before execution (terminal) | N/A |

## Configuration (MANDATORY)

Add to your `.env` file:

```bash
# MANDATORY Vertex AI Configuration
VERTEX_PROJECT_ID=your-gcp-project-id
VERTEX_LOCATION=us-central1

# Authentication (choose ONE):
# Option A: API Key (simpler)
VERTEX_API_KEY=your-vertex-api-key

# Option B: Service Account (more secure)
VERTEX_SERVICE_ACCOUNT_FILE=/path/to/service-account-key.json
# OR set environment variable:
# GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account-key.json
```

### Optional Configuration

```bash
# Model selection (default: gemini-2.0-flash)
VERTEX_MODEL=gemini-2.0-flash

# Legacy Gemini (kept for reference, not used)
# GEMINI_API_KEY=...  # No longer used
```

## Setup Instructions

1. **Run the setup script** to validate configuration:
   ```bash
   python backend/scripts/setup_vertex_ai.py
   ```

2. **If not configured**, follow the setup instructions printed by the script:
   - Create a Google Cloud project
   - Enable Vertex AI API
   - Create API key or service account
   - Add configuration to `.env`

3. **Run migrations** to add the `context_state_json` column:
   ```bash
   cd backend
   alembic upgrade head
   ```

## How It Works

### Context Window

The system maintains a sliding window of the **last 10 messages** from the channel:

```python
# When a new message arrives:
1. Fetch last 9 messages from DB (24h lookback)
2. Add current message (total: 10 messages)
3. Include signal state history (if exists)
4. Send to Vertex AI for analysis
```

### State Persistence

Signal state is persisted in the database:

```python
# Signal.context_state_json contains:
{
    "signal_id": 123,
    "telegram_message_id": 456789,
    "symbol": "XAUUSD",
    "direction": "BUY",
    "current_phase": "MODIFIED",
    "entry_price": 2950.50,
    "current_sl": 2950.50,  # Moved to breakeven
    "current_tp1": 2970.00,
    "phase_history": [
        {"timestamp": "2026-02-19T10:00:00Z", "from": null, "to": "ENTRY", "intent": "ENTRY"},
        {"timestamp": "2026-02-19T10:05:00Z", "from": "ENTRY", "to": "ACTIVE", "intent": "UPDATE"},
        {"timestamp": "2026-02-19T10:30:00Z", "from": "ACTIVE", "to": "MODIFIED", "intent": "MODIFY"}
    ],
    "modification_count": 1,
    "tp_hits": [],
    "context_message_ids": [456789, 456790, 456791]
}
```

### Deterministic Phase Transitions

The system enforces valid transitions:

| From | To | Allowed | Example Trigger |
|------|-----|---------|-----------------|
| ENTRY | ACTIVE | ✅ | "Entry filled", "Order executed" |
| ENTRY | INVALIDATED | ✅ | "Signal cancelled", "Deleted" |
| ENTRY | CLOSED | ✅ | "Closed manually" (rare) |
| ACTIVE | MODIFIED | ✅ | "SL moved to BE", "Trailing stop" |
| ACTIVE | CLOSED | ✅ | "TP hit", "SL hit", "Expired" |
| MODIFIED | MODIFIED | ✅ | Additional adjustments |
| MODIFIED | CLOSED | ✅ | Final close after modifications |
| CLOSED | * | ❌ | Terminal state |
| INVALIDATED | * | ❌ | Terminal state |

If an invalid transition is attempted, the system:
1. Logs a warning
2. Maintains the previous phase
3. Records the attempted transition in correlation_note

## Intent Classification

Vertex AI classifies each message into one of these intents:

| Intent | Description | Phase Impact |
|--------|-------------|--------------|
| **ENTRY** | New trading signal | Creates ENTRY phase |
| **UPDATE** | Status update on existing signal | May transition to ACTIVE/MODIFIED |
| **MODIFY** | SL/TP adjustment | Transitions to MODIFIED |
| **CLOSE** | Position closure | Transitions to CLOSED |
| **CANCEL** | Signal cancellation | Transitions to INVALIDATED |
| **INFO** | Informational (not actionable) | No phase change |
| **UNKNOWN** | Cannot determine | No phase change |

## Update Types

When intent is UPDATE or MODIFY, further classified as:

| Update Type | Description |
|-------------|-------------|
| BREAKEVEN | SL moved to entry price |
| TRAILING_STOP | SL trailed behind price |
| TP_PARTIAL | Partial take profit hit |
| SL_ADJUST | Stop loss manually adjusted |
| TP_ADJUST | Take profit manually adjusted |
| ENTRY_FILL | Entry order filled |
| PENDING_ACTIVATED | Pending order became active |
| OTHER | Other update type |

## Close Reasons

When phase is CLOSED, reason is classified as:

| Close Reason | Description |
|--------------|-------------|
| TP_HIT | Take profit reached |
| SL_HIT | Stop loss hit |
| MANUAL_CLOSE | Manually closed by trader |
| BREAKEVEN | Closed at breakeven (0 pips) |
| PARTIAL_CLOSE | Partial position closed |
| EXPIRED | Order expired |
| UNKNOWN | Unknown close reason |

## API Usage

### Processing a Message

```python
from backend.services.signal_lifecycle_manager import SignalLifecycleManager

# Initialize (validates Vertex AI config)
manager = SignalLifecycleManager(window_size=10)

# Process message
lifecycle = await manager.process_message(
    current_message={
        "message_id": 123456,
        "timestamp": datetime.now(timezone.utc),
        "text": "XAUUSD TP1 HIT +20 pips",
        "is_edit": False,
        "reply_to_message_id": None,
    },
    channel_id=1,
    db=db_session,
)

# Access results
print(lifecycle.intent)       # CLOSE
print(lifecycle.phase)        # CLOSED
print(lifecycle.close_reason) # TP_HIT
print(lifecycle.pnl_pips)     # 20
print(lifecycle.is_new_signal) # False
```

### Finding Parent Signal

```python
from backend.services.signal_lifecycle_manager import find_parent_signal_id

parent_id = await find_parent_signal_id(
    lifecycle=lifecycle,
    channel_id=1,
    db=db_session,
)
# Returns: signal_id of parent entry signal
```

## WebSocket Events

New lifecycle-specific WebSocket events are broadcast:

### signal_received
Standard event for all messages.

### signal_parsed
When a signal is successfully parsed (confidence >= 0.7).

### signal_modified
When a signal transitions to MODIFIED phase.

```json
{
  "type": "signal_modified",
  "payload": {
    "signal_id": 123,
    "update_type": "BREAKEVEN",
    "new_sl": 2950.50,
    "phase": "MODIFIED"
  }
}
```

### signal_closed
When a signal transitions to CLOSED phase.

```json
{
  "type": "signal_closed",
  "payload": {
    "signal_id": 123,
    "close_reason": "TP_HIT",
    "pnl_pips": 20,
    "phase": "CLOSED"
  }
}
```

## Database Schema

### signals table

| Column | Type | Description |
|--------|------|-------------|
| message_intent | VARCHAR(16) | Classified intent |
| lifecycle_phase | VARCHAR(16) | Current phase |
| update_type | VARCHAR(32) | Type of update |
| parent_signal_id | INTEGER | Reference to parent |
| correlation_note | TEXT | Explanation of relationship |
| context_state_json | TEXT | Persistent state JSON |
| confidence | FLOAT | AI confidence (0-1) |

### Migration

```bash
# Add context_state_json column
alembic upgrade 20260219_053813
```

## Error Handling

### Vertex AI Not Configured

If Vertex AI is not configured on startup:
- Critical error logged
- System continues but signals will fail to process
- Each signal will be stored with `status=FAILED` and error message

### Vertex AI Call Fails

If Vertex AI call fails during processing:
- Signal stored with `status=FAILED`
- Error message contains failure reason
- WebSocket broadcasts error event
- System continues processing next messages

### Invalid Phase Transition

If AI suggests invalid transition:
- Warning logged
- Phase maintained at previous valid state
- Correlation note records attempted transition
- Processing continues

## Comparison: Old vs New

| Aspect | Old (signal_parser.py) | New (signal_lifecycle_manager.py) |
|--------|------------------------|-----------------------------------|
| AI Usage | Optional (fallback to regex) | **MANDATORY** |
| Context | Single message | **Last 10 messages** |
| Lifecycle Tracking | Basic | **Full state machine** |
| Phase Enforcement | None | **Deterministic rules** |
| State Persistence | None | **JSON in database** |
| Parent Linking | Regex-based | **AI-powered correlation** |
| Update Classification | Basic | **9 update types** |
| Close Reason | None | **6 close reasons** |

## Deprecation

The `signal_parser.py` module is **DEPRECATED** and will be removed:

```python
# DEPRECATED - Do not use
from backend.services.signal_parser import parse_signal

# USE INSTEAD
from backend.services.signal_lifecycle_manager import SignalLifecycleManager
```

## Troubleshooting

### "Vertex AI is MANDATORY but not properly configured"

Run setup script:
```bash
python backend/scripts/setup_vertex_ai.py
```

### Rate Limit Errors

If you see 429 errors:
- Check quota in Google Cloud Console
- Consider using service account instead of API key
- Request quota increase if needed

### Invalid JSON Responses

If Vertex AI returns non-JSON:
- Check temperature setting (should be 0.05 for determinism)
- Review prompt template for clarity
- Check model version compatibility

### Phase Not Transitioning

If a signal stays in wrong phase:
- Check `correlation_note` for blocked transitions
- Review message text for clear intent indicators
- Check `context_state_json` for state history

## Performance Considerations

- **API Latency**: ~500ms-2s per request
- **Rate Limiting**: Built-in 50 req/sec limit
- **Context Size**: 10 messages max to fit token limits
- **Database**: Context state JSON adds ~1-2KB per signal
- **Caching**: Signal state cached in DB, not memory

## Security

- API keys stored in environment variables
- Service account JSON files should have restricted permissions
- Context state JSON does not contain sensitive pricing data
- All Vertex AI calls use HTTPS

## References

- [Vertex AI Documentation](https://cloud.google.com/vertex-ai/docs)
- [Gemini API Reference](https://cloud.google.com/vertex-ai/docs/generative-ai/model-reference/gemini)
- [State Machine Pattern](https://en.wikipedia.org/wiki/Finite-state_machine)
