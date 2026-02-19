# Dashboard Redesign - Deployment Checklist

## ✅ Pre-Deployment Verification

### Code Quality
- [x] Frontend builds successfully (`npm run build`)
- [x] No TypeScript errors
- [x] No ESLint warnings
- [x] Backend imports all modules without errors
- [x] All `broker_type` references updated to `account.type.value`
- [x] WebSocket events properly typed

### Backend Changes
- [x] New API router `/positions` registered in `main.py`
- [x] 3 new endpoints implemented:
  - `GET /positions/{account_id}` - Fetch positions
  - `POST /positions/{account_id}/reconcile` - Sync with broker
  - `GET /positions/{account_id}/info` - Account balance/equity
- [x] WebSocket event `POSITIONS_RECONCILED` added
- [x] Database schema compatible (no migrations needed)
- [x] Error handling for disconnected executors

### Frontend Changes
- [x] `LiveDashboard` component created
- [x] `SettingsPanel` component created
- [x] App routing updated (Dashboard → LiveDashboard)
- [x] API client methods added for positions endpoints
- [x] WebSocket event handling for real-time updates
- [x] Auto-refresh implemented (5s interval)

### Documentation
- [x] `DASHBOARD_REDESIGN.md` - Feature overview
- [x] `IMPLEMENTATION_SUMMARY.md` - Technical details
- [x] `TESTING_GUIDE.md` - Test scenarios and procedures
- [x] `DEPLOYMENT_CHECKLIST.md` - This file

---

## 🔧 Environment Configuration

### Backend `.env` Updates
No new environment variables required. Existing configuration sufficient:
```bash
# Existing variables work as-is
CTRADER_CLIENT_ID=...
CTRADER_CLIENT_SECRET=...
CTRADER_ACCESS_TOKEN=...
CTRADER_ACCOUNT_ID=...
```

### Frontend `.env` Updates
For production, update WebSocket URL:
```bash
# Development (default)
VITE_WS_BASE_URL=ws://localhost:8000

# Production
VITE_WS_BASE_URL=wss://your-domain.com
```

### CORS Configuration
Update `backend/core/config.py` for production frontend domain:
```python
CORS_ORIGINS = [
    "http://localhost:5173",  # Dev
    "https://your-frontend-domain.com",  # Prod
]
```

---

## 📦 Deployment Steps

### Backend Deployment

1. **Pull latest code**
   ```bash
   git pull origin main
   cd backend
   ```

2. **Install dependencies** (if new)
   ```bash
   pip install -r requirements.txt
   ```

3. **Verify database** (no migrations needed)
   ```bash
   # Just verify connection
   python -c "from models.session import init_db; import asyncio; asyncio.run(init_db())"
   ```

4. **Test import**
   ```bash
   python -c "from api.positions import router; print('✅ OK')"
   ```

5. **Restart service**
   ```bash
   # Systemd
   sudo systemctl restart tg-copier-backend
   
   # PM2
   pm2 restart tg-copier-backend
   
   # Docker
   docker-compose restart backend
   ```

6. **Verify endpoints**
   ```bash
   curl http://localhost:8000/health
   curl http://localhost:8000/docs  # Check /positions in Swagger
   ```

### Frontend Deployment

1. **Pull latest code**
   ```bash
   cd backend
   ```

2. **Update environment**
   ```bash
   # Edit .env for production WebSocket URL
   nano .env
   ```

3. **Build production bundle**
   ```bash
   npm run build
   # Output: dist/index.html (~404 KB)
   ```

4. **Deploy to static hosting**
   ```bash
   # Netlify
   netlify deploy --prod --dir=dist
   
   # Vercel
   vercel --prod
   
   # S3 + CloudFront
   aws s3 sync dist/ s3://your-bucket/
   aws cloudfront create-invalidation --distribution-id XXX --paths "/*"
   
   # Nginx
   cp -r dist/* /var/www/tg-copier/
   sudo systemctl reload nginx
   ```

---

## 🧪 Post-Deployment Testing

### Smoke Tests (5 minutes)

1. **Backend Health**
   ```bash
   curl https://your-api.com/health
   # Expected: {"status": "ok"}
   ```

2. **API Endpoints**
   ```bash
   # Get positions (requires auth token)
   curl https://your-api.com/positions/1 \
     -H "Authorization: Bearer YOUR_TOKEN"
   ```

3. **WebSocket Connection**
   - Open browser DevTools → Network → WS
   - Navigate to dashboard
   - Verify WebSocket connection established
   - Check for `connection_status` event

4. **Frontend Loads**
   - Visit `https://your-frontend.com`
   - Login succeeds
   - Dashboard displays
   - No console errors

### Integration Tests (10 minutes)

1. **Live Dashboard**
   - Positions load correctly
   - Account cards display balance/equity
   - Last signal widget shows data
   - Live indicator is green

2. **Real-time Updates**
   - Execute a test trade
   - Verify position appears in dashboard
   - Check WebSocket `trade_opened` event
   - Confirm balance updates

3. **Settings Panel**
   - Navigate to Settings
   - Toggle switches work
   - Quick access cards navigate correctly
   - Values save correctly

4. **WebSocket Reconnection**
   - Simulate network drop (airplane mode 5s)
   - Verify auto-reconnection
   - Confirm data refreshes

---

## 🚨 Rollback Plan

If issues arise post-deployment:

### Quick Rollback (Frontend Only)
```bash
# Revert to previous build
git checkout HEAD~1 backend/
cd backend
npm run build
# Redeploy dist/
```

### Full Rollback (Backend + Frontend)
```bash
# Revert to previous commit
git log --oneline -5  # Find last working commit
git revert <commit-hash>
git push origin main

# Redeploy both backend and frontend
```

### Emergency Disable (Remove New Features)
```python
# backend/main.py
# Comment out positions router
# app.include_router(positions_router)  # DISABLED

# Restart backend
```

```typescript
// src/App.tsx
// Revert dashboard to old component
import Dashboard from './components/Dashboard';
// case 'dashboard': return <Dashboard accounts={accounts} />;
```

---

## 📊 Monitoring & Alerts

### Metrics to Watch

1. **WebSocket Connections**
   - Normal: 10-50 concurrent connections
   - Alert if: > 100 connections (DoS?) or < 1 (backend down)

2. **Position API Response Time**
   - Normal: < 300ms
   - Alert if: > 1000ms (executor slow/disconnected)

3. **Error Rate**
   - Normal: < 1% of requests
   - Alert if: > 5% (configuration issue)

4. **Database Queries**
   - Watch for N+1 queries on `/positions` endpoint
   - Monitor connection pool usage

### Logging

Enable debug logging for first 24 hours:
```python
# backend/main.py
import logging
logging.getLogger("backend.api.positions").setLevel(logging.DEBUG)
logging.getLogger("backend.services.ctrader_executor").setLevel(logging.DEBUG)
```

### Health Checks

Add monitoring for:
```bash
# Every 1 minute
curl https://your-api.com/health

# Every 5 minutes
curl https://your-api.com/positions/1 \
  -H "Authorization: Bearer MONITOR_TOKEN" \
  --max-time 5
```

---

## 🐛 Known Issues & Workarounds

### Issue 1: Positions Not Loading (503 Error)
**Cause**: cTrader executor not connected  
**Workaround**: Restart backend to reconnect executors  
**Fix**: Check cTrader credentials in `.env` or database

### Issue 2: WebSocket Disconnects Frequently
**Cause**: Load balancer timeout  
**Workaround**: Increase timeout to 60s  
**Fix**: Configure nginx/ALB websocket timeout:
```nginx
proxy_read_timeout 300s;
proxy_connect_timeout 75s;
```

### Issue 3: Stale Position Data
**Cause**: Auto-refresh interval too long  
**Workaround**: Manual page refresh  
**Fix**: Call reconcile endpoint or reduce interval in Settings

### Issue 4: CORS Errors in Production
**Cause**: Frontend domain not in `CORS_ORIGINS`  
**Workaround**: Use proxy  
**Fix**: Add domain to `backend/core/config.py`

---

## 📞 Support Contacts

- **Technical Lead**: [Your Name]
- **DevOps**: [Team Contact]
- **On-Call**: [Phone/Slack]

---

## 📝 Post-Deployment Notes

### Completed By: ________________
### Date: ________________
### Issues Encountered: ________________
### Resolution Time: ________________

### Checklist Sign-off:
- [ ] Backend deployed successfully
- [ ] Frontend deployed successfully
- [ ] Smoke tests passed
- [ ] Integration tests passed
- [ ] Monitoring configured
- [ ] Documentation updated
- [ ] Team notified
- [ ] Rollback plan tested

---

**Deployment Status**: Ready ✅  
**Risk Level**: Low (backward compatible, no schema changes)  
**Estimated Downtime**: 0 minutes (rolling deployment)  
**Rollback Time**: < 5 minutes
