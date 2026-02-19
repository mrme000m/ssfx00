"""
Notification Service for TG Copier Pro.

Sends notifications via:
- Telegram Bot (for admin alerts)
- Discord Webhook (optional)

Used for trade events, system alerts, and daily summaries.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

import httpx

from backend.core.config import settings

logger = logging.getLogger(__name__)


class NotificationType(str, Enum):
    """Types of notifications that can be sent."""
    SIGNAL_RECEIVED = "signal_received"
    SIGNAL_PARSED = "signal_parsed"
    TRADE_OPENED = "trade_opened"
    TRADE_CLOSED = "trade_closed"
    TRADE_MODIFIED = "trade_modified"
    EXECUTION_ERROR = "execution_error"
    SYSTEM_ALERT = "system_alert"
    DAILY_SUMMARY = "daily_summary"


class NotificationPriority(str, Enum):
    """Priority levels for notifications."""
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class NotificationMessage:
    """Structured notification message."""
    type: NotificationType
    title: str
    message: str
    priority: NotificationPriority = NotificationPriority.NORMAL
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = field(default_factory=dict)
    
    # Optional trading context
    symbol: Optional[str] = None
    direction: Optional[str] = None
    account_id: Optional[int] = None
    account_label: Optional[str] = None
    trade_id: Optional[int] = None
    signal_id: Optional[int] = None
    pnl: Optional[float] = None
    
    def to_telegram_text(self) -> str:
        """Format message for Telegram."""
        # Emoji based on type
        emoji_map = {
            NotificationType.SIGNAL_RECEIVED: "📥",
            NotificationType.SIGNAL_PARSED: "✅",
            NotificationType.TRADE_OPENED: "🟢",
            NotificationType.TRADE_CLOSED: "🔴",
            NotificationType.TRADE_MODIFIED: "✏️",
            NotificationType.EXECUTION_ERROR: "❌",
            NotificationType.SYSTEM_ALERT: "⚠️",
            NotificationType.DAILY_SUMMARY: "📊",
        }
        emoji = emoji_map.get(self.type, "📢")
        
        # Priority indicator
        priority_emoji = {
            NotificationPriority.LOW: "",
            NotificationPriority.NORMAL: "",
            NotificationPriority.HIGH: "⚡ ",
            NotificationPriority.CRITICAL: "🚨 ",
        }
        priority_prefix = priority_emoji.get(self.priority, "")
        
        lines = [
            f"{emoji} *{priority_prefix}{self.title}*",
            "",
            self.message,
        ]
        
        # Add trading context if available
        if self.symbol:
            direction_emoji = "📈" if self.direction == "BUY" else "📉" if self.direction == "SELL" else ""
            lines.append(f"Symbol: `{self.symbol}` {direction_emoji}")
        if self.account_label:
            lines.append(f"Account: {self.account_label}")
        if self.pnl is not None:
            pnl_emoji = "💰" if self.pnl >= 0 else "💸"
            lines.append(f"PnL: {pnl_emoji} ${self.pnl:.2f}")
        
        # Timestamp
        lines.append(f"\n_⏰ {self.timestamp.strftime('%Y-%m-%d %H:%M:%S UTC')}_")
        
        return "\n".join(lines)
    
    def to_discord_embed(self) -> dict[str, Any]:
        """Format message as Discord embed."""
        # Color based on type
        color_map = {
            NotificationType.SIGNAL_RECEIVED: 0x3498db,  # Blue
            NotificationType.SIGNAL_PARSED: 0x2ecc71,    # Green
            NotificationType.TRADE_OPENED: 0x27ae60,     # Green
            NotificationType.TRADE_CLOSED: 0xe74c3c,    # Red
            NotificationType.TRADE_MODIFIED: 0xf39c12,  # Orange
            NotificationType.EXECUTION_ERROR: 0xff0000, # Bright Red
            NotificationType.SYSTEM_ALERT: 0xffcc00,    # Yellow
            NotificationType.DAILY_SUMMARY: 0x9b59b6,   # Purple
        }
        
        fields = []
        if self.symbol:
            fields.append({"name": "Symbol", "value": self.symbol, "inline": True})
        if self.direction:
            fields.append({"name": "Direction", "value": self.direction, "inline": True})
        if self.account_label:
            fields.append({"name": "Account", "value": self.account_label, "inline": True})
        if self.pnl is not None:
            fields.append({
                "name": "PnL", 
                "value": f"${self.pnl:.2f}", 
                "inline": True
            })
        
        return {
            "title": self.title,
            "description": self.message,
            "color": color_map.get(self.type, 0x95a5a6),
            "fields": fields,
            "timestamp": self.timestamp.isoformat(),
            "footer": {
                "text": f"TG Copier Pro • {self.type.value}"
            }
        }


class NotificationService:
    """
    Centralized notification service.
    
    Handles sending notifications via configured channels:
    - Telegram Bot (ADMIN_TG_BOT_TOKEN + ADMIN_TG_USER_ID)
    - Discord Webhook (DISCORD_WEBHOOK_URL)
    """
    
    def __init__(self):
        self._enabled: bool = False
        self._telegram_configured: bool = False
        self._discord_configured: bool = False
        self._http_client: Optional[httpx.AsyncClient] = None
        
        # Notification preferences (loaded from SystemConfig)
        self._preferences: dict[str, bool] = {
            "notify_signal_received": True,
            "notify_signal_parsed": False,
            "notify_trade_opened": True,
            "notify_trade_closed": True,
            "notify_trade_modified": False,
            "notify_execution_error": True,
            "notify_system_alert": True,
            "notify_daily_summary": False,
        }
    
    async def initialize(self) -> None:
        """Initialize the notification service."""
        # Check Telegram bot configuration
        if settings.ADMIN_TG_BOT_TOKEN and settings.ADMIN_TG_USER_ID:
            self._telegram_configured = True
            logger.info("Telegram bot notifications configured")
        else:
            logger.info("Telegram bot notifications not configured")
        
        # Check Discord webhook configuration
        if settings.DISCORD_WEBHOOK_URL:
            self._discord_configured = True
            logger.info("Discord webhook notifications configured")
        
        # Create HTTP client
        self._http_client = httpx.AsyncClient(timeout=30.0)
        
        # Enable if any channel is configured
        self._enabled = self._telegram_configured or self._discord_configured
        
        if self._enabled:
            logger.info("Notification service initialized (Telegram: %s, Discord: %s)",
                       self._telegram_configured, self._discord_configured)
        else:
            logger.info("Notification service disabled (no channels configured)")
    
    async def shutdown(self) -> None:
        """Shutdown the notification service."""
        if self._http_client:
            await self._http_client.aclose()
            self._http_client = None
        self._enabled = False
        logger.info("Notification service shut down")
    
    @property
    def is_enabled(self) -> bool:
        """Check if notification service is enabled."""
        return self._enabled
    
    @property
    def is_telegram_configured(self) -> bool:
        """Check if Telegram bot is configured."""
        return self._telegram_configured
    
    @property
    def is_discord_configured(self) -> bool:
        """Check if Discord webhook is configured."""
        return self._discord_configured
    
    def update_preferences(self, preferences: dict[str, bool]) -> None:
        """Update notification preferences."""
        self._preferences.update(preferences)
        logger.debug("Updated notification preferences: %s", self._preferences)
    
    def get_preferences(self) -> dict[str, bool]:
        """Get current notification preferences."""
        return self._preferences.copy()
    
    def _should_send(self, notification_type: NotificationType) -> bool:
        """Check if a notification type should be sent based on preferences."""
        preference_map = {
            NotificationType.SIGNAL_RECEIVED: "notify_signal_received",
            NotificationType.SIGNAL_PARSED: "notify_signal_parsed",
            NotificationType.TRADE_OPENED: "notify_trade_opened",
            NotificationType.TRADE_CLOSED: "notify_trade_closed",
            NotificationType.TRADE_MODIFIED: "notify_trade_modified",
            NotificationType.EXECUTION_ERROR: "notify_execution_error",
            NotificationType.SYSTEM_ALERT: "notify_system_alert",
            NotificationType.DAILY_SUMMARY: "notify_daily_summary",
        }
        pref_key = preference_map.get(notification_type)
        if pref_key:
            return self._preferences.get(pref_key, True)
        return True
    
    async def send(self, notification: NotificationMessage) -> bool:
        """
        Send a notification through all configured channels.
        
        Returns True if sent successfully through at least one channel.
        """
        if not self._enabled:
            logger.debug("Notification service disabled, skipping: %s", notification.title)
            return False
        
        if not self._should_send(notification.type):
            logger.debug("Notification type %s disabled by preferences", notification.type)
            return False
        
        results = []
        
        # Send via Telegram bot
        if self._telegram_configured:
            try:
                result = await self._send_telegram(notification)
                results.append(result)
            except Exception as e:
                logger.error("Failed to send Telegram notification: %s", e)
                results.append(False)
        
        # Send via Discord webhook
        if self._discord_configured:
            try:
                result = await self._send_discord(notification)
                results.append(result)
            except Exception as e:
                logger.error("Failed to send Discord notification: %s", e)
                results.append(False)
        
        return any(results)
    
    async def _send_telegram(self, notification: NotificationMessage) -> bool:
        """Send notification via Telegram bot."""
        if not self._http_client:
            return False
        
        bot_token = settings.ADMIN_TG_BOT_TOKEN
        user_id = settings.ADMIN_TG_USER_ID
        
        if not bot_token or not user_id:
            return False
        
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        
        payload = {
            "chat_id": user_id,
            "text": notification.to_telegram_text(),
            "parse_mode": "Markdown",
            "disable_notification": notification.priority == NotificationPriority.LOW,
        }
        
        try:
            response = await self._http_client.post(url, json=payload)
            response.raise_for_status()
            logger.debug("Sent Telegram notification: %s", notification.title)
            return True
        except httpx.HTTPStatusError as e:
            logger.error("Telegram API error: %s - %s", e.response.status_code, e.response.text)
            return False
        except Exception as e:
            logger.error("Telegram notification error: %s", e)
            return False
    
    async def _send_discord(self, notification: NotificationMessage) -> bool:
        """Send notification via Discord webhook."""
        if not self._http_client:
            return False
        
        webhook_url = settings.DISCORD_WEBHOOK_URL
        if not webhook_url:
            return False
        
        payload = {
            "embeds": [notification.to_discord_embed()],
            "username": "TG Copier Pro",
        }
        
        try:
            response = await self._http_client.post(webhook_url, json=payload)
            response.raise_for_status()
            logger.debug("Sent Discord notification: %s", notification.title)
            return True
        except httpx.HTTPStatusError as e:
            logger.error("Discord webhook error: %s - %s", e.response.status_code, e.response.text)
            return False
        except Exception as e:
            logger.error("Discord notification error: %s", e)
            return False
    
    # Convenience methods for common notifications
    
    async def notify_signal_received(
        self,
        signal_id: int,
        channel_name: str,
        raw_text_preview: str,
    ) -> bool:
        """Notify about a new signal received."""
        notification = NotificationMessage(
            type=NotificationType.SIGNAL_RECEIVED,
            title="New Signal Received",
            message=f"From: *{channel_name}*\n\nPreview:\n```\n{raw_text_preview[:200]}{'...' if len(raw_text_preview) > 200 else ''}\n```",
            signal_id=signal_id,
            priority=NotificationPriority.NORMAL,
        )
        return await self.send(notification)
    
    async def notify_signal_parsed(
        self,
        signal_id: int,
        symbol: str,
        direction: str,
        entry: Optional[float] = None,
        sl: Optional[float] = None,
        tps: Optional[list[float]] = None,
    ) -> bool:
        """Notify about a successfully parsed signal."""
        details = [f"Symbol: {symbol}", f"Direction: {direction}"]
        if entry:
            details.append(f"Entry: {entry}")
        if sl:
            details.append(f"SL: {sl}")
        if tps:
            details.append(f"TPs: {', '.join(str(tp) for tp in tps)}")
        
        notification = NotificationMessage(
            type=NotificationType.SIGNAL_PARSED,
            title="Signal Parsed Successfully",
            message="\n".join(details),
            symbol=symbol,
            direction=direction,
            signal_id=signal_id,
            priority=NotificationPriority.LOW,
        )
        return await self.send(notification)
    
    async def notify_trade_opened(
        self,
        trade_id: int,
        account_id: int,
        account_label: str,
        symbol: str,
        direction: str,
        volume: float,
        entry_price: Optional[float] = None,
        signal_id: Optional[int] = None,
    ) -> bool:
        """Notify about a trade being opened."""
        message = f"Position opened: {volume} lots {direction}"
        if entry_price:
            message += f" @ {entry_price}"
        
        notification = NotificationMessage(
            type=NotificationType.TRADE_OPENED,
            title="Trade Opened",
            message=message,
            symbol=symbol,
            direction=direction,
            account_id=account_id,
            account_label=account_label,
            trade_id=trade_id,
            signal_id=signal_id,
            priority=NotificationPriority.NORMAL,
        )
        return await self.send(notification)
    
    async def notify_trade_closed(
        self,
        trade_id: int,
        account_id: int,
        account_label: str,
        symbol: str,
        direction: str,
        volume: float,
        pnl: float,
        close_reason: Optional[str] = None,
    ) -> bool:
        """Notify about a trade being closed."""
        message = f"Position closed: {volume} lots {direction}"
        if close_reason:
            message += f" ({close_reason})"
        
        notification = NotificationMessage(
            type=NotificationType.TRADE_CLOSED,
            title="Trade Closed",
            message=message,
            symbol=symbol,
            direction=direction,
            account_id=account_id,
            account_label=account_label,
            trade_id=trade_id,
            pnl=pnl,
            priority=NotificationPriority.HIGH if pnl < 0 else NotificationPriority.NORMAL,
        )
        return await self.send(notification)
    
    async def notify_execution_error(
        self,
        error_message: str,
        symbol: Optional[str] = None,
        account_id: Optional[int] = None,
        account_label: Optional[str] = None,
        signal_id: Optional[int] = None,
    ) -> bool:
        """Notify about a trade execution error."""
        notification = NotificationMessage(
            type=NotificationType.EXECUTION_ERROR,
            title="Execution Error",
            message=f"```\n{error_message[:500]}\n```",
            symbol=symbol,
            account_id=account_id,
            account_label=account_label,
            signal_id=signal_id,
            priority=NotificationPriority.CRITICAL,
        )
        return await self.send(notification)
    
    async def notify_system_alert(
        self,
        title: str,
        message: str,
        priority: NotificationPriority = NotificationPriority.HIGH,
    ) -> bool:
        """Send a system alert notification."""
        notification = NotificationMessage(
            type=NotificationType.SYSTEM_ALERT,
            title=title,
            message=message,
            priority=priority,
        )
        return await self.send(notification)
    
    async def notify_daily_summary(
        self,
        total_trades: int,
        winning_trades: int,
        losing_trades: int,
        total_pnl: float,
        best_trade: Optional[float] = None,
        worst_trade: Optional[float] = None,
    ) -> bool:
        """Send a daily trading summary."""
        win_rate = (winning_trades / total_trades * 100) if total_trades > 0 else 0
        
        message_lines = [
            f"Total Trades: {total_trades}",
            f"Winning: {winning_trades} | Losing: {losing_trades}",
            f"Win Rate: {win_rate:.1f}%",
            f"Total PnL: ${total_pnl:.2f}",
        ]
        
        if best_trade is not None:
            message_lines.append(f"Best Trade: +${best_trade:.2f}")
        if worst_trade is not None:
            message_lines.append(f"Worst Trade: -${abs(worst_trade):.2f}")
        
        notification = NotificationMessage(
            type=NotificationType.DAILY_SUMMARY,
            title="Daily Trading Summary",
            message="\n".join(message_lines),
            pnl=total_pnl,
            priority=NotificationPriority.LOW,
        )
        return await self.send(notification)
    
    def get_status(self) -> dict[str, Any]:
        """Get notification service status."""
        return {
            "enabled": self._enabled,
            "telegram": {
                "configured": self._telegram_configured,
                "bot_token_set": bool(settings.ADMIN_TG_BOT_TOKEN),
                "user_id_set": bool(settings.ADMIN_TG_USER_ID),
            },
            "discord": {
                "configured": self._discord_configured,
                "webhook_set": bool(settings.DISCORD_WEBHOOK_URL),
            },
            "preferences": self._preferences,
        }


# Global notification service instance
notification_service = NotificationService()


async def init_notification_service() -> None:
    """Initialize the global notification service."""
    await notification_service.initialize()


async def shutdown_notification_service() -> None:
    """Shutdown the global notification service."""
    await notification_service.shutdown()
