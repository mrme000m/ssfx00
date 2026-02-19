"""Signal verification service.

The API exposes `/signals/verify/{signal_id}`.

This module previously contained non-Python text (likely pasted tool output),
which prevented the app from importing.

Current implementation is intentionally minimal: it returns a deterministic
verification payload without calling external AI services.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from backend.models.db import Signal


class SignalVerifier:
    async def verify_signal(self, signal: Signal) -> dict[str, Any]:
        parsed: dict[str, Any] = {}
        if signal.parsed_json:
            try:
                parsed = json.loads(signal.parsed_json)
                if not isinstance(parsed, dict):
                    parsed = {}
            except Exception:
                parsed = {}

        now = datetime.now(timezone.utc).isoformat()
        symbol = parsed.get("symbol")
        direction = parsed.get("direction")

        # Placeholder result: the endpoint remains functional without Gemini.
        return {
            "signal_id": signal.id,
            "verified_at": now,
            "status": "not_implemented",
            "summary": "AI verification is not configured; returning basic checks only.",
            "checks": {
                "has_symbol": bool(symbol),
                "has_direction": bool(direction),
                "has_entry": bool(parsed.get("entry")),
                "has_sl": bool(parsed.get("sl")),
                "has_tp": bool(parsed.get("tp")),
            },
            "parsed": {
                "symbol": symbol,
                "direction": direction,
            },
        }
