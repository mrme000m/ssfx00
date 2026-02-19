# Database Reset Guide

## Overview

The database reset feature allows you to completely wipe all data and start fresh. This is useful for:

- **Testing**: Reset between test runs
- **Development**: Clean slate for development
- **Troubleshooting**: When database is corrupted or inconsistent
- **Production**: Fresh start after major issues

## What Gets Deleted

The reset operation will **DELETE**:
- ✗ All signals (received from Telegram)
- ✗ All trades (executed or pending)
- ✗ All accounts (cTrader, MT4/MT5)
- ✗ All channels (Telegram channels)
- ✗ All routing rules (channel → account mappings)
- ✗ All system configuration

## What Gets Preserved

The reset operation will **PRESERVE**:
- ✓ Telegram session files (`.session` files)
- ✓ Environment variables (`.env` file)
- ✓ Application code

## Safety Features

### Double Confirmation
The reset script requires **two confirmations**:
1. Type `yes` to confirm you want to proceed
2. Type `RESET` to confirm again

### Authentication Required
The reset endpoint requires admin authentication to prevent unauthorized resets.

---

## Method 1: Using the Bash Script (Recommended)

### Prerequisites
- Backend server must be running
- Admin credentials configured in `.env`

### Steps

1. **Run the reset script:**
   ```bash
   ./reset_database.sh
   ```

2. **Review current database state:**
   The script will show:
   - Number of channels, accounts, routing rules
   - Number of signals and trades

3. **Confirm the reset:**
   - Type `yes` when prompted
   - Type `RESET` when prompted again

4. **Wait for completion:**
   - Database is reset (tables dropped and recreated)
   - Success message displayed

5. **Restart backend:**
   ```bash
   # Stop current backend (Ctrl+C)
   uvicorn backend.main:app --reload --port 8000
   ```

6. **Reconfigure system:**
   - Add channels via API or .env (`TG_CHANNELS`)
   - Add accounts via API or auto-configure (`POST /brokers/auto-configure`)
   - Create routing rules (`POST /routing`)

---

## Method 2: Using the API Directly

### Step 1: Get Authentication Token

```bash
curl -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}' \
  | jq -r '.access_token'
```

Save the token for next steps.

### Step 2: Reset Database

```bash
curl -X POST http://localhost:8000/system/reset-database \
  -H "Authorization: Bearer YOUR_TOKEN_HERE" \
  -H "X-Confirm: RESET_CONFIRMED"
```

**⚠️  CRITICAL**: You must include the header `X-Confirm: RESET_CONFIRMED` or the request will be rejected.

Response:
```json
{
  "success": true,
  "message": "Database reset successfully",
  "timestamp": "2026-02-18T14:45:32.456789",
  "warning": "All data has been deleted. Telegram session files preserved."
}
```

### Step 3: Restart Backend

```bash
# Stop current backend (Ctrl+C)
uvicorn backend.main:app --reload --port 8000
```

---

## Method 3: Manual Database Reset (PostgreSQL)

If you prefer to manually reset the database:

### Steps

1. **Drop and create database via psql:**
   ```bash
   dropdb your_database_name
   createdb your_database_name
   ```

2. **Run migrations:**
   ```bash
   cd backend
   alembic upgrade head
   ```

---

## After Reset: Reconfiguration

### Quick Setup with Auto-Configure

```bash
# Login
TOKEN=$(curl -s -X POST http://localhost:8000/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}' | jq -r '.access_token')

# Auto-configure brokers from .env
curl -X POST http://localhost:8000/brokers/auto-configure \
  -H "Authorization: Bearer $TOKEN"
```

This will:
- Create account from broker credentials in `.env`
- Create channels from `TG_CHANNELS` in `.env`
- NOT create routing rules (do manually)

---

## Troubleshooting

### "Backend is not running"
Start the backend first:
```bash
uvicorn backend.main:app --reload --port 8000
```

### "Failed to authenticate"
Check your admin credentials in `.env`.

### "Database backup only supported for SQLite"
The legacy automatic backup feature only works with SQLite. For PostgreSQL, use `pg_dump` manually before resetting.

---

## API Endpoints

### GET /system/database-info
Get current database statistics.

### POST /system/reset-database
Reset the database to a fresh state.

**Headers:**
- `Authorization: Bearer <token>`
- `X-Confirm: RESET_CONFIRMED` (required)

---

## Best Practices

1. **Always create a backup** using `pg_dump` before resetting
2. **Document your configuration** before resetting for easy restoration
3. **Test the reset in development** before using in production
4. **Keep .env file updated** for quick reconfiguration
5. **Restart backend after reset** to initialize fresh state

---

## Related Files

- `reset_database.sh` - Interactive reset script
- `backend/api/system.py` - System management endpoints
- `.env` - Environment configuration (preserved)
