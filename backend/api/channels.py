"""
Channels CRUD router — /channels
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Channel, Signal
from backend.models.session import get_db
from backend.schemas.api import ChannelCreate, ChannelOut, ChannelUpdate
from backend.services.telegram_listener import telegram_service

router = APIRouter(prefix="/channels", tags=["channels"], dependencies=[Depends(require_auth)])


async def _sync_telegram_subscriptions(db: AsyncSession) -> None:
    """Sync enabled DB channels to the Telegram listener subscription set."""
    channel_rows = await db.execute(
        select(Channel.tg_channel_id).where(Channel.is_enabled == True)  # noqa: E712
    )
    channel_ids = [row[0] for row in channel_rows.all()]
    await telegram_service.subscribe_channels(channel_ids)


@router.get("", response_model=list[ChannelOut])
async def list_channels(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Channel).order_by(Channel.created_at.desc()))
    return result.scalars().all()


@router.post("", response_model=ChannelOut, status_code=status.HTTP_201_CREATED)
async def create_channel(body: ChannelCreate, db: AsyncSession = Depends(get_db)):
    # Check duplicate
    existing = await db.execute(
        select(Channel).where(Channel.tg_channel_id == body.tg_channel_id)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Channel already exists")

    channel = Channel(**body.model_dump())
    db.add(channel)
    await db.flush()
    await _sync_telegram_subscriptions(db)
    await db.refresh(channel)
    return channel


@router.patch("/{channel_id}", response_model=ChannelOut)
async def update_channel(channel_id: int, body: ChannelUpdate, db: AsyncSession = Depends(get_db)):
    channel = await db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(channel, field, value)
    await db.flush()
    await _sync_telegram_subscriptions(db)
    await db.refresh(channel)
    return channel


@router.delete("/{channel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_channel(channel_id: int, db: AsyncSession = Depends(get_db)):
    channel = await db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")
    await db.delete(channel)
    await db.flush()
    await _sync_telegram_subscriptions(db)


@router.get("/{channel_id}/export")
async def export_channel_messages(
    channel_id: int,
    days: int = Query(7, ge=1, le=365, description="Number of days to export (1-365)"),
    format: Literal["json", "text"] = Query("json", description="Export format: 'json' for raw data, 'text' for formatted"),
    db: AsyncSession = Depends(get_db),
):
    """
    Export channel messages for analysis.
    
    - **days**: Number of days to look back (1-365)
    - **format**: 
      - `json` - Raw structured data with all fields
      - `text` - Human-readable formatted text
    
    Returns a downloadable file with the exported data.
    """
    # Get channel
    channel = await db.get(Channel, channel_id)
    if not channel:
        raise HTTPException(status_code=404, detail="Channel not found")
    
    # Calculate date range (add 1 day buffer to ensure we get all messages from the period)
    # This accounts for timezone differences and ensures inclusive date matching
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days + 1)
    
    # Query signals from this channel within date range
    result = await db.execute(
        select(Signal)
        .where(Signal.channel_id == channel_id)
        .where(Signal.received_at >= cutoff_date)
        .order_by(Signal.received_at.desc())
    )
    signals = result.scalars().all()
    
    if not signals:
        raise HTTPException(
            status_code=404, 
            detail=f"No messages found for this channel in the last {days} days"
        )
    
    # Generate filename
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    channel_name = channel.name.replace(" ", "_") if channel.name else f"channel_{channel_id}"
    
    if format == "json":
        # Export as JSON (raw data)
        export_data = {
            "channel": {
                "id": channel.id,
                "tg_channel_id": channel.tg_channel_id,
                "name": channel.name,
                "is_enabled": channel.is_enabled,
            },
            "export_info": {
                "days": days,
                "cutoff_date": cutoff_date.isoformat(),
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "total_messages": len(signals),
            },
            "messages": [
                {
                    "id": signal.id,
                    "received_at": signal.received_at.isoformat(),
                    "raw_text": signal.raw_text,
                    "telegram_message_id": signal.telegram_message_id,
                    "telegram_reply_to_message_id": signal.telegram_reply_to_message_id,
                    "is_edit": signal.is_edit,
                    "edited_at": signal.edited_at.isoformat() if signal.edited_at else None,
                    "message_intent": signal.message_intent,
                    "update_type": signal.update_type,
                    "parent_signal_id": signal.parent_signal_id,
                    "correlation_note": signal.correlation_note,
                    "parsed_json": signal.parsed_json,
                    "status": signal.status.value if signal.status else None,
                    "confidence": signal.confidence,
                    "error_message": signal.error_message,
                }
                for signal in signals
            ]
        }
        
        content = json.dumps(export_data, indent=2, ensure_ascii=False)
        filename = f"{channel_name}_export_{days}days_{timestamp}.json"
        media_type = "application/json"
        
    else:  # format == "text"
        # Export as formatted text
        lines = []
        lines.append("=" * 80)
        lines.append(f"Channel Export: {channel.name}")
        lines.append(f"Channel ID: {channel.tg_channel_id}")
        lines.append(f"Export Period: Last {days} days")
        lines.append(f"Exported At: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}")
        lines.append(f"Total Messages: {len(signals)}")
        lines.append("=" * 80)
        lines.append("")
        
        for i, signal in enumerate(signals, 1):
            lines.append("-" * 80)
            lines.append(f"Message #{i}")
            lines.append(f"Received: {signal.received_at.strftime('%Y-%m-%d %H:%M:%S UTC')}")
            lines.append(f"Status: {signal.status.value if signal.status else 'N/A'}")
            
            if signal.confidence:
                lines.append(f"Confidence: {signal.confidence:.2f}")
            
            lines.append("")
            lines.append("Raw Text:")
            lines.append(signal.raw_text or "(empty)")
            lines.append("")
            
            if signal.parsed_json:
                lines.append("Parsed Data:")
                try:
                    parsed = json.loads(signal.parsed_json) if isinstance(signal.parsed_json, str) else signal.parsed_json
                    for key, value in parsed.items():
                        lines.append(f"  {key}: {value}")
                except:
                    lines.append(f"  {signal.parsed_json}")
                lines.append("")
            
            if signal.error_message:
                lines.append(f"Error: {signal.error_message}")
                lines.append("")
        
        lines.append("=" * 80)
        lines.append(f"End of Export - {len(signals)} messages")
        lines.append("=" * 80)
        
        content = "\n".join(lines)
        filename = f"{channel_name}_export_{days}days_{timestamp}.txt"
        media_type = "text/plain; charset=utf-8"
    
    # Return file download
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": media_type,
        }
    )
