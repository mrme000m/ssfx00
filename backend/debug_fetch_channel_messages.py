#!/usr/bin/env python3
"""
Debug script to fetch raw messages from a Telegram channel.
Useful for testing and analyzing signal data.

Usage:
    python debug_fetch_channel_messages.py --channel -1001661400724 --days 7
    python debug_fetch_channel_messages.py --channel -1001661400724 --days 7 --save messages.json
    python debug_fetch_channel_messages.py --list-channels
"""

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from telethon import TelegramClient
from telethon.tl.types import Channel as TgChannel

from backend.core.config import settings


class Colors:
    """ANSI color codes for terminal output."""
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    END = '\033[0m'


async def get_client() -> TelegramClient:
    """Create and connect Telegram client."""
    if not settings.TG_API_ID or not settings.TG_API_HASH:
        print(f"{Colors.RED}Error: TG_API_ID and TG_API_HASH must be set in .env{Colors.END}")
        sys.exit(1)
    
    # Use session string if available, otherwise use file-based session
    if settings.TG_SESSION_STRING:
        from telethon.sessions import StringSession
        session = StringSession(settings.TG_SESSION_STRING)
    else:
        session = 'telegram_copier_session'  # Use the same session as the main app
    
    client = TelegramClient(
        session,
        int(settings.TG_API_ID),
        settings.TG_API_HASH,
    )
    
    await client.connect()
    
    if not await client.is_user_authorized():
        print(f"{Colors.YELLOW}Warning: Not authorized.{Colors.END}")
        if settings.TG_SESSION_STRING:
            print(f"{Colors.RED}Session string appears to be invalid or expired.{Colors.END}")
        else:
            print(f"{Colors.YELLOW}No session found. Please run the session generator first.{Colors.END}")
        print(f"Run: {Colors.CYAN}python backend/generate_telegram_session.py{Colors.END}")
        sys.exit(1)
    
    return client


async def list_channels(client: TelegramClient):
    """List all channels the user is part of."""
    print(f"\n{Colors.HEADER}{'=' * 80}{Colors.END}")
    print(f"{Colors.BOLD}📋 Your Telegram Channels{Colors.END}")
    print(f"{Colors.HEADER}{'=' * 80}{Colors.END}\n")
    
    async for dialog in client.iter_dialogs():
        if isinstance(dialog.entity, TgChannel):
            channel_id = dialog.entity.id
            # Convert to negative format for channel IDs
            formatted_id = f"-100{channel_id}"
            
            print(f"{Colors.CYAN}Channel: {Colors.BOLD}{dialog.name}{Colors.END}")
            print(f"  ID: {Colors.GREEN}{formatted_id}{Colors.END}")
            print(f"  Username: {dialog.entity.username or 'N/A'}")
            print(f"  Members: {getattr(dialog.entity, 'participants_count', 'N/A')}")
            print()


async def fetch_messages(client: TelegramClient, channel_id: int, days: int, save_to: str | None):
    """Fetch and display messages from a channel."""
    print(f"\n{Colors.HEADER}{'=' * 80}{Colors.END}")
    print(f"{Colors.BOLD}📥 Fetching Messages from Channel{Colors.END}")
    print(f"{Colors.HEADER}{'=' * 80}{Colors.END}\n")
    
    # Calculate date range
    end_date = datetime.now(timezone.utc)
    start_date = end_date - timedelta(days=days)
    
    print(f"{Colors.CYAN}Channel ID:{Colors.END} {channel_id}")
    print(f"{Colors.CYAN}Date Range:{Colors.END} {start_date.strftime('%Y-%m-%d %H:%M:%S UTC')} to {end_date.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"{Colors.CYAN}Last {days} days{Colors.END}\n")
    
    try:
        # Get the channel entity
        entity = await client.get_entity(channel_id)
        print(f"{Colors.GREEN}✓ Connected to channel: {entity.title}{Colors.END}\n")
        
        # Fetch messages
        messages = []
        message_count = 0
        
        print(f"{Colors.BLUE}Fetching messages...{Colors.END}\n")
        
        async for message in client.iter_messages(entity, offset_date=start_date, reverse=False):
            if message.date < start_date:
                continue
            if message.date > end_date:
                break
                
            message_count += 1
            
            # Build message data
            msg_data = {
                'id': message.id,
                'date': message.date.isoformat(),
                'text': message.text or '',
                'sender_id': message.sender_id,
                'views': message.views,
                'forwards': message.forwards,
                'replies': message.replies.replies if message.replies else 0,
                'edit_date': message.edit_date.isoformat() if message.edit_date else None,
                'has_media': bool(message.media),
                'media_type': type(message.media).__name__ if message.media else None,
            }
            
            messages.append(msg_data)
            
            # Display message
            print(f"{Colors.YELLOW}{'─' * 80}{Colors.END}")
            print(f"{Colors.BOLD}Message #{message_count} (ID: {message.id}){Colors.END}")
            print(f"{Colors.CYAN}Date:{Colors.END} {message.date.strftime('%Y-%m-%d %H:%M:%S UTC')}")
            if message.views:
                print(f"{Colors.CYAN}Views:{Colors.END} {message.views:,}")
            if message.text:
                print(f"\n{Colors.GREEN}Text:{Colors.END}")
                print(message.text[:500] + ('...' if len(message.text) > 500 else ''))
            if message.media:
                print(f"\n{Colors.CYAN}Media:{Colors.END} {type(message.media).__name__}")
            print()
        
        # Summary
        print(f"\n{Colors.HEADER}{'=' * 80}{Colors.END}")
        print(f"{Colors.BOLD}📊 Summary{Colors.END}")
        print(f"{Colors.HEADER}{'=' * 80}{Colors.END}\n")
        print(f"{Colors.GREEN}✓ Total messages fetched: {message_count}{Colors.END}")
        
        # Save to file if requested
        if save_to and messages:
            output_data = {
                'channel_id': channel_id,
                'channel_name': entity.title,
                'date_range': {
                    'start': start_date.isoformat(),
                    'end': end_date.isoformat(),
                    'days': days,
                },
                'total_messages': message_count,
                'exported_at': datetime.now(timezone.utc).isoformat(),
                'messages': messages,
            }
            
            with open(save_to, 'w', encoding='utf-8') as f:
                json.dump(output_data, f, indent=2, ensure_ascii=False)
            
            print(f"{Colors.GREEN}✓ Saved to: {save_to}{Colors.END}")
        
        if message_count == 0:
            print(f"{Colors.YELLOW}⚠ No messages found in the last {days} days{Colors.END}")
            print(f"{Colors.YELLOW}  Try increasing the --days parameter{Colors.END}")
        
    except Exception as e:
        print(f"{Colors.RED}✗ Error: {e}{Colors.END}")
        import traceback
        traceback.print_exc()


async def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(
        description='Fetch raw messages from Telegram channels for debugging',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # List all your channels
  python debug_fetch_channel_messages.py --list-channels
  
  # Fetch last 7 days from a channel
  python debug_fetch_channel_messages.py --channel -1001661400724 --days 7
  
  # Fetch and save to file
  python debug_fetch_channel_messages.py --channel -1001661400724 --days 30 --save messages.json
        """
    )
    
    parser.add_argument(
        '--channel',
        type=int,
        help='Channel ID to fetch messages from (e.g., -1001661400724)'
    )
    parser.add_argument(
        '--days',
        type=int,
        default=7,
        help='Number of days to look back (default: 7)'
    )
    parser.add_argument(
        '--save',
        type=str,
        help='Save messages to JSON file (e.g., messages.json)'
    )
    parser.add_argument(
        '--list-channels',
        action='store_true',
        help='List all channels you are part of'
    )
    
    args = parser.parse_args()
    
    # Validate arguments
    if not args.list_channels and not args.channel:
        parser.error('Either --channel or --list-channels is required')
    
    if args.days < 1 or args.days > 365:
        parser.error('Days must be between 1 and 365')
    
    # Create client
    client = await get_client()
    
    try:
        if args.list_channels:
            await list_channels(client)
        else:
            await fetch_messages(client, args.channel, args.days, args.save)
    finally:
        await client.disconnect()


if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print(f"\n{Colors.YELLOW}Interrupted by user{Colors.END}")
        sys.exit(0)
