"""
Telegram Listener Service — Telethon userbot.

Manages a single Telethon client that:
  1. Authenticates via API_ID / API_HASH / phone‑OTP (or session string).
  2. Subscribes to channels stored in the DB.
  3. Fires a callback on every new / edited message from subscribed channels.

Usage from the app lifespan:
    from backend.services.telegram_listener import telegram_service
    await telegram_service.start()   # in startup
    await telegram_service.stop()    # in shutdown
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine

from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.contacts import SearchRequest
from telethon.sessions import StringSession
from telethon.tl.types import Channel as TgChannel, Chat as TgChat

from backend.core.config import settings

logger = logging.getLogger(__name__)

# Type alias for the message callback
MessageCallback = Callable[[dict[str, Any]], Coroutine[Any, Any, None]]


class TelegramService:
    """Singleton managing the Telethon userbot lifecycle."""

    def __init__(self) -> None:
        self._client: TelegramClient | None = None
        self._running = False
        self._phone: str | None = None
        self._subscribed_channel_ids: set[int] = set()

        # OTP flow state (for the web UI session start / verify flow)
        self._pending_login: dict[str, Any] | None = None
        self._phone_code_future: asyncio.Future | None = None

        # Callback invoked for every incoming message from subscribed channels
        self._on_message: MessageCallback | None = None

    # ── Properties ───────────────────────────────────

    @property
    def connected(self) -> bool:
        return self._client is not None and self._client.is_connected()

    @property
    def phone(self) -> str | None:
        return self._phone

    # ── Lifecycle ────────────────────────────────────

    async def start(self, on_message: MessageCallback | None = None) -> None:
        """
        Start the Telegram client.

        If TG_SESSION_STRING is set in env we use it directly (headless).
        Otherwise the client is created but not signed in — the web UI
        must call start_login() / complete_login() to authenticate.
        """
        self._on_message = on_message

        api_id = int(settings.TG_API_ID) if settings.TG_API_ID else 0
        api_hash = settings.TG_API_HASH

        if not api_id or not api_hash:
            logger.warning("TG_API_ID / TG_API_HASH not configured — Telegram listener disabled.")
            return

        session = StringSession(settings.TG_SESSION_STRING) if settings.TG_SESSION_STRING else StringSession()

        self._client = TelegramClient(session, api_id, api_hash)
        await self._client.connect()

        if await self._client.is_user_authorized():
            me = await self._client.get_me()
            self._phone = me.phone if me else None
            self._running = True
            self._register_handlers()
            logger.info("Telegram client connected as %s (%s)", me.first_name if me else "?", self._phone)
        else:
            logger.info("Telegram client connected but NOT authorised — waiting for OTP flow.")

            # Optional: kick off OTP flow automatically (useful for headless setups)
            if settings.TG_AUTO_LOGIN and settings.TG_PHONE:
                try:
                    await self.start_login(phone=settings.TG_PHONE)
                    logger.info("Telegram auto-login: OTP requested for %s", settings.TG_PHONE)
                except Exception:
                    logger.exception("Telegram auto-login failed")

    async def stop(self) -> None:
        """Disconnect the Telethon client gracefully."""
        self._running = False
        if self._client:
            try:
                await self._client.disconnect()
            except Exception:
                pass
            self._client = None
        logger.info("Telegram client stopped.")

    # ── OTP login flow (called from API endpoints) ───

    async def start_login(self, phone: str, api_id: str | None = None, api_hash: str | None = None) -> str:
        """
        Begin phone‑OTP authentication.

        If api_id / api_hash are provided they override the env vars
        (useful when the user enters creds in the web UI).
        Returns a session_id token for the verify step.
        """
        _api_id = int(api_id) if api_id else (int(settings.TG_API_ID) if settings.TG_API_ID else 0)
        _api_hash = api_hash or settings.TG_API_HASH

        if not _api_id or not _api_hash:
            raise ValueError("Telegram API ID and Hash are required")

        # (Re)create client if needed
        if self._client is None or not self._client.is_connected():
            session = StringSession(settings.TG_SESSION_STRING) if settings.TG_SESSION_STRING else StringSession()
            self._client = TelegramClient(session, _api_id, _api_hash)
            await self._client.connect()

        # Request OTP
        result = await self._client.send_code_request(phone)
        self._phone = phone
        self._pending_login = {
            "phone": phone,
            "phone_code_hash": result.phone_code_hash,
        }
        logger.info("OTP sent to %s", phone)
        return result.phone_code_hash  # used as session_id

    async def complete_login(self, code: str, phone_code_hash: str | None = None) -> bool:
        """
        Complete phone‑OTP authentication.
        Returns True on success.
        Raises SessionPasswordNeededError if 2FA is enabled.
        """
        if self._client is None:
            raise RuntimeError("Telegram client not initialised — call start_login first")

        pending = self._pending_login or {}
        _hash = phone_code_hash or pending.get("phone_code_hash", "")
        _phone = pending.get("phone", self._phone or "")

        try:
            await self._client.sign_in(phone=_phone, code=code, phone_code_hash=_hash)
        except SessionPasswordNeededError:
            # 2FA is enabled, need password
            logger.info("2FA enabled for %s, password required", _phone)
            raise  # Re-raise so API can handle it
        except Exception as exc:
            logger.error("Telegram sign-in failed: %s", exc)
            raise

        me = await self._client.get_me()
        self._phone = me.phone if me else _phone
        self._running = True
        self._pending_login = None
        self._register_handlers()

        # Export session string so the user can persist it in .env
        session_string = self._client.session.save()  # type: ignore[union-attr]
        logger.info(
            "Telegram authenticated as %s. Session string (save to TG_SESSION_STRING): %s…",
            me.first_name if me else "?",
            session_string[:20],
        )
        return True

    async def complete_login_2fa(self, password: str) -> bool:
        """
        Complete 2FA authentication with password.
        Call this after complete_login() raises SessionPasswordNeededError.
        Returns True on success.
        """
        if self._client is None:
            raise RuntimeError("Telegram client not initialised")

        try:
            await self._client.sign_in(password=password)
        except Exception as exc:
            logger.error("2FA sign-in failed: %s", exc)
            raise

        me = await self._client.get_me()
        self._phone = me.phone if me else self._phone
        self._running = True
        self._pending_login = None
        self._register_handlers()

        # Export session string
        session_string = self._client.session.save()  # type: ignore[union-attr]
        logger.info(
            "Telegram authenticated (2FA) as %s. Session string: %s…",
            me.first_name if me else "?",
            session_string[:20],
        )
        return True

    def get_session_string(self) -> str | None:
        """Return the current StringSession value (for persistence)."""
        if self._client and hasattr(self._client.session, "save"):
            return self._client.session.save()  # type: ignore[union-attr]
        return None

    # ── Channel subscription ─────────────────────────

    async def subscribe_channels(self, channel_ids: list[int | str]) -> None:
        """
        Update the set of monitored channel IDs.
        The event handler filters messages against this set.
        """
        self._subscribed_channel_ids = {int(cid) for cid in channel_ids}
        logger.info("Subscribed to %d channels: %s", len(self._subscribed_channel_ids), self._subscribed_channel_ids)

    async def resolve_channel(self, identifier: str) -> dict[str, Any] | None:
        """
        Resolve a channel username, invite link, or numeric ID to its metadata.
        Useful for the "add channel" UI.
        """
        if not self._client:
            return None
        try:
            entity = await self._client.get_entity(identifier)
            return {
                "id": entity.id,
                "title": getattr(entity, "title", getattr(entity, "first_name", str(entity.id))),
                "username": getattr(entity, "username", None),
            }
        except Exception as exc:
            logger.warning("Failed to resolve channel %r: %s", identifier, exc)
            return None

    def get_subscribed_channel_ids(self) -> set[int]:
        """Return currently subscribed Telegram channel IDs."""
        return set(self._subscribed_channel_ids)

    async def search_channels(
        self,
        query: str,
        *,
        include_global: bool = False,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Search channels the account can access.

        - Always searches joined dialogs (channels/chats).
        - Optionally searches global Telegram space for public matches.
        - Supports term matching, including user-entered wildcard text like *gold*signals*.
        """
        if not self._client:
            return []

        cleaned_query = (query or "").strip()
        terms = [part.lower() for part in cleaned_query.replace("*", " ").split() if part.strip()]

        def _matches(title: str | None, username: str | None, channel_id: int) -> bool:
            if not terms:
                return True
            haystack = f"{title or ''} {username or ''} {channel_id}".lower()
            return all(term in haystack for term in terms)

        results_by_id: dict[int, dict[str, Any]] = {}

        def _upsert(entity: Any, source: str) -> None:
            if not isinstance(entity, (TgChannel, TgChat)):
                return

            channel_id = int(getattr(entity, "id", 0) or 0)
            if channel_id <= 0:
                return

            title = getattr(entity, "title", None) or getattr(entity, "first_name", None) or str(channel_id)
            username = getattr(entity, "username", None)

            if not _matches(title, username, channel_id):
                return

            existing = results_by_id.get(channel_id)
            if existing:
                if existing.get("source") != "subscribed" and source == "subscribed":
                    existing["source"] = "subscribed"
                return

            results_by_id[channel_id] = {
                "id": channel_id,
                "title": title,
                "username": username,
                "source": source,
            }

        dialog_search = cleaned_query if cleaned_query else None
        async for dialog in self._client.iter_dialogs(limit=max(limit * 2, 50), search=dialog_search):
            _upsert(dialog.entity, "dialogs")
            if len(results_by_id) >= max(limit * 2, 50):
                break

        if include_global and cleaned_query:
            try:
                global_result = await self._client(SearchRequest(q=cleaned_query, limit=max(limit * 2, 50)))
                for chat in getattr(global_result, "chats", []) or []:
                    _upsert(chat, "global")
            except Exception as exc:
                logger.debug("Global channel search failed for query %r: %s", cleaned_query, exc)

        sorted_results = sorted(
            results_by_id.values(),
            key=lambda item: (
                0 if item.get("source") == "subscribed" else 1,
                (item.get("title") or "").lower(),
            ),
        )
        return sorted_results[:limit]

    # ── Internal ─────────────────────────────────────

    def _register_handlers(self) -> None:
        """Register Telethon event handlers for new messages and edits."""
        if not self._client:
            return

        @self._client.on(events.NewMessage())
        async def _on_new_message(event: events.NewMessage.Event) -> None:
            await self._handle_message(event, is_edit=False)

        @self._client.on(events.MessageEdited())
        async def _on_edited_message(event: events.MessageEdited.Event) -> None:
            await self._handle_message(event, is_edit=True)

        logger.info("Telegram event handlers registered.")

    async def _handle_message(self, event: Any, *, is_edit: bool) -> None:
        """Process an incoming or edited message."""
        if not self._on_message:
            return

        try:
            chat = await event.get_chat()
            chat_id = event.chat_id

            # Only process messages from subscribed channels
            # If no channels are subscribed yet, accept all (useful for initial setup)
            if self._subscribed_channel_ids and abs(chat_id) not in self._subscribed_channel_ids:
                return

            text = event.raw_text or ""
            if not text.strip():
                return

            channel_name = ""
            if isinstance(chat, (TgChannel, TgChat)):
                channel_name = getattr(chat, "title", "")
            elif hasattr(chat, "first_name"):
                channel_name = chat.first_name or ""

            payload: dict[str, Any] = {
                "channel_id": abs(chat_id),
                "channel_name": channel_name,
                "message_id": event.id,
                "reply_to_message_id": getattr(event.message, "reply_to_msg_id", None),
                "text": text,
                "is_edit": is_edit,
                "edited_at": (
                    event.message.edit_date.isoformat()
                    if is_edit and getattr(event.message, "edit_date", None)
                    else None
                ),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }

            logger.info(
                "TG message from %s (%s): %s%s",
                channel_name,
                chat_id,
                text[:80],
                " [EDIT]" if is_edit else "",
            )

            await self._on_message(payload)

        except Exception:
            logger.exception("Error handling Telegram message")


# ── Singleton ────────────────────────────────────────

telegram_service = TelegramService()
