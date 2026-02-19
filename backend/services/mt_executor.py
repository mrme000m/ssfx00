"""
MetaAPI executor — stub for MT4/MT5 accounts.

Implements the same interface as CTraderExecutor but uses the MetaAPI
Python SDK (``metaapi-cloud-sdk``).  This is a Phase 5 stub: the
skeleton is correct; actual MetaAPI calls are commented/marked TODO.

The public interface mirrors ctrader_executor so the Trade Manager
can route to either executor uniformly.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.api.ws import ws_manager
from backend.core.config import settings

logger = logging.getLogger(__name__)

# ── Lazy MetaAPI import ──────────────────────────────

try:
    # metaapi-cloud-sdk is optional – we don't want a hard crash
    # if the user hasn't installed it yet.
    from metaapi_cloud_sdk import MetaApi  # type: ignore

    METAAPI_AVAILABLE = True
except ImportError:
    METAAPI_AVAILABLE = False
    logger.info("metaapi-cloud-sdk not installed — MT4/5 executor disabled")


# =====================================================================
#  MetaApiExecutor — one instance per MT4/MT5 account
# =====================================================================


class MetaApiExecutor:
    """
    Wraps a MetaAPI connection for a single MT4/MT5 account.

    Lifecycle:
        executor = MetaApiExecutor(account_db_id, creds)
        await executor.start()
        …
        await executor.stop()
    """

    def __init__(
        self,
        account_db_id: int,
        *,
        meta_api_token: str,
        meta_api_account_id: str,
    ) -> None:
        self.account_db_id = account_db_id
        self._token = meta_api_token
        self._meta_account_id = meta_api_account_id
        self._api: Any = None
        self._account: Any = None
        self._connection: Any = None
        self._connected = False

    # ── Lifecycle ────────────────────────────────────

    async def start(self) -> None:
        """Connect to the MetaAPI account."""
        if not METAAPI_AVAILABLE:
            raise RuntimeError("metaapi-cloud-sdk not installed")

        logger.info(
            "Connecting MetaAPI executor for account_db=%d …",
            self.account_db_id,
        )

        self._api = MetaApi(self._token)
        self._account = await self._api.metatrader_account_api.get_account(
            self._meta_account_id
        )

        # Ensure provisioned / deployed
        if self._account.state not in ("DEPLOYED",):
            await self._account.deploy()
            await self._account.wait_deployed()

        self._connection = self._account.get_rpc_connection()
        await self._connection.connect()
        await self._connection.wait_synchronized()

        self._connected = True
        logger.info("MetaAPI executor connected (account_db=%d).", self.account_db_id)

    async def stop(self) -> None:
        if self._connection:
            try:
                await self._connection.close()
            except Exception:
                logger.exception("Error closing MetaAPI connection")
        self._api = None
        self._account = None
        self._connection = None
        self._connected = False
        logger.info("MetaAPI executor stopped (account_db=%d).", self.account_db_id)

    @property
    def connected(self) -> bool:
        return self._connected

    # ── Trading operations ───────────────────────────

    async def place_order(
        self,
        *,
        symbol: str,
        direction: str,
        volume: float,
        entry_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        order_type: str = "MARKET",
        comment: str = "",
        time_in_force: str | None = None,
        expiration: str | None = None,
        advanced_options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Place an order via MetaAPI RPC."""
        self._ensure_connected()
        try:
            _ = (time_in_force, expiration, advanced_options)  # accepted for interface compatibility
            if order_type == "MARKET" or entry_price is None:
                action = "ORDER_TYPE_BUY" if direction.upper() == "BUY" else "ORDER_TYPE_SELL"
                result = await self._connection.create_market_buy_order(
                    symbol, volume, stop_loss, take_profit,
                    {"comment": comment}
                ) if direction.upper() == "BUY" else await self._connection.create_market_sell_order(
                    symbol, volume, stop_loss, take_profit,
                    {"comment": comment}
                )
            else:
                # Limit order
                if direction.upper() == "BUY":
                    result = await self._connection.create_limit_buy_order(
                        symbol, volume, entry_price, stop_loss, take_profit,
                        {"comment": comment}
                    )
                else:
                    result = await self._connection.create_limit_sell_order(
                        symbol, volume, entry_price, stop_loss, take_profit,
                        {"comment": comment}
                    )

            order_id = result.get("orderId") or result.get("positionId", "")
            return {
                "success": True,
                "broker_position_id": str(order_id),
                "order_type": order_type,
            }
        except Exception as e:
            logger.error("MetaAPI order error: %s", e)
            return {"success": False, "error": str(e), "broker_position_id": None}

    async def cancel_order(self, order_id: int) -> dict[str, Any]:
        self._ensure_connected()
        try:
            await self._connection.cancel_order(str(order_id))
            return {"success": True, "order_id": order_id}
        except Exception as e:
            logger.error("MetaAPI cancel_order error: %s", e)
            return {"success": False, "error": str(e)}

    async def modify_order(self, order_id: int, **kwargs: Any) -> dict[str, Any]:
        _ = kwargs
        return {"success": False, "error": "Pending order modification is not implemented for MetaAPI executor"}

    async def get_orders(self) -> list[dict[str, Any]]:
        self._ensure_connected()
        try:
            orders = await self._connection.get_orders()
            out: list[dict[str, Any]] = []
            for order in orders:
                order_id = str(order.get("id", ""))
                out.append(
                    {
                        "order_id": order_id,
                        "broker_order_id": order_id,
                        "symbol": order.get("symbol"),
                        "side": order.get("type"),
                        "volume": order.get("volume"),
                        "status": order.get("state"),
                        "order_type": order.get("type"),
                        "limit_price": order.get("openPrice"),
                        "stop_price": order.get("stopPrice"),
                        "stop_loss": order.get("stopLoss"),
                        "take_profit": order.get("takeProfit"),
                        "comment": order.get("comment"),
                    }
                )
            return out
        except Exception as e:
            logger.error("MetaAPI get_orders error: %s", e)
            return []

    async def get_quote(self, symbol: str) -> dict[str, Any]:
        self._ensure_connected()
        try:
            price = await self._connection.get_symbol_price(symbol)
            return {
                "symbol": symbol,
                "bid": price.get("bid"),
                "ask": price.get("ask"),
                "last": price.get("last"),
                "spread": price.get("spread"),
                "account_id": self.account_db_id,
                "account_db_id": self.account_db_id,
                "timestamp": price.get("time") or "",
            }
        except Exception as e:
            logger.error("MetaAPI get_quote error: %s", e)
            return {
                "symbol": symbol,
                "account_id": self.account_db_id,
                "account_db_id": self.account_db_id,
                "timestamp": "",
                "error": str(e),
            }

    async def get_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for symbol in symbols:
            out.append(await self.get_quote(symbol))
        return out

    async def modify_trade(
        self,
        position_id: int,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        self._ensure_connected()
        try:
            await self._connection.modify_position(
                str(position_id),
                stop_loss=stop_loss,
                take_profit=take_profit,
            )
            return {"success": True, "position_id": position_id}
        except Exception as e:
            logger.error("MetaAPI modify error: %s", e)
            return {"success": False, "error": str(e)}

    async def close_trade(
        self,
        position_id: int,
        volume: float | None = None,
    ) -> dict[str, Any]:
        self._ensure_connected()
        try:
            if volume:
                await self._connection.close_position_partially(str(position_id), volume)
            else:
                await self._connection.close_position(str(position_id))
            return {"success": True, "position_id": position_id}
        except Exception as e:
            logger.error("MetaAPI close error: %s", e)
            return {"success": False, "error": str(e)}

    async def get_positions(self) -> list[dict[str, Any]]:
        self._ensure_connected()
        try:
            positions = await self._connection.get_positions()
            return [_mt_position_to_dict(p) for p in positions]
        except Exception as e:
            logger.error("MetaAPI get_positions error: %s", e)
            return []

    async def get_account_info(self) -> dict[str, Any]:
        self._ensure_connected()
        try:
            info = await self._connection.get_account_information()
            return {
                "account_db_id": self.account_db_id,
                "account_id": self.account_db_id,
                "balance": info.get("balance"),
                "equity": info.get("equity"),
                "margin": info.get("margin"),
                "free_margin": info.get("freeMargin"),
                "currency": info.get("currency"),
                "leverage": info.get("leverage"),
            }
        except Exception as e:
            logger.error("MetaAPI get_account_info error: %s", e)
            return {"account_db_id": self.account_db_id, "error": str(e)}

    # ── Internal ─────────────────────────────────────

    def _ensure_connected(self) -> None:
        if not self._connected or not self._connection:
            raise RuntimeError(f"MetaAPI executor not connected (account={self.account_db_id})")


# =====================================================================
#  MetaApiExecutorManager
# =====================================================================


class MetaApiExecutorManager:
    """Registry of MetaApiExecutor instances, keyed by DB account id."""

    def __init__(self) -> None:
        self._executors: dict[int, MetaApiExecutor] = {}

    async def start_account(
        self,
        account_db_id: int,
        credentials: dict[str, Any],
    ) -> None:
        if account_db_id in self._executors:
            return

        executor = MetaApiExecutor(
            account_db_id,
            meta_api_token=credentials.get("meta_api_token", settings.META_API_TOKEN),
            meta_api_account_id=credentials.get("meta_api_account_id", settings.META_API_ACCOUNT_ID),
        )
        await executor.start()
        self._executors[account_db_id] = executor

    async def stop_account(self, account_db_id: int) -> None:
        executor = self._executors.pop(account_db_id, None)
        if executor:
            await executor.stop()

    async def stop_all(self) -> None:
        for aid in list(self._executors.keys()):
            await self.stop_account(aid)

    def get_executor(self, account_db_id: int) -> MetaApiExecutor | None:
        return self._executors.get(account_db_id)

    @property
    def active_accounts(self) -> list[int]:
        return [aid for aid, ex in self._executors.items() if ex.connected]


# ── Module-level singleton ──

metaapi_manager = MetaApiExecutorManager()


# =====================================================================
#  Helpers
# =====================================================================


def _mt_position_to_dict(pos: dict[str, Any]) -> dict[str, Any]:
    """Convert a MetaAPI position dict to our standard format."""
    return {
        "broker_position_id": str(pos.get("id", "")),
        "symbol": pos.get("symbol"),
        "side": pos.get("type", "").replace("POSITION_TYPE_", ""),
        "volume": pos.get("volume"),
        "entry_price": pos.get("openPrice"),
        "current_price": pos.get("currentPrice"),
        "stop_loss": pos.get("stopLoss"),
        "take_profit": pos.get("takeProfit"),
        "pnl_gross": pos.get("unrealizedProfit", 0),
        "pnl_net": pos.get("profit", 0),
        "swap": pos.get("swap", 0),
        "commission": pos.get("commission", 0),
    }
