#!/usr/bin/env python3
"""
Simple script to fetch channel messages using the backend's telegram service.
"""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.telegram_listener import TelegramService
from backend.core.config import settings


async def main():
    print("🔍 Fetching Telegram Channel Messages\n")
    
    channel_id = -1001661400724
    days = 7
    
    print(f"📱 Channel ID: {channel_id}")
    print(f"📅 Last {days} days\n")
    
    # Use the backend's telegram service
    telegram = TelegramService()
    
    try:
        print("🔌 Connecting...")
        await telegram.start()
        
        if telegram.connected:
            me = await telegram._client.get_me()
            print(f"✅ Connected as: {me.first_name} ({me.phone})\n")
        else:
            print("❌ Not connected\n")
            return
        
        # Calculate date range
        cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
        
        print(f"📥 Fetching messages since {cutoff_date.strftime('%Y-%m-%d %H:%M:%S UTC')}...\n")
        
        messages = []
        async for message in telegram._client.iter_messages(channel_id, offset_date=cutoff_date, reverse=False):
            if message.text:
                messages.append(message)
        
        print(f"✅ Found {len(messages)} messages\n")
        print("=" * 80)
        
        for i, msg in enumerate(messages, 1):
            print(f"\n📨 Message #{i}")
            print(f"   ID: {msg.id}")
            print(f"   Date: {msg.date}")
            print(f"   Text:\n{msg.text[:300]}")
            if len(msg.text) > 300:
                print(f"   ... ({len(msg.text)} chars total)")
            print("-" * 80)
        
        print(f"\n✅ Total: {len(messages)} messages")
        
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await telegram.stop()
        print("\n👋 Done")


if __name__ == "__main__":
    asyncio.run(main())
