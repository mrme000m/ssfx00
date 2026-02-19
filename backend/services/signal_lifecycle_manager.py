"""
Signal Lifecycle Manager — Deterministic State Machine with Vertex AI Gemini.

This module provides MANDATORY Vertex AI-based signal lifecycle management.
Unlike the optional lifecycle parser, this manager:
1. REQUIRES Vertex AI configuration (no fallback)
2. Maintains persistent context across all messages
3. Enforces deterministic lifecycle phase transitions
4. Tracks signal state with structured context

Lifecycle State Machine:
    ENTRY → ACTIVE → MODIFIED* → CLOSED
              ↘ INVALIDATED

Phase Transitions:
- ENTRY → ACTIVE: Entry order filled or market order executed
- ENTRY → INVALIDATED: Signal cancelled before execution
- ACTIVE → MODIFIED: SL/TP adjusted, partial TP hit
- ACTIVE → CLOSED: Full TP/SL hit, manual close, or expiry
- MODIFIED → CLOSED: Final close after modifications
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional
from enum import Enum

from pydantic import BaseModel, Field
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.models.db import Signal, Channel
from backend.schemas.signal_lifecycle import (
    SignalPhase,
    SignalIntent,
    UpdateType,
    CloseReason,
    SignalLifecycleContext,
    MessageContext,
    VERTEX_LIFECYCLE_PROMPT,
)
from backend.services.symbol_normalizer import normalize_symbol

logger = logging.getLogger(__name__)


# ── Deterministic State Transition Rules ─────────────────────────────


class StateTransitionRule(BaseModel):
    """Defines valid transitions between lifecycle phases."""
    from_phase: SignalPhase
    to_phase: SignalPhase
    allowed_intents: list[SignalIntent]
    requires_confirmation: bool = False
    description: str


# Valid state transitions - ENFORCED deterministically
VALID_TRANSITIONS: list[StateTransitionRule] = [
    # ENTRY phase transitions
    StateTransitionRule(
        from_phase=SignalPhase.ENTRY,
        to_phase=SignalPhase.ACTIVE,
        allowed_intents=[SignalIntent.UPDATE, SignalIntent.INFO],
        description="Entry order filled or market order executed",
    ),
    StateTransitionRule(
        from_phase=SignalPhase.ENTRY,
        to_phase=SignalPhase.INVALIDATED,
        allowed_intents=[SignalIntent.CANCEL, SignalIntent.CLOSE],
        description="Signal cancelled before execution",
    ),
    StateTransitionRule(
        from_phase=SignalPhase.ENTRY,
        to_phase=SignalPhase.CLOSED,
        allowed_intents=[SignalIntent.CLOSE],
        description="Immediate close (rare)",
    ),
    # ACTIVE phase transitions
    StateTransitionRule(
        from_phase=SignalPhase.ACTIVE,
        to_phase=SignalPhase.MODIFIED,
        allowed_intents=[SignalIntent.MODIFY, SignalIntent.UPDATE],
        description="SL/TP adjusted or partial TP hit",
    ),
    StateTransitionRule(
        from_phase=SignalPhase.ACTIVE,
        to_phase=SignalPhase.CLOSED,
        allowed_intents=[SignalIntent.CLOSE],
        description="Full TP/SL hit, manual close, or expiry",
    ),
    # MODIFIED phase transitions
    StateTransitionRule(
        from_phase=SignalPhase.MODIFIED,
        to_phase=SignalPhase.MODIFIED,
        allowed_intents=[SignalIntent.MODIFY, SignalIntent.UPDATE],
        description="Additional modifications",
    ),
    StateTransitionRule(
        from_phase=SignalPhase.MODIFIED,
        to_phase=SignalPhase.CLOSED,
        allowed_intents=[SignalIntent.CLOSE],
        description="Final close after modifications",
    ),
    # INVALIDATED (terminal)
    # CLOSED (terminal)
]


# ── Signal Context State ─────────────────────────────────────────────


class SignalContextState(BaseModel):
    """
    Persistent state for a signal across its lifecycle.
    Stored in Signal.context_state_json and updated with each message.
    """
    # Signal identification
    signal_id: int
    telegram_message_id: int
    channel_id: int
    symbol: str
    direction: str
    
    # Current state
    current_phase: SignalPhase
    entry_price: Optional[float] = None
    current_sl: Optional[float] = None
    current_tp1: Optional[float] = None
    current_tp2: Optional[float] = None
    current_tp3: Optional[float] = None
    
    # History tracking
    phase_history: list[dict] = Field(default_factory=list)
    modification_count: int = 0
    tp_hits: list[dict] = Field(default_factory=list)  # Which TPs hit and when
    
    # Context window references
    context_message_ids: list[int] = Field(default_factory=list)  # Last N message IDs
    
    # Computed metrics
    max_profit_pips: Optional[float] = None
    max_drawdown_pips: Optional[float] = None
    
    # State timestamps
    created_at: datetime
    activated_at: Optional[datetime] = None
    modified_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat(),
            SignalPhase: lambda v: v.value,
        }


# ── Enhanced Vertex AI Prompt ────────────────────────────────────────


ENHANCED_LIFECYCLE_PROMPT = """You are an expert trading signal lifecycle analyzer with DETERMINISTIC state management.

Your task is to analyze the CURRENT message in the context of the signal's lifecycle history and determine the EXACT phase transition.

SIGNAL STATE MACHINE (MUST FOLLOW EXACTLY):
┌─────────┐     ┌─────────┐     ┌──────────┐     ┌────────┐
│  ENTRY  │────→│ ACTIVE  │────→│ MODIFIED │────→│ CLOSED │
└────┬────┘     └────┬────┘     └────┬─────┘     └────────┘
     │               │               │
     │               │               └────────────────────┐
     │               │                                    │
     └──────────────→│ INVALIDATED (terminal)             │
                     └────────────────────────────────────┘

PHASE DEFINITIONS:
- ENTRY: Initial signal posted, order not yet filled
- ACTIVE: Order filled, position is open
- MODIFIED: SL/TP adjusted from original (breakeven, trailing, partial TP)
- CLOSED: Position closed (TP hit, SL hit, manual close, expired)
- INVALIDATED: Signal cancelled before execution

VALID TRANSITIONS (STRICT):
1. ENTRY → ACTIVE: Entry filled, "entry hit", "order executed"
2. ENTRY → INVALIDATED: "cancelled", "deleted", "no longer valid"
3. ENTRY → CLOSED: "closed manually" (rare)
4. ACTIVE → MODIFIED: "SL moved to BE", "trailing stop", "TP1 hit +50 pips"
5. ACTIVE → CLOSED: "TP1+TP2 hit", "SL hit", "closed at BE", "expired"
6. MODIFIED → MODIFIED: Additional adjustments
7. MODIFIED → CLOSED: Final close

CONTEXT WINDOW (Last {window_size} messages):
{context_messages}

SIGNAL STATE HISTORY:
{state_history}

CURRENT MESSAGE TO ANALYZE:
Message ID: {current_message_id}
Timestamp: {current_timestamp}
Text: {current_text}

DETERMINISTIC ANALYSIS REQUIRED:
1. First, check if this message refers to an existing signal (same symbol/direction)
2. Identify which phase transition this message represents (if any)
3. Extract ALL numerical data (prices, pips, percentages)
4. Determine if this is a NEW signal or UPDATE to existing

RETURN EXACT JSON (no markdown):
{{
  "intent": "ENTRY|UPDATE|CLOSE|MODIFY|CANCEL|INFO|UNKNOWN",
  "phase": "ENTRY|ACTIVE|MODIFIED|CLOSED|INVALIDATED",
  "confidence": 0.0-1.0,
  
  "is_new_signal": true|false,
  "parent_message_id": null|integer,
  "correlation_note": "explanation with message IDs referenced",
  
  "symbol": "XAUUSD",
  "direction": "BUY|SELL",
  "entry_price": number|null,
  "stop_loss": number|null,
  "take_profit_1": number|null,
  "take_profit_2": number|null,
  "take_profit_3": number|null,
  "order_type": "MARKET|LIMIT|STOP|null",
  
  "update_type": "BREAKEVEN|TRAILING_STOP|TP_PARTIAL|SL_ADJUST|TP_ADJUST|ENTRY_FILL|PENDING_ACTIVATED|OTHER|null",
  "new_stop_loss": number|null,
  "new_take_profit_1": number|null,
  "new_take_profit_2": number|null,
  "new_take_profit_3": number|null,
  
  "close_reason": "TP_HIT|SL_HIT|MANUAL_CLOSE|BREAKEVEN|PARTIAL_CLOSE|EXPIRED|UNKNOWN|null",
  "close_price": number|null,
  "pnl_pips": number|null,
  "pnl_percent": number|null,
  "pnl_amount": number|null,
  "is_partial_close": true|false,
  "running_count": 0,
  
  "extracted_text": "key phrases",
  "reasoning": "step-by-step logic for phase determination"
}}

CRITICAL RULES:
1. If message says "TP1 HIT" → phase=CLOSED (or MODIFIED if partial), close_reason=TP_HIT
2. If message says "SL HIT" → phase=CLOSED, close_reason=SL_HIT
3. If message says "BE" or "Breakeven" → phase=MODIFIED, update_type=BREAKEVEN
4. If message says "Entry filled" → phase=ACTIVE (transition from ENTRY)
5. If same symbol+direction appears without reference to previous → is_new_signal=true
6. Normalize: GOLD→XAUUSD, SILVER→XAGUSD, US30→US30
7. Confidence < 0.6 → intent=UNKNOWN, phase preserved from history
"""


# ── Signal Lifecycle Manager ─────────────────────────────────────────


class SignalLifecycleManager:
    """
    MANDATORY Vertex AI-based signal lifecycle manager.
    
    This class enforces deterministic lifecycle state transitions using
    Vertex AI Gemini with persistent context across messages.
    
    Usage:
        manager = SignalLifecycleManager()
        context = await manager.process_message(message, channel_id, db)
    """
    
    def __init__(self, window_size: int = 10):
        """
        Initialize the lifecycle manager.
        
        Args:
            window_size: Number of recent messages to include in context
            
        Raises:
            ValueError: If Vertex AI is not properly configured
        """
        self.window_size = window_size
        self._validate_mandatory_config()
        logger.info("✅ SignalLifecycleManager initialized (Vertex AI mandatory)")
    
    def _validate_mandatory_config(self) -> None:
        """Validate that Vertex AI is properly configured - MANDATORY."""
        project = (settings.VERTEX_PROJECT_ID or "").strip()
        location = (settings.VERTEX_LOCATION or "").strip()
        
        if not project or not location:
            raise ValueError(
                "MANDATORY Vertex AI configuration missing. "
                "Set VERTEX_PROJECT_ID and VERTEX_LOCATION in .env"
            )
        
        has_api_key = bool((settings.VERTEX_API_KEY or "").strip())
        has_service_account = bool(
            (settings.VERTEX_SERVICE_ACCOUNT_FILE or "").strip() or 
            os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        )
        
        if not has_api_key and not has_service_account:
            raise ValueError(
                "MANDATORY Vertex AI authentication missing. "
                "Set either VERTEX_API_KEY or VERTEX_SERVICE_ACCOUNT_FILE"
            )
        
        self._use_api_key = has_api_key
        logger.debug("Vertex AI config validated: project=%s, location=%s, auth=%s",
                     project, location, "api_key" if has_api_key else "service_account")
    
    async def process_message(
        self,
        current_message: dict,
        channel_id: int,
        db: AsyncSession,
    ) -> SignalLifecycleContext:
        """
        Process a message with full lifecycle context (MANDATORY Vertex AI).
        
        Args:
            current_message: Dict with keys: message_id, timestamp, text, is_edit, reply_to_message_id
            channel_id: Database ID of the channel
            db: Database session
            
        Returns:
            SignalLifecycleContext with deterministic phase analysis
            
        Raises:
            RuntimeError: If Vertex AI call fails (no fallback)
        """
        # 1. Check if this relates to an existing signal
        existing_state = await self._find_existing_signal_state(
            current_message["text"],
            channel_id,
            db,
        )
        
        # 2. Build context window (last N messages)
        context = await self._build_context_window(
            current_message=current_message,
            channel_id=channel_id,
            db=db,
            existing_state=existing_state,
        )
        
        # 3. Call Vertex AI (MANDATORY - no fallback)
        lifecycle_data = await self._call_vertex_with_context(
            context=context,
            existing_state=existing_state,
        )
        
        if not lifecycle_data:
            raise RuntimeError(
                "Vertex AI analysis failed - this is MANDATORY and has no fallback. "
                "Check Vertex AI configuration and quotas."
            )
        
        # 4. Validate and enforce deterministic phase transitions
        if existing_state:
            lifecycle_data = self._enforce_valid_transition(
                current=lifecycle_data,
                previous_phase=existing_state.current_phase,
            )
            # Update state history
            lifecycle_data = await self._update_signal_state(
                lifecycle_data=lifecycle_data,
                existing_state=existing_state,
                current_message=current_message,
                db=db,
            )
        
        # 5. Normalize symbol
        if lifecycle_data.symbol:
            lifecycle_data.symbol = normalize_symbol(lifecycle_data.symbol)
        
        return lifecycle_data
    
    async def _find_existing_signal_state(
        self,
        text: str,
        channel_id: int,
        db: AsyncSession,
    ) -> Optional[SignalContextState]:
        """
        Find if this message relates to an existing active signal.
        
        Searches for:
        1. Recent signals with matching symbol mentioned in text
        2. Signals this message replies to
        3. Signals with similar keywords (breakeven, TP hit, etc.)
        """
        text_upper = text.upper()
        
        # Extract potential symbol from text
        import re
        symbol_match = re.search(r"\b(XAUUSD|GOLD|XAGUSD|SILVER|EURUSD|GBPUSD|USDJPY|US30|NAS100|BTCUSD|ETHUSD)\b", text_upper)
        potential_symbol = symbol_match.group(1) if symbol_match else None
        if potential_symbol == "GOLD":
            potential_symbol = "XAUUSD"
        if potential_symbol == "SILVER":
            potential_symbol = "XAGUSD"
        
        # Look back 48 hours for active signals
        lookback = datetime.now(timezone.utc) - timedelta(hours=48)
        
        result = await db.execute(
            select(Signal)
            .where(
                and_(
                    Signal.channel_id == channel_id,
                    Signal.received_at >= lookback,
                    Signal.lifecycle_phase.in_(["ENTRY", "ACTIVE", "MODIFIED"]),
                )
            )
            .order_by(desc(Signal.received_at))
            .limit(5)
        )
        
        candidates = result.scalars().all()
        
        for signal in candidates:
            if not signal.context_state_json:
                continue
            
            try:
                state_data = json.loads(signal.context_state_json)
                state = SignalContextState(**state_data)
                
                # Match by symbol
                if potential_symbol and state.symbol == potential_symbol:
                    return state
                
                # Check if text references this signal
                if state.telegram_message_id and str(state.telegram_message_id) in text:
                    return state
                    
            except (json.JSONDecodeError, TypeError):
                continue
        
        return None
    
    async def _build_context_window(
        self,
        current_message: dict,
        channel_id: int,
        db: AsyncSession,
        existing_state: Optional[SignalContextState] = None,
    ) -> list[MessageContext]:
        """
        Build context window of recent messages.
        
        If existing_state is provided, includes messages from that signal's context.
        Otherwise, fetches recent messages from the channel.
        """
        current_timestamp = current_message["timestamp"]
        messages: list[MessageContext] = []
        
        if existing_state and existing_state.context_message_ids:
            # Fetch messages from existing signal's context
            result = await db.execute(
                select(Signal)
                .where(
                    Signal.telegram_message_id.in_(existing_state.context_message_ids)
                )
                .order_by(Signal.received_at)
            )
            history_signals = result.scalars().all()
            
            for sig in history_signals:
                messages.append(MessageContext(
                    message_id=sig.telegram_message_id or 0,
                    timestamp=sig.received_at or current_timestamp,
                    text=sig.raw_text,
                    is_edit=sig.is_edit,
                    reply_to_message_id=sig.telegram_reply_to_message_id,
                ))
        
        # Fetch additional recent messages if needed
        if len(messages) < self.window_size - 1:
            lookback_time = current_timestamp - timedelta(hours=24)
            
            result = await db.execute(
                select(Signal)
                .where(
                    and_(
                        Signal.channel_id == channel_id,
                        Signal.received_at >= lookback_time,
                        Signal.received_at < current_timestamp,
                    )
                )
                .order_by(desc(Signal.received_at))
                .limit(self.window_size - 1 - len(messages))
            )
            
            recent_signals = list(result.scalars().all())
            recent_signals.reverse()  # Oldest first
            
            for sig in recent_signals:
                # Avoid duplicates
                if not any(m.message_id == sig.telegram_message_id for m in messages):
                    messages.append(MessageContext(
                        message_id=sig.telegram_message_id or 0,
                        timestamp=sig.received_at or current_timestamp,
                        text=sig.raw_text,
                        is_edit=sig.is_edit,
                        reply_to_message_id=sig.telegram_reply_to_message_id,
                    ))
        
        # Add current message
        messages.append(MessageContext(
            message_id=current_message["message_id"],
            timestamp=current_timestamp,
            text=current_message["text"],
            is_edit=current_message.get("is_edit", False),
            reply_to_message_id=current_message.get("reply_to_message_id"),
        ))
        
        # Keep only last N messages
        if len(messages) > self.window_size:
            messages = messages[-self.window_size:]
        
        return messages
    
    async def _call_vertex_with_context(
        self,
        context: list[MessageContext],
        existing_state: Optional[SignalContextState] = None,
    ) -> Optional[SignalLifecycleContext]:
        """
        Call Vertex AI Gemini with context for lifecycle analysis.
        
        This is MANDATORY - there is no fallback.
        """
        current_msg = context[-1]
        
        # Format context messages
        context_messages_str = ""
        for i, msg in enumerate(context[:-1]):
            phase_indicator = ""
            if existing_state and msg.message_id in existing_state.context_message_ids:
                phase_indicator = f" [Phase: {existing_state.current_phase.value}]"
            context_messages_str += f"\n[Message {msg.message_id} @ {msg.timestamp}{phase_indicator}]\n{msg.text}\n"
            if msg.reply_to_message_id:
                context_messages_str += f"(Reply to message {msg.reply_to_message_id})\n"
        
        # Format state history
        state_history_str = "No existing state"
        if existing_state:
            state_history_str = f"""
Current Phase: {existing_state.current_phase.value}
Symbol: {existing_state.symbol}
Direction: {existing_state.direction}
Entry: {existing_state.entry_price}
Current SL: {existing_state.current_sl}
Current TP1: {existing_state.current_tp1}
Phase History: {json.dumps(existing_state.phase_history, default=str)}
Modifications: {existing_state.modification_count}
TP Hits: {json.dumps(existing_state.tp_hits, default=str)}
"""
        
        prompt = ENHANCED_LIFECYCLE_PROMPT.format(
            window_size=len(context),
            context_messages=context_messages_str,
            state_history=state_history_str,
            current_message_id=current_msg.message_id,
            current_timestamp=current_msg.timestamp,
            current_text=current_msg.text,
        )
        
        # Call Vertex AI
        if self._use_api_key:
            response_text = await self._run_vertex_api_key(prompt)
        else:
            response_text = await self._run_vertex_sdk(prompt)
        
        if not response_text:
            return None
        
        # Parse JSON response
        try:
            raw = response_text.strip()
            if raw.startswith("```"):
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            
            data = json.loads(raw)
            lifecycle = SignalLifecycleContext(**data)
            return lifecycle
            
        except json.JSONDecodeError as e:
            logger.error("Vertex AI returned invalid JSON: %s", str(e))
            logger.debug("Response: %s", response_text[:500])
            return None
        except Exception as e:
            logger.exception("Failed to parse Vertex AI response")
            return None
    
    def _enforce_valid_transition(
        self,
        current: SignalLifecycleContext,
        previous_phase: SignalPhase,
    ) -> SignalLifecycleContext:
        """
        Enforce deterministic phase transition rules.
        
        If the proposed transition is invalid, maintains the previous phase
        and logs a warning.
        """
        # If same phase, no transition needed
        if current.phase == previous_phase:
            return current
        
        # Check if transition is valid
        valid = False
        for rule in VALID_TRANSITIONS:
            if rule.from_phase == previous_phase and rule.to_phase == current.phase:
                if current.intent in rule.allowed_intents:
                    valid = True
                    break
        
        if not valid:
            logger.warning(
                "Invalid phase transition attempted: %s → %s (intent=%s). "
                "Maintaining previous phase.",
                previous_phase.value,
                current.phase.value,
                current.intent.value,
            )
            # Override to maintain valid state
            current.phase = previous_phase
            current.correlation_note = f"{current.correlation_note or ''} [Invalid transition blocked: {previous_phase.value} → {current.phase.value}]"
        else:
            logger.info(
                "Valid phase transition: %s → %s (intent=%s)",
                previous_phase.value,
                current.phase.value,
                current.intent.value,
            )
        
        return current
    
    async def _update_signal_state(
        self,
        lifecycle_data: SignalLifecycleContext,
        existing_state: SignalContextState,
        current_message: dict,
        db: AsyncSession,
    ) -> SignalLifecycleContext:
        """
        Update the persistent signal state with new lifecycle data.
        
        Updates the existing signal record with new phase, prices, and history.
        """
        # Find the signal record
        result = await db.execute(
            select(Signal).where(Signal.id == existing_state.signal_id)
        )
        signal = result.scalar_one_or_none()
        
        if not signal:
            return lifecycle_data
        
        # Build phase history entry
        history_entry = {
            "timestamp": current_message["timestamp"].isoformat(),
            "message_id": current_message["message_id"],
            "from_phase": existing_state.current_phase.value,
            "to_phase": lifecycle_data.phase.value,
            "intent": lifecycle_data.intent.value,
            "update_type": lifecycle_data.update_type.value if lifecycle_data.update_type else None,
        }
        
        # Update state
        new_state = existing_state.copy()
        new_state.current_phase = lifecycle_data.phase
        new_state.phase_history.append(history_entry)
        new_state.context_message_ids.append(current_message["message_id"])
        
        # Track modifications
        if lifecycle_data.phase == SignalPhase.MODIFIED:
            new_state.modified_at = current_message["timestamp"]
            new_state.modification_count += 1
            
            if lifecycle_data.new_stop_loss:
                new_state.current_sl = lifecycle_data.new_stop_loss
            if lifecycle_data.new_take_profit_1:
                new_state.current_tp1 = lifecycle_data.new_take_profit_1
            if lifecycle_data.new_take_profit_2:
                new_state.current_tp2 = lifecycle_data.new_take_profit_2
            if lifecycle_data.new_take_profit_3:
                new_state.current_tp3 = lifecycle_data.new_take_profit_3
        
        # Track TP hits
        if lifecycle_data.update_type == UpdateType.TP_PARTIAL:
            new_state.tp_hits.append({
                "timestamp": current_message["timestamp"].isoformat(),
                "message_id": current_message["message_id"],
                "tp_level": lifecycle_data.running_count,
            })
        
        # Track activation
        if lifecycle_data.phase == SignalPhase.ACTIVE and not new_state.activated_at:
            new_state.activated_at = current_message["timestamp"]
        
        # Track closure
        if lifecycle_data.phase == SignalPhase.CLOSED:
            new_state.closed_at = current_message["timestamp"]
        
        # Update signal record
        signal.lifecycle_phase = lifecycle_data.phase.value
        signal.message_intent = lifecycle_data.intent.value
        signal.update_type = lifecycle_data.update_type.value if lifecycle_data.update_type else None
        signal.context_state_json = new_state.model_dump_json()
        
        await db.commit()
        
        return lifecycle_data
    
    async def _run_vertex_api_key(self, prompt: str) -> Optional[str]:
        """Call Vertex AI using API key (REST API)."""
        import aiohttp
        
        project = settings.VERTEX_PROJECT_ID
        location = settings.VERTEX_LOCATION
        api_key = settings.VERTEX_API_KEY
        model = settings.VERTEX_MODEL or "gemini-2.0-flash"
        
        url = f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent"
        
        payload = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.05,  # Very low for determinism
                "maxOutputTokens": 1000,
            }
        }
        
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url, json=payload, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status == 429:
                        logger.error("Vertex API rate limit exceeded - MANDATORY service unavailable")
                        return None
                    
                    if response.status != 200:
                        error_text = await response.text()
                        logger.error("Vertex API error %d: %s", response.status, error_text[:500])
                        return None
                    
                    data = await response.json()
                    candidates = data.get("candidates", [])
                    if not candidates:
                        return None
                    
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if not parts:
                        return None
                    
                    return parts[0].get("text", "")
                    
        except Exception as e:
            logger.error("Vertex API request failed: %s", str(e)[:200])
            return None
    
    async def _run_vertex_sdk(self, prompt: str) -> Optional[str]:
        """Call Vertex AI using SDK (service account)."""
        import asyncio
        
        loop = asyncio.get_event_loop()
        
        def _sync_call() -> str:
            from google.oauth2 import service_account
            import vertexai
            from vertexai.generative_models import GenerationConfig, GenerativeModel
            
            sa_file = (
                settings.VERTEX_SERVICE_ACCOUNT_FILE or 
                os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
            )
            
            credentials = service_account.Credentials.from_service_account_file(
                sa_file,
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
            
            vertexai.init(
                project=settings.VERTEX_PROJECT_ID,
                location=settings.VERTEX_LOCATION,
                credentials=credentials,
            )
            
            model_name = settings.VERTEX_MODEL or "gemini-2.0-flash"
            model = GenerativeModel(model_name)
            
            resp = model.generate_content(
                prompt,
                generation_config=GenerationConfig(
                    temperature=0.05,  # Very low for determinism
                    max_output_tokens=1000,
                ),
            )
            return resp.text
        
        try:
            result = await asyncio.wait_for(
                loop.run_in_executor(None, _sync_call),
                timeout=30.0
            )
            return result
        except asyncio.TimeoutError:
            logger.error("Vertex SDK request timed out")
            return None
        except Exception as e:
            logger.error("Vertex SDK request failed: %s", str(e)[:200])
            return None


# ── Helper Functions ─────────────────────────────────────────────────


async def initialize_signal_state(
    signal: Signal,
    lifecycle: SignalLifecycleContext,
    db: AsyncSession,
) -> SignalContextState:
    """
    Initialize a new signal state record.
    
    Called when a new ENTRY signal is detected.
    """
    state = SignalContextState(
        signal_id=signal.id,
        telegram_message_id=signal.telegram_message_id or 0,
        channel_id=signal.channel_id or 0,
        symbol=lifecycle.symbol or "",
        direction=lifecycle.direction or "",
        current_phase=lifecycle.phase,
        entry_price=lifecycle.entry_price,
        current_sl=lifecycle.stop_loss,
        current_tp1=lifecycle.take_profit_1,
        current_tp2=lifecycle.take_profit_2,
        current_tp3=lifecycle.take_profit_3,
        phase_history=[{
            "timestamp": signal.received_at.isoformat() if signal.received_at else datetime.now(timezone.utc).isoformat(),
            "message_id": signal.telegram_message_id,
            "from_phase": None,
            "to_phase": lifecycle.phase.value,
            "intent": lifecycle.intent.value,
        }],
        context_message_ids=[signal.telegram_message_id] if signal.telegram_message_id else [],
        created_at=signal.received_at or datetime.now(timezone.utc),
    )
    
    # Save to signal record
    signal.context_state_json = state.model_dump_json()
    signal.lifecycle_phase = lifecycle.phase.value
    signal.message_intent = lifecycle.intent.value
    
    await db.commit()
    
    return state


async def find_parent_signal_id(
    lifecycle: SignalLifecycleContext,
    channel_id: int,
    db: AsyncSession,
) -> Optional[int]:
    """
    Find the parent signal ID for an update/close message.
    
    Uses the lifecycle context to find the correct parent.
    """
    if lifecycle.is_new_signal:
        return None
    
    # Strategy 1: Use parent_message_id from AI
    if lifecycle.parent_message_id:
        result = await db.execute(
            select(Signal.id)
            .where(
                and_(
                    Signal.channel_id == channel_id,
                    Signal.telegram_message_id == lifecycle.parent_message_id,
                )
            )
        )
        parent = result.scalar_one_or_none()
        if parent:
            return parent
    
    # Strategy 2: Find matching active signal by symbol/direction
    if lifecycle.symbol and lifecycle.direction:
        lookback = datetime.now(timezone.utc) - timedelta(hours=48)
        
        result = await db.execute(
            select(Signal)
            .where(
                and_(
                    Signal.channel_id == channel_id,
                    Signal.received_at >= lookback,
                    Signal.lifecycle_phase.in_(["ENTRY", "ACTIVE", "MODIFIED"]),
                )
            )
            .order_by(desc(Signal.received_at))
            .limit(10)
        )
        
        candidates = result.scalars().all()
        
        for candidate in candidates:
            if candidate.context_state_json:
                try:
                    state_data = json.loads(candidate.context_state_json)
                    if (
                        state_data.get("symbol") == lifecycle.symbol and
                        state_data.get("direction") == lifecycle.direction
                    ):
                        return candidate.id
                except (json.JSONDecodeError, TypeError):
                    continue
            
            # Fallback: check parsed_json
            if candidate.parsed_json:
                try:
                    parsed = json.loads(candidate.parsed_json)
                    if (
                        parsed.get("symbol") == lifecycle.symbol and
                        parsed.get("direction") == lifecycle.direction
                    ):
                        return candidate.id
                except json.JSONDecodeError:
                    continue
    
    return None
