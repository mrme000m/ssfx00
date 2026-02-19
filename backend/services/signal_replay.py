"""Signal replay utilities.

These endpoints are currently “scaffolding” features: they should not crash the
app even if full replay/price-data support is not configured.

This file previously contained non-Python text (likely pasted tool output),
which prevented the FastAPI app from importing.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.db import Signal

logger = logging.getLogger(__name__)


class SignalReplayEngine:
    """Replays a parsed signal against historical price action.

    Current implementation stores a placeholder replay result so the API works
    without requiring an external market data provider.
    """

    def __init__(self, db: AsyncSession):
        self._db = db

    async def replay_signal(self, signal: Signal) -> dict:
        """Compute and persist a replay result for a signal."""

        now = datetime.now(timezone.utc)
        logger.info("Replay requested for signal_id=%s at %s", signal.id, now.isoformat())

        payload: dict
        try:
            payload = json.loads(signal.parsed_json) if signal.parsed_json else {}
            if not isinstance(payload, dict):
                payload = {}
        except Exception:
            payload = {}

        # Placeholder output: enables UI/API flow without market data integration.
        payload["replay_result"] = {
            "status": "not_implemented",
            "computed_at": now.isoformat(),
            "hit_tp": False,
            "hit_sl": False,
            "profit_pips": 0.0,
            "loss_pips": 0.0,
            "note": "Replay requires historical price data provider; not configured.",
        }

        signal.parsed_json = json.dumps(payload)
        await self._db.commit()
        await self._db.refresh(signal)

        return {
            "signal_id": signal.id,
            "ok": True,
            "replay_result": payload["replay_result"],
        }
