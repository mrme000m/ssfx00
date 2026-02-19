"""Symbol diagnostics endpoints.

Provides raw symbol constraint + expected margin inspection to debug volume/margin issues
(like NOT_ENOUGH_MONEY when volume is below broker minimum or margin estimation is wrong).

Mounted under /execution via backend/api/execution.py import.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.deps import require_auth
from backend.models.db import Account, AccountType
from backend.models.session import get_db
from backend.services.ctrader_executor import ctrader_manager

router = APIRouter(prefix="/execution", tags=["execution"], dependencies=[Depends(require_auth)])


@router.get("/{account_id}/symbols/{symbol}/diagnostics")
async def symbol_diagnostics(
    account_id: int,
    symbol: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    account = await db.get(Account, account_id)
    if not account:
        raise HTTPException(status_code=404, detail="Account not found")
    if not account.is_active:
        raise HTTPException(status_code=400, detail="Account is not active")
    if account.type != AccountType.CTRADER:
        raise HTTPException(status_code=400, detail="Diagnostics currently supported for cTrader accounts only")

    executor = ctrader_manager.get_executor(account.id)
    if not executor or not executor.connected:
        raise HTTPException(status_code=503, detail="Broker executor not connected")

    sym = symbol.strip().upper()

    # Raw symbol object (ctc model)
    raw_sym = await executor._with_reconnect("get_symbol", lambda: executor._client.symbols.get_symbol(sym))
    if not raw_sym:
        raise HTTPException(status_code=404, detail=f"Symbol not found: {sym}")

    symbol_info = await executor.get_symbol_info(sym)

    # Expected margin snapshots (best-effort)
    volumes_to_test = [0.01, 0.1, 1.0]
    expected_margins: list[dict[str, Any]] = []
    for v in volumes_to_test:
        try:
            m = await executor._client.risk.get_expected_margin(sym, v)
            expected_margins.append(
                {
                    "lots": v,
                    "raw_type": type(m).__name__,
                    "raw_dict": {k: getattr(m, k) for k in dir(m) if not k.startswith('_') and k in ("margin", "buy_margin", "sell_margin", "money_digits", "moneyDigits")},
                    "margin": getattr(m, "margin", None),
                    "buy_margin": getattr(m, "buy_margin", None),
                    "sell_margin": getattr(m, "sell_margin", None),
                    "money_digits": getattr(m, "money_digits", getattr(m, "moneyDigits", None)),
                }
            )
        except Exception as e:
            expected_margins.append({"lots": v, "error": str(e)})

    # Account snapshot
    acct = await executor._client.account.get_info(refresh=True)
    acct_snapshot = {
        "balance": getattr(acct, "balance", None),
        "equity": getattr(acct, "equity", None),
        "free_margin": getattr(acct, "free_margin", None),
        "margin": getattr(acct, "margin", None),
        "currency": getattr(acct, "currency", None),
        "leverage": getattr(acct, "leverage", None),
        "money_digits": getattr(acct, "money_digits", None),
    }

    # Extract protocol constraints if present (Open API semantics: cents = 0.01 of a unit)
    proto_constraints = {
        "minVolume": getattr(raw_sym, "minVolume", None),
        "maxVolume": getattr(raw_sym, "maxVolume", None),
        "stepVolume": getattr(raw_sym, "stepVolume", None),
        "lotSize": getattr(raw_sym, "lotSize", None),
        "pipPosition": getattr(raw_sym, "pipPosition", None),
        "digits": getattr(raw_sym, "digits", None),
    }

    return {
        "account_id": account.id,
        "symbol": sym,
        "account": acct_snapshot,
        "symbol_info": symbol_info,
        "raw_symbol_constraints": proto_constraints,
        "expected_margin_samples": expected_margins,
        "notes": {
            "volume_units": "Open API uses int64 volume in cents (0.01 of a unit). minVolume/maxVolume/stepVolume are in the same units.",
            "money_digits": "Expected margin values may require scaling by 10^moneyDigits depending on upstream response.",
        },
    }
