# Signal Audit & Replay Tools

This directory contains CLI tools for analyzing, auditing, and replaying trading signals from Telegram channels against cTrader price data.

## Overview

These tools help you:

1. **Parse and analyze** historical Telegram messages to detect trading signals
2. **Track signal lifecycle** from entry → updates → close
3. **Correlate reply messages** as trade updates to original signals
4. **Verify signal outcomes** against actual market prices from cTrader
5. **Audit signal quality** and provider performance
6. **Verify external service integration** (Gemini AI, Telegram, cTrader, Database)

## Tools

### 1. `signal_audit_replay.py` - Comprehensive Signal Audit

The main audit tool that processes message history and generates quality reports.

#### Usage

```bash
cd backend

# Run full audit on latest 500 messages
python scripts/signal_audit_replay.py audit --limit 500

# Save reports to files
python scripts/signal_audit_replay.py audit \
    --limit 500 \
    --output reports/audit_report.txt \
    --json-output reports/audit_report.json \
    --store

# Verify all integrations
python scripts/signal_audit_replay.py verify
```

#### Features

- **Message Parsing**: Uses Gemini AI + regex fallback to parse signals
- **Lifecycle Detection**: Automatically tracks signal lifecycle from entry to close
- **Reply Correlation**: Links update messages (TP hit, SL hit, etc.) to parent entries
- **Quality Metrics**: Calculates win rate, average PnL, risk:reward ratios
- **Integration Verification**: Checks Gemini, Telegram, cTrader, and Database connections

#### Output Example

```
================================================================================
SIGNAL AUDIT & REPLAY REPORT
================================================================================
Generated: 2026-02-19T02:53:42+00:00

----------------------------------------
INTEGRATION STATUS
----------------------------------------
✅ GEMINI: ok - Gemini API responding
✅ TELEGRAM: configured - Telegram credentials present
✅ CTRADER: configured - cTrader credentials present and library available
✅ DATABASE: ok - Database connected

----------------------------------------
MESSAGE STATISTICS
----------------------------------------
Total Messages Processed: 59
Entry Signals: 32
Update Messages: 18
Info Messages: 9
Parsed with Confidence >= 0.7: 28

----------------------------------------
SIGNAL LIFECYCLE ANALYSIS
----------------------------------------
Total Entry Signals: 32
With Complete Lifecycle: 24

----------------------------------------
QUALITY METRICS
----------------------------------------
total_signals: 32
completed_trades: 24
completion_rate: 75.0
outcomes: {'TP_HIT': 18, 'SL_HIT': 4, 'MANUAL_CLOSE': 2, 'PARTIAL_CLOSE': 6, 'BREAKEVEN': 2}
win_rate: 83.33
average_pnl_pips: 124.5
total_pnl_pips: 2988.0
average_risk_reward: 2.34
average_hold_time_hours: 4.5
```

### 2. `signal_replay_ctrader.py` - cTrader Price Verification

Replay signals against actual cTrader price data to verify outcomes.

#### Usage

```bash
cd backend

# Replay a single signal
python scripts/signal_replay_ctrader.py replay --signal-id 123

# Replay all signals from last 7 days
python scripts/signal_replay_ctrader.py batch --days 7 \
    --output reports/replay_report.txt \
    --json-output reports/replay_report.json

# Verify a specific trade setup (manual check)
python scripts/signal_replay_ctrader.py verify \
    --symbol XAUUSD \
    --direction BUY \
    --entry 5030 \
    --sl 5020 \
    --tp 5050
```

#### Features

- **Price Verification**: Fetches actual market prices from cTrader
- **Outcome Calculation**: Determines what the outcome should have been
- **Discrepancy Detection**: Identifies differences between reported and actual outcomes
- **Confidence Scoring**: Provides confidence score for each replay result

#### Output Example

```
================================================================================
SIGNAL REPLAY REPORT WITH CTRADER PRICE VERIFICATION
================================================================================
Generated: 2026-02-19T02:53:42+00:00
Total Signals Replayed: 32

----------------------------------------
SUMMARY STATISTICS
----------------------------------------
Signals with Reported Outcome: 24
Outcome Matches: 22 (91.7% if completed)
High Confidence Replays: 18
Total Reported PnL: 2988.0 pips
Average PnL per Trade: 124.5 pips

----------------------------------------
DETAILED RESULTS
----------------------------------------

Signal #543: XAUUSD BUY
  Entry: 5034 @ 2026-02-11T02:30:39+00:00
  SL: 5026.0, TP: 5058.0
  Theoretical Outcome: TP_HIT
  Reported Outcome: TP_HIT
  Reported PnL: 240 pips
  Outcome Match: ✅
  Confidence: 85%

Signal #3: XAUUSD BUY
  Entry: 5044 @ 2026-02-11T01:58:10+00:00
  SL: 5036.0, TP: 5068.0
  Theoretical Outcome: SL_HIT
  Reported Outcome: SL_HIT
  Reported PnL: -80 pips
  Outcome Match: ✅
  Confidence: 90%
```

## Configuration

### Environment Variables

Ensure these are set in your `.env` file:

```bash
# Gemini AI (for signal parsing)
GEMINI_API_KEY=your_gemini_api_key

# Telegram (for message processing)
TG_API_ID=your_api_id
TG_API_HASH=your_api_hash
TG_SESSION_STRING=your_session_string

# cTrader (for price verification)
CTRADER_CLIENT_ID=your_client_id
CTRADER_CLIENT_SECRET=your_client_secret
CTRADER_ACCESS_TOKEN=your_access_token
CTRADER_ACCOUNT_ID=your_account_id
CTRADER_HOST_TYPE=demo

# Database
POSTGRES_URI=postgresql+asyncpg://user:pass@localhost/dbname
# or
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/dbname
```

### Input Data Format

The scripts expect a JSON export file in this format:

```json
{
  "channel": {
    "id": 3,
    "tg_channel_id": "-1001661400724",
    "name": "Channel Name",
    "is_enabled": true
  },
  "export_info": {
    "days": 7,
    "cutoff_date": "2026-02-10T03:26:08.679935+00:00",
    "exported_at": "2026-02-18T03:26:08.796762+00:00",
    "total_messages": 59
  },
  "messages": [
    {
      "id": 543,
      "received_at": "2026-02-11T02:30:39+00:00",
      "raw_text": "XAUUSD BUY LIMIT 5034\n\nSL:  5026.0\nTP:  5058.0\n--Trade by Matthew",
      "parsed_json": null,
      "status": "PENDING",
      "confidence": null,
      "telegram_reply_to_message_id": null
    }
  ]
}
```

## Signal Lifecycle Detection

The tools automatically detect signal lifecycles by:

1. **Entry Detection**: Identifying messages with BUY/SELL signals
2. **Update Correlation**: Linking reply messages to parent entries
3. **Outcome Classification**: Categorizing closes as:
   - `TP_HIT` - Take profit was hit
   - `SL_HIT` - Stop loss was hit
   - `MANUAL_CLOSE` - Trade was manually closed
   - `PARTIAL_CLOSE` - Partial position closed
   - `BREAKEVEN` - Moved to breakeven

### Message Intent Classification

| Intent | Keywords | Example |
|--------|----------|---------|
| ENTRY | BUY, SELL, LONG, SHORT + LIMIT, STOP, NOW | "XAUUSD BUY 5034 SL 5026 TP 5058" |
| UPDATE | CLOSE, TP HIT, SL HIT, MOVE SL, BREAKEVEN | "XAUUSD CLOSE HALF 56+ PIPS" |
| INFO | RUNNING, PROFIT, WAIT | "Not a best day for us, let wait" |

## Quality Metrics

The tools calculate several quality metrics:

### Win Rate
```
Win Rate = (TP_Hits + Breakevens) / Total Closed Trades * 100
```

### Risk:Reward Ratio
```
R:R = |TP - Entry| / |Entry - SL|
```

### Completion Rate
```
Completion Rate = Trades with Outcome / Total Entry Signals * 100
```

### Confidence Score
Based on:
- 30% - Price data availability
- 40% - Outcome match between theoretical and reported
- 30% - PnL accuracy (within 5 pips)

## Database Storage

When using `--store` flag, the audit tool stores:

1. **Audit Run Record** - Metadata about the audit session
2. **Signal Records** - Parsed signals with confidence scores
3. **Lifecycle Links** - Parent-child relationships between entries and updates

Query stored results:

```sql
-- Get all signals from latest audit
SELECT * FROM signals 
WHERE correlation_note LIKE 'Audit run %'
ORDER BY received_at DESC;

-- Get high confidence signals
SELECT * FROM signals 
WHERE confidence >= 0.7 
AND message_intent = 'ENTRY';
```

## Troubleshooting

### Gemini Not Responding
```bash
# Check Gemini integration
python scripts/signal_audit_replay.py verify

# Test with regex fallback (no Gemini)
export GEMINI_API_KEY=""
python scripts/signal_audit_replay.py audit
```

### cTrader Connection Failed
```bash
# Verify credentials are set
echo $CTRADER_CLIENT_ID
echo $CTRADER_ACCESS_TOKEN

# Run integration check
python scripts/signal_audit_replay.py verify
```

### Database Connection Issues
```bash
# Check database URL
python -c "from backend.core.config import settings; print(settings.resolved_database_url)"

# Test connection
python scripts/signal_audit_replay.py verify
```

## Advanced Usage

### Custom Analysis Script

```python
import asyncio
from backend.scripts.signal_audit_replay import (
    MessageLoader, SignalParser, LifecycleDetector, QualityAnalyzer
)

async def custom_analysis():
    # Load messages
    loader = MessageLoader("data/my_export.json")
    messages = await loader.load()
    
    # Parse
    parser = SignalParser()
    parsed = await parser.parse_all(messages)
    
    # Build lifecycles
    detector = LifecycleDetector()
    lifecycles = detector.build_lifecycles(parsed)
    
    # Analyze
    analyzer = QualityAnalyzer()
    quality = analyzer.analyze(lifecycles)
    
    print(f"Win Rate: {quality['win_rate']}%")
    print(f"Avg PnL: {quality['average_pnl_pips']} pips")

asyncio.run(custom_analysis())
```

### Integration with Existing Systems

The JSON output can be consumed by other systems:

```bash
# Generate JSON report
python scripts/signal_audit_replay.py audit \
    --json-output reports/audit.json

# Process with jq
cat reports/audit.json | jq '.quality_metrics.win_rate'
cat reports/audit.json | jq '.signals[] | select(.close_type == "TP_HIT")'
```

## Contributing

When adding new features:

1. Follow the existing code structure
2. Add proper error handling
3. Include logging at appropriate levels
4. Update this README with new functionality
5. Test with both demo and live cTrader accounts

## License

These tools are part of the Telegram Signal Copier project.
