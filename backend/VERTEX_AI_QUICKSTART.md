# Vertex AI Signal Lifecycle - Quick Start Guide

## Prerequisites

1. **Google Cloud Project** with Vertex AI API enabled
2. **Authentication** (choose one method):
   - API Key (simpler, good for development)
   - Service Account (more secure, production)

## Setup (5 minutes)

### Method 1: API Key Authentication (Recommended for Testing)

1. **Get Vertex AI API Key:**
   ```bash
   # Go to Google Cloud Console
   # → APIs & Services → Credentials → Create Credentials → API Key
   # → Edit API Key → Restrict to Vertex AI API
   ```

2. **Add to `.env`:**
   ```bash
   # Vertex AI Configuration
   VERTEX_PROJECT_ID=your-gcp-project-id
   VERTEX_LOCATION=us-central1
   VERTEX_MODEL=gemini-2.0-flash
   VERTEX_API_KEY=AIzaSy...your-api-key
   
   # Enable auto-parsing
   AUTO_PARSE_SIGNALS=true
   AUTO_EXECUTE_SIGNALS=false  # Review signals first
   ```

3. **Run migration:**
   ```bash
   alembic upgrade head
   ```

4. **Start backend:**
   ```bash
   uvicorn backend.main:app --reload
   ```

5. **Check logs:**
   ```
   ✅ Vertex AI Lifecycle Parser initialized
   ```

### Method 2: Service Account (Production)

1. **Create Service Account:**
   ```bash
   gcloud iam service-accounts create signal-parser \
     --display-name="Signal Lifecycle Parser"
   
   gcloud projects add-iam-policy-binding YOUR_PROJECT_ID \
     --member="serviceAccount:signal-parser@YOUR_PROJECT_ID.iam.gserviceaccount.com" \
     --role="roles/aiplatform.user"
   
   gcloud iam service-accounts keys create service-account.json \
     --iam-account=signal-parser@YOUR_PROJECT_ID.iam.gserviceaccount.com
   ```

2. **Add to `.env`:**
   ```bash
   VERTEX_PROJECT_ID=your-gcp-project-id
   VERTEX_LOCATION=us-central1
   VERTEX_MODEL=gemini-2.0-flash
   VERTEX_SERVICE_ACCOUNT_FILE=/absolute/path/to/service-account.json
   
   AUTO_PARSE_SIGNALS=true
   AUTO_EXECUTE_SIGNALS=false
   ```

3. **Run migration and start:**
   ```bash
   alembic upgrade head
   uvicorn backend.main:app --reload
   ```

## Verify It's Working

### 1. Check Database

```sql
-- Should see new lifecycle_phase column
\d signals;

-- Check recent signals
SELECT 
    id,
    message_intent,
    lifecycle_phase,
    parent_signal_id,
    confidence,
    LEFT(correlation_note, 50) as note
FROM signals 
ORDER BY received_at DESC 
LIMIT 5;
```

### 2. Watch Real-Time Processing

Terminal with backend logs:
```
Lifecycle parse: intent=ENTRY phase=ENTRY conf=0.92 parent=None
Signal #547 stored: symbol=XAUUSD dir=BUY status=PARSED conf=0.92

Lifecycle parse: intent=MODIFY phase=MODIFIED conf=0.88 parent=543
Signal #548 stored: symbol=None dir=None status=SKIPPED conf=0.88
```

### 3. Test with Existing Signals

```bash
# Replay historical signals with lifecycle tracking
python scripts/signal_replay_ctrader.py batch --days 7
```

Expected output:
```
Signal #547: XAUUSD BUY
  Entry: 5050.0 @ 2026-02-18T03:49:41
  SL: 5040.0, TP: 5070.0
  Theoretical Outcome: SL_HIT
  Reported Outcome: SL_HIT  ← Now extracted from update messages!
  Reported PnL: -100 pips   ← From closure message
  Outcome Match: ✅
  Confidence: 95%
```

## Example Signal Flow

### Message 1 (Entry Signal)
```
🟢 XAUUSD BUY
Entry: 5044.47
SL: 5036.53
TP1: 5068.53
TP2: 5080.00
```

**Vertex AI Output:**
```json
{
  "intent": "ENTRY",
  "phase": "ENTRY",
  "confidence": 0.95,
  "is_new_signal": true,
  "symbol": "XAUUSD",
  "direction": "BUY",
  "entry_price": 5044.47,
  "stop_loss": 5036.53,
  "take_profit_1": 5068.53,
  "take_profit_2": 5080.00
}
```

**Database Record:**
```python
Signal(
    id=543,
    message_intent="ENTRY",
    lifecycle_phase="ENTRY",
    parent_signal_id=None,
    status="PARSED",
    confidence=0.95
)
```

### Message 2 (Breakeven Update)
```
XAUUSD - SL moved to breakeven (5044.47)
```

**Vertex AI Output:**
```json
{
  "intent": "MODIFY",
  "phase": "MODIFIED",
  "confidence": 0.90,
  "is_new_signal": false,
  "parent_message_id": 543,
  "correlation_note": "SL modification for XAUUSD BUY from message 543",
  "update_type": "BREAKEVEN",
  "new_stop_loss": 5044.47
}
```

**Database Record:**
```python
Signal(
    id=544,
    message_intent="MODIFY",
    lifecycle_phase="MODIFIED",
    parent_signal_id=543,  ← Links to entry
    update_type="BREAKEVEN",
    status="SKIPPED",  ← Don't execute updates
    confidence=0.90
)
```

### Message 3 (TP1 Hit)
```
XAUUSD BUY - TP1 HIT ✅
Profit: +240 pips
```

**Vertex AI Output:**
```json
{
  "intent": "CLOSE",
  "phase": "CLOSED",
  "confidence": 0.92,
  "is_new_signal": false,
  "parent_message_id": 543,
  "close_reason": "TP_HIT",
  "pnl_pips": 240.0,
  "is_partial_close": true
}
```

**Database Record:**
```python
Signal(
    id=545,
    message_intent="CLOSE",
    lifecycle_phase="CLOSED",
    parent_signal_id=543,
    parsed_json={"close_reason": "TP_HIT", "pnl_pips": 240.0},
    status="SKIPPED",
    confidence=0.92
)
```

## Query Examples

### Get Complete Signal History

```python
from sqlalchemy import select
from models.db import Signal

# Get parent signal
parent_id = 543
parent = await db.get(Signal, parent_id)

# Get all related messages
updates = await db.execute(
    select(Signal)
    .where(Signal.parent_signal_id == parent_id)
    .order_by(Signal.received_at)
)

print(f"Entry: {parent.raw_text}")
for update in updates.scalars():
    print(f"  {update.message_intent}: {update.raw_text[:50]}")
```

Output:
```
Entry: 🟢 XAUUSD BUY Entry: 5044.47 SL: 5036.53...
  MODIFY: XAUUSD - SL moved to breakeven (5044.47)
  CLOSE: XAUUSD BUY - TP1 HIT ✅ Profit: +240 pips
```

### Track Active Signals

```python
# Get all active (not closed) entry signals
active = await db.execute(
    select(Signal)
    .where(
        and_(
            Signal.lifecycle_phase.in_(["ENTRY", "ACTIVE", "MODIFIED"]),
            Signal.message_intent == "ENTRY",
            Signal.status == "PARSED"
        )
    )
)

for sig in active.scalars():
    # Check if it has closure message
    closure = await db.execute(
        select(Signal)
        .where(
            and_(
                Signal.parent_signal_id == sig.id,
                Signal.lifecycle_phase == "CLOSED"
            )
        )
    )
    if not closure.scalar_one_or_none():
        print(f"Signal #{sig.id} still active: {sig.parsed_json['symbol']}")
```

### Extract PnL from Closures

```python
# Get all closed signals with PnL
closures = await db.execute(
    select(Signal)
    .where(
        and_(
            Signal.lifecycle_phase == "CLOSED",
            Signal.parsed_json.contains({"pnl_pips": })  # PostgreSQL JSON query
        )
    )
)

total_pnl = 0
for closure in closures.scalars():
    data = json.loads(closure.parsed_json)
    pnl = data.get("pnl_pips", 0)
    total_pnl += pnl
    print(f"Signal: {pnl:+.1f} pips")

print(f"\nTotal: {total_pnl:+.1f} pips")
```

## Configuration Options

### Window Size

```python
# In services/message_handler.py (line ~37)
_lifecycle_parser = SignalLifecycleParser(window_size=10)  # Default

# Larger context (slower, more accurate)
_lifecycle_parser = SignalLifecycleParser(window_size=15)

# Smaller context (faster, less accurate)
_lifecycle_parser = SignalLifecycleParser(window_size=5)
```

### Model Selection

```bash
# .env
VERTEX_MODEL=gemini-2.0-flash          # Default (balanced)
VERTEX_MODEL=gemini-2.5-flash-lite     # Faster, cheaper
VERTEX_MODEL=gemini-2.0-flash-thinking # More reasoning
```

### Confidence Thresholds

```python
# In services/message_handler.py (line ~180)

# Current thresholds:
if confidence < 0.5:
    status = SKIPPED
elif confidence < 0.7:
    status = PENDING  # Manual review
else:
    status = PARSED   # Auto-execute

# Adjust for your needs:
if confidence < 0.6:  # Stricter
    status = SKIPPED
elif confidence < 0.8:
    status = PENDING
else:
    status = PARSED
```

## Cost Estimate

### Pricing (Gemini 2.0 Flash)
- Input: $0.075 / 1M tokens
- Output: $0.30 / 1M tokens

### Typical Usage
- 100 signals/day
- 10 messages context per signal
- ~2,500 tokens per analysis

**Daily cost**: 100 × $0.0008 = **$0.08/day** (~$2.40/month)

### High Volume
- 1,000 signals/day
- **Daily cost**: ~$0.80/day (~$24/month)

💡 **Tip**: Use `gemini-2.5-flash-lite` for 50% cost reduction on high-volume channels.

## Troubleshooting

### Parser Not Initializing

**Check logs:**
```
⚠️  Lifecycle parser not available - using legacy parsing
```

**Solutions:**
1. Verify `.env` has `VERTEX_PROJECT_ID` and `VERTEX_LOCATION`
2. Check API key: `echo $VERTEX_API_KEY`
3. Test authentication:
   ```bash
   curl -H "x-goog-api-key: $VERTEX_API_KEY" \
     "https://aiplatform.googleapis.com/v1/projects/$VERTEX_PROJECT_ID/locations/$VERTEX_LOCATION/publishers/google/models/gemini-2.0-flash:generateContent" \
     -H 'Content-Type: application/json' \
     -d '{"contents":[{"role":"user","parts":[{"text":"test"}]}]}'
   ```

### Low Confidence Scores

**Check:**
```sql
SELECT id, confidence, LEFT(correlation_note, 100), LEFT(raw_text, 50)
FROM signals 
WHERE confidence < 0.5
ORDER BY received_at DESC
LIMIT 5;
```

**Common causes:**
- Incomplete signal format (missing SL/TP)
- Ambiguous language
- Non-trading messages mixed in

**Solution**: Review `correlation_note` for AI reasoning

### Parent Signal Not Found

**Debug:**
```sql
-- Check if entry signals exist
SELECT id, telegram_message_id, symbol, direction, received_at
FROM signals
WHERE message_intent = 'ENTRY'
  AND channel_id = 1
ORDER BY received_at DESC
LIMIT 5;
```

**Fix**: Ensure `telegram_message_id` is captured from Telegram

## Next Steps

1. **Monitor for 24 hours** - Watch logs and check database
2. **Enable auto-execution** - Set `AUTO_EXECUTE_SIGNALS=true` when confident
3. **Optimize window size** - Adjust based on channel message frequency
4. **Review correlation notes** - Learn how AI links messages
5. **Set up alerting** - Track low confidence or parsing errors

## Support

- **Documentation**: `SIGNAL_LIFECYCLE_IMPLEMENTATION.md`
- **Context Tree**: `.brv/context-tree/design/ai/`
- **Logs**: Check backend console for detailed parsing info
- **Database**: Query `signals` table for all lifecycle data

---

**Ready to go!** The system will now automatically track signal lifecycles with full context awareness. 🚀
