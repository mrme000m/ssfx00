# Telegram Channel Configuration

## Overview

You can configure which Telegram channels to monitor in two ways:

1. **Via .env file** (TG_CHANNELS) - Simple and recommended for most users
2. **Via Web UI or API** - For dynamic channel management

## Signal Automation (Auto-Parse / Auto-Execute)

By default, the backend will:

1. **Auto-parse** incoming Telegram messages into structured signals.
  - Uses **Gemini** if `GEMINI_API_KEY` is set
  - Otherwise uses **regex fallback** parsing
2. **Auto-execute** parsed signals via the Trade Manager (routing + risk engine).

You can disable either behavior in your `.env`:

```bash
# Disable auto parsing (signals will be stored as PENDING)
AUTO_PARSE_SIGNALS=false

# Disable auto execution (signals will be parsed, but require manual execution)
AUTO_EXECUTE_SIGNALS=false
```

## Method 1: Using .env File (Recommended)

### Configuration

Add channel IDs to your `.env` file:

```bash
# Single channel
TG_CHANNELS=-1001661400724

# Multiple channels (comma-separated)
TG_CHANNELS=-1001661400724,-1002345678901,-1003456789012
```

### How It Works

On backend startup:
1. Channels from `TG_CHANNELS` are parsed
2. New channels are automatically added to the database
3. Previously disabled channels are re-enabled
4. Telegram listener subscribes to all enabled channels

### Finding Channel IDs

**Option 1: Using @userinfobot**
1. Forward any message from the channel to [@userinfobot](https://t.me/userinfobot)
2. The bot will reply with channel information including the ID
3. Use the ID (including the `-100` prefix)

**Option 2: Using Telegram Desktop**
1. Right-click the channel
2. Copy invite link
3. The ID is in the link format: `t.me/c/1661400724/123`
4. Add `-100` prefix: `-1001661400724`

**Option 3: Using Web Telegram**
1. Open the channel in web.telegram.org
2. Check the URL: `https://web.telegram.org/z/#-1001661400724`
3. Use the ID from the URL

### Examples

```bash
# Single public channel
TG_CHANNELS=-1001661400724

# Multiple channels
TG_CHANNELS=-1001661400724,-1002345678901,-1003456789012

# With spaces (automatically cleaned)
TG_CHANNELS=-1001661400724, -1002345678901,  -1003456789012

# Empty (no channels configured)
TG_CHANNELS=
```

### Auto-Sync Behavior

When the backend starts with channels in `TG_CHANNELS`:

```
Found 1 channel(s) in TG_CHANNELS: ['-1001661400724']
Added new channel from TG_CHANNELS: -1001661400724
Synced 1 channel subscriptions from DB.
```

**New Channel:**
- Creates database entry
- Sets name to "Channel {id}" (updated on first message)
- Enables monitoring automatically
- Subscribes Telegram listener

**Existing Channel (Disabled):**
- Re-enables the channel
- Updates subscription

**Existing Channel (Enabled):**
- No changes needed
- Already monitored

## Method 2: Using Web UI

### Adding Channels

1. Go to Settings → Channels
2. Click "Add Channel"
3. Enter channel username or ID
4. Channel is added and enabled automatically

### Managing Channels

- **Enable/Disable**: Toggle monitoring on/off
- **Edit**: Update channel settings (multipliers, filters)
- **Delete**: Remove channel from monitoring

## Method 3: Using API

### List Channels

```bash
GET /channels
```

Response:
```json
{
  "channels": [
    {
      "id": 1,
      "tg_channel_id": "-1001661400724",
      "name": "Trading Signals VIP",
      "is_enabled": true,
      "lot_multiplier": 1.0,
      "created_at": "2024-01-01T00:00:00Z"
    }
  ]
}
```

### Add Channel

```bash
POST /channels
Content-Type: application/json

{
  "channel_id": "-1001661400724",
  "name": "My Signal Channel",
  "is_enabled": true
}
```

### Update Channel

```bash
PATCH /channels/{id}
Content-Type: application/json

{
  "is_enabled": false,
  "lot_multiplier": 1.5
}
```

## Channel Settings

Each channel has the following settings:

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `tg_channel_id` | String | Required | Telegram channel ID (e.g., "-1001661400724") |
| `name` | String | Auto-detected | Display name for the channel |
| `is_enabled` | Boolean | `true` | Whether to monitor this channel |
| `lot_multiplier` | Float | `1.0` | Multiply all trade sizes by this factor |
| `symbol_filter` | String | `""` | Comma-separated symbols to include (empty = all) |
| `cooldown_min` | Integer | `0` | Minimum minutes between signals from this channel |

### Example: Advanced Channel Configuration

```python
# Via API
{
  "tg_channel_id": "-1001661400724",
  "name": "Premium Forex Signals",
  "is_enabled": true,
  "lot_multiplier": 0.5,           # Trade at 50% of signal size
  "symbol_filter": "EURUSD,GBPUSD", # Only trade these pairs
  "cooldown_min": 15                # Max 1 signal per 15 minutes
}
```

## Combining Methods

You can use both `.env` and Web UI together:

1. **Core channels** in `.env` - Always monitored
2. **Test channels** via Web UI - Easy to enable/disable

The backend will:
- Add channels from `.env` on every startup
- Preserve manually added channels
- Respect enabled/disabled state for non-.env channels

## Validation

The system validates channel IDs:

```python
# Valid channel IDs
-1001661400724  ✅
-1002345678901  ✅
-100123456789   ✅

# Invalid channel IDs
abc123          ❌ (not numeric)
1001661400724   ❌ (missing - prefix)
-abc123         ❌ (not numeric)
```

On startup, validation warnings appear:
```
Config: Invalid channel IDs in TG_CHANNELS: abc123, -abc456
```

## Migration from Database-Only Setup

If you previously added channels via Web UI only:

**Before** (Web UI only):
```bash
TG_CHANNELS=  # Empty
# Channels only in database
```

**After** (Hybrid):
```bash
# Move important channels to .env
TG_CHANNELS=-1001661400724,-1002345678901

# Keep test channels in database only (via Web UI)
```

Benefits:
- Core channels survive database resets
- Easy to see configured channels in `.env`
- Version control friendly

## Best Practices

### Development

```bash
# Use .env for development channels
TG_CHANNELS=-1001234567890  # Your test channel

# Easy to switch channels by editing .env
# No database changes needed
```

### Production

```bash
# Core production channels in .env
TG_CHANNELS=-1001661400724,-1002345678901

# Production database has additional channels
# Added via Web UI for specific strategies
```

### Testing

```bash
# Disable all channels temporarily
# Set all to is_enabled=false in database

# Or comment out in .env
# TG_CHANNELS=-1001661400724
TG_CHANNELS=

# Backend will not monitor any channels
```

## Troubleshooting

### Channel not receiving messages

**Check 1: Channel ID correct?**
```bash
# Verify in startup logs
Found 1 channel(s) in TG_CHANNELS: ['-1001661400724']
Synced 1 channel subscriptions from DB.
```

**Check 2: Channel enabled?**
```sql
-- Query database
SELECT tg_channel_id, name, is_enabled FROM channels;
```

**Check 3: Telegram connected?**
```bash
# Check startup logs
Telegram client connected as m (8801970476136)
Telegram listener active.
```

**Check 4: Subscribed to channel?**
- Join the channel in Telegram app
- Must be a member to receive messages

### Channel ID format issues

```bash
# Wrong formats
TG_CHANNELS=@channelname        ❌ Use numeric ID
TG_CHANNELS=1001661400724       ❌ Missing - prefix
TG_CHANNELS=t.me/channelname    ❌ Use numeric ID

# Correct format
TG_CHANNELS=-1001661400724      ✅
```

### Changes not taking effect

**Issue**: Updated `.env` but channels didn't change

**Solution**: Restart backend
```bash
# Kill and restart
uvicorn backend.main:app --reload

# Or if already running with --reload, save any Python file
```

## Environment Variable Details

```bash
# Full syntax
TG_CHANNELS=-1001661400724,-1002345678901,-1003456789012

# Features:
# - Comma-separated list
# - Spaces are automatically trimmed
# - Empty value = no channels
# - Supports any number of channels
```

## Integration with Database

### Database Schema

```sql
CREATE TABLE channels (
    id SERIAL PRIMARY KEY,
    tg_channel_id VARCHAR(64) UNIQUE NOT NULL,
    name VARCHAR(255) NOT NULL,
    is_enabled BOOLEAN DEFAULT TRUE,
    lot_multiplier FLOAT DEFAULT 1.0,
    symbol_filter TEXT DEFAULT '',
    cooldown_min INTEGER DEFAULT 0,
    last_signal_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);
```

### Sync Process

```python
# On backend startup
1. Parse TG_CHANNELS from .env
2. For each channel ID:
   a. Check if exists in database
   b. If not exists: Create new entry
   c. If exists and disabled: Re-enable
3. Load all enabled channels from database
4. Subscribe Telegram listener to all channels
```

## Related Configuration

```bash
# Telegram authentication
TG_API_ID=12345678
TG_API_HASH=abcdef1234567890
TG_SESSION_STRING=1ApWapzMBu7...

# Channel monitoring
TG_CHANNELS=-1001661400724,-1002345678901

# Auto-login (optional)
TG_PHONE=+1234567890
TG_AUTO_LOGIN=false
```

## See Also

- [Telegram Authentication Guide](.brv/context-tree/structure/telegram_authentication.md)
- [Backend Configuration](backend/core/config.py)
- [Channel API Endpoints](backend/api/channels.py)
