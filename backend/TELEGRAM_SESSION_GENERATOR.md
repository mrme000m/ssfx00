# Telegram Session String Generator

Interactive CLI tool for generating Telegram session strings without manual API calls.

## Overview

This tool provides a simple, interactive way to authenticate with Telegram and generate a session string that can be saved to your `.env` file. It handles:
- ✅ OTP (One-Time Password) verification
- ✅ 2FA (Two-Factor Authentication) if enabled
- ✅ Automatic `.env` configuration loading
- ✅ Optional auto-save to `.env` file

## Prerequisites

Before running this tool, ensure you have:

1. **Telegram API Credentials** (from https://my.telegram.org/apps)
   - `TG_API_ID`
   - `TG_API_HASH`

2. **Phone Number** registered with Telegram
   - `TG_PHONE` (with country code, e.g., `+1234567890`)

3. **Environment file** set up:
   ```bash
   # .env file in project root
   TG_API_ID=your_api_id
   TG_API_HASH=your_api_hash
   TG_PHONE=+1234567890
   TG_SESSION_STRING=  # Will be filled by this tool
   ```

## Usage

### Basic Usage

```bash
# From project root
python backend/generate_telegram_session.py

# Or make it executable and run directly
chmod +x backend/generate_telegram_session.py
./backend/generate_telegram_session.py
```

### Step-by-Step Flow

1. **Tool starts and validates configuration**
   ```
   ══════════════════════════════════════════════════════════════════════
     Telegram Session String Generator
   ══════════════════════════════════════════════════════════════════════
   
   ℹ️  Checking configuration...
   ✅ TG_API_ID: 12345678
   ✅ TG_API_HASH: ****************************abcd
   ✅ TG_PHONE: +1234567890
   ```

2. **OTP is sent to your phone**
   ```
   ℹ️  Connecting to Telegram...
   ✅ Connected to Telegram
   
   ℹ️  Requesting OTP for +1234567890...
   ✅ OTP has been sent to +1234567890
   
   Enter the OTP code you received: _
   ```

3. **Enter the OTP code you received**
   - Check your Telegram app for a message from "Telegram"
   - Enter the 5-digit code
   - Press Enter

4. **If 2FA is enabled** (optional)
   ```
   ⚠️  Two-factor authentication (2FA) is enabled on this account
   Enter your 2FA password: _
   ```
   - Enter your cloud password
   - Password is hidden for security

5. **Session string is generated**
   ```
   ✅ Logged in as: John Doe (@johndoe)
   ℹ️  Phone: +1234567890
   ℹ️  User ID: 123456789
   
   ══════════════════════════════════════════════════════════════════════
     Session String Generated Successfully!
   ══════════════════════════════════════════════════════════════════════
   
   Session String:
   1ApWapzMBu7Nk8...your_session_string...xyz123
   
   Save this session string to .env? (yes/no): _
   ```

6. **Save to .env** (optional)
   - Type `yes` to automatically save to `.env`
   - Type `no` to copy manually

## Features

### 🔒 Security

- **Password masking**: 2FA passwords are hidden during input
- **No storage**: Credentials are only used for authentication
- **Session validation**: Displays user info after successful login
- **Overwrite protection**: Warns before overwriting existing session

### 📊 Configuration Validation

The tool validates your `.env` configuration before attempting authentication:
- Checks for required fields (`TG_API_ID`, `TG_API_HASH`, `TG_PHONE`)
- Displays helpful error messages if anything is missing
- Provides links to get API credentials

### 💾 Auto-Save

When saving to `.env`:
- Checks if `TG_SESSION_STRING` already exists
- Prompts for confirmation before overwriting
- Uses `python-dotenv` for safe `.env` file updates
- Preserves other environment variables

### 🎨 Colorful Output

Uses ANSI colors for better readability:
- 🔵 Blue for informational messages
- ✅ Green for success
- ⚠️ Yellow for warnings
- ❌ Red for errors

## Error Handling

### Invalid OTP Code
```
❌ Invalid OTP code. Please try again.
```
**Solution**: Run the tool again and enter the correct code

### 2FA Password Incorrect
```
❌ 2FA sign-in failed: PASSWORD_HASH_INVALID
```
**Solution**: Run the tool again with the correct password

### Missing Configuration
```
❌ Configuration errors found:
  • TG_API_ID is not set
  • TG_API_HASH is not set
```
**Solution**: Add missing variables to `.env`

### API Credentials Invalid
```
❌ Failed to send OTP: API_ID_INVALID
```
**Solution**: Get valid credentials from https://my.telegram.org/apps

## Examples

### First-Time Setup

```bash
# 1. Create .env file
cat > .env << EOF
TG_API_ID=12345678
TG_API_HASH=abcdef1234567890abcdef1234567890
TG_PHONE=+1234567890
TG_SESSION_STRING=
EOF

# 2. Run the generator
python backend/generate_telegram_session.py

# 3. Follow the prompts:
#    - Enter OTP code from your phone
#    - Enter 2FA password (if enabled)
#    - Type 'yes' to save to .env

# 4. Done! Session string is now in .env
```

### Regenerating Session

```bash
# If your session expires or you need a new one
python backend/generate_telegram_session.py

# The tool will:
# - Detect existing session in .env
# - Ask for confirmation before overwriting
# - Generate and save new session
```

### Manual Save

```bash
# If you prefer to save manually
python backend/generate_telegram_session.py

# When prompted: type 'no'
# Copy the displayed session string
# Add to .env manually:
TG_SESSION_STRING=1ApWapzMBu7Nk8...
```

## Integration with Backend

After generating the session string:

1. **Verify it's in `.env`**
   ```bash
   grep TG_SESSION_STRING .env
   ```

2. **Disable auto-login** (since you now have a session)
   ```bash
   # In .env
   TG_AUTO_LOGIN=false
   ```

3. **Start the backend**
   ```bash
   cd backend
   uvicorn backend.main:app --reload
   ```

4. **Verify connection**
   - Check logs for: "Telegram client connected as..."
   - No OTP prompts should appear
   - Backend connects automatically

## Troubleshooting

### Tool hangs at "Connecting to Telegram"

**Cause**: Network issues or firewall blocking Telegram

**Solution**: 
- Check internet connection
- Try a different network
- Disable VPN if using one

### "EOF when reading a line" error

**Cause**: Running in non-interactive environment (like in background)

**Solution**: 
- Run in an interactive terminal
- Ensure stdin is available
- Don't run with `&` (background)

### Session string not appearing in .env

**Cause**: Permission issues or file not writable

**Solution**:
- Check file permissions: `ls -l .env`
- Make writable: `chmod 644 .env`
- Or save session string manually

### "Module not found" errors

**Cause**: Missing dependencies

**Solution**:
```bash
cd backend
pip install -r requirements.txt
```

## Technical Details

### Dependencies
- `telethon` - Telegram client library
- `python-dotenv` - .env file management
- Python 3.10+

### Session String Format
- Base64-encoded string
- Contains auth key and DC info
- Typically 200-400 characters
- Safe to store (treat like a password)

### File Locations
- Script: `backend/generate_telegram_session.py`
- Config: `.env` (project root)
- No temporary files created

### Security Considerations
- Session string grants full account access
- Never commit to version control
- Keep `.env` in `.gitignore`
- Rotate by generating new session

## Advanced Usage

### Scripting

```python
# Example: Programmatic session generation
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.generate_telegram_session import generate_session, load_env_config

async def get_session():
    api_id, api_hash, phone, _ = load_env_config()
    session = await generate_session(api_id, api_hash, phone)
    print(f"Session: {session}")

asyncio.run(get_session())
```

### Custom .env Path

```python
# Modify the script to use custom .env path
import os
os.environ['ENV_FILE'] = '/path/to/custom/.env'
```

## FAQ

**Q: Do I need to run this every time I start the backend?**  
A: No, only once. The session string persists and the backend will reconnect automatically.

**Q: Can I use the same session on multiple machines?**  
A: Yes, but Telegram may log out previous sessions. Generate a new session per deployment if needed.

**Q: What if I lose my session string?**  
A: Just run this tool again to generate a new one.

**Q: Is my password stored anywhere?**  
A: No, the password is only used for authentication and not stored.

**Q: Can I automate this in CI/CD?**  
A: Not fully, as it requires interactive OTP input. Use existing session strings in CI/CD.

## Related Documentation

- [Telegram Authentication Guide](.brv/context-tree/structure/telegram_authentication.md)
- [Backend Configuration](backend/core/config.py)
- [Telethon Documentation](https://docs.telethon.dev/)

## Support

If you encounter issues:
1. Check the troubleshooting section above
2. Verify your `.env` configuration
3. Review logs for detailed error messages
4. Ensure you're using the latest code
