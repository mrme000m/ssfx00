#!/bin/bash

# Database Reset Script for Telegram Signal Copier
# 
# This script safely resets the database to a fresh state.
# It confirms with the user before proceeding.

set -e  # Exit on error

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Configuration
BACKEND_URL="http://localhost:8000"
ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-changeme}"

echo ""
echo "════════════════════════════════════════════════════════════════════════════════"
echo "                    🔴 DATABASE RESET TOOL 🔴"
echo "════════════════════════════════════════════════════════════════════════════════"
echo ""
echo -e "${YELLOW}⚠️  WARNING: This will DELETE ALL DATA in the database!${NC}"
echo ""
echo "What will be DELETED:"
echo "  • All signals"
echo "  • All trades"
echo "  • All accounts"
echo "  • All channels"
echo "  • All routing rules"
echo "  • All system configuration"
echo ""
echo "What will be PRESERVED:"
echo "  • Telegram session files (.session)"
echo "  • Environment variables (.env)"
echo "  • Application code"
echo ""

# Check if backend is running
echo "Checking backend status..."
if ! curl -s -f "${BACKEND_URL}/health" > /dev/null 2>&1; then
    echo -e "${RED}❌ Backend is not running!${NC}"
    echo ""
    echo "Please start the backend first:"
    echo "  uvicorn backend.main:app --reload --port 8000"
    echo ""
    exit 1
fi
echo -e "${GREEN}✅ Backend is running${NC}"
echo ""

# Show current database info
echo "Fetching current database information..."
echo ""

# Login to get token
TOKEN=$(curl -s -X POST "${BACKEND_URL}/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"${ADMIN_USERNAME}\",\"password\":\"${ADMIN_PASSWORD}\"}" | \
  python3 -c "import sys, json; print(json.load(sys.stdin)['access_token'])" 2>/dev/null || echo "")

if [ -z "$TOKEN" ]; then
    echo -e "${RED}❌ Failed to authenticate!${NC}"
    echo ""
    echo "Check your credentials:"
    echo "  ADMIN_USERNAME=${ADMIN_USERNAME}"
    echo "  ADMIN_PASSWORD=***"
    echo ""
    echo "Update them in .env or pass as environment variables:"
    echo "  ADMIN_USERNAME=admin ADMIN_PASSWORD=yourpass ./reset_database.sh"
    echo ""
    exit 1
fi

# Get database info
DB_INFO=$(curl -s -X GET "${BACKEND_URL}/system/database-info" \
  -H "Authorization: Bearer ${TOKEN}")

echo "Current Database State:"
echo "────────────────────────────────────────────────────────────────────────────────"
echo "$DB_INFO" | python3 -c "
import sys, json
data = json.load(sys.stdin)
counts = data['table_counts']
print(f\"  Channels: {counts['channels']}\")
print(f\"  Accounts: {counts['accounts']}\")
print(f\"  Routing Rules: {counts['routing_rules']}\")
print(f\"  Signals: {counts['signals']}\")
print(f\"  Trades: {counts['trades']}\")
print(f\"  System Config: {counts['system_config']}\")
print(f\"  ─────────────────────────────────────────────────────\")
print(f\"  Total Records: {data['total_records']}\")
" 2>/dev/null || echo "$DB_INFO"
echo "────────────────────────────────────────────────────────────────────────────────"
echo ""

# Confirm with user
echo -e "${RED}THIS ACTION CANNOT BE UNDONE!${NC}"
echo ""
echo -e "${YELLOW}Please ensure you have a manual backup (pg_dump) if needed.${NC}"
echo ""
read -p "Are you sure you want to reset the database? (type 'yes' to confirm): " CONFIRM

if [ "$CONFIRM" != "yes" ]; then
    echo ""
    echo "Reset cancelled."
    echo ""
    exit 0
fi

echo ""
read -p "Please type 'RESET' to proceed: " CONFIRM2

if [ "$CONFIRM2" != "RESET" ]; then
    echo ""
    echo "Reset cancelled."
    echo ""
    exit 0
fi

echo ""
echo "════════════════════════════════════════════════════════════════════════════════"
echo "                    🔄 RESETTING DATABASE..."
echo "════════════════════════════════════════════════════════════════════════════════"
echo ""

# Reset database
echo "Resetting database..."
RESET_RESULT=$(curl -s -X POST "${BACKEND_URL}/system/reset-database" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "X-Confirm: RESET_CONFIRMED")

echo "$RESET_RESULT" | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    if data.get('success'):
        print('\n✅ Database reset successful!')
        print(f\"   Timestamp: {data.get('timestamp', 'N/A')}\")
        print(f\"\n   {data.get('warning', '')}\")
    else:
        print('\n❌ Reset failed!')
        print(f\"   Error: {data.get('detail', 'Unknown error')}\")
        sys.exit(1)
except:
    print('\n❌ Failed to parse response')
    print(sys.stdin.read())
    sys.exit(1)
" || exit 1

echo ""
echo "════════════════════════════════════════════════════════════════════════════════"
echo "                    ✅ RESET COMPLETE"
echo "════════════════════════════════════════════════════════════════════════════════"
echo ""
echo "Next steps:"
echo ""
echo "1. Restart the backend server:"
echo "   uvicorn backend.main:app --reload --port 8000"
echo ""
echo "2. Reconfigure your system:"
echo "   • Add channels (POST /channels)"
echo "   • Add accounts (POST /accounts)"
echo "   • Create routing rules (POST /routing)"
echo ""
echo "3. Or use the auto-configuration:"
echo "   POST /brokers/auto-configure"
echo ""
echo "Telegram session is preserved, so you don't need to re-authenticate."
echo ""
