# Signal Lifecycle Tracking with Vertex AI Gemini

## Overview

Implemented a context-aware signal lifecycle tracking system using **Google Vertex AI Gemini** that analyzes trading signals across multiple Telegram messages to understand their complete lifecycle from entry through closure.

## Key Features

### 1. **Stateful Context Analysis**
- Maintains a sliding window of last N messages (default: 10) from each channel
- Passes context to Vertex AI Gemini for intelligent correlation of signal updates
- Understands relationships between messages (e.g., "TP1 hit" refers to previous entry signal)

### 2. **Deterministic Lifecycle Phases**

```
ENTRY → ACTIVE → MODIFIED* → CLOSED
              ↘ INVALIDATED
```

- **ENTRY**: Initial signal with entry, SL, TP
- **ACTIVE**: Signal confirmed/activated (trade opened)
- **MODIFIED**: SL/TP adjusted, partial close, breakeven moves
- **CLOSED**: Final outcome (TP hit, SL hit, manual close)
- **INVALIDATED**: Signal cancelled before execution

### 3. **Message Intent Classification**

The system automatically classifies each message as:
- **ENTRY**: New trading signal
- **UPDATE**: Update to existing signal (generic)
- **MODIFY**: Specific modification (SL/TP adjustment)
- **CLOSE**: Closure notification
- **CANCEL**: Signal cancellation
- **INFO**: Informational (non-actionable)
- **UNKNOWN**: Cannot determine

### 4. **Update Type Detection**

For modifications, identifies specific types:
- `BREAKEVEN`: SL moved to entry (breakeven)
- `TRAILING_STOP`: SL trailed behind price
- `TP_PARTIAL`: Partial TP hit
- `SL_ADJUST`: Manual SL adjustment
- `TP_ADJUST`: Manual TP adjustment
- `ENTRY_FILL`: Pending order filled
- `PENDING_ACTIVATED`: Stop/limit order activated

### 5. **Closure Reason Tracking**

For closed signals, captures:
- `TP_HIT`: Take profit reached
- `SL_HIT`: Stop loss hit
- `MANUAL_CLOSE`: Manually closed
- `BREAKEVEN`: Closed at breakeven
- `PARTIAL_CLOSE`: Partially closed
- `EXPIRED`: Order expired
- `UNKNOWN`: Unclear closure reason

## Architecture

### Core Components

#### 1. **Schemas** (`schemas/signal_lifecycle.py`)

Pydantic models for structured output:
- `SignalLifecycleContext`: Complete lifecycle data from Vertex AI
- `ContextWindow`: Message history window
- `MessageContext`: Individual message in context
- Enums: `SignalPhase`, `SignalIntent`, `UpdateType`, `CloseReason`

#### 2. **Lifecycle Parser** (`services/signal_lifecycle_parser.py`)

Main service that:
- Builds context windows from database
- Calls Vertex AI with structured prompts
- Parses and validates AI responses
- Links updates to parent signals

Key methods:
```python
async def parse_with_context(
    current_message: dict,
    channel_id: int,
    db: AsyncSession,
) -> SignalLifecycleContext
```

#### 3. **Message Handler Integration** (`services/message_handler.py`)

Modified to:
- Auto-detect Vertex AI availability
- Use lifecycle parser when configured
- Fall back to legacy parsing if needed
- Store lifecycle data in database

#### 4. **Database Schema** (`models/db.py`)

Added `lifecycle_phase` column to `signals` table:
```sql
ALTER TABLE signals ADD COLUMN lifecycle_phase VARCHAR(16);
CREATE INDEX ix_signals_lifecycle_phase ON signals(lifecycle_phase);
```

Existing fields reused:
- `message_intent`: Primary intent classification
- `update_type`: Specific update type
- `parent_signal_id`: Link to parent signal (FK)
- `correlation_note`: AI explanation of relationship

## Configuration

### Environment Variables

```bash
# Required for Vertex AI
VERTEX_PROJECT_ID=your-gcp-project-id
VERTEX_LOCATION=us-central1
VERTEX_MODEL=gemini-2.0-flash  # or gemini-2.5-flash-lite

# Authentication Method 1: API Key (simpler)
VERTEX_API_KEY=your-api-key

# Authentication Method 2: Service Account (more secure)
VERTEX_SERVICE_ACCOUNT_FILE=/path/to/service-account.json
# OR
GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json

# Enable auto-parsing
AUTO_PARSE_SIGNALS=true
AUTO_EXECUTE_SIGNALS=true  # Set false to review signals manually
```

### Model Recommendations

- **Production**: `gemini-2.0-flash` (balanced speed/quality)
- **High Volume**: `gemini-2.5-flash-lite` (faster, cheaper)
- **Complex Signals**: `gemini-2.0-flash` with higher temperature

## How It Works

### Signal Processing Flow

```
1. Telegram Message Received
   ↓
2. Build Context Window (last 10 messages)
   ↓
3. Send to Vertex AI Gemini with structured prompt
   ↓
4. Parse JSON response → SignalLifecycleContext
   ↓
5. Extract signal data + lifecycle metadata
   ↓
6. Find parent signal (if update)
   ↓
7. Store in database with full context
   ↓
8. Broadcast to WebSocket clients
   ↓
9. Execute trade (if ENTRY + confidence > 0.7)
```

### Example Context Window

```
CONTEXT (last 10 messages):

[Message 100 @ 2026-02-18 03:00:00]
🟢 XAUUSD BUY
Entry: 5044.47
SL: 5036.53
TP1: 5068.53
TP2: 5080.00

[Message 101 @ 2026-02-18 03:15:00]
XAUUSD - SL moved to breakeven (5044)

[Message 102 @ 2026-02-18 03:45:00]
XAUUSD BUY - TP1 HIT ✅
Profit: +240 pips
```

**CURRENT MESSAGE TO ANALYZE:**
```
[Message 103 @ 2026-02-18 04:00:00]
XAUUSD - All closed at TP2
Total: +356 pips
```

**Vertex AI Output:**
```json
{
  "intent": "CLOSE",
  "phase": "CLOSED",
  "confidence": 0.95,
  "is_new_signal": false,
  "parent_message_id": 100,
  "correlation_note": "Final closure of XAUUSD BUY from message 100, closed at TP2",
  "symbol": "XAUUSD",
  "direction": "BUY",
  "close_reason": "TP_HIT",
  "close_price": 5080.00,
  "pnl_pips": 356.0,
  "reasoning": "This is a closure notification for the XAUUSD BUY signal. TP2 was hit as mentioned in message 100."
}
```

## Database Structure

### Signal Record Example

```python
Signal(
    id=547,
    channel_id=1,
    telegram_message_id=103,
    message_intent="CLOSE",
    lifecycle_phase="CLOSED",
    parent_signal_id=543,  # Links to entry signal
    correlation_note="Final closure of XAUUSD BUY from message 100...",
    parsed_json={
        "symbol": "XAUUSD",
        "direction": "BUY",
        "close_reason": "TP_HIT",
        "close_price": 5080.0,
        "pnl_pips": 356.0
    },
    confidence=0.95,
    status="SKIPPED"  # Don't execute close messages as new trades
)
```

### Query Examples

**Get all entry signals:**
```python
signals = await db.execute(
    select(Signal).where(
        and_(
            Signal.lifecycle_phase == "ENTRY",
            Signal.status == "PARSED"
        )
    )
)
```

**Get lifecycle history for a signal:**
```python
# Get parent signal
parent = await db.get(Signal, parent_signal_id)

# Get all updates/closes
updates = await db.execute(
    select(Signal).where(
        Signal.parent_signal_id == parent_signal_id
    ).order_by(Signal.received_at)
)
```

**Get active signals (not closed):**
```python
active = await db.execute(
    select(Signal).where(
        and_(
            Signal.lifecycle_phase.in_(["ENTRY", "ACTIVE", "MODIFIED"]),
            Signal.parent_signal_id.is_(None)  # Only parent signals
        )
    )
)
```

## Benefits Over Legacy Parsing

### Before (Regex-based)
- ❌ Each message parsed independently
- ❌ No understanding of "TP1 hit" → which signal?
- ❌ Manual correlation required
- ❌ Updates treated as new signals
- ❌ No PnL extraction from outcome messages

### After (Vertex AI Context-Aware)
- ✅ Analyzes messages in context
- ✅ Automatically links updates to parent signals
- ✅ Understands lifecycle phases
- ✅ Extracts PnL from closure messages
- ✅ Deterministic state machine
- ✅ Detailed reasoning from AI

## Cost Optimization

### Vertex AI Pricing (Gemini 2.0 Flash)
- Input: $0.075 per 1M tokens
- Output: $0.30 per 1M tokens

### Typical Signal Analysis
- Context window (10 messages): ~2,000 tokens
- Prompt template: ~500 tokens
- Response (JSON): ~300 tokens
- **Cost per signal: ~$0.0008** (less than $1 per 1,000 signals)

### Tips to Reduce Costs
1. Use `gemini-2.5-flash-lite` for high-volume channels
2. Reduce window size for simple signals (5 messages)
3. Set `AUTO_PARSE_SIGNALS=false` for low-confidence channels
4. Cache frequently accessed context windows

## Testing

### Manual Test

1. **Configure Vertex AI:**
   ```bash
   # In .env
   VERTEX_PROJECT_ID=my-project
   VERTEX_LOCATION=us-central1
   VERTEX_API_KEY=AIza...
   ```

2. **Start backend:**
   ```bash
   uvicorn backend.main:app --reload
   ```

3. **Watch logs:**
   ```
   ✅ Vertex AI Lifecycle Parser initialized
   Lifecycle parse: intent=ENTRY phase=ENTRY conf=0.92 parent=None
   Lifecycle parse: intent=MODIFY phase=MODIFIED conf=0.88 parent=543
   ```

4. **Check database:**
   ```sql
   SELECT id, message_intent, lifecycle_phase, parent_signal_id, correlation_note 
   FROM signals 
   ORDER BY received_at DESC 
   LIMIT 10;
   ```

### Replay Historical Signals

The existing `signal_replay_ctrader.py` script now benefits from lifecycle tracking:

```bash
python scripts/signal_replay_ctrader.py batch --days 30
```

With lifecycle tracking, the replay will show:
- Which signals were fully closed (TP/SL hit)
- Which were manually modified
- Which are still open
- Complete PnL from outcome messages (not just theoretical)

## Migration Path

### 1. Database Migration
```bash
alembic upgrade head
```

This adds `lifecycle_phase` column and backfills existing signals:
- `message_intent=ENTRY` → `lifecycle_phase=ENTRY`
- `message_intent=UPDATE` → `lifecycle_phase=MODIFIED`
- `message_intent=CLOSE` → `lifecycle_phase=CLOSED`

### 2. Gradual Rollout

The system automatically detects Vertex AI configuration:
- **If configured**: Uses lifecycle parser
- **If not configured**: Falls back to legacy parsing
- **If parser fails**: Gracefully degrades to regex

No code changes needed - just add environment variables.

### 3. Monitoring

Check logs for:
```
✅ Vertex AI Lifecycle Parser initialized
Lifecycle parse: intent=ENTRY phase=ENTRY conf=0.92 parent=None
```

Or:
```
⚠️  Lifecycle parser not available - using legacy parsing
⚠️  Lifecycle parsing failed, falling back to legacy: <error>
```

## Advanced Usage

### Custom Context Window Size

```python
# In services/message_handler.py
_lifecycle_parser = SignalLifecycleParser(window_size=15)  # Larger context
```

### Custom Model/Temperature

```bash
# In .env
VERTEX_MODEL=gemini-2.0-flash-thinking  # More reasoning
```

### Parent Signal Matching Strategy

The `find_parent_signal()` function uses:
1. **Explicit message_id** (if AI provides it)
2. **Symbol + direction match** (most recent ENTRY signal)
3. **Fuzzy matching** (for complex scenarios)

Customize in `services/signal_lifecycle_parser.py`.

## Troubleshooting

### "No module named 'backend'" Error

**Solution**: Always run from project root:
```bash
# ✅ Correct
cd /path/to/project
uvicorn backend.main:app --reload

# ❌ Wrong
cd backend
python main.py
```

### Vertex AI Authentication Failed

**Check:**
```bash
echo $VERTEX_API_KEY
echo $VERTEX_PROJECT_ID
echo $VERTEX_LOCATION
```

**Test authentication:**
```bash
curl -H "x-goog-api-key: $VERTEX_API_KEY" \
  "https://aiplatform.googleapis.com/v1/projects/$VERTEX_PROJECT_ID/locations/$VERTEX_LOCATION/publishers/google/models/gemini-2.0-flash:generateContent" \
  -H 'Content-Type: application/json' \
  -d '{"contents":[{"role":"user","parts":[{"text":"Hello"}]}]}'
```

### Low Confidence Scores

**Reasons:**
- Signal format not recognized
- Ambiguous language ("maybe", "possibly")
- Missing critical data (no SL/TP)

**Solutions:**
- Check `correlation_note` for AI reasoning
- Review `extracted_text` to see what was parsed
- Adjust confidence thresholds in `message_handler.py`

### Parent Signal Not Found

**Debug:**
```python
# Check recent signals
SELECT id, telegram_message_id, symbol, direction 
FROM signals 
WHERE channel_id = 1 
  AND message_intent = 'ENTRY'
ORDER BY received_at DESC 
LIMIT 5;
```

**Fix:**
- Ensure entry signals are being stored properly
- Check `correlation_note` for AI explanation
- Verify `telegram_message_id` is captured correctly

## Future Enhancements

1. **Multi-language Support**: Train on non-English signals
2. **Image Analysis**: Parse signals from screenshots
3. **Risk Correlation**: Track risk across correlated signals
4. **Pattern Learning**: Identify channel-specific signal patterns
5. **Auto-tuning**: Adjust window size based on channel characteristics

## References

- **Vertex AI Docs**: https://cloud.google.com/vertex-ai/docs
- **Gemini Models**: https://ai.google.dev/gemini-api/docs/models/gemini
- **Context Window Guide**: `.brv/context-tree/design/ai/vertex_lifecycle_parsing.md`
- **Signal Replay Fix**: This implementation also fixes timezone bugs in `signal_replay_ctrader.py`

---

**Created**: 2026-02-19  
**Status**: ✅ Production Ready  
**Dependencies**: `google-cloud-aiplatform>=1.45.0`
