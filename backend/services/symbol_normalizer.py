"""
Symbol normalizer for trading signals.

Maps common aliases (GOLD, US30, NAS100, etc.) to their canonical
broker symbol names.
"""

from __future__ import annotations

import re

# Canonical mapping: alias (uppercased) → broker symbol
SYMBOL_ALIASES: dict[str, str] = {
    # Metals
    "GOLD": "XAUUSD",
    "XAUUSD": "XAUUSD",
    "SILVER": "XAGUSD",
    "XAGUSD": "XAGUSD",
    "PLATINUM": "XPTUSD",
    "PALLADIUM": "XPDUSD",
    # Indices
    "US30": "US30.cash",
    "DJ30": "US30.cash",
    "DOW": "US30.cash",
    "DOW30": "US30.cash",
    "DOWJONES": "US30.cash",
    "NAS100": "USTEC",
    "NASDAQ": "USTEC",
    "NASDAQ100": "USTEC",
    "USTEC": "USTEC",
    "US100": "USTEC",
    "NDX": "USTEC",
    "SPX500": "US500.cash",
    "SP500": "US500.cash",
    "US500": "US500.cash",
    "DAX": "DE40.cash",
    "DE30": "DE40.cash",
    "DE40": "DE40.cash",
    "GER40": "DE40.cash",
    "GER30": "DE40.cash",
    "FTSE": "UK100.cash",
    "UK100": "UK100.cash",
    "NIKKEI": "JP225.cash",
    "JP225": "JP225.cash",
    # Crypto
    "BTC": "BTCUSD",
    "BTCUSD": "BTCUSD",
    "BTCUSDT": "BTCUSD",
    "BITCOIN": "BTCUSD",
    "ETH": "ETHUSD",
    "ETHUSD": "ETHUSD",
    "ETHUSDT": "ETHUSD",
    "ETHEREUM": "ETHUSD",
    # Oil
    "OIL": "USOIL",
    "USOIL": "USOIL",
    "CRUDEOIL": "USOIL",
    "WTI": "USOIL",
    "BRENT": "UKOIL",
    "UKOIL": "UKOIL",
    # Natural Gas
    "NATGAS": "NATGAS",
    "NGAS": "NATGAS",
    "NATURALGAS": "NATGAS",
}


def normalize_symbol(raw: str) -> str:
    """
    Normalize a raw symbol string to the canonical broker form.

    - Strips whitespace, #, $ prefixes
    - Uppercases
    - Looks up alias table
    - Falls back to the cleaned string if no alias found
    """
    cleaned = raw.strip().lstrip("#$").strip().upper()
    # Remove trailing period or comma
    cleaned = cleaned.rstrip(".,")
    # Remove spaces within symbol (e.g. "XAU USD" → "XAUUSD")
    cleaned = re.sub(r"\s+", "", cleaned)

    return SYMBOL_ALIASES.get(cleaned, cleaned)
