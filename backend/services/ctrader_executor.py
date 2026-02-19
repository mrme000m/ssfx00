"""
cTrader executor — uses the ``ctc`` (ctrader-async) library.

Manages one persistent CTraderClient per configured cTrader account.
Provides order placement, modification, closure, and live event forwarding
to the WebSocket hub.

PRD references:
  - Client bootstrap pattern (CTraderClient async context manager)
  - ModelEventBridge + TradingStateCacheUpdater
  - Trading API: place_market_order, place_limit_order, modify_position, close_position
  - Risk validation: client.risk.validate_trade_risk()
  - Event hooks: model.position / model.deal / model.order / model.execution_error
"""

from __future__ import annotations

import inspect
import logging
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from backend.api.ws import ws_manager
from backend.core.config import settings
from backend.schemas.ws_events import WSEventType
from backend.services.base_executor import BaseExecutorManager

logger = logging.getLogger(__name__)

# ── Lazy ctc imports (only fail if actually called without library) ───

try:
    from ctc import CTraderClient
    from ctc.api.trading import TradeSide, TimeInForce
    from ctc.utils import ModelEventBridge, TradingStateCacheUpdater
    from ctc.utils.errors import (
        AuthenticationError,
        ConnectionError as CTraderConnectionError,
        CTraderError,
        MarketClosedError,
        OrderError,
        ProtocolError,
        PositionError,
        RateLimitError,
        TimeoutError,
        TradingError,
    )

    CTC_AVAILABLE = True
except ImportError:
    CTC_AVAILABLE = False
    logger.warning("ctc library not installed — cTrader executor disabled")


# =====================================================================
#  CTraderExecutor — one instance per cTrader account
# =====================================================================


class CTraderExecutor:
    """
    Wraps a single CTraderClient for one cTrader account.

    Lifecycle:
        executor = CTraderExecutor(account_db_id, creds)
        await executor.start()
        ...
        await executor.stop()
    """

    def __init__(
        self,
        account_db_id: int,
        *,
        client_id: str,
        client_secret: str,
        access_token: str,
        account_id: int,
        host_type: str = "demo",
    ) -> None:
        self.account_db_id = account_db_id
        self._client_id = client_id
        self._client_secret = client_secret
        self._access_token = access_token
        self._ctrader_account_id = account_id
        self._host_type = host_type

        self._client: Any = None  # CTraderClient | None
        self._bridge: Any = None  # ModelEventBridge | None
        self._cache_updater: Any = None  # TradingStateCacheUpdater | None
        self._connected = False

    # ── Lifecycle ────────────────────────────────────

    async def start(self) -> None:
        """Connect to cTrader and enable event forwarding."""
        if not CTC_AVAILABLE:
            raise RuntimeError("ctc library not installed")

        logger.info(
            "Connecting cTrader executor for account_db=%d (ctrader_acct=%d, %s) …",
            self.account_db_id,
            self._ctrader_account_id,
            self._host_type,
        )

        # PRD-aligned bootstrap: keep a long-lived async context open.
        # We intentionally do NOT rely on auto_model_bridge/auto_cache_updater,
        # to match the repo spec and keep the behavior explicit.
        self._client = CTraderClient(
            client_id=self._client_id,
            client_secret=self._client_secret,
            access_token=self._access_token,
            account_id=self._ctrader_account_id,
            host_type=self._host_type,
            auto_model_bridge=False,
            auto_cache_updater=False,
            request_timeout=30.0,
        )
        await self._client.__aenter__()
        self._connected = True

        self._bridge = ModelEventBridge(self._client.events, self._client.symbols, self._client.trading)
        self._bridge.enable()
        self._cache_updater = TradingStateCacheUpdater(self._client.events, self._client.trading)
        self._cache_updater.enable()

        # Register live event hooks → push to WS frontend
        self._client.events.on("model.position", self._on_position_update)
        self._client.events.on("model.deal", self._on_deal_update)
        self._client.events.on("model.order", self._on_order_update)
        self._client.events.on("model.execution_error", self._on_exec_error)

        logger.info("cTrader executor connected (account_db=%d).", self.account_db_id)

    async def stop(self) -> None:
        """Disconnect gracefully."""
        if self._cache_updater:
            try:
                self._cache_updater.disable()
            except Exception:
                logger.exception("Error disabling TradingStateCacheUpdater")
            self._cache_updater = None

        if self._bridge:
            try:
                self._bridge.disable()
            except Exception:
                logger.exception("Error disabling ModelEventBridge")
            self._bridge = None

        if self._client:
            try:
                await self._client.__aexit__(None, None, None)
            except Exception:
                logger.exception("Error closing cTrader client")
            self._client = None
        self._connected = False
        logger.info("cTrader executor stopped (account_db=%d).", self.account_db_id)

    async def _reconnect(self) -> None:
        """Best-effort reconnect for dropped transports."""
        try:
            await self.stop()
        except Exception:
            logger.exception("Error during cTrader stop() in reconnect")
        await self.start()

    async def _with_reconnect(self, op_name: str, op_factory):
        """Run an op, reconnect once on transport/protocol errors, then retry."""
        try:
            return await op_factory()
        except (CTraderConnectionError, ProtocolError) as e:
            logger.warning("cTrader %s failed (%s) — reconnecting and retrying once", op_name, e)
            await self._reconnect()
            return await op_factory()

    @property
    def connected(self) -> bool:
        return self._connected and self._client is not None

    def get_client(self) -> Any:
        """Expose underlying CTraderClient for advanced integrations (market data streams, etc.)."""
        self._ensure_connected()
        return self._client

    # ── Trading operations ───────────────────────────

    async def place_order(
        self,
        *,
        symbol: str,
        direction: str,  # "BUY" or "SELL"
        volume: float,  # lots
        entry_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        order_type: str = "MARKET",  # "MARKET" | "LIMIT" | "STOP"
        comment: str = "",
        time_in_force: str | None = None,
        expiration: str | None = None,
        advanced_options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """
        Place an order on cTrader.

        Returns dict with broker_position_id, entry_price, etc.
        """
        self._ensure_connected()

        logger.info(
            "[CTRADER_EXEC_TRACE] place_order request account_db=%s symbol=%s direction=%s volume=%s order_type=%s entry=%s sl=%s tp=%s tif=%s expiration=%s advanced_keys=%s",
            self.account_db_id,
            symbol,
            direction,
            volume,
            order_type,
            entry_price,
            stop_loss,
            take_profit,
            time_in_force,
            expiration,
            sorted(list(advanced_options.keys())) if isinstance(advanced_options, dict) else [],
        )

        symbol_info = await self._with_reconnect(
            "get_symbol",
            lambda: self._client.symbols.get_symbol(symbol),
        )
        if not symbol_info:
            logger.error("[CTRADER_EXEC_TRACE] symbol lookup failed account_db=%s symbol=%s", self.account_db_id, symbol)
            return {
                "success": False,
                "error": f"Symbol not found: {symbol}",
                "broker_position_id": None,
            }

        normalized_volume, volume_meta = _normalize_lots_for_symbol(symbol_info, volume)
        logger.info(
            "[CTRADER_EXEC_TRACE] volume normalized account_db=%s symbol=%s requested=%s normalized=%s meta=%s",
            self.account_db_id,
            symbol,
            volume,
            normalized_volume,
            volume_meta,
        )

        # -----------------------------------------------------------------
        # Margin-aware volume clamp
        # -----------------------------------------------------------------
        # Dynamic sizing based on pips/risk can still overshoot available margin.
        # If so, compute the maximum lots that fit free_margin and downsize before
        # sending the order to the broker (prevents NOT_ENOUGH_MONEY).
        try:
            acct_info = await self._client.account.get_info(refresh=True)
            free_margin = float(getattr(acct_info, "free_margin", 0.0) or 0.0)
            if free_margin > 0:
                expected = await self._client.risk.get_expected_margin(symbol, normalized_volume)
                required_margin = float(getattr(expected, "margin", 0.0) or 0.0)

                logger.info(
                    "[CTRADER_EXEC_TRACE] margin check account_db=%s symbol=%s normalized_volume=%s required_margin=%s free_margin=%s",
                    self.account_db_id,
                    symbol,
                    normalized_volume,
                    required_margin,
                    free_margin,
                )

                if required_margin > 0 and required_margin > free_margin:
                    # Estimate margin per 1.0 lot and compute maximum lots allowed.
                    per_lot_expected = await self._client.risk.get_expected_margin(symbol, 1.0)
                    per_lot_margin = float(getattr(per_lot_expected, "margin", 0.0) or 0.0)

                    if per_lot_margin > 0:
                        safety_free_margin = free_margin * 0.95
                        max_lots_raw = safety_free_margin / per_lot_margin

                        # Never increase volume above what caller requested
                        max_lots_raw = min(max_lots_raw, normalized_volume)

                        max_lots_norm, max_meta = _normalize_lots_for_symbol(symbol_info, max_lots_raw)

                        if max_lots_norm < normalized_volume:
                            logger.warning(
                                "[CTRADER_EXEC_TRACE] downsizing volume due to margin account_db=%s symbol=%s requested_norm=%s max_lots=%s per_lot_margin=%s free_margin=%s meta=%s",
                                self.account_db_id,
                                symbol,
                                normalized_volume,
                                max_lots_norm,
                                per_lot_margin,
                                free_margin,
                                max_meta,
                            )
                            normalized_volume = max_lots_norm
                            volume_meta["margin_clamped"] = True
                            volume_meta["margin_free"] = free_margin
                            volume_meta["margin_required_initial"] = required_margin
                            volume_meta["margin_per_lot_est"] = per_lot_margin
                            volume_meta["max_lots_by_margin_raw"] = max_lots_raw
                        else:
                            # Still can't fit even after normalization -> report early.
                            return {
                                "success": False,
                                "error": (
                                    f"Insufficient free margin for requested volume: "
                                    f"required={required_margin:.2f} free={free_margin:.2f}"
                                ),
                                "broker_position_id": None,
                            }
                    else:
                        logger.warning(
                            "[CTRADER_EXEC_TRACE] per-lot margin estimate failed account_db=%s symbol=%s",
                            self.account_db_id,
                            symbol,
                        )
        except Exception:
            # Do not block execution if margin precheck fails; broker will enforce.
            logger.debug(
                "[CTRADER_EXEC_TRACE] margin clamp precheck failed account_db=%s symbol=%s",
                self.account_db_id,
                symbol,
                exc_info=True,
            )

        side = TradeSide.BUY if direction.upper() == "BUY" else TradeSide.SELL

        try:
            logger.info(
                "[CTRADER_EXEC_TRACE] risk validation request account_db=%s symbol=%s volume=%s side=%s max_risk_percent=%s",
                self.account_db_id,
                symbol,
                normalized_volume,
                direction.upper(),
                settings.MAX_RISK_PERCENT,
            )
            validation = await self._client.risk.validate_trade_risk(
                symbol=symbol,
                volume=normalized_volume,
                side=direction.upper(),
                max_risk_percent=settings.MAX_RISK_PERCENT,
            )
            valid = validation.get("valid") if isinstance(validation, dict) else None
            warnings = validation.get("warnings", []) if isinstance(validation, dict) else []
            logger.info(
                "[CTRADER_EXEC_TRACE] risk validation result account_db=%s valid=%s margin_required=%s margin_available=%s risk_percent=%s warnings=%s",
                self.account_db_id,
                valid,
                validation.get("margin_required"),
                validation.get("margin_available"),
                validation.get("risk_percent"),
                warnings,
            )
            if valid is False:
                if _is_non_blocking_risk_warning(warnings):
                    logger.warning(
                        "Risk validation produced non-blocking internal warning for %s %s %.2f lots: %s — proceeding",
                        symbol,
                        direction,
                        normalized_volume,
                        warnings,
                    )
                else:
                    logger.warning(
                        "[CTRADER_EXEC_TRACE] RISK VALIDATION BLOCKED account_db=%s symbol=%s volume=%s warnings=%s",
                        self.account_db_id,
                        symbol,
                        normalized_volume,
                        warnings,
                    )
                    return {
                        "success": False,
                        "error": f"Risk validation failed: {'; '.join(warnings) or 'validation rejected'}",
                        "broker_position_id": None,
                    }
        except Exception as exc:
            message = str(exc)
            if _is_non_blocking_risk_warning(message):
                logger.warning(
                    "[CTRADER_EXEC_TRACE] risk validation exception (internal fault) account_db=%s symbol=%s volume=%s error=%s — proceeding",
                    self.account_db_id,
                    symbol,
                    normalized_volume,
                    message,
                )
            else:
                logger.warning(
                    "[CTRADER_EXEC_TRACE] risk validation exception account_db=%s symbol=%s volume=%s error=%s",
                    self.account_db_id,
                    symbol,
                    normalized_volume,
                    message,
                )
                return {
                    "success": False,
                    "error": f"Risk validation exception: {message}",
                    "broker_position_id": None,
                }

        order_type_normalized = (order_type or "MARKET").upper()
        options = advanced_options.copy() if isinstance(advanced_options, dict) else {}
        tif = _parse_time_in_force(time_in_force)
        expiration_dt = _parse_iso_datetime(expiration)

        # Auto-adjust invalid TP/SL for MARKET orders using live price
        adjustments: dict[str, Any] = {}
        if order_type_normalized == "MARKET":
            try:
                quote = await self.get_quote(symbol)
                bid = float(quote.get("bid") or 0.0)
                ask = float(quote.get("ask") or 0.0)
                if bid > 0 and ask > 0:
                    if side == TradeSide.BUY:
                        if take_profit is not None and take_profit < bid:
                            adjustments["take_profit"] = bid
                            take_profit = bid
                        if stop_loss is not None and stop_loss > bid:
                            adjustments["stop_loss"] = bid
                            stop_loss = bid
                    else:
                        if take_profit is not None and take_profit > ask:
                            adjustments["take_profit"] = ask
                            take_profit = ask
                        if stop_loss is not None and stop_loss < ask:
                            adjustments["stop_loss"] = ask
                            stop_loss = ask
                    if adjustments:
                        adjustments["reference_price"] = bid if side == TradeSide.BUY else ask
                        adjustments["side"] = "BUY" if side == TradeSide.BUY else "SELL"
                        logger.warning(
                            "[CTRADER_EXEC_TRACE] adjusted invalid TP/SL account_db=%s symbol=%s adjustments=%s",
                            self.account_db_id,
                            symbol,
                            adjustments,
                        )
            except Exception:
                logger.debug(
                    "[CTRADER_EXEC_TRACE] failed to auto-adjust TP/SL account_db=%s symbol=%s",
                    self.account_db_id,
                    symbol,
                    exc_info=True,
                )

        logger.info(
            "[CTRADER_EXEC_TRACE] broker dispatch account_db=%s symbol=%s side=%s order_type=%s normalized_volume=%s tif=%s expiration_dt=%s",
            self.account_db_id,
            symbol,
            side,
            order_type_normalized,
            normalized_volume,
            tif,
            expiration_dt,
        )

        try:
            if order_type_normalized == "LIMIT":
                if entry_price is None:
                    return {
                        "success": False,
                        "error": "entry_price is required for LIMIT orders",
                        "broker_position_id": None,
                    }
                base_kwargs = {
                    "symbol": symbol,
                    "side": side,
                    "volume": normalized_volume,
                    "price": entry_price,
                    "stop_loss": stop_loss,
                    "take_profit": take_profit,
                    "time_in_force": tif,
                    "comment": comment or None,
                    "expiration": expiration_dt,
                }
                result = await self._call_trading_method("place_limit_order", base_kwargs, options)
                logger.info(
                    "[CTRADER_EXEC_TRACE] limit order success account_db=%s symbol=%s order_id=%s",
                    self.account_db_id,
                    symbol,
                    getattr(result, "id", ""),
                )
                return {
                    "success": True,
                    "broker_position_id": str(getattr(result, "id", "")),
                    "order_type": "LIMIT",
                    "is_order": True,
                    "limit_price": getattr(result, "limit_price", entry_price),
                    "requested_volume": volume,
                    "normalized_volume": normalized_volume,
                    "volume_meta": volume_meta,
                }

            if order_type_normalized == "STOP":
                if entry_price is None:
                    return {
                        "success": False,
                        "error": "entry_price is required for STOP orders",
                        "broker_position_id": None,
                    }
                base_kwargs = {
                    "symbol": symbol,
                    "side": side,
                    "volume": normalized_volume,
                    "stop_price": entry_price,
                    "stop_loss": stop_loss,
                    "take_profit": take_profit,
                    "time_in_force": tif,
                    "comment": comment or None,
                    "expiration": expiration_dt,
                }
                result = await self._call_trading_method("place_stop_order", base_kwargs, options)
                logger.info(
                    "[CTRADER_EXEC_TRACE] stop order success account_db=%s symbol=%s order_id=%s",
                    self.account_db_id,
                    symbol,
                    getattr(result, "id", ""),
                )
                return {
                    "success": True,
                    "broker_position_id": str(getattr(result, "id", "")),
                    "order_type": "STOP",
                    "is_order": True,
                    "stop_price": entry_price,
                    "requested_volume": volume,
                    "normalized_volume": normalized_volume,
                    "volume_meta": volume_meta,
                }

            if order_type_normalized in ("STOP_LIMIT", "STOP-LIMIT", "STOPLIMIT"):
                if entry_price is None:
                    return {
                        "success": False,
                        "error": "entry_price (stop trigger) is required for STOP_LIMIT orders",
                        "broker_position_id": None,
                    }
                limit_price = options.pop("limit_price", None)
                if limit_price is None:
                    limit_price = entry_price
                base_kwargs = {
                    "symbol": symbol,
                    "side": side,
                    "volume": normalized_volume,
                    "stop_price": entry_price,
                    "limit_price": limit_price,
                    "stop_loss": stop_loss,
                    "take_profit": take_profit,
                    "time_in_force": tif,
                    "comment": comment or None,
                    "expiration": expiration_dt,
                }
                result = await self._call_trading_method("place_stop_limit_order", base_kwargs, options)
                logger.info(
                    "[CTRADER_EXEC_TRACE] stop-limit order success account_db=%s symbol=%s order_id=%s",
                    self.account_db_id,
                    symbol,
                    getattr(result, "id", ""),
                )
                return {
                    "success": True,
                    "broker_position_id": str(getattr(result, "id", "")),
                    "order_type": "STOP_LIMIT",
                    "is_order": True,
                    "stop_price": entry_price,
                    "limit_price": limit_price,
                    "requested_volume": volume,
                    "normalized_volume": normalized_volume,
                    "volume_meta": volume_meta,
                }

            # MARKET order with automatic downsize retry on NOT_ENOUGH_MONEY.
            # This is needed because broker-side margin checks can be stricter than
            # get_expected_margin() (especially on metals/CFDs).
            min_lots = float(volume_meta.get("min_lots") or 0.01)
            attempt = 0
            current_volume = float(normalized_volume)
            last_exc: Exception | None = None

            while True:
                base_kwargs = {
                    "symbol": symbol,
                    "side": side,
                    "volume": current_volume,
                    "stop_loss": stop_loss,
                    "take_profit": take_profit,
                    "comment": comment or None,
                }
                try:
                    result = await self._call_trading_method("place_market_order", base_kwargs, options)
                    logger.info(
                        "[CTRADER_EXEC_TRACE] market order success account_db=%s symbol=%s position_id=%s entry_price=%s",
                        self.account_db_id,
                        symbol,
                        getattr(result, "id", ""),
                        getattr(result, "entry_price", None),
                    )
                    return {
                        "success": True,
                        "broker_position_id": str(getattr(result, "id", "")),
                        "entry_price": getattr(result, "entry_price", None),
                        "order_type": "MARKET",
                        "is_order": False,
                        "requested_volume": volume,
                        "normalized_volume": current_volume,
                        "volume_meta": {
                            **volume_meta,
                            "retry_attempts": attempt,
                        },
                        "tp_sl_adjustments": adjustments or None,
                        "applied_stop_loss": stop_loss,
                        "applied_take_profit": take_profit,
                    }
                except (OrderError, PositionError, TradingError) as e:
                    last_exc = e
                    text = str(e).upper()
                    if "NOT_ENOUGH_MONEY" not in text and "NOT ENOUGH" not in text:
                        raise

                    if attempt >= 5 or current_volume <= min_lots:
                        raise

                    # Reduce by 50% and re-snap to symbol constraints
                    reduced = max(min_lots, current_volume * 0.5)
                    snapped, _ = _normalize_lots_for_symbol(symbol_info, reduced)
                    if snapped >= current_volume:
                        # Avoid infinite loop if snapping doesn't reduce
                        snapped = max(min_lots, current_volume - float(volume_meta.get("step_lots") or 0.01))
                    logger.warning(
                        "[CTRADER_EXEC_TRACE] NOT_ENOUGH_MONEY retry downsizing account_db=%s symbol=%s from=%s to=%s attempt=%s",
                        self.account_db_id,
                        symbol,
                        current_volume,
                        snapped,
                        attempt + 1,
                    )
                    current_volume = float(snapped)
                    attempt += 1

        except AuthenticationError as e:
            logger.error("[CTRADER_EXEC_TRACE] cTrader authentication error account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": f"Authentication error: {e}", "broker_position_id": None}
        except TimeoutError as e:
            logger.error("[CTRADER_EXEC_TRACE] cTrader timeout account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": f"Timeout: {e}", "broker_position_id": None}
        except RateLimitError as e:
            logger.error("[CTRADER_EXEC_TRACE] cTrader rate limit account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": f"Rate limited: {e}", "broker_position_id": None}
        except MarketClosedError as e:
            logger.error("[CTRADER_EXEC_TRACE] cTrader market closed account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": f"Market closed: {e}", "broker_position_id": None}
        except (OrderError, PositionError, TradingError) as e:
            err_msg = str(e)
            if hasattr(e, "description") and e.description:
                err_msg += f" ({e.description})"
            logger.error("[CTRADER_EXEC_TRACE] cTrader trading/order error account_db=%s: %s", self.account_db_id, err_msg)
            return {"success": False, "error": err_msg, "broker_position_id": None}
        except CTraderError as e:
            logger.error("[CTRADER_EXEC_TRACE] cTrader error account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": str(e), "broker_position_id": None}
        except Exception as e:
            logger.exception("[CTRADER_EXEC_TRACE] Unexpected error in cTrader place_order account_db=%s: %s", self.account_db_id, e)
            return {"success": False, "error": f"Unexpected error: {e}", "broker_position_id": None}

    async def modify_trade(
        self,
        position_id: int,
        *,
        stop_loss: float | None = None,
        take_profit: float | None = None,
    ) -> dict[str, Any]:
        """Modify SL/TP on an open position."""
        self._ensure_connected()
        try:
            await self._with_reconnect(
                "modify_position",
                lambda: self._client.trading.modify_position(
                    position_id=position_id,
                    stop_loss=stop_loss,
                    take_profit=take_profit,
                ),
            )
            return {"success": True, "position_id": position_id}
        except CTraderError as e:
            logger.error("Modify position %d failed: %s", position_id, e)
            return {"success": False, "error": str(e)}

    async def close_trade(
        self,
        position_id: int,
        volume: float | None = None,
    ) -> dict[str, Any]:
        """
        Close a broker entity by id.

        In this system we only persist one id field ("broker_position_id").
        For LIMIT/STOP orders, that id is actually an order id — so if closing
        as a position fails, fall back to canceling as an order.
        """
        self._ensure_connected()
        close_volume = volume
        if close_volume is not None:
            position = await self._with_reconnect("get_positions", lambda: self._client.trading.get_positions())
            matched = next((p for p in position if int(getattr(p, "id", -1)) == int(position_id)), None)
            if matched:
                symbol_name = getattr(matched, "symbol_name", None)
                if symbol_name:
                    symbol_info = await self._with_reconnect(
                        "get_symbol",
                        lambda: self._client.symbols.get_symbol(symbol_name),
                    )
                    if symbol_info:
                        close_volume, _ = _normalize_lots_for_symbol(symbol_info, close_volume)

        try:
            await self._with_reconnect(
                "close_position",
                lambda: self._client.trading.close_position(
                    position_id=position_id,
                    volume=close_volume,
                ),
            )
            return {"success": True, "position_id": position_id, "normalized_volume": close_volume}
        except CTraderError as e:
            logger.warning("Close position %d failed (%s) — trying cancel_order fallback", position_id, e)
            try:
                await self._with_reconnect(
                    "cancel_order",
                    lambda: self._client.trading.cancel_order(order_id=position_id),
                )
                return {"success": True, "order_id": position_id, "cancelled": True}
            except CTraderError as e2:
                logger.error("Cancel order %d also failed: %s", position_id, e2)
                return {"success": False, "error": str(e)}

    async def cancel_order(self, order_id: int) -> dict[str, Any]:
        """Cancel a pending order."""
        self._ensure_connected()
        try:
            await self._with_reconnect(
                "cancel_order",
                lambda: self._client.trading.cancel_order(order_id=order_id),
            )
            return {"success": True, "order_id": order_id}
        except CTraderError as e:
            logger.error("Cancel order %d failed: %s", order_id, e)
            return {"success": False, "error": str(e)}

    async def modify_order(
        self,
        order_id: int,
        *,
        limit_price: float | None = None,
        stop_price: float | None = None,
        stop_loss: float | None = None,
        take_profit: float | None = None,
        time_in_force: str | None = None,
        expiration: str | None = None,
        advanced_options: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Modify an existing pending order when supported by the upstream API."""
        self._ensure_connected()
        method = getattr(self._client.trading, "modify_order", None)
        if method is None:
            return {"success": False, "error": "Order modification is not supported by this executor build"}

        tif = _parse_time_in_force(time_in_force)
        expiration_dt = _parse_iso_datetime(expiration)
        options = advanced_options.copy() if isinstance(advanced_options, dict) else {}
        base_kwargs = {
            "order_id": order_id,
            "price": limit_price,
            "limit_price": limit_price,
            "stop_price": stop_price,
            "stop_loss": stop_loss,
            "take_profit": take_profit,
            "time_in_force": tif,
            "expiration": expiration_dt,
        }
        try:
            kwargs = _filter_method_kwargs(method, {**base_kwargs, **options})
            if len(kwargs) <= 1 and "order_id" in kwargs:
                return {"success": False, "error": "No valid modifiable fields provided"}

            await self._with_reconnect("modify_order", lambda: method(**kwargs))
            return {"success": True, "order_id": order_id}
        except CTraderError as e:
            logger.error("Modify order %d failed: %s", order_id, e)
            return {"success": False, "error": str(e)}

    async def get_orders(self) -> list[dict[str, Any]]:
        """Return open/pending orders if supported by the connected broker adapter."""
        self._ensure_connected()
        getter = getattr(self._client.trading, "get_orders", None) or getattr(
            self._client.trading, "get_pending_orders", None
        )
        if getter is None:
            return []

        try:
            orders = await self._with_reconnect("get_orders", lambda: getter())
            return [_order_to_dict(o) for o in orders]
        except CTraderError as e:
            logger.error("Get orders failed: %s", e)
            return []

    async def get_quote(self, symbol: str) -> dict[str, Any]:
        """Get best-effort realtime quote for a symbol."""
        self._ensure_connected()
        market_data = getattr(self._client, "market_data", None)

        if market_data is not None:
            for method_name in ("get_symbol_price", "get_quote"):
                method = getattr(market_data, method_name, None)
                if method is None:
                    continue
                try:
                    quote = await self._with_reconnect(method_name, lambda: method(symbol))
                    return _quote_to_dict(symbol, quote, self.account_db_id)
                except Exception:
                    logger.debug("Quote fetch via %s failed for %s", method_name, symbol, exc_info=True)

        sym = await self._with_reconnect("get_symbol", lambda: self._client.symbols.get_symbol(symbol))
        if sym is None:
            return {
                "symbol": symbol,
                "account_id": self.account_db_id,
                "account_db_id": self.account_db_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "error": "Symbol not found",
            }

        fallback_quote = {
            "bid": getattr(sym, "bid", None),
            "ask": getattr(sym, "ask", None),
            "last": getattr(sym, "last", None),
            "spread": getattr(sym, "spread", None),
        }
        return _quote_to_dict(symbol, fallback_quote, self.account_db_id)

    async def get_quotes(self, symbols: list[str]) -> list[dict[str, Any]]:
        """Get best-effort realtime quotes for multiple symbols."""
        out: list[dict[str, Any]] = []
        for symbol in symbols:
            out.append(await self.get_quote(symbol))
        return out

    async def get_positions(self) -> list[dict[str, Any]]:
        """Return all open positions as dicts."""
        self._ensure_connected()
        positions = await self._with_reconnect(
            "get_positions",
            lambda: self._client.trading.get_positions(),
        )
        return [_position_to_dict(p) for p in positions]

    async def get_account_info(self) -> dict[str, Any]:
        """Return account balance / equity / margin info."""
        self._ensure_connected()
        info = await self._with_reconnect(
            "get_account_info",
            lambda: self._client.account.get_info(refresh=True),
        )
        return {
            "account_db_id": self.account_db_id,
            "account_id": self.account_db_id,
            "broker_account_id": getattr(info, "account_id", self._ctrader_account_id),
            "balance": info.balance,
            "equity": info.equity,
            "margin": info.margin,
            "free_margin": info.free_margin,
            "margin_level": info.margin_level,
            "currency": info.currency,
            "leverage": info.leverage,
            "money_digits": getattr(info, "money_digits", None),
            "deposit_asset_id": getattr(info, "deposit_asset_id", None),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    async def get_symbol_info(self, symbol: str) -> dict[str, Any] | None:
        """Resolve a symbol from the broker's catalog with fuzzy matching."""
        self._ensure_connected()
        
        # 1. Direct match
        sym = await self._with_reconnect("get_symbol", lambda: self._client.symbols.get_symbol(symbol))
        
        # 2. Fuzzy match if direct fails
        if not sym:
            logger.info("[CTRADER_EXEC_TRACE] direct lookup failed for %s, trying fuzzy match...", symbol)
            # Try some common suffixes
            suffixes = [".cash", ".m", ".p", ".raw", ".pro", "_"]
            for sfx in suffixes:
                candidate = f"{symbol}{sfx}"
                sym = await self._with_reconnect("get_symbol", lambda: self._client.symbols.get_symbol(candidate))
                if sym:
                    logger.info("[CTRADER_EXEC_TRACE] found fuzzy match: %s -> %s", symbol, candidate)
                    break
            
            # 3. Last resort: scan the catalog for anything containing the base symbol
            if not sym:
                all_syms = await self._with_reconnect("get_all_symbols", lambda: self._client.symbols.get_all_symbols())
                if all_syms:
                    for s in all_syms:
                        s_name = (getattr(s, "symbol_name", "") or getattr(s, "name", "")).upper()
                        if s_name == symbol.upper() or s_name.startswith(symbol.upper()) or symbol.upper() in s_name:
                            # Heuristic: base metal names
                            if symbol.upper() in ["XAU", "GOLD", "XAG", "SILVER"] and "USD" in s_name:
                                sym = s
                                break
                            # Other matches
                            sym = s
                            break

        if not sym:
            return None
            
        min_lots, max_lots, step_lots = _volume_constraints_lots(sym)

        # ctc Symbol models use `symbol_name` (not `name`). Keep compatibility with
        # any older wrappers by falling back to `name` if present.
        symbol_name = getattr(sym, "symbol_name", None) or getattr(sym, "name", None) or symbol

        # Best-effort: derive contract size in *units per 1.0 lot*.
        # If lots_to_protocol_volume uses (lots * units * 100), then units = proto(1 lot) / 100.
        contract_size_units = None
        lots_to_proto = getattr(sym, "lots_to_protocol_volume", None)
        if callable(lots_to_proto):
            try:
                proto_for_one = float(lots_to_proto(1.0))
                derived = proto_for_one / 100.0
                if derived > 0:
                    contract_size_units = derived
            except Exception:
                contract_size_units = None

        return {
            "name": symbol_name,
            "symbol": symbol_name,
            "description": getattr(sym, "description", None),
            "digits": getattr(sym, "digits", None),
            "pip_size": getattr(sym, "pip_size", None),
            "contract_size_units": contract_size_units,
            "lot_size_units": getattr(sym, "lot_size_units", None),
            "lot_size": getattr(sym, "lot_size", None),
            "base_asset_id": getattr(sym, "base_asset_id", None),
            "quote_asset_id": getattr(sym, "quote_asset_id", None),
            "min_volume_protocol": getattr(sym, "min_volume", None),
            "max_volume_protocol": getattr(sym, "max_volume", None),
            "volume_step_protocol": getattr(sym, "volume_step", None),
            "min_lots": min_lots,
            "max_lots": max_lots,
            "step_lots": step_lots,
            "leverage": getattr(sym, "leverage", None),
            "margin_rate": getattr(sym, "margin_rate", None),
            "category": getattr(sym, "category_name", None),
        }

    async def get_expected_margin(self, symbol: str, volume: float) -> dict[str, Any]:
        """Get expected margin for a potential trade."""
        self._ensure_connected()
        margin = await self._client.risk.get_expected_margin(symbol, volume)
        return {
            "margin": margin.margin,
            "buy_margin": getattr(margin, "buy_margin", None),
            "sell_margin": getattr(margin, "sell_margin", None),
        }

    async def get_trade_history(self, days: int = 30) -> dict[str, Any]:
        """Get performance summary."""
        self._ensure_connected()
        summary = await self._client.history.get_performance_summary(days=days)
        return summary if isinstance(summary, dict) else {"raw": str(summary)}

    # ── Internal ─────────────────────────────────────

    def _ensure_connected(self) -> None:
        if not self._connected or not self._client:
            raise RuntimeError(f"cTrader executor not connected (account={self.account_db_id})")

    async def _call_trading_method(
        self,
        method_name: str,
        base_kwargs: dict[str, Any],
        extra_kwargs: dict[str, Any] | None = None,
    ) -> Any:
        method = getattr(self._client.trading, method_name, None)
        if method is None:
            raise RuntimeError(f"cTrader trading method '{method_name}' is not available")

        merged_kwargs = dict(base_kwargs)
        if extra_kwargs:
            merged_kwargs.update(extra_kwargs)
        filtered_kwargs = _filter_method_kwargs(method, merged_kwargs)

        return await self._with_reconnect(method_name, lambda: method(**filtered_kwargs))

    # ── Live event handlers → WebSocket broadcast ────

    async def _on_position_update(self, position: Any) -> None:
        """Forward position update to WS clients."""
        try:
            data = _position_to_dict(position)
            data["account_db_id"] = self.account_db_id
            data["account_id"] = self.account_db_id
            await ws_manager.broadcast(WSEventType.TRADE_MODIFIED, data)
            await ws_manager.broadcast("position_updated", data)
        except Exception:
            logger.exception("Error broadcasting position update")

    async def _on_deal_update(self, deal: Any) -> None:
        """Forward deal (fill) event to WS clients and update DB."""
        try:
            data = {
                "deal_id": deal.deal_id,
                "position_id": deal.position_id,
                "symbol": deal.symbol_name,
                "side": deal.side,
                "volume": deal.volume,
                "price": deal.execution_price,
                "pnl": deal.pnl,
                "commission": deal.commission,
                "swap": deal.swap,
                "account_db_id": self.account_db_id,
            }

            # Update DB synchronously with event
            await self._update_trade_db(deal)

            # If PnL present it's a close — broadcast trade_closed
            if deal.pnl and deal.pnl != 0:
                await ws_manager.broadcast(WSEventType.TRADE_CLOSED, data)
            else:
                await ws_manager.broadcast(WSEventType.TRADE_OPENED, data)
        except Exception:
            logger.exception("Error broadcasting deal update")

    async def _update_trade_db(self, deal: Any) -> None:
        """Update Trade record in DB based on deal event."""
        from sqlalchemy import select
        from backend.models.db import Trade, TradeStatus
        from backend.models.session import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as db:
                # Find trade by broker position ID
                result = await db.execute(
                    select(Trade).where(
                        Trade.broker_position_id == str(deal.position_id)
                    )
                )
                trade = result.scalar_one_or_none()

                if not trade:
                    return

                # If closing deal (has PnL)
                if deal.pnl and deal.pnl != 0:
                    trade.status = TradeStatus.CLOSED
                    trade.close_time = getattr(deal, "execution_timestamp", None) or datetime.now(timezone.utc)
                    trade.pnl = deal.pnl
                    trade.commission = getattr(deal, "commission", 0)
                    trade.swap = getattr(deal, "swap", 0)
                    trade.close_price = deal.execution_price
                    logger.info("Trade #%d closed via deal event (PnL=%.2f)", trade.id, trade.pnl)
                
                # If opening/entry deal
                else:
                    # Optional: update entry price if slippage occurred
                    if not trade.entry_price or trade.entry_price != deal.execution_price:
                        trade.entry_price = deal.execution_price
                        logger.info("Trade #%d entry price updated to %.5f", trade.id, trade.entry_price)

                await db.commit()
        except Exception:
            logger.exception("Error updating DB from deal event")

    async def _on_order_update(self, order: Any) -> None:
        """Forward order update to WS clients."""
        try:
            data = {
                "order_id": order.id,
                "symbol": order.symbol_name,
                "side": order.side,
                "volume": order.volume,
                "status": order.status,
                "order_type": order.order_type,
                "account_db_id": self.account_db_id,
                "account_id": self.account_db_id,
            }
            await ws_manager.broadcast(WSEventType.ACCOUNT_UPDATE, data)
        except Exception:
            logger.exception("Error broadcasting order update")

    async def _on_exec_error(self, error: Any) -> None:
        """Forward execution error to WS clients."""
        try:
            data = {
                "error": str(error),
                "account_db_id": self.account_db_id,
            }
            await ws_manager.broadcast(WSEventType.ERROR, data)
        except Exception:
            logger.exception("Error broadcasting execution error")


# =====================================================================
#  Executor Manager (manages multiple executor instances)
# =====================================================================


class CTraderExecutorManager:
    """
    Registry of CTraderExecutor instances, keyed by account DB id.

    Usage:
        manager = CTraderExecutorManager()
        await manager.start_account(account_id, creds_dict)
        result = await manager.place_order(account_id, ...)
    """

    def __init__(self) -> None:
        self._executors: dict[int, CTraderExecutor] = {}

    async def start_account(
        self,
        account_db_id: int,
        credentials: dict[str, Any],
    ) -> None:
        """Start an executor for a given account."""
        if account_db_id in self._executors:
            logger.info("Executor for account %d already running", account_db_id)
            return

        def _get_cred(key: str, fallback: str) -> str:
            """
            Get credential for this account.

            Security rule: if the key is present in the account's credentials JSON,
            do NOT silently fall back to process-wide .env secrets.
            This avoids accidentally trading with env credentials when the UI submits
            empty strings/placeholders.

            We only fall back to .env when the key is absent entirely.
            """
            if key in credentials:
                val = credentials.get(key)
                if val is None:
                    return ""
                sval = str(val).strip()
                if sval.lower() in ("x", "string", "test", "undefined", "null"):
                    return ""
                return sval

            return str(fallback or "").strip()

        client_id = _get_cred("client_id", settings.CTRADER_CLIENT_ID)
        client_secret = _get_cred("client_secret", settings.CTRADER_CLIENT_SECRET)
        access_token = _get_cred("access_token", settings.CTRADER_ACCESS_TOKEN)

        # account_id: same rule as above (no silent fallback if key present)
        if "account_id" in credentials:
            raw_account_id = str(credentials.get("account_id") or "").strip()
            if raw_account_id.lower() in ("x", "string", "test", "undefined", "null", "999", "0"):
                raw_account_id = ""
        else:
            raw_account_id = str(settings.CTRADER_ACCOUNT_ID or "").strip()

        host_type = str(credentials.get("host_type") or settings.CTRADER_HOST_TYPE or "demo").strip()

        missing: list[str] = []
        if not client_id:
            missing.append("CTRADER_CLIENT_ID")
        if not client_secret:
            missing.append("CTRADER_CLIENT_SECRET")
        if not access_token:
            missing.append("CTRADER_ACCESS_TOKEN")
        if not raw_account_id:
            missing.append("CTRADER_ACCOUNT_ID")
        if missing:
            # Determine if we're using account credentials or .env
            using_account_creds = any(key in credentials for key in ["client_id", "client_secret", "access_token", "account_id"])
            source = "account credentials" if using_account_creds else ".env file"
            raise RuntimeError(
                f"Missing cTrader credentials in {source}: "
                + ", ".join(missing)
                + f". Provide them in the {'account credentials JSON' if using_account_creds else '.env file'}."
            )

        try:
            ctrader_account_id = int(raw_account_id)
        except Exception as exc:
            raise RuntimeError(
                f"Invalid CTRADER_ACCOUNT_ID/account_id (must be int): {raw_account_id!r}"
            ) from exc

        executor = CTraderExecutor(
            account_db_id,
            client_id=client_id,
            client_secret=client_secret,
            access_token=access_token,
            account_id=ctrader_account_id,
            host_type=host_type,
        )
        await executor.start()
        self._executors[account_db_id] = executor

    async def stop_account(self, account_db_id: int) -> None:
        executor = self._executors.pop(account_db_id, None)
        if executor:
            await executor.stop()

    async def stop_all(self) -> None:
        for account_id in list(self._executors.keys()):
            await self.stop_account(account_id)

    def get_executor(self, account_db_id: int) -> CTraderExecutor | None:
        return self._executors.get(account_db_id)

    async def get_client(self, account_db_id: int) -> Any:
        """Return the underlying CTraderClient for a specific account (if connected)."""
        ex = self.get_executor(account_db_id)
        if not ex or not ex.connected:
            return None
        return ex.get_client()

    def get_any_client(self) -> Any:
        """Return any connected CTraderClient (first available)."""
        for ex in self._executors.values():
            if ex and ex.connected:
                try:
                    return ex.get_client()
                except Exception:
                    continue
        return None

    @property
    def active_accounts(self) -> list[int]:
        return [aid for aid, ex in self._executors.items() if ex.connected]


# ── Module-level singleton ──

ctrader_manager = CTraderExecutorManager()


# =====================================================================
#  Helpers
# =====================================================================


def _position_to_dict(pos: Any) -> dict[str, Any]:
    """Convert a ctc Position to a plain dict."""
    position_id = str(pos.id)
    return {
        "broker_position_id": position_id,
        "position_id": position_id,
        "symbol": getattr(pos, "symbol_name", None),
        "side": pos.side,
        "volume": pos.volume,
        "entry_price": pos.entry_price,
        "current_price": getattr(pos, "current_price", None),
        "stop_loss": pos.stop_loss,
        "take_profit": pos.take_profit,
        "pnl_gross": getattr(pos, "pnl_gross_unrealized", 0),
        "pnl_net": getattr(pos, "pnl_net_unrealized", 0),
        "swap": getattr(pos, "swap", 0),
        "commission": getattr(pos, "commission", 0),
        "open_timestamp": getattr(pos, "open_timestamp", None),
    }


def _order_to_dict(order: Any) -> dict[str, Any]:
    order_id = str(getattr(order, "id", getattr(order, "order_id", "")))
    return {
        "order_id": order_id,
        "broker_order_id": order_id,
        "symbol": getattr(order, "symbol_name", getattr(order, "symbol", None)),
        "side": str(getattr(order, "side", "")),
        "volume": getattr(order, "volume", None),
        "status": str(getattr(order, "status", "")),
        "order_type": str(getattr(order, "order_type", "")),
        "limit_price": getattr(order, "limit_price", getattr(order, "price", None)),
        "stop_price": getattr(order, "stop_price", None),
        "stop_loss": getattr(order, "stop_loss", None),
        "take_profit": getattr(order, "take_profit", None),
        "time_in_force": str(getattr(order, "time_in_force", "")),
        "expiration": getattr(order, "expiration", None),
        "comment": getattr(order, "comment", None),
    }


def _quote_to_dict(symbol: str, quote: Any, account_db_id: int) -> dict[str, Any]:
    if isinstance(quote, dict):
        bid = quote.get("bid")
        ask = quote.get("ask")
        last = quote.get("last")
        spread = quote.get("spread")
    else:
        bid = getattr(quote, "bid", None)
        ask = getattr(quote, "ask", None)
        last = getattr(quote, "last", None)
        spread = getattr(quote, "spread", None)

    if spread is None and bid is not None and ask is not None:
        try:
            spread = float(ask) - float(bid)
        except Exception:
            spread = None

    return {
        "symbol": symbol,
        "bid": bid,
        "ask": ask,
        "last": last,
        "spread": spread,
        "account_id": account_db_id,
        "account_db_id": account_db_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def _volume_constraints_lots(symbol_info: Any) -> tuple[float | None, float | None, float | None]:
    """Best-effort extraction of volume constraints in lots.

    Different broker adapters / ctc versions may expose slightly different attribute names.
    We try, in order:
      1) symbol_info.volume_constraints_lots()
      2) protocol_volume_to_lots(min/max/step protocol volume)

    Returns (min_lots, max_lots, step_lots) where each may be None.
    """

    converter = getattr(symbol_info, "volume_constraints_lots", None)
    if callable(converter):
        try:
            min_lots, max_lots, step_lots = converter()
            return (
                float(min_lots) if min_lots is not None else None,
                float(max_lots) if max_lots is not None else None,
                float(step_lots) if step_lots is not None else None,
            )
        except Exception:
            pass

    lots_from_protocol = getattr(symbol_info, "protocol_volume_to_lots", None)
    if callable(lots_from_protocol):
        def _first_attr(*names: str):
            for name in names:
                if hasattr(symbol_info, name):
                    val = getattr(symbol_info, name)
                    if val is not None:
                        return val
            return None

        # Common attr names across ctc builds
        min_raw = _first_attr("min_volume", "minVolume", "min_volume_protocol", "min_volume_in_units")
        max_raw = _first_attr("max_volume", "maxVolume", "max_volume_protocol", "max_volume_in_units")
        step_raw = _first_attr("volume_step", "volumeStep", "volume_step_protocol", "volume_step_in_units")

        try:
            min_lots = float(lots_from_protocol(int(min_raw))) if min_raw is not None else None
            max_lots = float(lots_from_protocol(int(max_raw))) if max_raw is not None else None
            step_lots = float(lots_from_protocol(int(step_raw))) if step_raw is not None else None
            return (min_lots, max_lots, step_lots)
        except Exception:
            pass

    return (None, None, None)


def _normalize_lots_for_symbol(symbol_info: Any, requested_lots: float) -> tuple[float, dict[str, Any]]:
    """Normalize requested lots using symbol constraints.

    Primary path: use lot-based constraints derived from protocol constraints (minVolume/stepVolume).
    Fallback path: if we cannot derive lot constraints, normalize directly in *protocol volume units*
    (0.01 of a unit) using ProtoOASymbol.minVolume/maxVolume/stepVolume, then convert back to lots.

    This is important because some broker/ctc builds expose protocol constraints but do not expose
    conversion helpers consistently.
    """

    requested = float(requested_lots)
    if requested <= 0:
        requested = 0.00001



    min_lots, max_lots, step_lots = _volume_constraints_lots(symbol_info)

    # Prefer lot-based snapping when available
    normalized = requested
    if min_lots is not None:
        normalized = max(normalized, min_lots)
    if max_lots is not None:
        normalized = min(normalized, max_lots)

    if step_lots and step_lots > 0:
        base = min_lots or 0.0
        units = (Decimal(str(normalized)) - Decimal(str(base))) / Decimal(str(step_lots))
        snapped_units = units.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        snapped = Decimal(str(base)) + snapped_units * Decimal(str(step_lots))
        normalized = float(snapped)
        if min_lots is not None and normalized < min_lots:
            normalized = float(min_lots)
        if max_lots is not None and normalized > max_lots:
            normalized = float(max_lots)

    normalized = float(round(normalized, 8))

    # Build protocol volume + allow protocol-based fallback snapping
    to_protocol = getattr(symbol_info, "lots_to_protocol_volume", None)
    from_protocol = getattr(symbol_info, "protocol_volume_to_lots", None)

    def _first_attr(*names: str):
        for name in names:
            if hasattr(symbol_info, name):
                val = getattr(symbol_info, name)
                if val is not None:
                    return val
        return None

    min_proto = _first_attr("min_volume", "minVolume", "min_volume_protocol")
    max_proto = _first_attr("max_volume", "maxVolume", "max_volume_protocol")
    step_proto = _first_attr("volume_step", "stepVolume", "volumeStep", "volume_step_protocol")

    protocol_volume = None
    if callable(to_protocol):
        try:
            protocol_volume = int(to_protocol(normalized))
        except Exception:
            protocol_volume = None

    used_protocol_fallback = False
    if (min_lots is None or step_lots is None) and protocol_volume is not None and callable(from_protocol):
        # Snap in protocol units (cents = 0.01 of a unit)
        try:
            pv = int(protocol_volume)
            if min_proto is not None:
                pv = max(pv, int(min_proto))
            if max_proto is not None:
                pv = min(pv, int(max_proto))
            if step_proto is not None and int(step_proto) > 0:
                base = int(min_proto) if min_proto is not None else 0
                step = int(step_proto)
                units = (pv - base) / step
                snapped_units = int(Decimal(str(units)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                pv = base + snapped_units * step
                if min_proto is not None:
                    pv = max(pv, int(min_proto))
                if max_proto is not None:
                    pv = min(pv, int(max_proto))

            normalized = float(from_protocol(pv))
            protocol_volume = pv
            used_protocol_fallback = True

            # After protocol snapping, also recompute min/max/step lots for metadata if possible
            if min_lots is None and min_proto is not None:
                min_lots = float(from_protocol(int(min_proto)))
            if max_lots is None and max_proto is not None:
                max_lots = float(from_protocol(int(max_proto)))
            if step_lots is None and step_proto is not None:
                step_lots = float(from_protocol(int(step_proto)))
        except Exception:
            pass

    return normalized, {
        "requested_lots": requested_lots,
        "normalized_lots": normalized,
        "min_lots": min_lots,
        "max_lots": max_lots,
        "step_lots": step_lots,
        "protocol_volume": protocol_volume,
        "protocol_constraints": {
            "min": int(min_proto) if min_proto is not None else None,
            "max": int(max_proto) if max_proto is not None else None,
            "step": int(step_proto) if step_proto is not None else None,
        },
        "used_protocol_fallback": used_protocol_fallback,
    }


def _filter_method_kwargs(method: Any, kwargs: dict[str, Any]) -> dict[str, Any]:
    cleaned = {k: v for k, v in kwargs.items() if v is not None}
    try:
        signature = inspect.signature(method)
        allowed = set(signature.parameters.keys())
        return {k: v for k, v in cleaned.items() if k in allowed}
    except Exception:
        return cleaned


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        iso = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return None


def _parse_time_in_force(value: str | None) -> Any:
    if not value:
        return TimeInForce.GOOD_TILL_CANCEL
    key = value.strip().upper().replace("-", "_").replace(" ", "_")
    if not key:
        return TimeInForce.GOOD_TILL_CANCEL
    return getattr(TimeInForce, key, TimeInForce.GOOD_TILL_CANCEL)


def _is_non_blocking_risk_warning(warnings: Any) -> bool:
    """
    Detect internal validator calculation faults from the upstream ctc risk helper.
    These can manifest as warnings or exceptions. When detected we log and treat the
    validation as non-blocking because the broker will ultimately enforce the trade.
    """
    if not warnings:
        return False

    texts: list[str] = []
    if isinstance(warnings, list):
        texts = [str(w) for w in warnings]
    else:
        texts = [str(warnings)]

    joined = " | ".join(texts).lower()
    
    # Internal calculation errors - always non-blocking
    internal_errors = [
        "failed to calculate margin",
        "unsupported operand type",
        "repeatedcompositecontainer",
        "google._upb",
        "nonetype",
        "attributeerror",
        "typeerror",
        "keyerror",
        "indexerror",
        "valueerror",
        "protocol",
        "protobuf",
    ]
    
    for err in internal_errors:
        if err in joined:
            return True
    
    return False


