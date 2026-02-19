#!/usr/bin/env python3
"""Quick fetch of Telegram messages - verbose output."""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon import TelegramClient
from backend.core.config import settings

async def main():
    channel_id = -1001661400724
    days = 7
    
    print(f"Channel: {channel_id}, Days: {days}")
    
    from telethon.sessions import StringSession
    
    client = TelegramClient(
        StringSession(settings.TG_SESSION_STRING),
        int(settings.TG_API_ID),
        settings.TG_API_HASH,
    )
    
    print("Connecting with session string...")
    await client.connect()
    
    if not await client.is_user_authorized():
        print("ERROR: Not authorized!")
        return
    
    print("Connected!")
    
    me = await client.get_me()
    print(f"Logged in as: {me.first_name}")
    
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    print(f"Fetching since: {cutoff}")
    
    count = 0
    print("\nMessages:")
    print("=" * 80)
    
    try:
        async for msg in client.iter_messages(channel_id, offset_date=cutoff, limit=100):
            if msg.text:
                count += 1
                print(f"\n#{count} - {msg.date}")
                print(f"{msg.text[:200]}")
                print("-" * 40)
    except Exception as e:
        print(f"Error: {e}")
    
    print(f"\n\nTotal: {count} messages")
    await client.disconnect()

if __name__ == "__main__":
    asyncio.run(main())
