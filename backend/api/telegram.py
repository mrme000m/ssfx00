"""
Telegram session management endpoints — /telegram

Backed by the real TelegramService (Telethon).
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from telethon.errors import SessionPasswordNeededError

from backend.api.deps import require_auth
from backend.models.db import Channel
from backend.models.session import get_db
from backend.schemas.api import (
    TelegramSessionStartRequest,
    TelegramSessionStartResponse,
    TelegramSessionVerifyRequest,
    TelegramSession2FARequest,
    TelegramStatusResponse,
)
from backend.services.telegram_listener import telegram_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/telegram", tags=["telegram"], dependencies=[Depends(require_auth)])


@router.post("/session/start", response_model=TelegramSessionStartResponse)
async def start_session(body: TelegramSessionStartRequest):
    """
    Begin the Telegram OTP flow.
    Sends a verification code to the phone number.
    Returns a session_id (phone_code_hash) to use with /session/verify.
    """
    try:
        session_id = await telegram_service.start_login(
            phone=body.phone,
            api_id=body.api_id,
            api_hash=body.api_hash,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        logger.exception("Failed to start Telegram login")
        raise HTTPException(status_code=500, detail=f"Failed to send OTP: {exc}")

    return TelegramSessionStartResponse(session_id=session_id)


@router.post("/session/verify")
async def verify_session(body: TelegramSessionVerifyRequest):
    """Submit OTP code to complete Telegram login."""
    try:
        ok = await telegram_service.complete_login(
            code=body.code,
            phone_code_hash=body.session_id,
        )
    except SessionPasswordNeededError:
        # 2FA is enabled, need password
        return {
            "status": "2fa_required",
            "message": "Two-factor authentication enabled. Please enter your password.",
        }
    except Exception as exc:
        logger.exception("Telegram verification failed")
        raise HTTPException(status_code=400, detail=f"Verification failed: {exc}")

    if not ok:
        raise HTTPException(status_code=400, detail="Verification failed")

    session_string = telegram_service.get_session_string()
    return {
        "status": "ok",
        "message": "Telegram session connected",
        "session_string": session_string,  # so user can save to .env
    }


@router.post("/session/2fa")
async def submit_2fa_password(body: TelegramSession2FARequest):
    """Submit 2FA password to complete Telegram login."""
    try:
        ok = await telegram_service.complete_login_2fa(password=body.password)
    except Exception as exc:
        logger.exception("2FA verification failed")
        raise HTTPException(status_code=400, detail=f"2FA verification failed: {exc}")

    if not ok:
        raise HTTPException(status_code=400, detail="2FA verification failed")

    session_string = telegram_service.get_session_string()
    return {
        "status": "ok",
        "message": "Telegram session connected",
        "session_string": session_string,
    }


@router.get("/status", response_model=TelegramStatusResponse)
async def get_status():
    return TelegramStatusResponse(
        connected=telegram_service.connected,
        phone=telegram_service.phone,
    )


@router.post("/resolve-channel")
async def resolve_channel(body: dict):
    """Resolve a Telegram channel by username, ID, or invite link."""
    identifier = body.get("identifier", "")
    if not identifier:
        raise HTTPException(status_code=400, detail="Channel identifier required")
    
    try:
        result = await telegram_service.resolve_channel(identifier)
        if not result:
            raise HTTPException(status_code=404, detail="Channel not found or Telegram not connected")
        return result
    except Exception as exc:
        logger.exception("Failed to resolve channel")
        raise HTTPException(status_code=400, detail=f"Failed to resolve channel: {exc}")


@router.get("/channels/search")
async def search_channels(
    q: str = Query("", description="Search query"),
    include_global: bool = Query(False, description="Search global Telegram public channels"),
    limit: int = Query(30, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    """Search channels and include already subscribed channels from the database."""
    query = (q or "").strip()
    terms = [part.lower() for part in query.replace("*", " ").split() if part.strip()]

    def _matches_local(name: str, tg_channel_id: str) -> bool:
        if not terms:
            return True
        haystack = f"{name} {tg_channel_id}".lower()
        return all(term in haystack for term in terms)

    channel_rows = await db.execute(select(Channel).order_by(Channel.created_at.desc()))
    subscribed_channels = channel_rows.scalars().all()

    subscribed_by_tg_id: dict[int, Channel] = {}
    local_results: list[dict] = []

    for channel in subscribed_channels:
        try:
            channel_id_int = int(str(channel.tg_channel_id).strip())
        except Exception:
            continue

        subscribed_by_tg_id[channel_id_int] = channel
        channel_name = (channel.name or "").strip() or f"Channel {channel.tg_channel_id}"
        if _matches_local(channel_name, str(channel.tg_channel_id)):
            local_results.append(
                {
                    "id": channel_id_int,
                    "title": channel_name,
                    "username": None,
                    "source": "subscribed",
                    "is_subscribed": True,
                    "is_enabled": bool(channel.is_enabled),
                    "db_channel_id": channel.id,
                    "tg_channel_id": channel.tg_channel_id,
                }
            )

    remote_results: list[dict] = []
    if telegram_service.connected and query:
        remote_results = await telegram_service.search_channels(
            query,
            include_global=include_global,
            limit=limit,
        )

    merged: dict[int, dict] = {item["id"]: item for item in local_results}

    for item in remote_results:
        channel_id = int(item.get("id", 0) or 0)
        if channel_id <= 0:
            continue

        subscribed = subscribed_by_tg_id.get(channel_id)
        existing = merged.get(channel_id)
        base = {
            "id": channel_id,
            "title": item.get("title") or (subscribed.name if subscribed else str(channel_id)),
            "username": item.get("username"),
            "source": "subscribed" if subscribed else item.get("source", "dialogs"),
            "is_subscribed": subscribed is not None,
            "is_enabled": bool(subscribed.is_enabled) if subscribed else None,
            "db_channel_id": subscribed.id if subscribed else None,
            "tg_channel_id": subscribed.tg_channel_id if subscribed else str(channel_id),
        }

        if existing:
            existing.update({k: v for k, v in base.items() if v is not None})
            if existing.get("source") != "subscribed" and base.get("source") == "subscribed":
                existing["source"] = "subscribed"
        else:
            merged[channel_id] = base

    results = sorted(
        merged.values(),
        key=lambda item: (
            0 if item.get("is_subscribed") else 1,
            0 if item.get("source") == "subscribed" else 1,
            (item.get("title") or "").lower(),
        ),
    )[:limit]

    return {
        "query": query,
        "include_global": include_global,
        "telegram_connected": telegram_service.connected,
        "results": results,
        "count": len(results),
    }


@router.post("/session/disconnect")
async def disconnect_session():
    """Disconnect the Telegram client."""
    await telegram_service.stop()
    return {"status": "ok", "message": "Telegram session disconnected"}
