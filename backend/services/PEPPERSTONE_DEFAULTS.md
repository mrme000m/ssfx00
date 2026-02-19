# Pepperstone Standard Account - Default Configuration

Based on Perplexity research findings (2024), this document outlines realistic default values for Pepperstone Standard accounts using cTrader.

## Account Specifications

### General Account Info
- **Platform**: cTrader
- **Account Type**: Standard (Raw Spread)
- **Default Leverage**: 1:100 (up to 1:500 available)
- **Minimum Deposit**: $200 USD
- **Base Currency**: Multiple supported (USD, EUR, GBP, AUD, etc.)

### Trading Specifications

#### Forex Pairs (Major)
**EURUSD, GBPUSD, USDJPY, USDCHF, AUDUSD, NZDUSD, USDCAD**

- **Contract Size**: 100,000 units (1 standard lot)
- **Min Volume**: 0.01 lots (1,000 units)
- **Max Volume**: 100 lots (10,000,000 units)
- **Volume Step**: 0.01 lots
- **Pip Size**: 0.0001 (4 decimal places for JPY pairs: 0.01)
- **Pip Value (USD)**: $10 per standard lot
- **Spread (Typical)**: 0.0-0.2 pips (raw spread)
- **Commission**: $3.50 per side per lot ($7 round trip)

#### Gold (XAUUSD)
- **Contract Size**: 100 oz
- **Min Volume**: 0.01 lots (1 oz)
- **Max Volume**: 100 lots
- **Volume Step**: 0.01 lots
- **Pip Size**: 0.01
- **Spread**: 0.12-0.30 pips typical
- **Commission**: $3.50 per side per lot

#### Oil (WTI/Brent)
- **Contract Size**: 1,000 barrels
- **Min Volume**: 0.01 lots
- **Max Volume**: 50 lots
- **Pip Size**: 0.01

### Margin Requirements

**Calculation**: 
```
Required Margin = (Contract Size × Volume × Price) / Leverage
```

**Examples** (Leverage 1:100):
- EURUSD @ 1.1000: $1,100 margin per lot
- XAUUSD @ 2,000: $2,000 margin per lot
- With 0.01 lots: $11 margin (EURUSD), $20 margin (XAUUSD)

### Risk Management Defaults

**Recommended Settings**:
- **Risk per Trade**: 1-2% of account balance
- **Max Daily Drawdown**: 5% of account balance
- **Max Concurrent Trades**: 5-10 (depending on correlation)
- **Max Lot Size**: Calculated based on account size

**Pip Value Calculation**:
```python
# For EURUSD (quote currency = USD)
pip_value = (pip_size * contract_size * lots) / quote_to_account_rate

# Example: 0.01 lots EURUSD
pip_value = (0.0001 * 100000 * 0.01) / 1.0 = $0.10 per pip

# For XAUUSD (gold)
pip_value = (0.01 * 100 * 0.01) = $0.01 per pip
```

### cTrader Volume Units

**Important**: cTrader uses **volume in units** internally:
- API accepts: Volume in units (e.g., 1000 = 0.01 lots)
- Conversion: `volume_units = lots × 100,000` (for forex)
- Example: 0.01 lots = 1,000 units

### Default Symbol Info Structure

```json
{
  "EURUSD": {
    "symbol": "EURUSD",
    "description": "Euro vs US Dollar",
    "digits": 5,
    "pip_size": 0.0001,
    "pip_position": 4,
    "contract_size": 100000.0,
    "min_volume": 0.01,
    "max_volume": 100.0,
    "volume_step": 0.01,
    "base_currency": "EUR",
    "quote_currency": "USD",
    "leverage": 100,
    "swap_long": -0.56,
    "swap_short": 0.18,
    "commission_per_lot": 7.0
  },
  "XAUUSD": {
    "symbol": "XAUUSD",
    "description": "Gold vs US Dollar",
    "digits": 2,
    "pip_size": 0.01,
    "pip_position": 2,
    "contract_size": 100.0,
    "min_volume": 0.01,
    "max_volume": 100.0,
    "volume_step": 0.01,
    "base_currency": "XAU",
    "quote_currency": "USD",
    "leverage": 100,
    "swap_long": -8.50,
    "swap_short": -2.50,
    "commission_per_lot": 7.0
  }
}
```

### Minimum Order Calculation Example

**Scenario**: $10,000 account, 2% risk, EURUSD @ 1.1000, SL @ 1.0950 (50 pips)

```python
risk_amount = 10000 * 0.02 = $200
sl_distance_pips = 50
pip_value_per_lot = $10

# Lots required
lots = risk_amount / (sl_distance_pips * pip_value_per_lot)
lots = 200 / (50 * 10) = 0.40 lots

# Check against broker constraints
min_lots = max(0.40, 0.01)  # 0.40 lots
volume_units = 0.40 * 100000 = 40,000 units

# Required margin (1:100 leverage)
required_margin = (100000 * 0.40 * 1.1000) / 100 = $440
```

### Trading Hours

- **Forex**: Sunday 22:00 GMT - Friday 22:00 GMT
- **Gold**: Sunday 23:05 GMT - Friday 21:58 GMT
- **Indices**: Varies by market

### Data Sources

Research conducted via Perplexity AI (February 2026) based on:
- Pepperstone official specifications (2024-2025)
- cTrader platform documentation
- Live market data from Pepperstone Standard accounts

---

**Note**: These are realistic defaults. Actual values should be fetched from the broker API using the `BrokerSyncService` for maximum accuracy.

