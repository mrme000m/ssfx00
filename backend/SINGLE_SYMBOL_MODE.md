# Single-Symbol Trading Mode

## Overview

This system is configured to trade **only one instrument** as defined in the `.env` file. All symbol data is automatically downloaded and cached at application startup.

### Key Features

✅ **Single Instrument Focus** - Trade only the configured symbol  
✅ **Automatic Data Caching** - All symbol specs fetched from broker on startup  
✅ **Signal Filtering** - Signals for other symbols are automatically ignored  
✅ **Trade Validation** - Prevents accidental trading of wrong symbols  
✅ **Pre-cached Data** - No delays waiting for symbol data lookups  

---

## Configuration

### Step 1: Set Trading Symbol in `.env`

```bash
# .env file
TRADING_SYMBOL=EURUSD  # Change to your desired instrument

# Options:
# EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, EURGBP, etc.  (Forex)
# XAUUSD, XAGUSD                                                 (Metals)
# US30, NAS100, SPX500, UK100, GER30                            (Indices)
# WTI, BRENT                                                     (Commodities)

SKIP_NON_CONFIGURED_SYMBOLS=true  # Ignore signals for other symbols
```

### Step 2: Restart Application

```bash
# Stop current instance
ctrl+C

# Start with new configuration
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

---

## What Happens at Startup

### 1. Configuration Validation ✅
```
📋 Step 1: Validating Configuration...
   ✅ Trading Symbol: EURUSD
   ✅ Telegram API configured
   ✅ Telegram session configured
   ✅ Database configured
   ✅ Channels configured: 3
```

### 2. Account Selection ✅
```
📋 Step 2: Selecting Primary Trading Account...
   ✅ Account: cTrader Demo (Type: ctrader)
```

### 3. Symbol Initialization ✅
```
📋 Step 3: Initializing Single-Symbol Mode...
   ✅ Cached metadata for EURUSD
   Pip Size: 0.0001
   Contract Size: 100000.0
   Quote Currency: USD
   Min Volume: 0.01
   Max Volume: 100.0
```

### 4. Broker Sync ✅
```
📋 Step 4: Syncing Symbol Data from Broker...
   Syncing EURUSD from broker...
   ✅ Successfully synced 1 symbol(s)
```

### 5. System Ready ✅
```
📋 Step 5: System Status...
======================================================================
SINGLE SYMBOL TRADING MODE - SYSTEM STATUS
======================================================================
Configured Symbol: EURUSD
Skip Non-Configured: true

📊 Symbol Specifications:
   Pip Size: 0.0001
   Contract Size: 100000.0
   Quote Currency: USD
   Category: forex
   Min Volume: 0.01
   Max Volume: 100.0
   Spread (pips): 1.1
======================================================================

✅ SYSTEM READY FOR TRADING
```

---

## How Signal Filtering Works

### Example 1: Valid Signal (Matches Configured Symbol)

**Configuration:** `TRADING_SYMBOL=EURUSD`

**Telegram Message:**
```
BUY EURUSD
Entry: 1.1000
Stop Loss: 1.0900
Take Profit: 1.1100
```

**Result:** ✅ Signal processed and executed

### Example 2: Invalid Signal (Wrong Symbol)

**Configuration:** `TRADING_SYMBOL=EURUSD`

**Telegram Message:**
```
SELL GBPUSD
Entry: 1.2600
Stop Loss: 1.2700
Take Profit: 1.2500
```

**Result:** ⏭️ Signal skipped
```
⏭️  Skipped signal: Signal is for GBPUSD, not EURUSD
```

### Example 3: Ambiguous Signal (No Symbol)

**Telegram Message:**
```
BUY at 1.1000
SL: 1.0900
TP: 1.1100
```

**Result:** ✅ Allowed to proceed to parsing stage
- Signal parser will attempt to extract symbol
- If parser determines symbol, filtering applies
- If parser can't determine symbol, signal is skipped

---

## Supported Symbols

### Forex Pairs (6 decimal places)
```
EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD
AUDUSD, NZDUSD, NZDJPY, GBPJPY, EURJPY
EURGBP, EURCHF, EURCAD, AUDNZD, AUDJPY
CADCHF, CADJPY, CHFJPY, GBPCHF
```

### Precious Metals (2-3 decimal places)
```
XAUUSD (Gold)        - Contract: 100 oz/lot
XAGUSD (Silver)      - Contract: 5,000 oz/lot
```

### Indices (1-2 decimal places)
```
US30 (Dow Jones)
NAS100 (NASDAQ 100)
SPX500 (S&P 500)
UK100 (FTSE 100)
GER30 (DAX 30)
EU50 (Eurostoxx 50)
JPN225 (Nikkei 225)
```

### Commodities
```
WTI (West Texas Intermediate Oil)
BRENT (Brent Crude Oil)
NATGAS (Natural Gas)
```

---

## Troubleshooting

### Symbol Not Found at Startup

**Error:** `Failed to cache metadata for EURUSD`

**Solutions:**
1. Verify symbol name is correct (check broker platform)
2. Verify broker connection is configured correctly
3. Try a different symbol to test

### Signals Ignored for Wrong Symbol

**Symptom:** `⏭️  Skipped signal: Signal is for GBPUSD, not EURUSD`

**Solution:** This is expected. Only signals for configured symbol are processed.

### No Signals Received

**Causes:**
1. No channels configured in `TG_CHANNELS`
2. Channels don't contain signals for your symbol
3. Signal format not recognized

---

## Performance

- **Startup time**: 5-10s (includes broker sync)
- **Signal filter**: <1ms per signal
- **Memory overhead**: ~100KB per cached symbol

---

**Status:** ✅ Production Ready
