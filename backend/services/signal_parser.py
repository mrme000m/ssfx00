"""
Signal Parser — DEPRECATED in favor of SignalLifecycleManager.

⚠️  DEPRECATION NOTICE:
    This module is DEPRECATED and will be removed in a future version.
    
    Use backend.services.signal_lifecycle_manager instead, which provides:
    - MANDATORY Vertex AI Gemini integration (no fallback)
    - Context-aware signal lifecycle management
    - Deterministic phase transitions (ENTRY → ACTIVE → MODIFIED → CLOSED)
    - Persistent state across messages (last 10 messages context window)

Legacy function for backward compatibility:
    parse_signal(text) → ParsedSignal dict

For new code, use:
    from backend.services.signal_lifecycle_manager import SignalLifecycleManager
    manager = SignalLifecycleManager()
    context = await manager.process_message(message, channel_id, db)
"""

from __future__ import annotations

import json
import logging
import re
import os
from typing import Any

from backend.core.config import settings
from backend.services.symbol_normalizer import normalize_symbol

logger = logging.getLogger(__name__)

# ── Result type ──────────────────────────────────────

ParsedSignal = dict[str, Any]

EMPTY_SIGNAL: ParsedSignal = {
    "symbol": None,
    "direction": None,
    "entry": None,
    "sl": None,
    "tp1": None,
    "tp2": None,
    "tp3": None,
    "order_type": None,
    "raw_text": "",
    "confidence": 0.0,
}


# =====================================================================
#  PUBLIC API
# =====================================================================


async def parse_signal(text: str) -> ParsedSignal:
    """
    Parse a raw Telegram message into a structured trading signal.
    
    ⚠️  DEPRECATED: Use SignalLifecycleManager.process_message() instead.

    Strategy:
      1. Try Gemini Flash (if API key configured and confidence >= 0.7).
      2. Fall back to regex patterns.
      3. Return whatever we found (may still be partial).
    """
    import warnings
    warnings.warn(
        "parse_signal() is deprecated. Use SignalLifecycleManager for mandatory Vertex AI lifecycle management.",
        DeprecationWarning,
        stacklevel=2
    )
    result: ParsedSignal = {**EMPTY_SIGNAL, "raw_text": text}

    # 1. Vertex AI (preferred if configured)
    if _vertex_is_configured():
        try:
            vertex_result = await _parse_with_vertex(text)
            if vertex_result and (vertex_result.get("confidence") or 0) >= 0.7:
                result.update(vertex_result)
                result["raw_text"] = text
                logger.info(
                    "Vertex parsed signal: %s %s (conf=%.2f)",
                    result["symbol"],
                    result["direction"],
                    result["confidence"],
                )
                return result
            elif vertex_result:
                logger.info(
                    "Vertex confidence too low (%.2f) — falling back to regex",
                    vertex_result.get("confidence", 0),
                )
        except Exception:
            logger.exception("Vertex parsing failed — falling back to regex")

    # 2. Gemini Flash
    if settings.GEMINI_API_KEY:
        try:
            gemini_result = await _parse_with_gemini(text)
            if gemini_result and (gemini_result.get("confidence") or 0) >= 0.7:
                result.update(gemini_result)
                result["raw_text"] = text
                logger.info("Gemini parsed signal: %s %s (conf=%.2f)", result["symbol"], result["direction"], result["confidence"])
                return result
            elif gemini_result:
                logger.info("Gemini confidence too low (%.2f) — falling back to regex", gemini_result.get("confidence", 0))
        except Exception:
            logger.exception("Gemini parsing failed — falling back to regex")

    # 2. Regex fallback
    regex_result = _parse_with_regex(text)
    if regex_result and regex_result.get("symbol"):
        result.update(regex_result)
        result["raw_text"] = text
        logger.info("Regex parsed signal: %s %s (conf=%.2f)", result["symbol"], result["direction"], result["confidence"])

    return result


def _vertex_is_configured() -> bool:
    """Check if Vertex AI is configured (either API key or service account)."""
    project = (settings.VERTEX_PROJECT_ID or "").strip()
    location = (settings.VERTEX_LOCATION or "").strip()
    api_key = (settings.VERTEX_API_KEY or "").strip()
    sa_file = (settings.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    
    # API key method (simpler)
    if project and location and api_key:
        return True
    
    # Service account method (existing)
    if project and location and sa_file:
        return True
    
    return False


def _vertex_uses_api_key() -> bool:
    """Check if Vertex AI should use API key authentication."""
    return bool((settings.VERTEX_API_KEY or "").strip())


async def _parse_with_vertex(text: str) -> ParsedSignal | None:
    """
    Call Gemini via Google Vertex AI.
    
    Supports two authentication methods:
    1. API Key (VERTEX_API_KEY) - uses REST API, simpler setup
    2. Service Account (VERTEX_SERVICE_ACCOUNT_FILE) - uses SDK, more secure
    """
    # Choose authentication method
    if _vertex_uses_api_key():
        # Use REST API with API key
        response = await _run_vertex_api_key(text)
    else:
        # Use SDK with service account
        # Keep imports optional so local dev doesn't require Vertex deps.
        try:
            import vertexai  # noqa: F401
        except ImportError:
            logger.warning("google-cloud-aiplatform not installed — Vertex parsing unavailable")
            return None
        response = await _run_vertex_sdk(text)
    
    if not response:
        return None

    raw = response.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Vertex returned non-JSON: %s", raw[:200])
        return None

    # Reuse Gemini normalization logic.
    entry = _to_float(data.get("entry"))
    if entry is None:
        entry = _to_float(data.get("entry_price"))
    if entry is None:
        entry = _to_float(data.get("price"))

    sl = _to_float(data.get("sl"))
    if sl is None:
        sl = _to_float(data.get("stop_loss"))

    tp1 = _to_float(data.get("tp1"))
    tp2 = _to_float(data.get("tp2"))
    tp3 = _to_float(data.get("tp3"))
    if tp1 is None:
        tp1 = _to_float(data.get("take_profit"))

    tps = data.get("take_profits")
    if isinstance(tps, list):
        if tp1 is None and len(tps) > 0:
            tp1 = _to_float(tps[0])
        if tp2 is None and len(tps) > 1:
            tp2 = _to_float(tps[1])
        if tp3 is None and len(tps) > 2:
            tp3 = _to_float(tps[2])

    if entry is None or sl is None or tp1 is None:
        regex_guess = _parse_with_regex(text) or {}
        entry = entry if entry is not None else regex_guess.get("entry")
        sl = sl if sl is not None else regex_guess.get("sl")
        tp1 = tp1 if tp1 is not None else regex_guess.get("tp1")
        tp2 = tp2 if tp2 is not None else regex_guess.get("tp2")
        tp3 = tp3 if tp3 is not None else regex_guess.get("tp3")

    order_type = (data.get("order_type") or "").upper().strip()
    if not order_type:
        order_type = "MARKET" if entry is None else "LIMIT"

    symbol_raw = data.get("symbol") or data.get("pair") or data.get("instrument") or ""

    parsed: ParsedSignal = {
        "symbol": normalize_symbol(symbol_raw),
        "direction": _normalize_direction(data.get("direction")),
        "entry": entry,
        "sl": sl,
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "order_type": order_type,
        "confidence": float(data.get("confidence", 0)),
    }
    return parsed


async def _run_vertex_sdk(text: str) -> str | None:
    """Run Vertex AI generation. Handles timeouts/quota issues gracefully."""
    import asyncio

    loop = asyncio.get_event_loop()
    full_prompt = _GEMINI_PROMPT + text

    def _sync_call() -> str:
        from google.oauth2 import service_account
        import vertexai
        from vertexai.generative_models import GenerationConfig, GenerativeModel

        sa_file = (settings.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        if not sa_file:
            raise ValueError("Missing Vertex service account file (VERTEX_SERVICE_ACCOUNT_FILE or GOOGLE_APPLICATION_CREDENTIALS)")

        credentials = service_account.Credentials.from_service_account_file(
            sa_file,
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )

        vertexai.init(
            project=(settings.VERTEX_PROJECT_ID or "").strip(),
            location=(settings.VERTEX_LOCATION or "").strip(),
            credentials=credentials,
        )

        model_name = (settings.VERTEX_MODEL or "").strip() or "gemini-2.0-flash"
        model = GenerativeModel(model_name)
        resp = model.generate_content(
            full_prompt,
            generation_config=GenerationConfig(
                temperature=0.1,
                max_output_tokens=500,
            ),
        )
        return resp.text

    try:
        result = await asyncio.wait_for(loop.run_in_executor(None, _sync_call), timeout=20.0)
        return result
    except asyncio.TimeoutError:
        logger.warning("Vertex request timed out")
        return None
    except Exception as e:
        error_str = str(e).lower()
        if any(x in error_str for x in ["quota", "rate limit", "429", "exceeded", "resource_exhausted"]):
            logger.warning("Vertex quota/rate limit exceeded - falling back to regex parsing")
            return None
        logger.warning("Vertex request failed: %s", str(e)[:200])
        return None


async def _run_vertex_api_key(text: str) -> str | None:
    """
    Run Vertex AI generation using API key authentication (REST API).
    This is a simpler alternative to service account authentication.
    
    Endpoint: https://aiplatform.googleapis.com/v1/publishers/google/models/{model}:generateContent
    """
    import aiohttp
    
    project = (settings.VERTEX_PROJECT_ID or "").strip()
    location = (settings.VERTEX_LOCATION or "").strip()
    api_key = (settings.VERTEX_API_KEY or "").strip()
    model = (settings.VERTEX_MODEL or "").strip() or "gemini-2.0-flash"
    
    if not all([project, location, api_key]):
        logger.warning("Vertex API key method requires VERTEX_PROJECT_ID, VERTEX_LOCATION, and VERTEX_API_KEY")
        return None
    
    # Build the REST API URL
    url = f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent"
    
    full_prompt = _GEMINI_PROMPT + text
    
    payload = {
        "contents": [
            {
                "role": "user",
                "parts": [{"text": full_prompt}]
            }
        ],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 500,
        }
    }
    
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }
    
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=20)) as response:
                if response.status == 429:
                    logger.warning("Vertex API rate limit exceeded - falling back to regex parsing")
                    return None
                
                if response.status != 200:
                    error_text = await response.text()
                    logger.warning("Vertex API error %d: %s", response.status, error_text[:200])
                    return None
                
                data = await response.json()
                
                # Extract text from response
                # Response structure: {"candidates": [{"content": {"parts": [{"text": "..."}]}}]}
                candidates = data.get("candidates", [])
                if not candidates:
                    logger.warning("Vertex API returned no candidates")
                    return None
                
                parts = candidates[0].get("content", {}).get("parts", [])
                if not parts:
                    logger.warning("Vertex API returned no parts")
                    return None
                
                return parts[0].get("text", "")
                
    except asyncio.TimeoutError:
        logger.warning("Vertex API request timed out")
        return None
    except aiohttp.ClientError as e:
        logger.warning("Vertex API request failed: %s", str(e)[:200])
        return None
    except Exception as e:
        error_str = str(e).lower()
        if any(x in error_str for x in ["quota", "rate limit", "429", "exceeded", "resource_exhausted"]):
            logger.warning("Vertex API quota/rate limit exceeded - falling back to regex parsing")
            return None
        logger.exception("Vertex API request failed")
        return None


# =====================================================================
#  GEMINI FLASH
# =====================================================================

_GEMINI_PROMPT = """You are a forex/crypto trading signal parser. Extract the trading signal from the message below.

Return ONLY a JSON object with these fields (no markdown, no code fences):
{
  "symbol": "string — the asset symbol (e.g. XAUUSD, EURUSD, BTCUSD)",
  "direction": "BUY or SELL",
  "entry": number or null (the entry price, null for market entry),
  "sl": number or null (stop-loss price),
  "tp1": number or null (first take-profit),
  "tp2": number or null (second take-profit, if mentioned),
  "tp3": number or null (third take-profit, if mentioned),
  "order_type": "MARKET or LIMIT or STOP",
  "confidence": number between 0 and 1 (how confident you are this is a valid trading signal)
}

Rules:
- If the message is NOT a trading signal, set confidence to 0.
- Normalize common aliases: GOLD→XAUUSD, US30→US30, NAS100→USTEC, SILVER→XAGUSD.
- "BUY" includes "LONG"; "SELL" includes "SHORT".
- If entry says "NOW" or "MARKET", set entry to null and order_type to "MARKET".
- If there are multiple TPs like TP1, TP2, TP3, put them in the corresponding fields.

Message:
"""


async def _parse_with_gemini(text: str) -> ParsedSignal | None:
    """Call Google Gemini Flash to parse the signal."""
    # Try new SDK first, fallback to deprecated one
    try:
        from google import genai
        from google.genai import types
        USE_NEW_SDK = True
    except ImportError:
        try:
            import google.generativeai as genai
            USE_NEW_SDK = False
        except ImportError:
            logger.warning("google-genai not installed — Gemini parsing unavailable")
            return None

    response = await _run_gemini_sdk(text, use_new_sdk=USE_NEW_SDK)

    if not response:
        return None

    # Extract JSON from response
    raw = response.strip()
    # Strip markdown code fences if present
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Gemini returned non-JSON: %s", raw[:200])
        return None

    # Normalize + tolerate alternative key names that Gemini may emit.
    entry = _to_float(data.get("entry"))
    if entry is None:
        entry = _to_float(data.get("entry_price"))
    if entry is None:
        entry = _to_float(data.get("price"))

    sl = _to_float(data.get("sl"))
    if sl is None:
        sl = _to_float(data.get("stop_loss"))

    tp1 = _to_float(data.get("tp1"))
    tp2 = _to_float(data.get("tp2"))
    tp3 = _to_float(data.get("tp3"))
    if tp1 is None:
        tp1 = _to_float(data.get("take_profit"))

    tps = data.get("take_profits")
    if isinstance(tps, list):
        if tp1 is None and len(tps) > 0:
            tp1 = _to_float(tps[0])
        if tp2 is None and len(tps) > 1:
            tp2 = _to_float(tps[1])
        if tp3 is None and len(tps) > 2:
            tp3 = _to_float(tps[2])

    # Final fallback: if Gemini is confident but missed entry/sl/tp keys, recover from text patterns.
    if entry is None or sl is None or tp1 is None:
        regex_guess = _parse_with_regex(text) or {}
        entry = entry if entry is not None else regex_guess.get("entry")
        sl = sl if sl is not None else regex_guess.get("sl")
        tp1 = tp1 if tp1 is not None else regex_guess.get("tp1")
        tp2 = tp2 if tp2 is not None else regex_guess.get("tp2")
        tp3 = tp3 if tp3 is not None else regex_guess.get("tp3")

    order_type = (data.get("order_type") or "").upper().strip()
    if not order_type:
        order_type = "MARKET" if entry is None else "LIMIT"

    symbol_raw = data.get("symbol") or data.get("pair") or data.get("instrument") or ""

    parsed: ParsedSignal = {
        "symbol": normalize_symbol(symbol_raw),
        "direction": _normalize_direction(data.get("direction")),
        "entry": entry,
        "sl": sl,
        "tp1": tp1,
        "tp2": tp2,
        "tp3": tp3,
        "order_type": order_type,
        "confidence": float(data.get("confidence", 0)),
    }
    return parsed


async def _run_gemini_sdk(text: str, use_new_sdk: bool = False) -> str | None:
    """
    Run Gemini generation with support for both old and new SDK.
    Handles rate limits and timeouts gracefully.
    """
    import asyncio

    loop = asyncio.get_event_loop()
    full_prompt = _GEMINI_PROMPT + text

    def _sync_call_new() -> str:
        """Use new google-genai SDK."""
        from google import genai
        from google.genai import types
        
        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=full_prompt,
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=500,
            )
        )
        return response.text

    def _sync_call_old() -> str:
        """Use deprecated google-generativeai SDK."""
        import google.generativeai as genai
        genai.configure(api_key=settings.GEMINI_API_KEY)
        model = genai.GenerativeModel("gemini-2.0-flash")
        resp = model.generate_content(full_prompt)
        return resp.text

    def _sync_call() -> str:
        if use_new_sdk:
            return _sync_call_new()
        return _sync_call_old()

    try:
        result = await asyncio.wait_for(
            loop.run_in_executor(None, _sync_call),
            timeout=15.0,
        )
        return result
    except asyncio.TimeoutError:
        logger.warning("Gemini request timed out")
        return None
    except Exception as e:
        error_str = str(e).lower()
        # Handle rate limit errors gracefully
        if any(x in error_str for x in ["quota", "rate limit", "429", "exceeded"]):
            logger.warning("Gemini rate limit exceeded - falling back to regex parsing")
            return None
        logger.exception("Gemini API call failed")
        return None


# =====================================================================
#  REGEX FALLBACK
# =====================================================================


def _parse_with_regex(text: str) -> ParsedSignal | None:
    """
    Try multiple regex patterns against common signal formats.

    Supported formats:
      1) XAUUSD BUY 1920 SL 1910 TP 1935
      2) #EURUSD SELL NOW | SL: 1.0850 | TP1: 1.0800 | TP2: 1.0750
      3) GBPUSD Long @ 1.2650 – Stop: 1.2600 – Target: 1.2750
      4) 🟢 GOLD BUY NOW\n   Entry: 1920\n   SL: 1910\n   TP: 1935
      5) Symbol: XAUUSD\n   Direction: BUY\n   Entry: 1920\n   ...
    """
    upper = text.upper()

    # Quick check — does this look like a signal at all?
    has_direction = bool(re.search(r"\b(BUY|SELL|LONG|SHORT)\b", upper))
    if not has_direction:
        return None

    # Try each pattern — most specific first, broadest catch-all last
    for parser in [_regex_pattern_5, _regex_pattern_4, _regex_pattern_2, _regex_pattern_3, _regex_pattern_1]:
        result = parser(text)
        if result and result.get("symbol"):
            return result

    return None


# ── Pattern 1: Compact inline ────────────────────────
# "XAUUSD BUY 1920 SL 1910 TP 1935"
# "EURUSD SELL NOW SL 1.0850 TP1 1.0800 TP2 1.0750"

_P1 = re.compile(
    r"(?:^|\s)"
    r"#?(?P<symbol>[A-Z][A-Z0-9]{1,9}(?:\.cash)?)"
    r"\s+"
    r"(?P<direction>BUY|SELL|LONG|SHORT)"
    r"(?:\s+(?:@\s*)?(?P<entry>NOW|MARKET|\d+\.?\d*))"
    r"(?:.*?(?:SL|STOP(?:\s*LOSS)?)[:\s]*(?P<sl>\d+\.?\d*))?"
    r"(?:.*?(?:TP\s*1|TP|TAKE\s*PROFIT\s*1?|TARGET\s*1?)[:\s]+(?P<tp1>\d+\.?\d*))?"
    r"(?:.*?(?:TP\s*2|TAKE\s*PROFIT\s*2|TARGET\s*2)[:\s]+(?P<tp2>\d+\.?\d*))?"
    r"(?:.*?(?:TP\s*3|TAKE\s*PROFIT\s*3|TARGET\s*3)[:\s]+(?P<tp3>\d+\.?\d*))?"
    , re.IGNORECASE | re.DOTALL
)


def _regex_pattern_1(text: str) -> ParsedSignal | None:
    m = _P1.search(text)
    if not m:
        return None
    entry_raw = m.group("entry")
    entry = None if entry_raw and entry_raw.upper() in ("NOW", "MARKET") else _to_float(entry_raw)
    return {
        "symbol": normalize_symbol(m.group("symbol")),
        "direction": _normalize_direction(m.group("direction")),
        "entry": entry,
        "sl": _to_float(m.group("sl")),
        "tp1": _to_float(m.group("tp1")),
        "tp2": _to_float(m.group("tp2")),
        "tp3": _to_float(m.group("tp3")),
        "order_type": "MARKET" if entry is None else "LIMIT",
        "confidence": 0.8,
    }


# ── Pattern 2: Pipe-separated ────────────────────────
# "#EURUSD SELL NOW | SL: 1.0850 | TP1: 1.0800"

_P2 = re.compile(
    r"#?(?P<symbol>[A-Z][A-Z0-9]{1,9})"
    r"\s+(?P<direction>BUY|SELL|LONG|SHORT)"
    r"\s+(?P<entry>NOW|MARKET|\d+\.?\d*)"
    r".*?"
    r"\|\s*SL[:\s]*(?P<sl>\d+\.?\d*)"
    r"(?:.*?\|\s*TP\s*1?[:\s]*(?P<tp1>\d+\.?\d*))?"
    r"(?:.*?\|\s*TP\s*2[:\s]*(?P<tp2>\d+\.?\d*))?"
    r"(?:.*?\|\s*TP\s*3[:\s]*(?P<tp3>\d+\.?\d*))?"
    , re.IGNORECASE | re.DOTALL
)


def _regex_pattern_2(text: str) -> ParsedSignal | None:
    m = _P2.search(text)
    if not m:
        return None
    entry_raw = m.group("entry")
    entry = None if entry_raw and entry_raw.upper() in ("NOW", "MARKET") else _to_float(entry_raw)
    return {
        "symbol": normalize_symbol(m.group("symbol")),
        "direction": _normalize_direction(m.group("direction")),
        "entry": entry,
        "sl": _to_float(m.group("sl")),
        "tp1": _to_float(m.group("tp1")),
        "tp2": _to_float(m.group("tp2")),
        "tp3": _to_float(m.group("tp3")),
        "order_type": "MARKET" if entry is None else "LIMIT",
        "confidence": 0.8,
    }


# ── Pattern 3: @ / Stop / Target format ─────────────
# "GBPUSD Long @ 1.2650 – Stop: 1.2600 – Target: 1.2750"

_P3 = re.compile(
    r"#?(?P<symbol>[A-Z][A-Z0-9]{1,9}(?:\.cash)?)"
    r"\s+(?P<direction>BUY|SELL|LONG|SHORT)"
    r"\s*@\s*(?P<entry>\d+\.?\d*)"
    r".*?(?:stop|sl)[:\s]*(?P<sl>\d+\.?\d*)"
    r".*?(?:target|tp|take\s*profit)[:\s]*(?P<tp1>\d+\.?\d*)"
    , re.IGNORECASE | re.DOTALL
)


def _regex_pattern_3(text: str) -> ParsedSignal | None:
    m = _P3.search(text)
    if not m:
        return None
    return {
        "symbol": normalize_symbol(m.group("symbol")),
        "direction": _normalize_direction(m.group("direction")),
        "entry": _to_float(m.group("entry")),
        "sl": _to_float(m.group("sl")),
        "tp1": _to_float(m.group("tp1")),
        "tp2": None,
        "tp3": None,
        "order_type": "LIMIT",
        "confidence": 0.75,
    }


# ── Pattern 4: Multi-line with labels ───────────────
# GOLD BUY NOW
# Entry: 1920
# SL: 1910
# TP: 1935

_P4_SYMBOL = re.compile(r"#?(?P<symbol>[A-Z][A-Z0-9]{1,9}(?:\.cash)?)\s+(?P<direction>BUY|SELL|LONG|SHORT)", re.IGNORECASE)
_P4_ENTRY = re.compile(r"(?:entry|price)[:\s]*(?P<val>NOW|MARKET|\d+\.?\d*)", re.IGNORECASE)
_P4_SL = re.compile(r"(?:sl|stop\s*loss)[:\s]*(?P<val>\d+\.?\d*)", re.IGNORECASE)
_P4_TP1 = re.compile(r"(?:tp\s*1\b|tp\b|take\s*profit\s*1?\b|target\s*1?\b)[:\s]+(?P<val>\d+\.?\d*)", re.IGNORECASE)
_P4_TP2 = re.compile(r"(?:tp\s*2\b|take\s*profit\s*2\b|target\s*2\b)[:\s]+(?P<val>\d+\.?\d*)", re.IGNORECASE)
_P4_TP3 = re.compile(r"(?:tp\s*3\b|take\s*profit\s*3\b|target\s*3\b)[:\s]+(?P<val>\d+\.?\d*)", re.IGNORECASE)


def _regex_pattern_4(text: str) -> ParsedSignal | None:
    # P4 is for multi-line labeled format — require at least one newline
    if '\n' not in text:
        return None
    sym_m = _P4_SYMBOL.search(text)
    if not sym_m:
        return None

    entry_m = _P4_ENTRY.search(text)
    sl_m = _P4_SL.search(text)
    tp1_m = _P4_TP1.search(text)
    tp2_m = _P4_TP2.search(text)
    tp3_m = _P4_TP3.search(text)

    # Must have at least SL or TP to be a credible signal
    if not sl_m and not tp1_m:
        return None

    entry_raw = entry_m.group("val") if entry_m else None
    
    # If no labeled entry found, try to extract inline price after direction on first line
    if entry_raw is None:
        first_line = text.split('\n')[0]
        # Look for price after direction (e.g., "XAUUSD BUY  5044.47")
        inline_entry = re.search(
            r"(?:BUY|SELL|LONG|SHORT)\s+(?:LIMIT|STOP)?\s*(\d+\.?\d*)",
            first_line, re.IGNORECASE
        )
        if inline_entry:
            entry_raw = inline_entry.group(1)
    
    entry = None if entry_raw and entry_raw.upper() in ("NOW", "MARKET") else _to_float(entry_raw)

    return {
        "symbol": normalize_symbol(sym_m.group("symbol")),
        "direction": _normalize_direction(sym_m.group("direction")),
        "entry": entry,
        "sl": _to_float(sl_m.group("val")) if sl_m else None,
        "tp1": _to_float(tp1_m.group("val")) if tp1_m else None,
        "tp2": _to_float(tp2_m.group("val")) if tp2_m else None,
        "tp3": _to_float(tp3_m.group("val")) if tp3_m else None,
        "order_type": "MARKET" if entry is None else "LIMIT",
        "confidence": 0.75,
    }


# ── Pattern 5: Labelled lines (Symbol: / Direction:) ─
# Symbol: XAUUSD
# Direction: BUY
# Entry: 1920
# SL: 1910

_P5_SYMBOL = re.compile(r"(?:symbol|pair|instrument)[:\s]+#?(?P<val>[A-Z][A-Z0-9]{1,9}(?:\.cash)?)", re.IGNORECASE)
_P5_DIR = re.compile(r"(?:direction|side|action)[:\s]+(?P<val>BUY|SELL|LONG|SHORT)", re.IGNORECASE)


def _regex_pattern_5(text: str) -> ParsedSignal | None:
    sym_m = _P5_SYMBOL.search(text)
    dir_m = _P5_DIR.search(text)
    if not sym_m or not dir_m:
        return None

    entry_m = _P4_ENTRY.search(text)
    sl_m = _P4_SL.search(text)
    tp1_m = _P4_TP1.search(text)
    tp2_m = _P4_TP2.search(text)
    tp3_m = _P4_TP3.search(text)

    entry_raw = entry_m.group("val") if entry_m else None
    entry = None if entry_raw and entry_raw.upper() in ("NOW", "MARKET") else _to_float(entry_raw)

    return {
        "symbol": normalize_symbol(sym_m.group("val")),
        "direction": _normalize_direction(dir_m.group("val")),
        "entry": entry,
        "sl": _to_float(sl_m.group("val")) if sl_m else None,
        "tp1": _to_float(tp1_m.group("val")) if tp1_m else None,
        "tp2": _to_float(tp2_m.group("val")) if tp2_m else None,
        "tp3": _to_float(tp3_m.group("val")) if tp3_m else None,
        "order_type": "MARKET" if entry is None else "LIMIT",
        "confidence": 0.7,
    }


# =====================================================================
#  HELPERS
# =====================================================================


def _normalize_direction(raw: str | None) -> str | None:
    if not raw:
        return None
    d = raw.strip().upper()
    if d in ("BUY", "LONG"):
        return "BUY"
    if d in ("SELL", "SHORT"):
        return "SELL"
    return d


def _to_float(val: str | float | int | None) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None
