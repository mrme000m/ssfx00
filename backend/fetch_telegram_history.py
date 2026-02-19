#!/usr/bin/env python3
"""
Fetch message history from a Telegram channel.
Simpler version that just displays messages without hanging.
"""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add parent to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from backend.core.config import settings


async def main():
    print("🔍 Fetching Telegram Channel Messages\n")
    
    # Configuration
    channel_id = int(settings.get_telegram_channels()[0]) if settings.get_telegram_channels() else -1001661400724
    days = 7
    
    print(f"📱 Channel ID: {channel_id}")
    print(f"📅 Last {days} days")
    print(f"🔑 API ID: {settings.TG_API_ID}\n")
    
    # Try to use existing session file if available
    session_file = Path(__file__).parent / 'debug_session.session'
    if session_file.exists():
        print(f"📁 Using existing session: {session_file.name}")
        session_name = str(session_file.with_suffix(''))
    else:
        session_name = 'fetch_history_session'
    
    # Create client
    client = TelegramClient(
        session_name,
        int(settings.TG_API_ID),
        settings.TG_API_HASH,
    )
    
    try:
        print("🔌 Connecting to Telegram...")
        await client.connect()
        
        if not await client.is_user_authorized():
            print("❌ Not authorized. Session string might be invalid.")
            return
        
        me = await client.get_me()
        print(f"✅ Connected as: {me.first_name} ({me.phone})\n")
        
        # Calculate date range
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        print(f"📥 Fetching messages since {cutoff_date.strftime('%Y-%m-%d %H:%M:%S UTC')}...\n")
        
        messages = []
        async for message in client.iter_messages(channel_id, offset_date=cutoff_date, reverse=False):
            if message.text:  # Only text messages
                messages.append(message)
        
        print(f"✅ Found {len(messages)} messages\n")
        print("=" * 80)
        
        for i, msg in enumerate(messages, 1):
            print(f"\n📨 Message #{i}")
            print(f"   ID: {msg.id}")
            print(f"   Date: {msg.date}")
            print(f"   Text: {msg.text[:200]}")
            if len(msg.text) > 200:
                print(f"        ... ({len(msg.text)} chars total)")
            print("-" * 80)
        
        print(f"\n✅ Total: {len(messages)} messages in last {days} days")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await client.disconnect()
        print("\n👋 Disconnected")


if __name__ == "__main__":
    asyncio.run(main())
