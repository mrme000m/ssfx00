# Risk Dashboard Implementation Guide

## Overview

A comprehensive risk management dashboard for the Telegram Signals Copier, designed specifically for **small accounts ($100-$500)** with intelligent position sizing and minimum viable order calculations.

## Key Features

### 1. **USD-First Risk Management** 💵
- Set risk in **USD amount** (e.g., $1, $5, $10)
- All calculations auto-adjust: lot size, pips, margin
- User-friendly: traders think in dollars, not lots

### 2. **Minimum Viable Order Calculator** 📊
- Calculates the **smallest tradeable position** for each symbol
- Shows minimum margin required
- Displays minimum risk exposure
- Warns if symbol is unsuitable for account size

### 3. **Interactive Risk Control** 🎚️
- Real-time slider with safe zones:
  - 🟢 **Safe Zone** (1-2% risk): Conservative trading
  - 🟡 **Moderate Zone** (3-5% risk): Balanced approach
  - 🟠 **Caution Zone** (6-8% risk): Aggressive trading
  - 🔴 **Danger Zone** (9-10% risk): Maximum risk
- Live validation against account balance and leverage
- Instant feedback on margin requirements

### 4. **Risk Ladder** 📈
- Shows scaling path from minimum to maximum risk
- Table view of lot sizes at different risk levels
- Helps users understand growth trajectory

## $100 Account, $10 Max Risk Scenario

### Test Results ✅

#### EURUSD (Ideal for Small Accounts)
```
Account: $100 USD
Leverage: 50:1
Risk Target: $10 (10% - aggressive but testable)

✅ Results:
  Lot Size: 0.05 lots
  Risk: $10.00 (10.0%)
  Margin: $110.00 (110.0% - requires pending order or additional margin)
  
💡 Better Option:
  Lot Size: 0.02 lots
  Risk: $4.00 (4.0%)
  Margin: $44.00 (44.0% - safe)
```

#### XAUUSD (Gold - High Margin Symbol)
```
Account: $100 USD
Leverage: 50:1
Minimum Trade: 0.01 lots (1 oz gold)

⚠️ Results:
  Min Lot Size: 0.01 lots
  Margin Required: $50.00 (50% of account!)
  Min Risk (50 pip SL): $0.50
  
⚠️ Warning: Minimum position uses 50% margin
💡 Recommendation: Start with EURUSD or GBPUSD instead
```

### Safe Scaling Path for $100 Account (EURUSD)

| Risk USD | Risk % | Lot Size | Margin USD | Margin % | Status |
|----------|--------|----------|------------|----------|--------|
| $1       | 1%     | 0.005    | $11        | 11%      | 🟢 Very Safe |
| $2       | 2%     | 0.01     | $22        | 22%      | 🟢 Safe |
| $4       | 4%     | 0.02     | $44        | 44%      | 🟡 Moderate |
| $5       | 5%     | 0.025    | $55        | 55%      | 🟡 Moderate |
| $8       | 8%     | 0.04     | $88        | 88%      | 🟠 Caution |
| $10      | 10%    | 0.05     | $110       | 110%     | 🔴 Danger |

## Architecture

### Backend Components

#### 1. **MinimumOrderCalculator** (`backend/services/minimum_order_calculator.py`)
```python
class MinimumOrderCalculator:
    """
    Calculates minimum viable order sizes based on:
    - Broker constraints (min volume, step size)
    - Account leverage and margin
    - Typical stop loss distances by symbol type
    - Practical risk thresholds ($1-10)
    """
    
    async def calculate_minimum_order(
        symbol: str,
        account_balance_usd: float,
        leverage: int,
        pip_size: float,
        contract_size: float,
        current_price: float,
        broker_min_volume: float,
        broker_volume_step: float,
    ) -> MinimumOrderResult
```

**Key Calculations:**
```python
# Margin Required
position_value = lot_size * contract_size * current_price
margin_required = position_value / leverage

# Risk Calculation
pip_value_per_lot = contract_size * pip_size  # For XXX/USD pairs
risk_usd = lot_size * pip_value_per_lot * sl_pips

# Position Sizing (from risk)
lot_size = risk_usd / (pip_value_per_lot * sl_pips)
```

#### 2. **Risk Profile API** (`backend/api/risk_profile.py`)

**Endpoints:**

- `POST /risk-profile/minimum-order` - Calculate minimum viable order
- `POST /risk-profile/risk-ladder` - Get full risk scaling table
- `GET /risk-profile/presets/{account_size}` - Get recommended presets

**Example Request:**
```json
POST /risk-profile/minimum-order
{
  "symbol": "EURUSD",
  "account_balance_usd": 100.0,
  "leverage": 50,
  "current_price": 1.1000,
  "broker_min_volume": 0.01,
  "broker_volume_step": 0.01
}
```

**Example Response:**
```json
{
  "success": true,
  "data": {
    "symbol": "EURUSD",
    "min_lot_size": 0.01,
    "min_margin_required_usd": 22.0,
    "min_risk_usd": 2.0,
    "recommended_min_risk_usd": 2.0,
    "recommended_lot_size": 0.01,
    "pip_value_per_lot": 10.0,
    "typical_sl_pips": 20,
    "is_tradeable": true,
    "warnings": []
  }
}
```

### Frontend Components

#### 1. **RiskControlCard** (`RiskControlCard.tsx`)

**Features:**
- Live minimum risk calculation for selected symbol
- Interactive slider with color-coded zones
- Real-time validation against account balance
- Quick preset buttons ($1, $2, $5, $10)
- Calculation breakdown (expandable)

**Props:**
```typescript
interface RiskControlCardProps {
  accountId: string;
  accountBalance: number;
  accountCurrency: string;
  leverage: number;
  onRiskUpdate: (riskUsd: number) => void;
}
```

**Usage in LiveDashboard:**
```tsx
<RiskControlCard
  accountId={selectedAccountId}
  accountBalance={accountInfo.balance}
  accountCurrency={accountInfo.currency}
  leverage={selectedAccount.leverage || 50}
  onRiskUpdate={(newRiskUsd) => {
    console.log('Risk per trade updated:', newRiskUsd);
    // Save to account preferences
  }}
/>
```

#### 2. **Visual Indicators**

**Safe Zones:**
- 🟢 **1-2%**: Conservative (Green background)
- 🟡 **3-5%**: Moderate (Yellow background)
- 🟠 **6-8%**: Caution (Orange background)
- 🔴 **9-10%**: Danger (Red background)

**Margin Warnings:**
- ⚠️ Yellow: Margin > 50% of account
- 🔴 Red: Margin > 80% of account

## Usage Guide

### For Users

#### Starting with $100 Account

1. **Select Your Symbol**
   - Start with **EURUSD** or **GBPUSD** (low margin)
   - Avoid **XAUUSD** initially (high margin)

2. **Set Your Risk**
   - Begin at **$1-2 per trade** (1-2% risk)
   - Monitor performance for 10-20 trades
   - Scale up gradually to $5-10 as account grows

3. **Monitor Margin**
   - Keep margin usage under 50%
   - Never use more than 80% margin
   - Leave buffer for drawdowns

4. **Risk Ladder**
   - View the risk ladder to see scaling path
   - Plan your growth: $1 → $2 → $5 → $10
   - Set milestones (e.g., "reach $200 balance before $5 risk")

### For Developers

#### Adding New Symbols

```python
# In minimum_order_calculator.py, add to typical_sl_pips
self.typical_sl_pips = {
    "forex": 20,
    "gold": 50,
    "silver": 100,
    "oil": 30,
    "index": 50,
    "crypto": 100,  # NEW
}

# Add detection logic
def _detect_symbol_type(self, symbol: str) -> str:
    if "BTC" in symbol_upper or "ETH" in symbol_upper:
        return "crypto"
    # ... existing logic
```

#### Custom Risk Presets

```python
# In risk_profile.py, modify get_risk_presets
presets = {
    100: {
        "min_risk_usd": 1.0,
        "recommended_risk_usd": 2.0,
        "max_risk_usd": 5.0,
        "custom_field": "your_value"
    }
}
```

#### Integrating with Trade Execution

```python
# In trade_manager.py
from backend.services.minimum_order_calculator import MinimumOrderCalculator

calculator = MinimumOrderCalculator()

# Before placing trade
min_order = await calculator.calculate_minimum_order(...)

if not min_order.is_tradeable:
    raise ValueError(f"Symbol not tradeable: {min_order.warnings}")

# Use calculated lot size
lot_size = calculate_lot_size_from_risk(
    risk_usd=account.risk_per_trade_usd,
    pip_value=min_order.pip_value_per_lot,
    sl_pips=min_order.typical_sl_pips
)
```

## Validation & Testing

### Test Coverage

```bash
# Run risk profile tests
pytest tests/test_risk_profile_api.py -v

# Test scenarios:
# ✅ XAUUSD with $100 account (50% margin)
# ✅ EURUSD with $100 account (22% margin)
# ✅ $10 max risk scenario (10% risk, 0.05 lots)
# ✅ Risk ladder generation
# ✅ Symbol type detection
```

### Manual Testing Checklist

- [ ] Load dashboard with $100 test account
- [ ] Select EURUSD symbol
- [ ] Verify minimum risk shows $2
- [ ] Move slider to $10 and check warnings
- [ ] Verify margin calculation is correct
- [ ] Test XAUUSD and check high margin warning
- [ ] Verify preset buttons ($1, $2, $5, $10)
- [ ] Check calculation breakdown expands correctly
- [ ] Test with different leverage values (50, 100, 500)

## Important Formulas

### Pip Value Calculation

**For XXX/USD pairs (EURUSD, GBPUSD, XAUUSD):**
```
pip_value = contract_size × pip_size
```

**For USD/XXX pairs (USDJPY, USDCHF):**
```
pip_value = (contract_size × pip_size) / current_price
```

### Margin Calculation
```
position_value = lot_size × contract_size × current_price
margin_required = position_value / leverage
```

### Position Sizing (from Risk USD)
```
lot_size = risk_usd / (pip_value_per_lot × sl_pips)
```

### Risk Percentage
```
risk_percent = (risk_usd / account_balance) × 100
```

## Best Practices

### For Small Accounts ($100-$500)

1. **Start Conservative**
   - Use 1-2% risk per trade
   - Build confidence and track record
   - Scale gradually

2. **Choose Low-Margin Symbols**
   - EURUSD, GBPUSD, USDJPY (forex majors)
   - Avoid XAUUSD, XAGUSD until account > $500

3. **Monitor Margin Usage**
   - Never exceed 50% total margin
   - Keep buffer for multiple trades
   - Use risk ladder to plan scaling

4. **Set Daily/Weekly Limits**
   - Max 3-5 trades per day
   - Stop trading after 2 consecutive losses
   - Review performance weekly

### For Medium Accounts ($500-$5000)

1. **Scale Risk Proportionally**
   - $500: $5-15 per trade (1-3%)
   - $1000: $10-30 per trade (1-3%)
   - $5000: $50-150 per trade (1-3%)

2. **Diversify Symbols**
   - Trade multiple forex pairs
   - Add gold/silver for diversification
   - Consider indices (US30, NAS100)

3. **Advanced Risk Management**
   - Use trailing stops
   - Partial profit taking
   - Correlation-aware position sizing

## Troubleshooting

### "Minimum risk too high for account"

**Problem:** Symbol's minimum broker size already exceeds your risk threshold.

**Solution:**
- Switch to lower-margin symbol (EURUSD instead of XAUUSD)
- Increase account balance
- Use higher leverage (if available and safe)

### "Margin required exceeds account balance"

**Problem:** Position requires more margin than available.

**Solution:**
- Reduce lot size
- Close other positions to free margin
- Lower risk per trade setting

### "Slider won't go below minimum"

**Expected behavior:** Minimum is determined by broker constraints and practical limits ($1-5 USD).

**If too high:**
- Check broker's minimum volume setting
- Verify symbol's contract size and pip value
- Consider switching to micro lot account

## Future Enhancements

### Planned Features

1. **Portfolio-Level Risk** 
   - Total exposure across all positions
   - Correlation-adjusted risk
   - Multi-symbol risk aggregation

2. **Real-Time FX Rates**
   - Live currency conversion for non-USD accounts
   - Auto-update pip values on price changes

3. **Risk Analytics Dashboard**
   - Historical risk vs. reward charts
   - Win rate by risk level
   - Optimal risk finder based on past performance

4. **Smart Risk Suggestions**
   - AI-powered risk recommendations
   - Volatility-adjusted position sizing
   - Market condition-aware risk scaling

## API Reference

See detailed API documentation in:
- `backend/api/risk_profile.py` - Risk profile endpoints
- `backend/services/minimum_order_calculator.py` - Calculation engine
- `POSITION_SIZING_GUIDE.md` - Complete position sizing guide
- `RISK_MANAGEMENT_IMPLEMENTATION.md` - Full risk management architecture

## Support

For questions or issues:
1. Review test suite: `tests/test_risk_profile_api.py`
2. Check logs: Backend console shows calculation details
3. Inspect browser console: Frontend shows API responses
4. Review ByteRover context: `brv query "risk management"`

---

**Version:** 1.0  
**Last Updated:** 2026-02-18  
**Status:** Production Ready ✅
