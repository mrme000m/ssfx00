#!/usr/bin/env python3
"""
Interactive CLI tool for generating Telegram session string.

This script:
1. Loads TG_API_ID, TG_API_HASH, and TG_PHONE from .env
2. Requests OTP code from user
3. Handles 2FA password if enabled
4. Generates session string
5. Optionally saves it back to .env

Usage:
    python backend/generate_telegram_session.py
    
    # Or make it executable:
    chmod +x backend/generate_telegram_session.py
    ./backend/generate_telegram_session.py
"""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
from getpass import getpass
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError, PhoneCodeInvalidError
from telethon.sessions import StringSession
from dotenv import load_dotenv, set_key


class Colors:
    """ANSI color codes for terminal output."""
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'


def print_header():
    """Print the tool header."""
    print(f"\n{Colors.BOLD}{Colors.OKCYAN}{'=' * 70}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.OKCYAN}  Telegram Session String Generator{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.OKCYAN}{'=' * 70}{Colors.ENDC}\n")


def print_success(msg: str):
    """Print success message."""
    print(f"{Colors.OKGREEN}✅ {msg}{Colors.ENDC}")


def print_error(msg: str):
    """Print error message."""
    print(f"{Colors.FAIL}❌ {msg}{Colors.ENDC}")


def print_warning(msg: str):
    """Print warning message."""
    print(f"{Colors.WARNING}⚠️  {msg}{Colors.ENDC}")


def print_info(msg: str):
    """Print info message."""
    print(f"{Colors.OKBLUE}ℹ️  {msg}{Colors.ENDC}")


def load_env_config() -> tuple[str, str, str, str]:
    """
    Load configuration from .env file.
    Returns: (api_id, api_hash, phone, env_path)
    """
    # Find .env file in repo root
    root_dir = Path(__file__).resolve().parent.parent
    env_path = root_dir / ".env"
    
    if not env_path.exists():
        print_error(f".env file not found at: {env_path}")
        print_info("Please create a .env file in the project root with:")
        print("  TG_API_ID=your_api_id")
        print("  TG_API_HASH=your_api_hash")
        print("  TG_PHONE=+1234567890")
        sys.exit(1)
    
    # Load .env file
    load_dotenv(env_path)
    
    api_id = os.getenv("TG_API_ID", "")
    api_hash = os.getenv("TG_API_HASH", "")
    phone = os.getenv("TG_PHONE", "")
    
    return api_id, api_hash, phone, str(env_path)


def validate_config(api_id: str, api_hash: str, phone: str) -> bool:
    """Validate that required configuration is present."""
    print_info("Checking configuration...")
    
    errors = []
    
    if not api_id:
        errors.append("TG_API_ID is not set")
    else:
        print_success(f"TG_API_ID: {api_id}")
    
    if not api_hash:
        errors.append("TG_API_HASH is not set")
    else:
        print_success(f"TG_API_HASH: {'*' * (len(api_hash) - 4) + api_hash[-4:]}")
    
    if not phone:
        errors.append("TG_PHONE is not set")
    else:
        print_success(f"TG_PHONE: {phone}")
    
    if errors:
        print()
        print_error("Configuration errors found:")
        for error in errors:
            print(f"  • {error}")
        print()
        print_info("Please add the missing variables to your .env file.")
        print_info("Get API credentials from: https://my.telegram.org/apps")
        return False
    
    print()
    return True


async def generate_session(api_id: str, api_hash: str, phone: str) -> str | None:
    """
    Generate Telegram session string interactively.
    Returns the session string or None if failed.
    """
    print_info("Connecting to Telegram...")
    
    # Create client with empty session
    client = TelegramClient(StringSession(), int(api_id), api_hash)
    
    try:
        await client.connect()
        
        if not await client.is_user_authorized():
            print_success("Connected to Telegram")
            print()
            
            # Request OTP
            print_info(f"Requesting OTP for {phone}...")
            try:
                await client.send_code_request(phone)
                print_success(f"OTP has been sent to {phone}")
            except Exception as e:
                print_error(f"Failed to send OTP: {e}")
                return None
            
            print()
            
            # Get OTP from user
            code = input(f"{Colors.BOLD}Enter the OTP code you received: {Colors.ENDC}").strip()
            
            if not code:
                print_error("OTP code cannot be empty")
                return None
            
            print()
            print_info("Signing in with OTP...")
            
            try:
                # Try to sign in with code
                await client.sign_in(phone, code)
                print_success("Successfully signed in!")
                
            except SessionPasswordNeededError:
                # 2FA is enabled
                print()
                print_warning("Two-factor authentication (2FA) is enabled on this account")
                password = getpass(f"{Colors.BOLD}Enter your 2FA password: {Colors.ENDC}")
                
                if not password:
                    print_error("Password cannot be empty")
                    return None
                
                print()
                print_info("Signing in with 2FA password...")
                
                try:
                    await client.sign_in(password=password)
                    print_success("Successfully signed in with 2FA!")
                except Exception as e:
                    print_error(f"2FA sign-in failed: {e}")
                    return None
                    
            except PhoneCodeInvalidError:
                print_error("Invalid OTP code. Please try again.")
                return None
                
            except Exception as e:
                print_error(f"Sign-in failed: {e}")
                return None
        
        else:
            print_success("Already authorized with existing session")
        
        # Get user info
        me = await client.get_me()
        print()
        print_success(f"Logged in as: {me.first_name} {me.last_name or ''} (@{me.username or 'N/A'})")
        print_info(f"Phone: {me.phone}")
        print_info(f"User ID: {me.id}")
        print()
        
        # Get session string
        session_string = client.session.save()
        
        return session_string
        
    except Exception as e:
        print_error(f"Unexpected error: {e}")
        return None
        
    finally:
        await client.disconnect()


def save_to_env(env_path: str, session_string: str) -> bool:
    """
    Save session string to .env file.
    Returns True if successful.
    """
    try:
        # Check if TG_SESSION_STRING already exists
        with open(env_path, 'r') as f:
            content = f.read()
        
        if 'TG_SESSION_STRING=' in content and 'TG_SESSION_STRING=""' not in content and 'TG_SESSION_STRING=' in content:
            existing_value = None
            for line in content.split('\n'):
                if line.startswith('TG_SESSION_STRING='):
                    existing_value = line.split('=', 1)[1].strip().strip('"')
                    break
            
            if existing_value and existing_value != session_string:
                print()
                print_warning("TG_SESSION_STRING already exists in .env")
                print_info(f"Existing: {existing_value[:30]}...")
                print_info(f"New:      {session_string[:30]}...")
                response = input(f"\n{Colors.BOLD}Overwrite existing session? (yes/no): {Colors.ENDC}").strip().lower()
                
                if response not in ['yes', 'y']:
                    print_info("Session string NOT saved to .env")
                    return False
        
        # Save using python-dotenv
        set_key(env_path, "TG_SESSION_STRING", session_string)
        print_success(f"Session string saved to {env_path}")
        return True
        
    except Exception as e:
        print_error(f"Failed to save to .env: {e}")
        return False


async def main():
    """Main entry point."""
    print_header()
    
    # Load configuration
    api_id, api_hash, phone, env_path = load_env_config()
    
    # Validate configuration
    if not validate_config(api_id, api_hash, phone):
        sys.exit(1)
    
    # Generate session
    print_info("Starting Telegram authentication...")
    print()
    
    session_string = await generate_session(api_id, api_hash, phone)
    
    if not session_string:
        print()
        print_error("Failed to generate session string")
        sys.exit(1)
    
    # Display session string
    print()
    print(f"{Colors.BOLD}{Colors.OKGREEN}{'=' * 70}{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.OKGREEN}  Session String Generated Successfully!{Colors.ENDC}")
    print(f"{Colors.BOLD}{Colors.OKGREEN}{'=' * 70}{Colors.ENDC}")
    print()
    print(f"{Colors.BOLD}Session String:{Colors.ENDC}")
    print(f"{Colors.OKCYAN}{session_string}{Colors.ENDC}")
    print()
    
    # Ask to save to .env
    save_response = input(f"{Colors.BOLD}Save this session string to .env? (yes/no): {Colors.ENDC}").strip().lower()
    
    if save_response in ['yes', 'y']:
        if save_to_env(env_path, session_string):
            print()
            print_success("✨ All done! Your Telegram session is ready.")
            print_info("You can now start the backend and it will connect automatically.")
            print_info("Set TG_AUTO_LOGIN=false in .env since you now have a session string.")
        else:
            print()
            print_warning("Session string was not saved to .env")
            print_info("You can manually add it to your .env file:")
            print(f"  TG_SESSION_STRING={session_string}")
    else:
        print()
        print_info("Session string NOT saved to .env")
        print_info("To use this session, add it manually to your .env file:")
        print(f"  TG_SESSION_STRING={session_string}")
    
    print()
    print(f"{Colors.BOLD}{Colors.OKCYAN}{'=' * 70}{Colors.ENDC}\n")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print()
        print_warning("Cancelled by user")
        sys.exit(0)
    except Exception as e:
        print()
        print_error(f"Unexpected error: {e}")
        sys.exit(1)
