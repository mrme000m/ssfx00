# Development Guide

## Quick Start

### Option 1: Simple Dev Mode (Recommended)

```bash
./dev.sh
```

This starts both backend and frontend with:
- ✅ Auto-reload on code changes
- ✅ Unified log output
- ✅ Process management
- ✅ Automatic cleanup on exit

### Option 2: Advanced Dev Mode

```bash
./dev-advanced.sh
```

Additional features:
- ✅ Error highlighting
- ✅ Health monitoring
- ✅ Separate error log
- ✅ Log filtering options

### Option 3: Manual (Separate Terminals)

**Terminal 1 - Backend:**
```bash
source .venv/bin/activate
cd backend
uvicorn backend.main:app --reload --port 8000
```

**Terminal 2 - Frontend:**
```bash
cd backend
npm run dev
```

---

## Development Scripts

### dev.sh - Simple Development Mode

**Usage:**
```bash
./dev.sh
```

**Features:**
- Starts both backend (port 8000) and frontend (port 5173)
- Auto-reload enabled for both
- Color-coded log output
- Single Ctrl+C stops everything
- Logs saved to `logs/` directory

**Log Files:**
- `logs/backend.log` - Backend output
- `logs/frontend.log` - Frontend output
- `logs/combined.log` - All logs together

---

### dev-advanced.sh - Advanced Development Mode

**Usage:**
```bash
# Normal mode
./dev-advanced.sh

# Show only errors and warnings
./dev-advanced.sh --errors-only

# Verbose mode (includes debug logs)
./dev-advanced.sh --verbose

# Custom ports
./dev-advanced.sh --backend-port 8080 --frontend-port 3000

# Disable health checks
./dev-advanced.sh --no-health-check
```

**Options:**
- `--errors-only` - Only show errors and warnings in console
- `--verbose` - Show all logs including debug
- `--no-health-check` - Disable automatic health monitoring
- `--backend-port PORT` - Custom backend port (default: 8000)
- `--frontend-port PORT` - Custom frontend port (default: 5173)
- `--help` - Show help message

**Features:**
- **Error Highlighting**: Errors in red, warnings in yellow, success in green
- **Separate Error Log**: All errors collected in `logs/errors.log`
- **Health Monitoring**: Checks every 30 seconds:
  - Backend health endpoint
  - Process status
  - Logs failures to error log
- **Smart Filtering**: Skip noise, focus on important messages
- **Session Summary**: Shows error count and recent errors on exit

**Log Files:**
- `logs/backend.log` - All backend output
- `logs/frontend.log` - All frontend output
- `logs/errors.log` - Errors only (from both)
- `logs/combined.log` - Everything (no filtering)

---

## Development Workflow

### 1. Start Development Environment

```bash
./dev.sh
```

Wait for:
```
🎉 Development servers are running!

Backend:   http://localhost:8000
           http://localhost:8000/docs (API Documentation)

Frontend:  http://localhost:5173
```

### 2. Make Code Changes

**Backend changes** (Python files):
- Edit files in `backend/`
- Uvicorn auto-reloads on save
- See reload message in logs: `[BACKEND] Application startup complete`

**Frontend changes** (TypeScript/React):
- Edit files in `backend/src/`
- Vite hot-reloads automatically
- See update in browser immediately

### 3. Monitor Logs

**In the dev script terminal:**
- See color-coded output from both servers
- Errors highlighted in red
- Success messages in green

**Tail specific logs:**
```bash
# Watch errors only
tail -f logs/errors.log

# Watch backend only
tail -f logs/backend.log

# Watch frontend only
tail -f logs/frontend.log
```

### 4. Test Your Changes

**Backend API:**
```bash
# Health check
curl http://localhost:8000/health

# API docs (interactive)
open http://localhost:8000/docs
```

**Frontend:**
```bash
# Open in browser
open http://localhost:5173
```

### 5. Stop Development Environment

Press **Ctrl+C** in the dev script terminal.

All processes are cleaned up automatically.

---

## Troubleshooting

### "Backend failed to start"

**Check logs:**
```bash
cat logs/backend.log
```

**Common issues:**
- Port 8000 already in use: `lsof -ti:8000 | xargs kill`
- Missing dependencies: `pip install -r backend/requirements.txt`
- Database issue: Check PostgreSQL connectivity in `.env`

### "Frontend failed to start"

**Check logs:**
```bash
cat logs/frontend.log
```

**Common issues:**
- Port 5173 already in use: `lsof -ti:5173 | xargs kill`
- Missing dependencies: `cd backend && npm install`
- Node version: Requires Node.js 18+

### "Process keeps running after Ctrl+C"

**Force kill all:**
```bash
pkill -f "uvicorn backend.main:app"
pkill -f "vite.*5173"
```

### "Logs not updating"

**Check processes:**
```bash
ps aux | grep uvicorn
ps aux | grep vite
```

**Restart dev environment:**
```bash
# Stop
pkill -f "uvicorn backend.main:app"
pkill -f "vite"

# Start
./dev.sh
```

---

## Tips & Best Practices

### 1. Use Error-Only Mode for Focus

```bash
./dev-advanced.sh --errors-only
```

Only see errors and warnings, ignore noise.

### 2. Monitor Errors in Separate Terminal

```bash
# Terminal 1: Dev environment
./dev.sh

# Terminal 2: Error watch
tail -f logs/errors.log
```

### 3. Check Health Regularly

```bash
curl -s http://localhost:8000/health | jq
```

### 4. Use API Documentation

http://localhost:8000/docs

- Interactive API testing
- See all endpoints
- Try requests directly in browser

### 5. Clear Logs Periodically

```bash
rm -rf logs/
```

Logs are recreated on next dev.sh run.

### 6. Diagnostic Tools

**Backend diagnostics:**
```bash
python backend/diagnostic_script.py
```

**Executor verification:**
```bash
python verify_executor_ready.py
```

---

## Log File Structure

```
logs/
├── backend.log      # All backend output (uvicorn, FastAPI, app logs)
├── frontend.log     # All frontend output (Vite, React, build logs)
├── errors.log       # Errors only (both backend and frontend)
└── combined.log     # Everything (unfiltered, for debugging)
```

**Log rotation**: Not automatic. Delete old logs manually or use `rm -rf logs/`.

---

## Environment Variables

Development scripts respect these environment variables:

```bash
# Admin credentials
ADMIN_USERNAME=admin
ADMIN_PASSWORD=changeme

# Backend port
BACKEND_PORT=8000

# Frontend port (if not using --frontend-port)
VITE_PORT=5173
```

Override at runtime:
```bash
BACKEND_PORT=8080 ./dev.sh
```

---

## Keyboard Shortcuts

| Key | Action |
|-----|--------|
| Ctrl+C | Stop all servers |
| Ctrl+Z | Suspend (not recommended - use Ctrl+C) |

---

## Related Scripts

| Script | Purpose |
|--------|---------|
| `dev.sh` | Simple dev mode with auto-reload |
| `dev-advanced.sh` | Advanced dev mode with filtering |
| `reset_database.sh` | Reset database to fresh state |
| `test_system_endpoints.sh` | Test system API endpoints |
| `verify_executor_ready.py` | Verify cTrader executor status |
| `backend/diagnostic_script.py` | Full system diagnostic |

---

## Advanced Topics

### Custom Port Configuration

```bash
./dev-advanced.sh --backend-port 9000 --frontend-port 4000
```

Update frontend API client:
```typescript
// backend/src/services/api.ts
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:9000';
```

### Debugging Backend with Breakpoints

**Install debugpy:**
```bash
pip install debugpy
```

**Add to code:**
```python
import debugpy
debugpy.listen(5678)
print("Waiting for debugger...")
debugpy.wait_for_client()
```

**In VS Code**, attach debugger to port 5678.

### Debugging Frontend in Browser

**Open DevTools:**
- Chrome/Edge: F12 or Cmd+Option+I (Mac)
- Firefox: F12 or Cmd+Option+K (Mac)

**React DevTools:**
```bash
npm install -g react-devtools
react-devtools
```

---

## Production Deployment

These scripts are **for development only**.

For production, see:
- `DEPLOYMENT_CHECKLIST.md`
- `docker-compose.yml` (when created)

---

## Getting Help

**Check logs first:**
```bash
# Errors only
cat logs/errors.log

# Last 50 backend lines
tail -50 logs/backend.log

# Last 50 frontend lines
tail -50 logs/frontend.log
```

**Run diagnostics:**
```bash
python backend/diagnostic_script.py
```

**Health check:**
```bash
curl http://localhost:8000/health | jq
```
