#!/usr/bin/env python3
"""
Import historical messages from Telegram channel into database.
"""
import asyncio
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon import TelegramClient
from telethon.sessions import StringSession
from backend.core.config import settings
from backend.models.session import AsyncSessionLocal
from backend.models.db import Signal, Channel
from sqlalchemy import select


async def main():
    channel_id = -1001661400724
    days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
    
    print(f"📥 Importing Channel History to Database")
    print(f"   Channel: {channel_id}")
    print(f"   Days: {days}\n")
    
    # Get channel from DB
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(Channel).where(Channel.tg_channel_id == str(channel_id))
        )
        channel = result.scalar_one_or_none()
        
        if not channel:
            print(f"❌ Channel {channel_id} not found in database!")
            print(f"   Add it via the web UI first.")
            return
        
        print(f"✅ Channel found: {channel.name} (ID: {channel.id})\n")
    
    # Connect to Telegram
    client = TelegramClient(
        StringSession(settings.TG_SESSION_STRING),
        int(settings.TG_API_ID),
        settings.TG_API_HASH,
    )
    
    print("🔌 Connecting to Telegram...")
    await client.connect()
    
    if not await client.is_user_authorized():
        print("❌ Not authorized!")
        return
    
    me = await client.get_me()
    print(f"✅ Connected as: {me.first_name}\n")
    
    # Fetch messages
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    print(f"📡 Fetching messages since {cutoff.strftime('%Y-%m-%d %H:%M')}...\n")
    
    messages = []
    async for msg in client.iter_messages(channel_id, offset_date=cutoff, limit=1000):
        if msg.text:
            messages.append(msg)
    
    print(f"✅ Found {len(messages)} messages\n")
    
    if not messages:
        print("No messages to import!")
        await client.disconnect()
        return
    
    # Import to database
    print("💾 Importing to database...")
    imported = 0
    skipped = 0
    
    async with AsyncSessionLocal() as db:
        for msg in messages:
            # Check if already exists
            result = await db.execute(
                select(Signal).where(
                    Signal.channel_id == channel.id,
                    Signal.raw_text == msg.text
                )
            )
            existing = result.scalar_one_or_none()
            
            if existing:
                skipped += 1
                continue
            
            # Create new signal
            signal = Signal(
                channel_id=channel.id,
                channel_name=channel.name,
                raw_text=msg.text,
                received_at=msg.date.replace(tzinfo=timezone.utc),
                status="PENDING",  # Will be parsed later
            )
            db.add(signal)
            imported += 1
            
            if imported % 10 == 0:
                print(f"  Imported {imported}...")
        
        await db.commit()
    
    print(f"\n✅ Import complete!")
    print(f"   Imported: {imported}")
    print(f"   Skipped (duplicates): {skipped}")
    print(f"   Total: {len(messages)}\n")
    
    await client.disconnect()
    
    print("💡 Tip: Run the backend to parse these signals with Gemini AI")
    print("   Or check them in the Signals view in the web UI")


if __name__ == "__main__":
    asyncio.run(main())
