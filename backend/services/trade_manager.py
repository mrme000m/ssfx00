"""
Trade Manager — routing + risk engine + dedup + execution dispatch.

Receives parsed signals and:
  1. Looks up routing rules (channel → account list)
  2. Applies risk checks (max DD, max concurrent trades, dedup)
  3. Dispatches to the correct executor (cTrader or MetaAPI)
  4. Records Trade in DB and broadcasts via WebSocket
"""

from __future__ import annotations

import json
import logging
from uuid import uuid4
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.api.ws import ws_manager
from backend.core.config import settings
from backend.core.crypto import decode_credentials_payload, encrypt_credentials
from backend.schemas.ws_events import WSEventType
from backend.models.db import (
    Account,
    AccountType,
    Channel,
    RoutingRule,
    Signal,
    SignalStatus,
    Trade,
    TradeStatus,
)
from backend.models.session import AsyncSessionLocal
from backend.services.ctrader_executor import ctrader_manager
from backend.services.mt_executor import metaapi_manager
from backend.services.pip_calculator import PipValueCalculator
from backend.services.price_data import PriceDataService
from backend.services.symbol_metadata import (
    SymbolMetadataService,
    get_symbol_metadata_service,
)


def _decode_account_credentials(account: Account, db: AsyncSession | None = None) -> dict[str, Any]:
    """Decode credentials payload and encrypt on-disk when plain-text is detected."""
    raw = getattr(account, "credentials_json", "") or ""
    credentials, encrypted = decode_credentials_payload(raw)
    if not encrypted:
        account.credentials_json = encrypt_credentials(credentials)
        if db is not None:
            db.add(account)
    return credentials

logger = logging.getLogger(__name__)

# ── Dedup window (minutes) — signals with same symbol+direction within this window are skipped
DEDUP_WINDOW_MIN = 3

# ── Global instances for position sizing
_pip_calculator: PipValueCalculator | None = None
_price_service: PriceDataService | None = None


def _get_pip_calculator() -> PipValueCalculator:
    """Get or create global pip calculator instance."""
    global _pip_calculator
    if _pip_calculator is None:
        _pip_calculator = PipValueCalculator(price_fetcher=_fetch_exchange_rate)
    return _pip_calculator


def _get_price_service() -> PriceDataService:
    """Get or create global price service instance."""
    global _price_service
    if _price_service is None:
        _price_service = PriceDataService()
    return _price_service


# =====================================================================
#  PUBLIC API
# =====================================================================


async def process_signal(
    signal_id: int,
    parsed: dict[str, Any],
    trace_id: str | None = None,
) -> list[int]:
    """
    Route a parsed signal to the appropriate broker account(s),
    apply risk checks, and execute.

    Returns list of Trade IDs created.
    """
    trace_id = trace_id or f"auto-{signal_id}-{uuid4().hex[:8]}"
    symbol = parsed.get("symbol")
    direction = parsed.get("direction")

    logger.info(
        "[EXEC_TRACE %s] process_signal start signal_id=%s symbol=%s direction=%s parsed_keys=%s",
        trace_id,
        signal_id,
        symbol,
        direction,
        sorted(parsed.keys()),
    )

    if not symbol or not direction:
        logger.warning("Signal #%d has no symbol/direction — skipping", signal_id)
        return []

    async with AsyncSessionLocal() as db:
        # 1. Load the signal from DB
        signal = await db.get(Signal, signal_id)
        if not signal:
            logger.error("Signal #%d not found in DB", signal_id)
            return []

        # 2. Find routing rules for this signal's channel
        routes = await _get_active_routes(db, signal.channel_id)
        logger.info(
            "[EXEC_TRACE %s] active routes resolved signal_id=%s channel_id=%s routes=%s",
            trace_id,
            signal_id,
            signal.channel_id,
            [
                {
                    "route_id": route.id,
                    "account_id": route.account.id if route.account else None,
                    "account_label": route.account.label if route.account else None,
                    "account_type": (
                        route.account.type.value if route.account and isinstance(route.account.type, AccountType) else str(route.account.type)
                    ) if route.account else None,
                    "lot_multiplier_override": route.lot_multiplier_override,
                }
                for route in routes
            ],
        )
        if not routes:
            logger.info("No active routing rules for signal #%d (channel=%s)", signal_id, signal.channel_id)
            # Mark signal as SKIPPED if no routes
            signal.status = SignalStatus.SKIPPED
            signal.error_message = "No routing rules configured"
            await db.commit()
            await _broadcast_signal_update(signal)
            return []

        # 3. Risk checks
        # 3a. Dedup check — same symbol + direction within N minutes
        if await _is_duplicate(db, symbol, direction):
            logger.info(
                "Duplicate signal detected: %s %s within %d min — skipping",
                symbol, direction, DEDUP_WINDOW_MIN,
            )
            signal.status = SignalStatus.SKIPPED
            signal.error_message = f"Duplicate signal ({symbol} {direction}) within {DEDUP_WINDOW_MIN}min"
            await db.commit()
            await _broadcast_signal_update(signal)
            return []

        # 3b. Max daily drawdown check (global)
        if await _daily_drawdown_exceeded(db):
            logger.warning("Daily drawdown limit exceeded — skipping signal #%d", signal_id)
            signal.status = SignalStatus.SKIPPED
            signal.error_message = "Daily drawdown limit exceeded"
            await db.commit()
            await _broadcast_signal_update(signal)
            await ws_manager.broadcast(WSEventType.ERROR, {
                "message": "Daily drawdown limit exceeded — trading paused",
                "signal_id": signal_id,
            })
            return []

        # 3c. Max concurrent trades per symbol
        if await _max_concurrent_reached(db, symbol):
            logger.info(
                "Max concurrent trades for %s reached — skipping signal #%d",
                symbol, signal_id,
            )
            signal.status = SignalStatus.SKIPPED
            signal.error_message = f"Max concurrent trades for {symbol} reached"
            await db.commit()
            await _broadcast_signal_update(signal)
            return []

        # 4. Execute on each routed account
        trade_ids: list[int] = []
        execution_errors: list[str] = []
        for route in routes:
            account = route.account

            # Compute volume
            volume = await _compute_volume(parsed, route)
            logger.info(
                "[EXEC_TRACE %s] attempting account execution signal_id=%s account_id=%s account_label=%s symbol=%s direction=%s order_type=%s volume=%s entry=%s sl=%s tp1=%s",
                trace_id,
                signal_id,
                account.id if account else None,
                account.label if account else None,
                parsed.get("symbol"),
                parsed.get("direction"),
                parsed.get("order_type", "MARKET"),
                volume,
                parsed.get("entry"),
                parsed.get("sl"),
                parsed.get("tp1"),
            )

            try:
                trade_id = await _execute_on_account(
                    db=db,
                    signal=signal,
                    parsed=parsed,
                    account=account,
                    volume=volume,
                    route=route,
                    trace_id=trace_id,
                )
                if trade_id:
                    trade_ids.append(trade_id)
                else:
                    # _execute_on_account commits a Trade row with status=ERROR and error_message.
                    # Fetch that so the API returns a useful reason (executor disconnected, broker rejection, etc.).
                    last_err_result = await db.execute(
                        select(Trade.error_message)
                        .where(
                            Trade.signal_id == signal.id,
                            Trade.account_id == (account.id if account else None),
                        )
                        .order_by(Trade.id.desc())
                        .limit(1)
                    )
                    last_err = last_err_result.scalar_one_or_none()
                    if last_err:
                        execution_errors.append(f"{account.label}: {last_err}")
                    else:
                        execution_errors.append(f"{account.label}: execution failed")
            except Exception:
                logger.exception(
                    "Execution failed for signal #%d on account %d (%s)",
                    signal_id, account.id, account.label,
                )
                execution_errors.append(f"{account.label}: unexpected execution exception")

        # 5. Update signal status based on results
        if trade_ids:
            signal.status = SignalStatus.EXECUTED
        else:
            signal.status = SignalStatus.FAILED
            signal.error_message = "; ".join(execution_errors) if execution_errors else "All execution attempts failed"

        logger.info(
            "[EXEC_TRACE %s] process_signal completed signal_id=%s status=%s trade_ids=%s errors=%s",
            trace_id,
            signal_id,
            signal.status.value if isinstance(signal.status, SignalStatus) else signal.status,
            trade_ids,
            execution_errors,
        )

        await db.commit()
        await _broadcast_signal_update(signal)
        return trade_ids


async def close_trade(trade_id: int, volume: float | None = None) -> dict[str, Any]:
    """
    Close a specific trade (full or partial).
    Called from POST /trades/{id}/close.
    """
    async with AsyncSessionLocal() as db:
        trade = await db.get(Trade, trade_id)
        if not trade:
            return {"success": False, "error": "Trade not found"}
        if trade.status != TradeStatus.OPEN:
            return {"success": False, "error": f"Trade is {trade.status.value}, not open"}

        account = await db.get(Account, trade.account_id) if trade.account_id else None
        if not account:
            return {"success": False, "error": "Account not found"}

        broker_pos_id = trade.broker_position_id
        if not broker_pos_id:
            return {"success": False, "error": "No broker position ID"}

        result = await _close_on_broker(account, int(broker_pos_id), volume)

        if result.get("success"):
            trade.status = TradeStatus.CLOSED
            trade.close_time = datetime.now(timezone.utc)
            # PnL will be updated by event handlers or a refresh
            await db.commit()

            await ws_manager.broadcast(WSEventType.TRADE_CLOSED, {
                "trade_id": trade_id,
                "symbol": trade.symbol,
                "direction": trade.direction,
                "account_id": trade.account_id,
            })

        return result


async def execute_signal_manually(
    signal_id: int,
    account_id: int | None = None,
    overrides: dict[str, Any] | None = None,
    trace_id: str | None = None,
) -> dict[str, Any]:
    """
    Manually execute a signal (from POST /signals/{id}/execute).
    """
    exec_trace_id = trace_id or f"manual-{signal_id}-{uuid4().hex[:8]}"
    async with AsyncSessionLocal() as db:
        signal = await db.get(Signal, signal_id)
        if not signal:
            logger.warning("[EXEC_TRACE %s] execute_signal_manually signal not found", exec_trace_id)
            return {"success": False, "error": "Signal not found"}

        parsed = json.loads(signal.parsed_json) if signal.parsed_json else {}
        if overrides:
            parsed = _merge_signal_overrides(parsed, overrides)

        logger.info(
            "[EXEC_TRACE %s] execute_signal_manually start signal_id=%s account_id=%s signal_status=%s parsed=%s",
            exec_trace_id,
            signal_id,
            account_id,
            signal.status.value if isinstance(signal.status, SignalStatus) else signal.status,
            {
                "symbol": parsed.get("symbol"),
                "direction": parsed.get("direction"),
                "order_type": parsed.get("order_type", "MARKET"),
                "entry": parsed.get("entry"),
                "sl": parsed.get("sl"),
                "tp1": parsed.get("tp1"),
                "volume": parsed.get("volume"),
            },
        )

        if not parsed.get("symbol"):
            logger.warning("[EXEC_TRACE %s] signal missing parsed symbol", exec_trace_id)
            return {"success": False, "error": "Signal not parsed"}

        if account_id:
            # Execute on specific account
            account = await db.get(Account, account_id)
            if not account:
                logger.warning("[EXEC_TRACE %s] selected account not found account_id=%s", exec_trace_id, account_id)
                return {"success": False, "error": "Account not found"}

            volume = await _compute_volume_simple(parsed)
            logger.info(
                "[EXEC_TRACE %s] executing on selected account account_id=%s account_label=%s account_type=%s volume=%s",
                exec_trace_id,
                account.id,
                account.label,
                account.type.value if isinstance(account.type, AccountType) else account.type,
                volume,
            )
            trade_id = await _execute_on_account(
                db=db,
                signal=signal,
                parsed=parsed,
                account=account,
                volume=volume,
                route=None,
                trace_id=exec_trace_id,
            )
            if trade_id:
                signal.status = SignalStatus.EXECUTED
                signal.error_message = None
                await db.commit()
                await _broadcast_signal_update(signal)
                logger.info("[EXEC_TRACE %s] manual execution succeeded trade_id=%s", exec_trace_id, trade_id)
                return {"success": True, "trade_id": trade_id}
            else:
                # Refresh from DB to get the error message if it was updated in a sub-transaction or separate flush
                # But since we committed the failed trade in _execute_on_account, 
                # we should manually fetch the last trade error if needed or rely on _execute_on_account's return value.
                # Let's just set the error on signal here.
                signal.status = SignalStatus.FAILED
                # Attempt to get the error message from the failed trade record
                trade_result = await db.execute(
                    select(Trade.error_message)
                    .where(Trade.signal_id == signal.id)
                    .order_by(Trade.id.desc())
                    .limit(1)
                )
                last_error = trade_result.scalar_one_or_none()
                signal.error_message = last_error or "Manual execution failed"
                await db.commit()
                await _broadcast_signal_update(signal)
                logger.error(
                    "[EXEC_TRACE %s] manual execution failed account_id=%s signal_error=%s",
                    exec_trace_id,
                    account_id,
                    signal.error_message,
                )
                return {"success": False, "error": signal.error_message}
        else:
            # Use routing rules
            logger.info("[EXEC_TRACE %s] manual execution using routing rules", exec_trace_id)
            trade_ids = await process_signal(signal_id, parsed, trace_id=exec_trace_id)
            if trade_ids:
                logger.info("[EXEC_TRACE %s] routed manual execution succeeded trade_ids=%s", exec_trace_id, trade_ids)
                return {"success": True, "trade_ids": trade_ids}

            await db.refresh(signal)
            logger.error(
                "[EXEC_TRACE %s] routed manual execution failed signal_error=%s",
                exec_trace_id,
                signal.error_message,
            )
            return {
                "success": False,
                "trade_ids": [],
                "error": signal.error_message or "All execution attempts failed",
            }


async def preview_signal_execution(
    signal_id: int,
    account_id: int | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Build a non-persistent execution preview for a signal.
    Returns routed multi-account trade candidates and readiness warnings.
    """
    async with AsyncSessionLocal() as db:
        signal = await db.get(Signal, signal_id)
        if not signal:
            return {"success": False, "error": "Signal not found"}

        parsed = json.loads(signal.parsed_json) if signal.parsed_json else {}
        if overrides:
            parsed = _merge_signal_overrides(parsed, overrides)

        symbol = parsed.get("symbol")
        direction = parsed.get("direction")
        if not symbol or not direction:
            return {
                "success": True,
                "signal_id": signal_id,
                "channel_name": signal.channel_name,
                "trades": [],
                "total_trades": 0,
                "warning": "Signal is not parsed with symbol/direction yet",
            }

        duplicate_block = await _is_duplicate(db, symbol, direction)
        concurrent_count = await _open_trade_count_for_symbol(db, symbol)
        max_concurrent = settings.MAX_CONCURRENT_TRADES
        concurrent_block = concurrent_count >= max_concurrent
        drawdown_block = await _daily_drawdown_exceeded(db)

        risk_checks = {
            "duplicate_window": {
                "blocked": duplicate_block,
                "window_min": DEDUP_WINDOW_MIN,
                "message": (
                    f"Duplicate signal for {symbol} {direction} detected within {DEDUP_WINDOW_MIN} min"
                    if duplicate_block
                    else "No duplicate detected in dedup window"
                ),
            },
            "max_concurrent": {
                "blocked": concurrent_block,
                "open_count": concurrent_count,
                "limit": max_concurrent,
                "symbol": symbol,
                "message": (
                    f"Open trades for {symbol}: {concurrent_count}/{max_concurrent} (limit reached)"
                    if concurrent_block
                    else f"Open trades for {symbol}: {concurrent_count}/{max_concurrent}"
                ),
            },
            "drawdown_gate": {
                "blocked": drawdown_block,
                "limit_percent": settings.MAX_DAILY_DRAWDOWN_PERCENT,
                "message": (
                    f"Daily drawdown gate would block execution (limit {settings.MAX_DAILY_DRAWDOWN_PERCENT:.2f}%)"
                    if drawdown_block
                    else "Daily drawdown gate clear"
                ),
            },
        }
        would_block = duplicate_block or concurrent_block or drawdown_block
        blocked_reasons: list[str] = []
        if duplicate_block:
            blocked_reasons.append(risk_checks["duplicate_window"]["message"])
        if concurrent_block:
            blocked_reasons.append(risk_checks["max_concurrent"]["message"])
        if drawdown_block:
            blocked_reasons.append(risk_checks["drawdown_gate"]["message"])

        trade_candidates: list[dict[str, Any]] = []

        if account_id is not None:
            account = await db.get(Account, account_id)
            if not account:
                return {"success": False, "error": "Account not found"}
            if not account.is_active:
                return {"success": False, "error": "Selected account is not active"}

            volume = await _compute_volume_simple(parsed)
            trade_candidates.append(_build_trade_preview(account, parsed, volume))
        else:
            routes = await _get_active_routes(db, signal.channel_id)
            if not routes:
                return {
                    "success": True,
                    "signal_id": signal_id,
                    "channel_name": signal.channel_name,
                    "trades": [],
                    "total_trades": 0,
                    "warning": "No active routing rules configured for this signal channel",
                }

            for route in routes:
                account = route.account
                if not account:
                    continue
                volume = await _compute_volume(parsed, route)
                trade_candidates.append(_build_trade_preview(account, parsed, volume))

        warning: str | None = None
        if trade_candidates and not any(item.get("executor_connected") for item in trade_candidates):
            warning = "No broker executors are currently connected for the previewed account(s)"

        if would_block:
            risk_warning = "Would be blocked by risk checks: " + "; ".join(blocked_reasons)
            warning = f"{warning} | {risk_warning}" if warning else risk_warning

        for item in trade_candidates:
            if would_block:
                item["can_execute"] = False
                existing_reason = item.get("reason")
                risk_reason = "; ".join(blocked_reasons)
                item["reason"] = f"{existing_reason}; {risk_reason}" if existing_reason else risk_reason

        return {
            "success": True,
            "signal_id": signal_id,
            "channel_name": signal.channel_name,
            "trades": trade_candidates,
            "total_trades": len(trade_candidates),
            "warning": warning,
            "risk_checks": {
                **risk_checks,
                "would_block": would_block,
            },
        }


# =====================================================================
#  INTERNAL — routing, risk, execution
# =====================================================================


async def _get_active_routes(
    db: AsyncSession,
    channel_id: int | None,
) -> list[RoutingRule]:
    """Get enabled routing rules for a channel, with account and channel loaded."""
    if channel_id is None:
        return []

    result = await db.execute(
        select(RoutingRule)
        .options(selectinload(RoutingRule.account))
        .options(selectinload(RoutingRule.channel))  # Eagerly load channel to avoid lazy loading
        .where(
            and_(
                RoutingRule.channel_id == channel_id,
                RoutingRule.is_enabled == True,  # noqa: E712
            )
        )
    )
    rules = list(result.scalars().all())

    # Filter to active accounts only
    return [r for r in rules if r.account and r.account.is_active]


async def _is_duplicate(db: AsyncSession, symbol: str, direction: str) -> bool:
    """Check if the same signal was already processed recently."""
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=DEDUP_WINDOW_MIN)
    result = await db.execute(
        select(func.count(Trade.id)).where(
            and_(
                Trade.symbol == symbol,
                Trade.direction == direction,
                Trade.status.in_([TradeStatus.PENDING, TradeStatus.OPEN]),
                Trade.open_time >= cutoff,
            )
        )
    )
    count = result.scalar() or 0
    return count > 0


async def _daily_drawdown_exceeded(db: AsyncSession) -> bool:
    """Check if total losses today exceed MAX_DAILY_DRAWDOWN_PERCENT of total balance."""
    today_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)

    # Sum losses from closed trades today
    result = await db.execute(
        select(func.sum(Trade.pnl)).where(
            and_(
                Trade.close_time >= today_start,
                Trade.pnl < 0,
            )
        )
    )
    total_loss = abs(result.scalar() or 0)

    # Get total balance across accounts
    result = await db.execute(select(func.sum(Account.balance)))
    total_balance = result.scalar() or 0

    if total_balance <= 0:
        return False  # Can't compute DD without balance

    dd_percent = (total_loss / total_balance) * 100
    max_dd = settings.MAX_DAILY_DRAWDOWN_PERCENT

    if dd_percent >= max_dd:
        logger.warning(
            "Daily DD: %.2f%% (limit: %.2f%%) — loss=$%.2f / balance=$%.2f",
            dd_percent, max_dd, total_loss, total_balance,
        )
        return True
    return False


async def _max_concurrent_reached(db: AsyncSession, symbol: str) -> bool:
    """Check if max concurrent trades per symbol is reached."""
    result = await db.execute(
        select(func.count(Trade.id)).where(
            and_(
                Trade.symbol == symbol,
                Trade.status.in_([TradeStatus.PENDING, TradeStatus.OPEN]),
            )
        )
    )
    count = result.scalar() or 0
    return count >= settings.MAX_CONCURRENT_TRADES


async def _open_trade_count_for_symbol(db: AsyncSession, symbol: str) -> int:
    """Return current number of active trades for a symbol (pending + open)."""
    result = await db.execute(
        select(func.count(Trade.id)).where(
            and_(
                Trade.symbol == symbol,
                Trade.status.in_([TradeStatus.PENDING, TradeStatus.OPEN]),
            )
        )
    )
    return int(result.scalar() or 0)


async def _compute_volume(parsed: dict[str, Any], route: RoutingRule) -> float:
    """
    Compute trade volume based on routing config and channel lot multiplier.
    
    Now supports dynamic position sizing based on risk parameters!
    """
    override_volume = _to_positive_float(parsed.get("volume"))
    if override_volume is not None:
        # Allow smaller lot sizes if requested by override
        return round(override_volume, 8)

    # Check if dynamic sizing is enabled (can be set per account or globally)
    account = route.account
    use_dynamic_sizing = False
    
    if account:
        creds = _decode_account_credentials(account, db)
        use_dynamic_sizing = bool(creds.get("use_dynamic_sizing", account.use_dynamic_sizing))
    
    # If dynamic sizing enabled and we have required data, calculate
    if use_dynamic_sizing:
        try:
            calculated = await _calculate_dynamic_volume(parsed, account, db)
            if calculated > 0:
                logger.info(
                    "Dynamic sizing calculated %.4f lots for %s (account: %s)",
                    calculated, parsed.get("symbol"), account.label if account else "unknown"
                )
                return calculated
        except Exception as e:
            logger.warning("Dynamic volume calculation failed, falling back to fixed: %s", e)
    
    # Fallback to fixed lot sizing
    base_volume = 0.01  # Default 0.01 lots (micro lot)

    # Channel lot multiplier
    if route.channel and hasattr(route.channel, "lot_multiplier"):
        base_volume *= route.channel.lot_multiplier

    # Route-level override
    if route.lot_multiplier_override is not None:
        base_volume = 0.01 * route.lot_multiplier_override

    # Allow smaller lots but keep it sane
    return max(0.00001, round(base_volume, 8))


async def _compute_volume_simple(parsed: dict[str, Any]) -> float:
    """Simple volume for manual execution (no routing rule context)."""
    override_volume = _to_positive_float(parsed.get("volume"))
    if override_volume is not None:
        return round(override_volume, 8)
    return 0.01


def _merge_signal_overrides(parsed: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    """Merge user-confirmed execution overrides into parsed signal payload."""
    merged = dict(parsed)

    symbol = overrides.get("symbol")
    if symbol:
        merged["symbol"] = str(symbol).strip().upper()

    direction = overrides.get("direction")
    if direction:
        merged["direction"] = str(direction).strip().upper()

    for key in ("entry", "sl", "tp1", "tp2", "tp3", "volume"):
        if key in overrides:
            merged[key] = _to_optional_float(overrides.get(key))

    if "order_type" in overrides and overrides.get("order_type"):
        merged["order_type"] = str(overrides.get("order_type")).strip().upper()

    return merged


def _to_optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_positive_float(value: Any) -> float | None:
    parsed = _to_optional_float(value)
    if parsed is None or parsed <= 0:
        return None
    return parsed


async def _calculate_dynamic_volume(parsed: dict[str, Any], account: Account, db: AsyncSession | None = None) -> float:
    """
    Calculate position size dynamically based on risk parameters.
    
    Args:
        parsed: Parsed signal data
        account: Trading account
        
    Returns:
        Calculated lot size (minimum 0.00001)
    """
    # Get risk parameters from account
    credentials = _decode_account_credentials(account, db)
    # Prefer live account snapshot fields, then explicit credentials override
    account_equity = float(account.equity or account.balance or credentials.get("initial_balance", 10000.0))
    account_currency = str(account.currency or credentials.get("account_currency", "USD"))

    # Prefer per-account risk settings columns, allow credentials overrides
    risk_percent = float(credentials.get("risk_percent", account.risk_per_trade_percent or settings.MAX_RISK_PERCENT))
    
    # Get signal data
    symbol = parsed.get("symbol")
    entry = parsed.get("entry")
    sl = parsed.get("sl")
    
    if not symbol or not entry or not sl:
        logger.warning("Missing required data for dynamic sizing: symbol=%s, entry=%s, sl=%s", symbol, entry, sl)
        return 0.01
    
    try:
        # Calculate pip value
        pip_calculator = _get_pip_calculator()
        pip_value_result = await pip_calculator.calculate_pip_value(
            symbol=symbol,
            account_currency=account_currency,
            current_price=entry,
            account_id=account.id
        )

        
        # Calculate stop loss distance in pips
        sl_distance_pips = abs(entry - sl) / pip_value_result.pip_size
        
        if sl_distance_pips == 0:
            logger.warning("Stop loss distance is 0 pips")
            return 0.01
        
        # Calculate position size
        position_calc = pip_calculator.calculate_position_size_from_risk(
            account_equity=account_equity,
            risk_percent=risk_percent,
            stop_loss_pips=sl_distance_pips,
            pip_value_per_lot=pip_value_result.pip_value_per_lot,
            account_currency=account_currency
        )
        
        calculated_lots = position_calc["position_size_lots"]
        # Allow smaller lot sizes for symbols with huge contract sizes
        return max(0.00001, round(calculated_lots, 8))
        
    except Exception as e:
        logger.error("Error in dynamic volume calculation: %s", e)
        return 0.01


async def _fetch_exchange_rate(from_currency: str, to_currency: str) -> float:
    """Fetch exchange rate for currency conversion (used by pip calculator)."""
    try:
        price_service = _get_price_service()
        symbol = f"{from_currency}{to_currency}"
        price_data = await price_service.get_current_price(symbol)
        return price_data.get("bid", 1.0)
    except Exception as e:
        logger.warning("Could not fetch exchange rate %s/%s: %s", from_currency, to_currency, e)
        # Fallback rates
        common_rates = {
            ("USD", "EUR"): 0.92,
            ("EUR", "USD"): 1.09,
            ("USD", "GBP"): 0.79,
            ("GBP", "USD"): 1.27,
        }
        return common_rates.get((from_currency, to_currency), 1.0)


def _build_trade_preview(account: Account, parsed: dict[str, Any], volume: float) -> dict[str, Any]:
    executor_connected = False
    if account.type == AccountType.CTRADER:
        executor = ctrader_manager.get_executor(account.id)
        executor_connected = bool(executor and executor.connected)
    elif account.type in (AccountType.MT4, AccountType.MT5):
        executor = metaapi_manager.get_executor(account.id)
        executor_connected = bool(executor and executor.connected)

    return {
        "account_id": account.id,
        "account_label": account.label,
        "broker_type": account.type.value if isinstance(account.type, AccountType) else str(account.type),
        "symbol": parsed.get("symbol"),
        "direction": parsed.get("direction"),
        "order_type": parsed.get("order_type", "MARKET"),
        "volume": volume,
        "entry_price": parsed.get("entry"),
        "sl": parsed.get("sl"),
        "tp1": parsed.get("tp1"),
        "tp2": parsed.get("tp2"),
        "tp3": parsed.get("tp3"),
        "executor_connected": executor_connected,
        "can_execute": executor_connected,
        "reason": None if executor_connected else "Executor not connected",
    }


async def _execute_on_account(
    *,
    db: AsyncSession,
    signal: Signal,
    parsed: dict[str, Any],
    account: Account,
    volume: float,
    route: RoutingRule | None,
    trace_id: str | None = None,
) -> int | None:
    """
    Execute a signal on one broker account.
    Creates a Trade record and dispatches to the correct executor.
    Returns the Trade ID on success, None on failure.
    """
    symbol = parsed["symbol"]
    direction = parsed["direction"]
    entry = parsed.get("entry")
    sl = parsed.get("sl")
    tp1 = parsed.get("tp1")
    order_type = parsed.get("order_type", "MARKET")
    comment = f"TG-COPIER signal #{signal.id}"
    exec_trace_id = trace_id or f"trade-{signal.id}-{account.id}-{uuid4().hex[:8]}"

    logger.info(
        "[EXEC_TRACE %s] _execute_on_account start signal_id=%s account_id=%s account_label=%s account_type=%s symbol=%s direction=%s order_type=%s volume=%s entry=%s sl=%s tp1=%s route_id=%s",
        exec_trace_id,
        signal.id,
        account.id,
        account.label,
        account.type.value if isinstance(account.type, AccountType) else account.type,
        symbol,
        direction,
        order_type,
        volume,
        entry,
        sl,
        tp1,
        route.id if route else None,
    )

    # Create Trade record (status=PENDING, awaiting broker confirmation)
    trade = Trade(
        signal_id=signal.id,
        account_id=account.id,
        symbol=symbol,
        direction=direction,
        volume=volume,
        entry_price=entry,
        stop_loss=sl,
        take_profit=tp1,
        open_time=datetime.now(timezone.utc),
        status=TradeStatus.PENDING,
        comment=comment,
    )
    db.add(trade)
    await db.flush()
    await db.refresh(trade)

    # Use broker-mapped symbol if available (e.g. "XAUUSD" -> "XAUUSD.m")
    # This prevents execution errors when broker names differ from canonical names.
    from backend.models.db import SymbolInfo
    stmt_sym = select(SymbolInfo.broker_symbol).where(
        and_(SymbolInfo.account_id == account.id, SymbolInfo.symbol == symbol.upper())
    )
    res_sym = await db.execute(stmt_sym)
    broker_symbol = res_sym.scalar_one_or_none()
    
    execution_symbol = broker_symbol or symbol
    if broker_symbol and broker_symbol != symbol:
        logger.info(
            "[EXEC_TRACE %s] using broker-mapped symbol %s -> %s",
            exec_trace_id, symbol, broker_symbol
        )

    logger.info(
        "[EXEC_TRACE %s] trade row created trade_id=%s status=%s",
        exec_trace_id,
        trade.id,
        trade.status.value if isinstance(trade.status, TradeStatus) else trade.status,
    )

    # Dispatch to correct executor
    result: dict[str, Any] = {"success": False, "error": "No executor available"}

    if account.type == AccountType.CTRADER:
        executor = ctrader_manager.get_executor(account.id)
        logger.info(
            "[EXEC_TRACE %s] dispatching to cTrader executor account_id=%s connected=%s",
            exec_trace_id,
            account.id,
            bool(executor and executor.connected),
        )
        if executor and executor.connected:
            result = await executor.place_order(
                symbol=execution_symbol,
                direction=direction,
                volume=volume,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp1,
                order_type=order_type,
                comment=comment,
            )
        else:
            result = {"success": False, "error": "cTrader executor not connected"}

    elif account.type in (AccountType.MT4, AccountType.MT5):
        executor = metaapi_manager.get_executor(account.id)
        logger.info(
            "[EXEC_TRACE %s] dispatching to MetaAPI executor account_id=%s connected=%s",
            exec_trace_id,
            account.id,
            bool(executor and executor.connected),
        )
        if executor and executor.connected:
            result = await executor.place_order(
                symbol=execution_symbol,
                direction=direction,
                volume=volume,
                entry_price=entry,
                stop_loss=sl,
                take_profit=tp1,
                order_type=order_type,
                comment=comment,
            )
        else:
            result = {"success": False, "error": "MetaAPI executor not connected"}

    else:
        result = {"success": False, "error": f"Unknown account type: {account.type}"}

    logger.info(
        "[EXEC_TRACE %s] broker execution result trade_id=%s success=%s broker_position_id=%s error=%s payload=%s",
        exec_trace_id,
        trade.id,
        result.get("success"),
        result.get("broker_position_id"),
        result.get("error"),
        result,
    )

    # Update trade record with result
    if result.get("success"):
        normalized_volume = _to_positive_float(result.get("normalized_volume"))
        executed_volume = normalized_volume if normalized_volume is not None else volume
        trade.volume = executed_volume
        trade.broker_position_id = result.get("broker_position_id")
        trade.status = TradeStatus.OPEN
        if result.get("entry_price"):
            trade.entry_price = result["entry_price"]

        logger.info(
            "[EXEC_TRACE %s] Trade #%d opened: %s %s %.2f lots on %s (broker_pos=%s)",
            exec_trace_id,
            trade.id, symbol, direction, executed_volume, account.label,
            trade.broker_position_id,
        )

        await db.commit()

        # Broadcast trade opened after commit so frontend refetch sees committed row
        await ws_manager.broadcast(WSEventType.TRADE_OPENED, {
            "trade_id": trade.id,
            "signal_id": signal.id,
            "symbol": symbol,
            "direction": direction,
            "volume": executed_volume,
            "entry_price": trade.entry_price,
            "stop_loss": sl,
            "take_profit": tp1,
            "account_id": account.id,
            "account_label": account.label,
            "broker_position_id": trade.broker_position_id,
        })
    else:
        trade.status = TradeStatus.ERROR
        trade.error_message = result.get("error", "Unknown error")
        logger.error(
            "[EXEC_TRACE %s] Trade #%d failed on %s: %s",
            exec_trace_id,
            trade.id, account.label, trade.error_message,
        )

        # Commit the trade record even if it failed, so it shows up in history/logs
        await db.commit()

        await ws_manager.broadcast(WSEventType.ERROR, {
            "message": f"Trade execution failed: {trade.error_message}",
            "signal_id": signal.id,
            "account_id": account.id,
        })
        return None

    return trade.id


async def _close_on_broker(
    account: Account,
    broker_position_id: int,
    volume: float | None,
) -> dict[str, Any]:
    """Close a position on the correct broker."""
    if account.type == AccountType.CTRADER:
        executor = ctrader_manager.get_executor(account.id)
        if executor and executor.connected:
            return await executor.close_trade(broker_position_id, volume)
    elif account.type in (AccountType.MT4, AccountType.MT5):
        executor = metaapi_manager.get_executor(account.id)
        if executor and executor.connected:
            return await executor.close_trade(broker_position_id, volume)

    return {"success": False, "error": "Executor not connected"}


async def _broadcast_signal_update(signal: Signal) -> None:
    """Broadcast latest signal lifecycle state to realtime clients."""
    parsed: dict[str, Any] | None = None
    if signal.parsed_json:
        try:
            parsed = json.loads(signal.parsed_json)
        except Exception:
            parsed = None

    await ws_manager.broadcast(
        WSEventType.SIGNAL_UPDATED,
        {
            "id": signal.id,
            "channel_id": signal.channel_id,
            "channel_name": signal.channel_name,
            "received_at": signal.received_at.isoformat() if signal.received_at else None,
            "raw_text": signal.raw_text,
            "parsed_json": parsed,
            "status": signal.status.value if isinstance(signal.status, SignalStatus) else str(signal.status),
            "confidence": signal.confidence,
            "error_message": signal.error_message,
        },
    )


# =====================================================================
#  Account info refresh (called periodically or on demand)
# =====================================================================


async def sync_symbol_info(account_id: int, symbols: list[str] | None = None) -> None:
    """
    Fetch detailed symbol specifications from the broker and persist to the database.
    
    Uses SymbolMetadataService to ensure consistent handling of symbol properties.
    All values are fetched from the broker and cached in PostgreSQL.
    """
    if symbols is None:
        symbols = ["EURUSD", "GBPUSD", "USDJPY", "AUDUSD", "XAUUSD", "XAGUSD", "BTCUSD", "ETHUSD", "US30", "NAS100"]

    # Use SymbolMetadataService for consistent symbol handling
    metadata_service = get_symbol_metadata_service()
    
    for symbol in symbols:
        try:
            # This will fetch from broker and cache in database
            metadata = await metadata_service.refresh_symbol_metadata(symbol, account_id)
            logger.info(
                "Synced symbol info for %s on account %d (source: %s)",
                symbol, account_id, metadata.source
            )
        except Exception as e:
            logger.error("Error syncing symbol %s for account %d: %s", symbol, account_id, e)


async def refresh_account_balances() -> None:
    """
    Refresh balance/equity/margin AND reconcile open positions for all connected broker accounts.
    """
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(Account).where(Account.is_active == True))  # noqa: E712
        accounts = list(result.scalars().all())

        for account in accounts:
            try:
                # 1. Get Executor
                executor = None
                if account.type == AccountType.CTRADER:
                    executor = ctrader_manager.get_executor(account.id)
                elif account.type in (AccountType.MT4, AccountType.MT5):
                    executor = metaapi_manager.get_executor(account.id)
                
                if not executor or not executor.connected:
                    continue

                # 2. Refresh Account Info
                info = await executor.get_account_info()
                if info:
                    account.balance = info.get("balance")
                    account.equity = info.get("equity")
                    account.margin = info.get("margin")
                    account.free_margin = info.get("free_margin")
                    if info.get("currency"):
                        account.currency = info["currency"]

                    await ws_manager.broadcast(WSEventType.ACCOUNT_UPDATE, {
                        "account_id": account.id,
                        "account_db_id": account.id,
                        "label": account.label,
                        "balance": account.balance,
                        "equity": account.equity,
                        "margin": account.margin,
                        "free_margin": account.free_margin,
                        "currency": account.currency,
                        "leverage": info.get("leverage"),
                    })

                # 3. Reconcile Positions
                # Fetch all open positions from broker
                broker_positions = await executor.get_positions()
                broker_pos_ids = {
                    str(p.get("broker_position_id") or p.get("position_id"))
                    for p in broker_positions
                    if p.get("broker_position_id") or p.get("position_id")
                }
                reconciled_closed_trade_ids: list[int] = []

                # Fetch all OPEN trades for this account from DB
                db_trades_result = await db.execute(
                    select(Trade).where(
                        and_(
                            Trade.account_id == account.id,
                            Trade.status.in_([TradeStatus.PENDING, TradeStatus.OPEN]),
                        )
                    )
                )
                db_trades = list(db_trades_result.scalars().all())

                for trade in db_trades:
                    if not trade.broker_position_id:
                        continue
                    
                    # If DB trade is OPEN but not in broker positions -> It closed externally
                    if str(trade.broker_position_id) not in broker_pos_ids:
                        logger.info(
                            "Reconciliation: Trade #%d (broker_id=%s) not found in broker positions. Marking CLOSED.",
                            trade.id, trade.broker_position_id,
                        )
                        trade.status = TradeStatus.CLOSED
                        trade.close_time = datetime.now(timezone.utc)
                        trade.comment = (trade.comment or "") + " [Auto-closed via reconciliation]"
                        reconciled_closed_trade_ids.append(trade.id)
                        
                        await ws_manager.broadcast(WSEventType.TRADE_CLOSED, {
                            "trade_id": trade.id,
                            "symbol": trade.symbol,
                            "direction": trade.direction,
                            "account_id": trade.account_id,
                            "reason": "reconciliation_missing",
                        })

                await ws_manager.broadcast(WSEventType.POSITIONS_RECONCILED, {
                    "account_id": account.id,
                    "account_db_id": account.id,
                    "positions": broker_positions,
                    "positions_count": len(broker_positions),
                    "closed_trade_ids": reconciled_closed_trade_ids,
                })

            except Exception:
                logger.exception("Error refreshing account %d (%s)", account.id, account.label)

        await db.commit()
