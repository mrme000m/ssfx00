# Dashboard Redesign - Testing Guide

## Quick Start Testing

### 1. Start the Backend
```bash
cd backend
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### 2. Start the Frontend
```bash
cd backend
npm run dev
```

### 3. Access the Application
Open browser to: `http://localhost:5173`

---

## Test Scenarios

### Scenario 1: Live Dashboard Initial Load
**Steps:**
1. Login to the application
2. Navigate to Dashboard (should be default view)
3. Select an account from sidebar

**Expected Results:**
- ✅ Account health cards display Balance, Equity, P&L, Margin
- ✅ "Last Signal" widget shows most recent signal (if any exist)
- ✅ Open positions table loads (empty or with positions)
- ✅ Live indicator shows green dot with "Live" text
- ✅ WebSocket connection established (check browser console)

**Verify in Console:**
```javascript
// Should see:
"WebSocket connected"
```

---

### Scenario 2: Real-time Position Updates
**Steps:**
1. Navigate to Signals view
2. Manually execute a parsed signal
3. Return to Dashboard

**Expected Results:**
- ✅ Position appears in table automatically (no refresh needed)
- ✅ Account balance/equity cards update
- ✅ Floating P&L updates
- ✅ Position count increases

**Verify WebSocket Event:**
```javascript
// Browser console should show:
{
  type: "trade_opened",
  data: { broker_position_id: "...", symbol: "...", ... },
  timestamp: "..."
}
```

---

### Scenario 3: Position Auto-Refresh
**Steps:**
1. Open Dashboard with active positions
2. Modify a position in cTrader platform (change SL/TP)
3. Wait 5 seconds

**Expected Results:**
- ✅ Position table refreshes automatically
- ✅ Updated SL/TP values appear
- ✅ No page reload required

---

### Scenario 4: Last Signal Widget
**Steps:**
1. Send a test signal via Telegram to monitored channel
2. Observe Dashboard

**Expected Results:**
- ✅ "Last Signal" widget updates immediately
- ✅ Shows correct symbol and direction
- ✅ Time ago updates (e.g., "5s ago" → "6s ago")
- ✅ Signal status badge displays (PENDING/EXECUTED/FAILED)

**Test Signal Format:**
```
GOLD BUY @ 2050
SL: 2045
TP: 2060
```

---

### Scenario 5: WebSocket Reconnection
**Steps:**
1. Open Dashboard
2. Stop backend server
3. Observe "Live" indicator turns red
4. Restart backend
5. Wait 3-5 seconds

**Expected Results:**
- ✅ Indicator shows "Disconnected" when backend down
- ✅ Auto-reconnection attempt visible in console
- ✅ Indicator returns to "Live" when reconnected
- ✅ Data refreshes after reconnection

---

### Scenario 6: Settings Panel Navigation
**Steps:**
1. Navigate to Settings view
2. Click "Trading Accounts" quick access card
3. Should navigate to Accounts view

**Expected Results:**
- ✅ Settings panel shows three tabs (General, Risk, Notifications)
- ✅ Quick access cards navigate correctly
- ✅ Toggle switches work
- ✅ Input fields accept values

---

### Scenario 7: Position Close Event
**Steps:**
1. Have an open position in Dashboard
2. Close position via Trades view or cTrader platform
3. Return to Dashboard

**Expected Results:**
- ✅ Position disappears from table immediately
- ✅ Floating P&L updates
- ✅ Account balance increases/decreases based on P&L
- ✅ Position count decreases

**Verify WebSocket Event:**
```javascript
{
  type: "trade_closed",
  data: { position_id: "...", pnl: "...", ... }
}
```

---

### Scenario 8: Multi-Account Switching
**Steps:**
1. Create 2+ accounts
2. Open Dashboard
3. Switch account from sidebar dropdown
4. Observe Dashboard updates

**Expected Results:**
- ✅ Position table shows positions for selected account only
- ✅ Account health cards update to selected account
- ✅ Last signal widget shows global signals (all accounts)

---

### Scenario 9: Empty States
**Steps:**
1. Select account with no open positions
2. View Dashboard

**Expected Results:**
- ✅ Position table shows "No open positions" message
- ✅ Summary footer hidden
- ✅ Account cards still display balance/equity
- ✅ Icon (📊) displayed in empty state

---

### Scenario 10: Position Reconciliation API
**Steps:**
1. Use Postman or curl to test reconcile endpoint
2. Execute: `POST http://localhost:8000/positions/{account_id}/reconcile`
3. Check response and WebSocket broadcast

**Expected Results:**
- ✅ API returns positions array and account_info
- ✅ WebSocket broadcasts `positions_reconciled` event
- ✅ Database updated with latest balance/equity
- ✅ Frontend receives broadcast and updates

**Example Request:**
```bash
curl -X POST http://localhost:8000/positions/4/reconcile \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

---

## API Endpoint Testing

### Test `/positions/{account_id}`
```bash
curl http://localhost:8000/positions/4 \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

**Expected Response:**
```json
{
  "account_id": 4,
  "account_label": "cTrader Demo",
  "broker_type": "ctrader",
  "positions": [
    {
      "broker_position_id": "12345",
      "symbol": "EURUSD",
      "side": "BUY",
      "volume": 0.01,
      "entry_price": 1.10000,
      "current_price": 1.10050,
      "stop_loss": 1.09500,
      "take_profit": 1.11000,
      "pnl_net": 5.00,
      ...
    }
  ],
  "count": 1
}
```

### Test `/positions/{account_id}/info`
```bash
curl http://localhost:8000/positions/4/info \
  -H "Authorization: Bearer YOUR_JWT_TOKEN"
```

**Expected Response:**
```json
{
  "account_db_id": 4,
  "balance": 10000.00,
  "equity": 10005.00,
  "margin": 100.00,
  "free_margin": 9900.00,
  "margin_level": 10005.00,
  "currency": "USD",
  "leverage": 100
}
```

---

## Browser DevTools Debugging

### Check WebSocket Connection
```javascript
// Open Console, run:
wsClient.isConnected() // Should return true
```

### Monitor WebSocket Messages
```javascript
// All messages will log automatically:
"WebSocket connected"
{ type: "signal_received", data: {...}, timestamp: "..." }
{ type: "trade_opened", data: {...}, timestamp: "..." }
```

### Check API Calls
1. Open Network tab
2. Filter by "Fetch/XHR"
3. Execute actions in UI
4. Verify requests to `/positions/`, `/trades/`, etc.

---

## Common Issues & Solutions

### Issue: "WebSocket not connected"
**Solution:**
- Check backend is running on port 8000
- Verify JWT token in localStorage
- Check CORS settings in `backend/core/config.py`
- Look for errors in backend logs

### Issue: "Positions not loading"
**Solution:**
- Verify account has an active cTrader executor
- Check account credentials in database
- Look for 503 errors in Network tab
- Ensure `CTRADER_CLIENT_ID`, `ACCESS_TOKEN` set in `.env`

### Issue: "Last signal not updating"
**Solution:**
- Verify Telegram listener is running
- Check channel is in database and enabled
- Look for `signal_received` events in console
- Verify channel has sent messages recently

### Issue: "P&L not calculating"
**Solution:**
- Check trade has valid `entry_price` and `current_price`
- Verify position data from broker includes prices
- Look for calculation errors in browser console

### Issue: "Account balance not updating"
**Solution:**
- Trigger reconciliation: `POST /positions/{id}/reconcile`
- Check account executor is connected
- Verify balance update broadcast in WebSocket
- Look for database update errors in backend logs

---

## Performance Benchmarks

### Expected Metrics
- **Initial Dashboard Load**: < 1 second
- **Position Table Render**: < 200ms (for 10-20 positions)
- **WebSocket Event Processing**: < 50ms
- **Auto-refresh Cycle**: < 500ms
- **API Response Time**: < 300ms (with active executor)

### Load Testing
```bash
# Test position API under load
ab -n 100 -c 10 -H "Authorization: Bearer TOKEN" \
  http://localhost:8000/positions/4
```

---

## Regression Testing

Before deployment, verify:
- [ ] Old Dashboard.tsx still works (if not removed)
- [ ] Signals view executes trades correctly
- [ ] Trades view displays positions
- [ ] Accounts view CRUD operations work
- [ ] Channels view enables/disables channels
- [ ] Settings persist correctly
- [ ] Login/logout flow works
- [ ] WebSocket reconnects after network issues

---

## Automated Testing (Future)

### Unit Tests
```python
# backend/tests/test_positions_api.py
async def test_get_positions_success():
    # Mock executor with positions
    # Call GET /positions/{id}
    # Assert response contains positions
```

### Integration Tests
```python
async def test_reconcile_broadcasts_websocket():
    # Connect WebSocket client
    # Call POST /positions/{id}/reconcile
    # Assert WebSocket receives positions_reconciled event
```

### E2E Tests (Playwright/Cypress)
```javascript
test('Dashboard displays live positions', async () => {
  await page.goto('http://localhost:5173');
  await page.click('text=Dashboard');
  await expect(page.locator('table')).toBeVisible();
  await expect(page.locator('.live-indicator')).toHaveClass(/green/);
});
```

---

## Sign-off Checklist

Before marking complete:
- [ ] All 10 scenarios tested and passing
- [ ] No console errors in browser
- [ ] No 500 errors in backend logs
- [ ] WebSocket events firing correctly
- [ ] Position data matches cTrader platform
- [ ] Account balance matches broker
- [ ] Settings save correctly
- [ ] All API endpoints return expected responses
- [ ] Frontend builds without errors
- [ ] Documentation complete and accurate

---

**Last Updated**: 2026-02-18  
**Status**: Ready for Testing  
**Tested By**: [Your Name]  
**Test Environment**: Development (localhost)
