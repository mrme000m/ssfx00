# Position Sizing & Risk Management Implementation Guide

## 📋 Overview

This system implements **USD-first position sizing** with automatic calculations across all inputs. Users think in their account currency (USD) first, and the system automatically calculates lots, pips, and risk percentages.

---

## 🎯 Key Features

### 1. **USD-First Approach**
- Users specify risk in USD → System calculates lot size
- Users specify lot size → System calculates USD risk
- Users specify risk % → System calculates both USD and lots

### 2. **Reactive Calculations**
- Change any input → All others auto-update
- 500ms debounce to prevent excessive calculations
- Real-time validation and error handling

### 3. **Multi-Symbol Support**
- **Forex pairs**: EURUSD, GBPJPY, etc. (auto-detects pip size)
- **Metals**: XAUUSD (gold), XAGUSD (silver)
- **Indices**: US30, SPX500, GER30, etc.
- **Proper currency conversion** when needed

### 4. **Broker Integration**
- Uses **actual broker data** from cTrader client
- Fetches symbol info (pip size, contract size, digits)
- Real-time margin calculations
- Leverage-aware position sizing

---

## 🧮 Calculation Formulas

### Pip Value Calculation

```
Base Pip Value = Pip Size × Contract Size
```

**Examples:**
- **EURUSD**: 0.0001 × 100,000 = **$10 per lot**
- **XAUUSD**: 0.01 × 100 = **$1 per lot**
- **USDJPY**: 0.01 × 100,000 = 1,000 JPY (converted to USD)

### Position Size from Risk USD

```
Position Size (lots) = Risk USD / (Stop Loss Pips × Pip Value per Lot)
```

**Example:**
- Risk: $100
- Stop Loss: 50 pips
- Pip Value: $10/lot (EURUSD)
- Position Size = 100 / (50 × 10) = **0.2 lots**

### Position Size from Risk %

```
Risk Amount = Account Equity × (Risk % / 100)
Position Size = Risk Amount / (Stop Loss Pips × Pip Value per Lot)
```

**Example:**
- Account: $10,000
- Risk: 2%
- Stop Loss: 50 pips
- Pip Value: $10/lot
- Risk Amount = 10,000 × 0.02 = $200
- Position Size = 200 / (50 × 10) = **0.4 lots**

### Risk from Lot Size (Reverse)

```
Risk USD = Lot Size × Stop Loss Pips × Pip Value per Lot
Risk % = (Risk USD / Account Equity) × 100
```

**Example:**
- Lot Size: 0.5 lots
- Stop Loss: 20 pips
- Pip Value: $10/lot
- Risk USD = 0.5 × 20 × 10 = **$100**
- Risk % = (100 / 10,000) × 100 = **1%**

---

## 📊 Real-World Examples

### Example 1: EURUSD Standard Trade

**Setup:**
- Account: $5,000 equity
- Symbol: EURUSD
- Entry: 1.10000
- Stop Loss: 1.09500 (50 pips)
- Risk: 2% of account

**Calculation:**
```
Risk Amount = $5,000 × 2% = $100
Pip Value = $10 per lot (standard forex)
Stop Loss Distance = 50 pips
Position Size = $100 / (50 × $10) = 0.2 lots

Verification:
- 0.2 lots × 50 pips × $10 = $100 risk ✓
```

### Example 2: XAUUSD (Gold) Trade - Your Scenario

**Setup:**
- Account: $5,000 equity, 50:1 leverage
- Symbol: XAUUSD
- Entry: $2,500/oz
- Stop Loss: $2,480 (20 pips = $20 distance)
- Desired: Risk $100

**Calculation:**
```
Pip Value = $1 per lot (100 oz)
Pip Value per 0.01 lot = $0.01 (1 oz)
Stop Loss Distance = 20 pips
Position Size = $100 / (20 × $1) = 5.0 lots

For 0.01 lots (what you asked about):
- Position Value = 1 oz × $2,500 = $2,500
- Margin @ 50:1 = $2,500 / 50 = $50 ✓
- Risk = 0.01 lots × 20 pips × $1 = $0.20

To achieve $100 risk with 20 pip SL:
- Need: 5.0 lots
- Margin: 500 oz × $2,500 / 50 = $25,000 margin required
```

**Note**: Your observation of ~$100 margin for 0.01 lot suggests Pepperstone may use **tiered leverage** (lower leverage for larger positions).

### Example 3: Small Account Conservative Trading

**Setup:**
- Account: $1,000 equity
- Symbol: EURUSD
- Entry: 1.10000
- Stop Loss: 1.09700 (30 pips)
- Risk: 1% (conservative)

**Calculation:**
```
Risk Amount = $1,000 × 1% = $10
Position Size = $10 / (30 × $10) = 0.033 lots
Rounded to: 0.03 lots (minimum practical size)

Actual Risk = 0.03 × 30 × $10 = $9 (0.9%)
```

---

## 🔧 API Endpoints

### 1. Calculate from Risk USD

```http
POST /calculator/from-risk-usd
Content-Type: application/json

{
  "symbol": "EURUSD",
  "risk_usd": 100.0,
  "entry_price": 1.10000,
  "stop_loss_price": 1.09500,
  "account_currency": "USD"
}
```

**Response:**
```json
{
  "symbol": "EURUSD",
  "lot_size": 0.2,
  "risk_usd": 100.0,
  "stop_loss_pips": 50.0,
  "pip_value_per_lot": 10.0,
  "calculation_steps": "Position Size = 100.00 USD / (50.0 pips × 10.00) = 0.20 lots"
}
```

### 2. Calculate from Lot Size

```http
POST /calculator/from-lot-size
{
  "symbol": "XAUUSD",
  "lot_size": 0.01,
  "entry_price": 2500.0,
  "stop_loss_price": 2480.0,
  "account_equity": 5000.0,
  "account_currency": "USD"
}
```

**Response:**
```json
{
  "lot_size": 0.01,
  "risk_usd": 0.20,
  "risk_percent": 0.004,
  "stop_loss_pips": 20.0,
  "pip_value_per_lot": 1.0
}
```

### 3. Calculate from Risk %

```http
POST /calculator/from-risk-percent
{
  "symbol": "GBPUSD",
  "risk_percent": 2.0,
  "account_equity": 10000.0,
  "entry_price": 1.27000,
  "stop_loss_price": 1.26500,
  "account_currency": "USD"
}
```

---

## 🎨 UI Component Usage

### Basic Usage

```tsx
import { PositionSizeCalculator } from './components/PositionSizeCalculator';

function MyTradingPage() {
  return (
    <PositionSizeCalculator
      accountId={1}
      initialSymbol="EURUSD"
      onCalculated={(result) => {
        console.log('Position size:', result.lot_size);
        console.log('Risk USD:', result.risk_usd);
      }}
    />
  );
}
```

### Modes

1. **💵 Risk USD Mode** (Default)
   - User enters: Risk amount in USD
   - System calculates: Lot size, Risk %

2. **📊 Lot Size Mode**
   - User enters: Desired lot size
   - System calculates: Risk USD, Risk %

3. **📈 Risk % Mode**
   - User enters: Risk as % of equity
   - System calculates: Risk USD, Lot size

---

## ⚙️ Configuration

### Account-Level Settings

Store in `Account.credentials` JSON:

```json
{
  "account_currency": "USD",
  "initial_balance": 10000.0,
  "risk_percent": 2.0,
  "use_dynamic_sizing": true
}
```

### Enable Dynamic Sizing

When `use_dynamic_sizing = true`, the system automatically calculates position sizes for all signals based on:
- Account equity
- Risk percentage setting
- Stop loss distance
- Symbol pip value

---

## 🧪 Testing

### Run All Tests

```bash
pytest tests/test_position_calculator.py -v
```

### Test Coverage

- ✅ Forex pairs (EURUSD, GBPJPY, USDJPY)
- ✅ Metals (XAUUSD, XAGUSD)
- ✅ Position sizing algorithms
- ✅ Risk calculations (forward and reverse)
- ✅ Symbol detection
- ✅ Real-world scenarios

### Example Test Run

```
tests/test_position_calculator.py::TestPipValueCalculation::test_eurusd_pip_value PASSED
tests/test_position_calculator.py::TestPipValueCalculation::test_xauusd_pip_value PASSED
tests/test_position_calculator.py::TestPositionSizing::test_position_size_from_risk_percent PASSED
tests/test_position_calculator.py::TestRealWorldScenarios::test_pepperstone_xauusd_scenario PASSED

16 passed in 0.22s
```

---

## 🚨 Important Considerations

### 1. Margin vs Risk

**Don't confuse them!**
- **Margin**: Collateral required by broker (based on leverage)
- **Risk**: Potential loss if stop loss is hit

**Example:**
- 0.01 lot XAUUSD at $2,500 with 50:1 leverage
- Margin = $50 (what broker holds)
- Risk = $0.20 with 20 pip SL (what you could lose)

### 2. Leverage Tiers

Many brokers use **dynamic leverage**:
- Small positions: 50:1 or 100:1
- Large positions: 20:1 or lower

Always check actual margin requirements with broker.

### 3. Minimum Lot Sizes

- Most brokers: 0.01 lots minimum
- Some micro accounts: 0.001 lots
- Round calculated sizes to broker minimum

### 4. Pip Size Auto-Detection

The system auto-detects:
- **Standard Forex** (5-digit): 0.0001
- **JPY pairs** (3-digit): 0.01
- **Gold/Silver**: 0.01
- **Indices**: 1.0

Override if broker uses different conventions.

---

## 📈 Integration with Trade Execution

### Automatic Position Sizing

When a signal is received:

1. **Parse signal** (entry, SL, TP)
2. **Fetch account info** (equity, currency, risk %)
3. **Calculate pip value** for symbol
4. **Calculate position size** based on risk
5. **Validate margin requirements**
6. **Execute trade** with calculated size

### Manual Override

Users can always override:
- Set fixed lot size in routing rule
- Disable dynamic sizing per account
- Manually adjust before execution

---

## 🔍 Troubleshooting

### Issue: "Risk is too high"

**Cause**: Stop loss too tight or account too small

**Solution**:
- Widen stop loss
- Reduce risk percentage
- Increase account size

### Issue: "Lot size rounds to 0.01 (minimum)"

**Cause**: Calculated size < 0.01 lots

**Solution**:
- Increase risk amount/percentage
- Use tighter stop loss (carefully!)
- Trade smaller pip value symbols

### Issue: "Margin insufficient"

**Cause**: Calculated position requires more margin than available

**Solution**:
- System should warn before execution
- Reduce position size
- Close other positions to free margin

---

## 📚 Additional Resources

- **cTrader API**: Symbol info and margin calculations
- **Pip Calculator Service**: `backend/services/pip_calculator.py`
- **Position Calculator API**: `backend/api/position_calculator.py`
- **React Component**: `backend/src/components/PositionSizeCalculator.tsx`
- **Risk Manager**: `backend/services/risk_manager.py`

---

## 🎓 Best Practices

1. **Never risk more than 2% per trade**
2. **Use wide enough stops** (avoid getting stopped out by noise)
3. **Account for spread** in stop loss calculation
4. **Test with demo first** before live trading
5. **Monitor drawdown** across all positions
6. **Adjust risk** based on market conditions

---

**Last Updated**: 2026-02-18  
**Version**: 1.0.0
