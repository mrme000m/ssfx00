┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃                                                                ┃
┃           TELEGRAM SESSION STRING GENERATOR                   ┃
┃           Quick Reference Guide                               ┃
┃                                                                ┃
┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛

📋 PREREQUISITES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Before running the tool, ensure these are set in your .env file:

   TG_API_ID=your_api_id          # From https://my.telegram.org/apps
   TG_API_HASH=your_api_hash      # From https://my.telegram.org/apps
   TG_PHONE=+1234567890          # Your phone with country code


🚀 QUICK START
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

   1. Run the tool:
      
      python backend/generate_telegram_session.py
   
   2. Enter OTP code from your phone
   
   3. Enter 2FA password (if you have it enabled)
   
   4. Type 'yes' to save to .env
   
   5. Done! Your backend will now connect automatically


📝 WHAT IT DOES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

   ✅ Loads config from .env automatically
   ✅ Sends OTP to your phone
   ✅ Handles 2FA if enabled
   ✅ Generates session string
   ✅ Optionally saves to .env
   ✅ Validates everything
   ✅ Pretty colored output


🎯 COMMON SCENARIOS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

First Time Setup:
   python backend/generate_telegram_session.py
   → Enter OTP
   → Type 'yes' to save
   → Start backend (no OTP needed anymore!)

Regenerate Session:
   python backend/generate_telegram_session.py
   → Tool detects existing session
   → Confirms before overwriting
   → Generates new session

Just Want to See Session:
   python backend/generate_telegram_session.py
   → Enter OTP
   → Type 'no' when asked to save
   → Copy session string manually


⚙️ AFTER GENERATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. Verify session is in .env:
   
   grep TG_SESSION_STRING .env

2. Set auto-login to false (not needed with session):
   
   TG_AUTO_LOGIN=false

3. Start backend:
   
   uvicorn backend.main:app --reload

4. Backend will connect automatically - no OTP needed!


🔒 SECURITY TIPS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

   ⚠️  Never commit .env to version control
   ⚠️  Treat session string like a password
   ⚠️  Keep .env in .gitignore
   ✅ Generate new session if compromised
   ✅ Each deployment can have its own session


🐛 TROUBLESHOOTING
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Problem: "TG_API_ID is not set"
Fix: Add TG_API_ID to .env

Problem: "Invalid OTP code"
Fix: Run tool again with correct code

Problem: "2FA sign-in failed"
Fix: Check your cloud password is correct

Problem: Session not in .env after saving
Fix: Check .env file permissions (chmod 644 .env)


📖 FULL DOCUMENTATION
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

See: backend/TELEGRAM_SESSION_GENERATOR.md


💡 TIPS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

• Run in an interactive terminal (not background)
• Have your phone nearby for OTP
• If 2FA enabled, have password ready
• Session string is ~300 characters
• Works offline after first generation
• Can regenerate anytime

┗━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┛
