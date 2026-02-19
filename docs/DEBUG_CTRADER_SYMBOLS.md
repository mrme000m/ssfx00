# cTrader Symbol Information Debugging Guide

This guide provides tools and scripts to debug symbol information fetching from cTrader broker.

## Overview

The system fetches symbol information from cTrader using the `ctrader-async` (ctc) library. Symbol metadata includes:
- **Pip size**: Used for profit/loss and distance calculations
- **Volume constraints**: Min/max lots and step sizes
- **Leverage and margin rates**: For risk calculations
- **Asset IDs**: For currency conversions

## How Symbol Info is Fetched

### 1. API Flow
```
Frontend/API → GET /execution/{account_id}/symbols/{symbol}
           → CTraderExecutor.get_symbol_info(symbol)
           → ctc client.symbols.get_symbol(symbol)
           → cTrader Open API
```

### 2. Key Implementation Files
- **Backend Executor**: `backend/services/ctrader_executor.py`
  - Method: `get_symbol_info(self, symbol: str)`
  - Uses: `self._client.symbols.get_symbol(symbol)`
  
- **API Endpoint**: `backend/api/execution.py`
  - Route: `GET /{account_id}/symbols/{symbol}`
  - Calls executor's `get_symbol_info()` method

### 3. Symbol Data Structure
```python
{
    "name": "EURUSD",
    "symbol": "EURUSD",
    "digits": 5,
    "pip_size": 0.0001,
    "lot_size_units": 100000,
    "lot_size": 100000,
    "base_asset_id": 1,
    "quote_asset_id": 2,
    "min_volume_protocol": 1000,
    "max_volume_protocol": 100000000,
    "volume_step_protocol": 1000,
    "min_lots": 0.01,
    "max_lots": 1000.0,
    "step_lots": 0.01,
    "leverage": 30,
    "margin_rate": 0.03333,
    "category": "Forex"
}
```

## Debugging Tools

### 1. Bash Script (`debug_ctrader_symbols.sh`)

A comprehensive bash script that tests symbol fetching via the REST API.

#### Usage:
```bash
# Test default symbol (EURUSD)
./debug_ctrader_symbols.sh

# Test specific symbol
./debug_ctrader_symbols.sh XAUUSD

# Test multiple symbols
./debug_ctrader_symbols.sh EURUSD
```

#### Features:
- ✅ Checks backend connectivity
- ✅ Authenticates with the API
- ✅ Lists available accounts
- ✅ Tests cTrader connection status
- ✅ Fetches symbol information
- ✅ Displays key symbol properties
- ✅ Provides copy-paste curl commands

#### Prerequisites:
- Backend running on `http://localhost:8000`
- Valid `.env` file with cTrader credentials
- `jq` command installed (for pretty JSON output)

### 2. Python Script (`debug_ctrader_symbols.py`)

A detailed Python script that directly uses the cTrader client library.

#### Usage:
```bash
# Test default symbols
python debug_ctrader_symbols.py

# Test specific symbol
python debug_ctrader_symbols.py EURUSD

# Test gold symbol
python debug_ctrader_symbols.py XAUUSD
```

#### Features:
- ✅ Direct cTrader client connection
- ✅ Detailed symbol metadata display
- ✅ Volume conversion testing
- ✅ Pip calculation verification
- ✅ Market data retrieval
- ✅ Lists all available symbols
- ✅ Color-coded output

#### Prerequisites:
- `ctrader-async` library installed
- Valid `.env` file with cTrader credentials

## Common Issues and Solutions

### 1. Authentication Failures

**Error**: `AuthenticationError` or 401 Unauthorized

**Solution**:
- Check `CTRADER_CLIENT_ID`, `CTRADER_CLIENT_SECRET`, and `CTRADER_ACCESS_TOKEN` in `.env`
- Ensure access token is valid and not expired
- Verify account ID matches the access token

### 2. Connection Issues

**Error**: `ConnectionError` or timeout

**Solution**:
- Check `CTRADER_HOST_TYPE` (demo vs live)
- Verify network connectivity
- Check if cTrader servers are operational

### 3. Symbol Not Found

**Error**: Symbol returns null or 404

**Solution**:
- Verify symbol name format (e.g., "XAUUSD" not "GOLD")
- Check if symbol is available on your account type
- Use the Python script to list all available symbols

### 4. Volume Constraint Errors

**Error**: Trade rejected due to volume limits

**Solution**:
- Check `min_lots`, `max_lots`, and `step_lots` from symbol info
- Ensure requested volume is within constraints
- Verify volume is a multiple of step size

## Copy-Paste Commands

### Quick API Test (Single Symbol)
```bash
# Get auth token
TOKEN=$(curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}' | \
  jq -r '.access_token')

# Get symbol info (replace ACCOUNT_ID and SYMBOL)
curl -X GET "http://localhost:8000/execution/ACCOUNT_ID/symbols/SYMBOL" \
  -H "Authorization: Bearer $TOKEN"
```

### Quick API Test (Multiple Symbols)
```bash
# Get prices for multiple symbols
curl -X GET "http://localhost:8000/execution/ACCOUNT_ID/prices?symbols=EURUSD,XAUUSD,GBPUSD" \
  -H "Authorization: Bearer $TOKEN"
```

### Direct Python Test
```python
import asyncio
from ctc import CTraderClient

async def test_symbol():
    client = CTraderClient.from_env()
    await client.connect()
    
    symbol = await client.symbols.get_symbol("EURUSD")
    print(f"Pip size: {symbol.pip_size}")
    print(f"Min lots: {symbol.protocol_volume_to_lots(symbol.min_volume)}")
    
    await client.disconnect()

asyncio.run(test_symbol())
```

## Environment Variables Required

```bash
# cTrader credentials
CTRADER_CLIENT_ID=your_client_id
CTRADER_CLIENT_SECRET=your_client_secret
CTRADER_ACCESS_TOKEN=your_access_token
CTRADER_ACCOUNT_ID=your_account_id
CTRADER_HOST_TYPE=demo  # or live
```

## Testing Checklist

- [ ] Backend is running and accessible
- [ ] `.env` file contains valid cTrader credentials
- [ ] cTrader account is active and funded
- [ ] Symbol exists on the account
- [ ] Volume constraints are respected
- [ ] API returns valid symbol metadata
- [ ] Pip calculations are correct
- [ ] Market data is accessible

## Additional Resources

- **cTrader Library Docs**: https://github.com/mrme000m/ctrader-async
- **cTrader Open API**: https://help.ctrader.com/open-api/
- **Project Context**: `.brv/context-tree/structure/ctrader_async/`
- **Integration Design**: `.brv/context-tree/design/trading/ctrader_integration_design.md`