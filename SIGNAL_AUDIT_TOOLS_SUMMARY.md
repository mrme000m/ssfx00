# Signal Audit & Replay Tools - Summary

## Overview

I've created a comprehensive signal analysis and replay system for auditing trading signals from Telegram channels. The system integrates with the backend's existing Gemini client, Telegram handling, cTrader (ctc) client, and database to provide complete signal lifecycle tracking and quality verification.

## Created Files

### 1. `backend/scripts/signal_audit_replay.py`
**Main audit CLI tool** - Comprehensive signal analysis and quality reporting

**Key Features:**
- Parses messages using Gemini AI + regex fallback (uses `signal_parser.py`)
- Detects signal lifecycle (entry → updates → close)
- Correlates reply messages as trade updates using `signal_correlation.py`
- Tracks signal outcomes (TP_HIT, SL_HIT, PARTIAL_CLOSE, etc.)
- Calculates quality metrics (win rate, R:R ratio, avg PnL, completion rate)
- Verifies all external integrations (Gemini, Telegram, cTrader, Database)
- Stores results to database for historical tracking

**Commands:**
```bash
# Full audit with report generation
python scripts/signal_audit_replay.py audit --limit 500 --store

# Verify all integrations
python scripts/signal_audit_replay.py verify
```

### 2. `backend/scripts/signal_replay_ctrader.py`
**cTrader price verification tool** - Replays signals against actual market prices

**Key Features:**
- Connects to cTrader via existing `ctrader_executor.py`
- Fetches price data for signal timestamps
- Verifies if SL/TP levels were actually hit
- Calculates theoretical vs reported PnL
- Detects discrepancies between reported and actual outcomes
- Provides confidence scores for each replay

**Commands:**
```bash
# Replay single signal
python scripts/signal_replay_ctrader.py replay --signal-id 123

# Batch replay last 7 days
python scripts/signal_replay_ctrader.py batch --days 7

# Manual trade verification
python scripts/signal_replay_ctrader.py verify --symbol XAUUSD --direction BUY --entry 5030 --sl 5020 --tp 5050
```

### 3. `backend/scripts/README_SIGNAL_AUDIT.md`
**Complete documentation** with usage examples, configuration, and troubleshooting

## Signal Lifecycle Detection

The system detects the complete lifecycle of trading signals:

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  ENTRY SIGNAL   │────▶│  UPDATE MESSAGES │────▶│  CLOSE SIGNAL   │
│  (BUY/SELL)     │     │  (Reply links)   │     │  (TP/SL Hit)    │
└─────────────────┘     └──────────────────┘     └─────────────────┘
        │                       │                       │
        ▼                       ▼                       ▼
   Store in DB            Correlate to           Calculate
   with parsed            parent signal          outcome &
   data (SL/TP)           via reply_to           PnL
```

### Message Classification

| Type | Detection | Example |
|------|-----------|---------|
| **ENTRY** | BUY/SELL + LIMIT/STOP/NOW | "XAUUSD BUY LIMIT 5034 SL 5026 TP 5058" |
| **UPDATE** | CLOSE, TP HIT, SL HIT, MOVE SL | "XAUUSD CLOSE HALF 56+ PIPS PROFIT" |
| **INFO** | No trading keywords | "Not a best day for us, let wait" |

### Reply Correlation

Update messages are correlated to parent entries via:
1. **Explicit reply_to_message_id** - Telegram reply relationship
2. **Symbol + Time proximity** - Same symbol within 24 hours
3. **Edit chain** - Message edits of the same signal

## Quality Metrics Calculated

### Win Rate
```
Win Rate = (TP_Hits + Breakevens) / Total Closed Trades × 100
```

### Risk:Reward Ratio
```
R:R = |TP - Entry| / |Entry - SL|
```

### Completion Rate
```
Completion Rate = Trades with Outcome / Total Entry Signals × 100
```

### Signal Provider Score
- **High Quality**: Win rate > 70%, R:R > 1.5, completion rate > 80%
- **Medium Quality**: Win rate 50-70%, R:R 1-1.5
- **Low Quality**: Win rate < 50%, R:R < 1

## Integration Verification

The tools verify all external services:

| Service | Verification | Status Indicator |
|---------|--------------|------------------|
| **Gemini AI** | API key valid, test generation | ✅ API responding |
| **Telegram** | Credentials present, Telethon available | ✅ Configured |
| **cTrader** | Credentials present, ctc library available | ✅ Configured |
| **Database** | Connection test, count existing signals | ✅ Connected |

## Data Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          SIGNAL AUDIT FLOW                              │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ┌──────────────┐    ┌─────────────┐    ┌─────────────┐                │
│  │ data/channel │───▶│  Message    │───▶│   Signal    │                │
│  │ _export_7days│    │  Loader     │    │   Parser    │                │
│  │    .json     │    │             │    │  (Gemini)   │                │
│  └──────────────┘    └─────────────┘    └──────┬──────┘                │
│                                                 │                       │
│                                                 ▼                       │
│  ┌──────────────┐    ┌─────────────┐    ┌─────────────┐                │
│  │   Quality    │◀───│  Lifecycle  │◀───│   Intent    │                │
│  │   Analyzer   │    │  Detector   │    │ Classifier  │                │
│  └──────┬───────┘    └─────────────┘    └─────────────┘                │
│         │                                                               │
│         ▼                                                               │
│  ┌──────────────┐    ┌─────────────┐    ┌─────────────┐                │
│  │    Report    │◀───│   cTrader   │◀───│   Signal    │                │
│  │  Generator   │    │Price Verify │    │   Replay    │                │
│  └──────────────┘    └─────────────┘    └─────────────┘                │
│                                                                         │
│  Output: Text report + JSON report + Database storage                   │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

## Sample Report Output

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

## Usage Examples

### Quick Start

```bash
cd backend

# 1. Verify all integrations
python scripts/signal_audit_replay.py verify

# 2. Run full audit
python scripts/signal_audit_replay.py audit \
    --input data/channel_export_7days.json \
    --limit 500 \
    --output reports/audit.txt \
    --json-output reports/audit.json \
    --store

# 3. Verify specific signals with cTrader prices
python scripts/signal_replay_ctrader.py batch \
    --days 7 \
    --output reports/replay.txt \
    --json-output reports/replay.json
```

### Programmatic Usage

```python
import asyncio
from backend.scripts.signal_audit_replay import (
    MessageLoader, SignalParser, LifecycleDetector, QualityAnalyzer
)

async def analyze_signals():
    # Load messages
    loader = MessageLoader("data/channel_export_7days.json")
    messages = await loader.load()
    
    # Parse with Gemini
    parser = SignalParser()
    parsed = await parser.parse_all(messages)
    
    # Build lifecycles
    detector = LifecycleDetector()
    lifecycles = detector.build_lifecycles(parsed)
    
    # Analyze quality
    analyzer = QualityAnalyzer()
    metrics = analyzer.analyze(lifecycles)
    
    print(f"Win Rate: {metrics['win_rate']}%")
    print(f"Average PnL: {metrics['average_pnl_pips']} pips")
    print(f"Risk:Reward: {metrics['average_risk_reward']}")

asyncio.run(analyze_signals())
```

## Key Technical Details

### Signal Correlation Algorithm

1. **Reply-based correlation** (deterministic)
   - Check `telegram_reply_to_message_id`
   - Link to parent entry signal

2. **Time-based correlation** (fallback)
   - Find recent entries for same symbol
   - Within 24-hour window
   - Most recent first

3. **Edit chain correlation**
   - Same `telegram_message_id`
   - Prior entry record

### Price Verification Logic

```python
# For BUY signals:
if current_bid >= tp_price:
    outcome = "TP_HIT"
elif current_bid <= sl_price:
    outcome = "SL_HIT"
else:
    outcome = "OPEN"

# For SELL signals:
if current_ask <= tp_price:
    outcome = "TP_HIT"
elif current_ask >= sl_price:
    outcome = "SL_HIT"
else:
    outcome = "OPEN"
```

### Confidence Score Calculation

```python
confidence = 0.0
if price_data_available:      confidence += 0.3
if outcome_matches:           confidence += 0.4
if pnl_within_5_pips:         confidence += 0.3
```

## Benefits

1. **Quality Assurance**: Verify signal provider claims against actual market data
2. **Risk Management**: Calculate true win rates and R:R ratios
3. **Integration Testing**: Verify all external services are working
4. **Audit Trail**: Store complete signal history with outcomes
5. **Discrepancy Detection**: Identify when reported outcomes don't match market reality

## Next Steps

1. Run `verify` command to check all integrations
2. Run `audit` command on your exported message data
3. Review quality metrics to assess signal provider performance
4. Use `replay` command to verify specific signals against cTrader prices
5. Store results to database for ongoing tracking
