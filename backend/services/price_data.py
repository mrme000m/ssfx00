"""Price data utilities (placeholder).

This repo has planned signal replay features that require historical price data.
If/when a provider is added (cTrader history, MT history, TradingView, etc.),
this module is a good home for that integration.

This file previously contained non-Python text and broke imports.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from backend.services.ctrader_executor import ctrader_manager


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class OHLCVBar:
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None


class PriceDataUnavailableError(RuntimeError):
    pass


class PriceDataService:
    async def get_current_price(self, symbol: str, account_id: int | None = None) -> dict[str, float | str | bool]:
        normalized_symbol = (symbol or "").strip().upper()
        if not normalized_symbol:
            raise PriceDataUnavailableError("Symbol is required")

        executor = None
        if account_id is not None:
            executor = ctrader_manager.get_executor(account_id)
        else:
            active_accounts = ctrader_manager.active_accounts
            if active_accounts:
                executor = ctrader_manager.get_executor(active_accounts[0])

        if executor and executor.connected and hasattr(executor, "get_quotes"):
            try:
                quotes = await executor.get_quotes([normalized_symbol])
                if quotes:
                    quote = quotes[0]
                    bid = float(quote.get("bid") or 0.0)
                    ask = float(quote.get("ask") or bid)
                    if bid > 0:
                        return {
                            "symbol": normalized_symbol,
                            "bid": bid,
                            "ask": ask,
                            "synthetic": False,
                        }
            except Exception as exc:
                logger.warning("Price fetch via executor failed for %s: %s", normalized_symbol, exc)

        logger.info("Using synthetic fallback current price for %s", normalized_symbol)
        return {
            "symbol": normalized_symbol,
            "bid": 1.0,
            "ask": 1.0,
            "synthetic": True,
        }


async def fetch_history(*args, **kwargs) -> list[OHLCVBar]:
    raise PriceDataUnavailableError("No price data provider configured")
