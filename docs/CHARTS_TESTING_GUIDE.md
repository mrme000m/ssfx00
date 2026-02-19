# TradingView Signal Charts - Testing Guide

## Quick Start Testing

### 1. Start the Application

**Backend**:
```bash
cd backend
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

**Frontend**:
```bash
cd backend
npm run dev
# Opens at http://localhost:5173
```

---

## Test Scenarios

### Scenario 1: Chart Displays on Signal Receipt

**Steps**:
1. Login to the application
2. Navigate to **Signals** view
3. Send a test signal via Telegram to a monitored channel:
   ```
   EURUSD BUY @ 1.10000
   SL: 1.09500
   TP1: 1.11000
   TP2: 1.12000
   ```
4. Wait for signal to appear in the list

**Expected Results**:
- ✅ Signal card displays with parsed data
- ✅ Chart appears below the signal card
- ✅ Entry price line is visible (green for BUY)
- ✅ Stop loss line is visible (orange, dashed)
- ✅ Two take profit lines are visible (cyan, dotted)
- ✅ Risk/Reward ratio displays in chart header
- ✅ Price level legend shows all levels with correct values

**Verify in Browser Console**:
```javascript
// Should see:
"Loading chart data..."
"WebSocket connected"
```

---

### Scenario 2: Chart Renders with Synthetic Data

**Steps**:
1. Navigate to Signals view with existing signals
2. Check signals that have `symbol` and `entry_price` parsed
3. Observe charts below those signals

**Expected Results**:
- ✅ Chart displays even if backend price API unavailable
- ✅ Synthetic price data generates realistic movement
- ✅ Price levels are marked correctly
- ✅ Chart dimensions responsive to screen size

**Verify Synthetic Data**:
```bash
# Check API response
curl http://localhost:8000/prices/EURUSD/historical?timeframe=5m&count=10

# Should return:
# { "synthetic": true, "data": [...] }
```

---

### Scenario 3: Price Level Colors

**Steps**:
1. View a signal with BUY direction
2. Check entry line color
3. View a signal with SELL direction
4. Check entry line color

**Expected Results**:
- ✅ BUY signals: Entry line is **green** (#10B981)
- ✅ SELL signals: Entry line is **red** (#EF4444)
- ✅ Stop Loss always **orange** (#F59E0B)
- ✅ Take Profits always **cyan** (#06B6D4)

---

### Scenario 4: Risk/Reward Ratio Calculation

**Test Cases**:

**High R:R (≥ 2:1)**:
```
Entry: 1.10000
SL: 1.09500 (50 pips risk)
TP: 1.11000 (100 pips reward)
R:R = 1:2.0
```
Expected: Green text, "1:2.00"

**Medium R:R (≥ 1:1)**:
```
Entry: 1.10000
SL: 1.09500 (50 pips risk)
TP: 1.10600 (60 pips reward)
R:R = 1:1.2
```
Expected: Yellow text, "1:1.20"

**Low R:R (< 1:1)**:
```
Entry: 1.10000
SL: 1.09500 (50 pips risk)
TP: 1.10300 (30 pips reward)
R:R = 1:0.6
```
Expected: Red text, "1:0.60"

---

### Scenario 5: Live Price Updates (Requires Active Position)

**Steps**:
1. Have an active signal with chart displayed
2. Execute the signal to open a position
3. Monitor chart for price updates

**Expected Results**:
- ✅ Live price value displays in chart header
- ✅ Chart line updates as new price data arrives
- ✅ Price updates reflect TRADE_MODIFIED WebSocket events

**Verify WebSocket Events**:
```javascript
// Browser console should show:
{
  type: "trade_modified",
  data: { 
    symbol: "EURUSD", 
    current_price: 1.10050 
  }
}
```

---

### Scenario 6: Chart Responsiveness

**Steps**:
1. Display a signal with chart
2. Resize browser window (narrow → wide)
3. Toggle mobile view (DevTools responsive mode)

**Expected Results**:
- ✅ Chart width adjusts to container
- ✅ Height remains 400px
- ✅ Price labels remain visible
- ✅ No horizontal scroll

---

### Scenario 7: Multiple Take Profits

**Steps**:
1. Send signal with 3 take profits:
   ```
   GOLD BUY @ 2050
   SL: 2040
   TP1: 2060
   TP2: 2070
   TP3: 2080
   ```

**Expected Results**:
- ✅ All 3 TP lines display on chart
- ✅ Each labeled as TP1, TP2, TP3
- ✅ All cyan dotted lines
- ✅ Legend shows first 2 TPs (space constraints)

---

### Scenario 8: No Chart Data (Empty State)

**Steps**:
1. Create signal manually without `symbol` or `entry_price`
2. View in Signals list

**Expected Results**:
- ✅ Signal card displays
- ✅ No chart appears (only signals with chart data show charts)
- ✅ No errors in console

---

### Scenario 9: Chart Loading States

**Steps**:
1. Clear browser cache
2. Navigate to Signals view
3. Observe chart loading

**Expected Results**:
- ✅ Loading spinner/skeleton displays
- ✅ "Loading chart data..." message shows
- ✅ Chart appears after data loads
- ✅ Smooth transition from loading to chart

---

### Scenario 10: API Error Handling

**Steps**:
1. Stop backend server
2. Navigate to Signals view with existing signals
3. Observe chart behavior

**Expected Results**:
- ✅ Chart still displays (synthetic data fallback)
- ✅ No error thrown to user
- ✅ Console logs show fallback message
- ✅ Chart functionality preserved

---

## API Testing

### Test Historical Prices Endpoint

**Test 1: Default Parameters**
```bash
curl "http://localhost:8000/prices/EURUSD/historical" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Expected Response**:
```json
{
  "symbol": "EURUSD",
  "timeframe": "5m",
  "count": 100,
  "data": [
    {
      "time": "2026-02-18T12:00:00Z",
      "open": 1.10000,
      "high": 1.10050,
      "low": 1.09980,
      "close": 1.10020,
      "volume": 5432
    }
  ],
  "synthetic": true
}
```

**Test 2: Custom Timeframe**
```bash
curl "http://localhost:8000/prices/GOLD/historical?timeframe=15m&count=50" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Expected**: 50 candles, 15-minute intervals

**Test 3: Invalid Timeframe**
```bash
curl "http://localhost:8000/prices/EURUSD/historical?timeframe=invalid" \
  -H "Authorization: Bearer YOUR_TOKEN"
```

**Expected**: 400 error with list of valid timeframes

---

## Browser DevTools Debugging

### Check Chart Rendering

**Console Commands**:
```javascript
// Check if TradingView library loaded
window.LightweightCharts
// Should return: {createChart: ƒ, ...}

// Find chart containers
document.querySelectorAll('[class*="SignalChart"]')
// Should return: NodeList of chart elements
```

### Monitor WebSocket Messages

**Network Tab**:
1. Open DevTools → Network → WS filter
2. Click WebSocket connection
3. Monitor Messages tab
4. Look for `trade_modified` and `account_update` events

### Check API Calls

**Network Tab**:
1. Filter by "Fetch/XHR"
2. Look for `/prices/` requests
3. Check response contains OHLCV data
4. Verify `synthetic: true` flag

---

## Performance Testing

### Chart Render Time

**Measure**:
```javascript
console.time('chart-render');
// Navigate to Signals view
console.timeEnd('chart-render');
// Should be < 500ms
```

### Memory Usage

**Steps**:
1. Open DevTools → Performance → Memory
2. Take heap snapshot
3. Navigate to Signals with 10+ charts
4. Take another heap snapshot
5. Compare memory increase

**Expected**: < 50MB increase for 10 charts

---

## Common Issues & Solutions

### Issue: Chart Not Displaying

**Symptoms**: Signal card shows but no chart below

**Solution**:
1. Check browser console for errors
2. Verify signal has `parsed_json` with `symbol` and `entry_price`
3. Check `hasChartData` condition in SignalsView
4. Inspect DOM for chart container element

### Issue: Price Levels Not Visible

**Symptoms**: Chart displays but no colored lines

**Solution**:
1. Verify signal has `entry_price`, `stop_loss`, `take_profits`
2. Check price values are numbers (not strings)
3. Inspect TradingView price line creation in browser console
4. Check chart price scale range includes all levels

### Issue: Live Price Not Updating

**Symptoms**: Static chart, no live price in header

**Solution**:
1. Verify WebSocket connected (green dot in dashboard)
2. Check `TRADE_MODIFIED` events in console
3. Confirm symbol matches between signal and event
4. Verify `livePrice` state updates in React DevTools

### Issue: Synthetic Data Not Generating

**Symptoms**: Chart shows "Loading..." indefinitely

**Solution**:
1. Check `/prices` API endpoint accessible
2. Verify API returns 200 status
3. Check `generateSyntheticCandles` function runs
4. Look for errors in backend logs

---

## Regression Testing

Before deployment, verify:
- [ ] Charts display for all parsed signals
- [ ] Price levels marked correctly (Entry/SL/TP)
- [ ] R:R ratio calculates accurately
- [ ] Live price updates work
- [ ] Synthetic data fallback functions
- [ ] Chart responsive to window resize
- [ ] No console errors
- [ ] WebSocket events process correctly
- [ ] API endpoints return valid data
- [ ] Loading states display properly

---

## Automated Testing (Future)

### Unit Tests (Vitest)
```typescript
// Test R:R calculation
test('calculates risk reward ratio', () => {
  const signal = {
    entry_price: 1.10000,
    stop_loss: 1.09500,
    take_profits: [1.11000],
  };
  const rr = getRiskReward(signal);
  expect(rr.ratio).toBe('2.00');
});
```

### Integration Tests (Playwright)
```typescript
test('chart displays on signal receipt', async ({ page }) => {
  await page.goto('http://localhost:5173');
  await page.click('text=Signals');
  
  // Wait for signal with chart
  await page.waitForSelector('.SignalChart');
  
  // Verify price lines
  const entryLine = page.locator('[title="Entry"]');
  await expect(entryLine).toBeVisible();
});
```

---

## Sign-off Checklist

- [ ] All 10 manual scenarios tested and passing
- [ ] API endpoints return expected data
- [ ] Charts display correctly on all screen sizes
- [ ] WebSocket events trigger chart updates
- [ ] No console errors or warnings
- [ ] Performance meets expectations (< 500ms render)
- [ ] Documentation reviewed and accurate
- [ ] Screenshots captured for reference

---

**Last Updated**: 2026-02-18  
**Status**: Ready for Testing  
**Tested By**: [Your Name]  
**Environment**: Development (localhost)
