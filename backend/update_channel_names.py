#!/usr/bin/env python3
"""
Update channel names from Telegram for better display in UI.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from backend.models.session import AsyncSessionLocal
from backend.models.db import Channel
from backend.services.telegram_listener import telegram_service
from sqlalchemy import select


async def update_channel_names():
    """Fetch real channel names from Telegram and update database."""
    
    print("🔄 Updating Channel Names from Telegram\n")
    
    # Ensure Telegram is connected
    if not telegram_service.connected:
        print("Connecting to Telegram...")
        await telegram_service.start()
    
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Channel))
        channels = result.scalars().all()
        
        print(f"Found {len(channels)} channels in database\n")
        
        for channel in channels:
            try:
                print(f"📡 Channel ID: {channel.tg_channel_id}")
                
                # Get channel entity from Telegram
                entity = await telegram_service._client.get_entity(int(channel.tg_channel_id))
                
                # Extract name/title
                if hasattr(entity, 'title'):
                    name = entity.title
                elif hasattr(entity, 'username'):
                    name = f"@{entity.username}"
                else:
                    name = f"Channel {channel.tg_channel_id}"
                
                # Update database
                old_name = channel.name
                channel.name = name
                await session.commit()
                
                print(f"  Old: {old_name}")
                print(f"  New: {name}")
                print(f"  ✅ Updated\n")
                
            except Exception as e:
                print(f"  ❌ Error: {e}\n")
                continue
    
    print("✅ Done!")


if __name__ == "__main__":
    asyncio.run(update_channel_names())
