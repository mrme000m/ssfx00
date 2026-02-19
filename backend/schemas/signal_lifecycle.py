"""
Signal Lifecycle Schemas for Vertex AI Gemini Context-Aware Parsing.

This module defines the structured output schemas for tracking signal lifecycle
phases through multiple Telegram messages with stateful context.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field


# ── Signal Lifecycle State Machine ──────────────────────────────────


class SignalPhase(str, enum.Enum):
    """
    Deterministic phases of a trading signal lifecycle.
    
    State transitions:
      ENTRY → ACTIVE → MODIFIED* → CLOSED
                    ↘ INVALIDATED
    """
    ENTRY = "ENTRY"           # Initial signal with entry, SL, TP
    ACTIVE = "ACTIVE"         # Signal confirmed/activated (trade opened)
    MODIFIED = "MODIFIED"     # SL/TP adjusted, partial close
    CLOSED = "CLOSED"         # Final outcome: TP hit, SL hit, manual close
    INVALIDATED = "INVALIDATED"  # Signal cancelled/deleted before execution


class SignalIntent(str, enum.Enum):
    """Message intent classification."""
    ENTRY = "ENTRY"           # New signal entry
    UPDATE = "UPDATE"         # Update to existing signal
    CLOSE = "CLOSE"           # Close/outcome notification
    MODIFY = "MODIFY"         # Modify SL/TP
    CANCEL = "CANCEL"         # Cancel signal
    INFO = "INFO"             # Informational (not actionable)
    UNKNOWN = "UNKNOWN"       # Cannot determine


class UpdateType(str, enum.Enum):
    """Specific type of signal update."""
    BREAKEVEN = "BREAKEVEN"           # SL moved to breakeven
    TRAILING_STOP = "TRAILING_STOP"   # SL trailed
    TP_PARTIAL = "TP_PARTIAL"         # Partial TP hit
    SL_ADJUST = "SL_ADJUST"           # SL manually adjusted
    TP_ADJUST = "TP_ADJUST"           # TP manually adjusted
    ENTRY_FILL = "ENTRY_FILL"         # Entry order filled
    PENDING_ACTIVATED = "PENDING_ACTIVATED"  # Pending order activated
    OTHER = "OTHER"


class CloseReason(str, enum.Enum):
    """Reason for signal closure."""
    TP_HIT = "TP_HIT"             # Take profit reached
    SL_HIT = "SL_HIT"             # Stop loss hit
    MANUAL_CLOSE = "MANUAL_CLOSE"  # Manually closed
    BREAKEVEN = "BREAKEVEN"       # Closed at breakeven
    PARTIAL_CLOSE = "PARTIAL_CLOSE"  # Partially closed
    EXPIRED = "EXPIRED"           # Order expired
    UNKNOWN = "UNKNOWN"


# ── Pydantic Schemas for Vertex AI Structured Output ────────────────


class SignalLifecycleContext(BaseModel):
    """
    Complete context for a signal extracted from message history.
    
    This is what Vertex AI returns after analyzing the last N messages.
    """
    
    # ── Message Classification ──
    intent: SignalIntent = Field(
        description="Primary intent of this message (ENTRY, UPDATE, CLOSE, etc.)"
    )
    phase: SignalPhase = Field(
        description="Current phase in signal lifecycle"
    )
    confidence: float = Field(
        ge=0.0, le=1.0,
        description="Confidence that this is a trading signal (0-1)"
    )
    
    # ── Signal Correlation ──
    is_new_signal: bool = Field(
        description="True if this is a new entry signal, False if update to existing"
    )
    parent_message_id: Optional[int] = Field(
        None,
        description="Telegram message ID of the parent signal (if this is an update)"
    )
    correlation_note: Optional[str] = Field(
        None,
        description="Explanation of how this message relates to previous messages"
    )
    
    # ── Core Signal Data ──
    symbol: Optional[str] = Field(None, description="Trading symbol (e.g., XAUUSD)")
    direction: Optional[str] = Field(None, description="BUY or SELL")
    entry_price: Optional[float] = Field(None, description="Entry price")
    stop_loss: Optional[float] = Field(None, description="Stop loss price")
    take_profit_1: Optional[float] = Field(None, description="First take profit")
    take_profit_2: Optional[float] = Field(None, description="Second take profit")
    take_profit_3: Optional[float] = Field(None, description="Third take profit")
    order_type: Optional[str] = Field(None, description="MARKET, LIMIT, or STOP")
    
    # ── Update/Modification Data ──
    update_type: Optional[UpdateType] = Field(
        None,
        description="Type of update if this is a modification"
    )
    new_stop_loss: Optional[float] = Field(
        None,
        description="Updated SL (if modified)"
    )
    new_take_profit_1: Optional[float] = Field(None, description="Updated TP1")
    new_take_profit_2: Optional[float] = Field(None, description="Updated TP2")
    new_take_profit_3: Optional[float] = Field(None, description="Updated TP3")
    
    # ── Closure Data ──
    close_reason: Optional[CloseReason] = Field(
        None,
        description="Reason for closure if phase=CLOSED"
    )
    close_price: Optional[float] = Field(None, description="Closing price")
    pnl_pips: Optional[float] = Field(None, description="Profit/loss in pips")
    pnl_percent: Optional[float] = Field(None, description="Profit/loss in %")
    pnl_amount: Optional[float] = Field(None, description="Profit/loss in currency")
    
    # ── Contextual Metadata ──
    is_partial_close: bool = Field(
        False,
        description="True if this is a partial closure (not full close)"
    )
    running_count: int = Field(
        0,
        description="For multi-TP signals: count of TPs hit so far"
    )
    
    # ── Raw Extraction ──
    extracted_text: Optional[str] = Field(
        None,
        description="Key text extracted from message that led to this classification"
    )
    reasoning: Optional[str] = Field(
        None,
        description="Brief explanation of the classification decision"
    )


class ContextWindow(BaseModel):
    """
    Context window containing last N messages from a channel.
    Passed to Vertex AI for analysis.
    """
    messages: list[MessageContext] = Field(
        description="Ordered list of messages (oldest first)"
    )
    current_message_index: int = Field(
        description="Index of the message being analyzed (0-based)"
    )


class MessageContext(BaseModel):
    """Single message in the context window."""
    message_id: int = Field(description="Telegram message ID")
    timestamp: datetime = Field(description="Message timestamp")
    text: str = Field(description="Raw message text")
    is_edit: bool = Field(default=False, description="Is this an edit of previous message")
    reply_to_message_id: Optional[int] = Field(
        None,
        description="Message ID this replies to (if any)"
    )


# ── Database Integration Models ──


class SignalLifecycleUpdate(BaseModel):
    """
    Update to apply to Signal model based on Vertex AI analysis.
    """
    message_intent: SignalIntent
    phase: SignalPhase
    update_type: Optional[UpdateType] = None
    parent_signal_id: Optional[int] = None
    correlation_note: Optional[str] = None
    
    # Updated values
    parsed_data: dict[str, Any]  # JSON with all signal data
    confidence: float
    
    # Closure info
    close_reason: Optional[CloseReason] = None
    close_price: Optional[float] = None
    pnl_pips: Optional[float] = None


# ── Vertex AI Prompt Template ──

VERTEX_LIFECYCLE_PROMPT = """You are an expert trading signal lifecycle analyzer. You will receive a context window of the last {window_size} messages from a Telegram trading channel.

Your task is to analyze the CURRENT message (marked below) in the context of previous messages and determine:
1. What phase of the signal lifecycle this message represents
2. Whether this is a new signal or an update to a previous signal
3. Extract all relevant trading data (prices, symbols, directions, etc.)
4. Track signal modifications and closures

CONTEXT WINDOW (last {window_size} messages):
{context_messages}

CURRENT MESSAGE TO ANALYZE:
Message ID: {current_message_id}
Timestamp: {current_timestamp}
Text:
{current_text}

Return ONLY a JSON object matching this exact schema (no markdown, no code fences):
{{
  "intent": "ENTRY|UPDATE|CLOSE|MODIFY|CANCEL|INFO|UNKNOWN",
  "phase": "ENTRY|ACTIVE|MODIFIED|CLOSED|INVALIDATED",
  "confidence": 0.0-1.0,
  
  "is_new_signal": true|false,
  "parent_message_id": null or message_id,
  "correlation_note": "explanation of relationship to previous messages",
  
  "symbol": "XAUUSD" or null,
  "direction": "BUY|SELL" or null,
  "entry_price": number or null,
  "stop_loss": number or null,
  "take_profit_1": number or null,
  "take_profit_2": number or null,
  "take_profit_3": number or null,
  "order_type": "MARKET|LIMIT|STOP" or null,
  
  "update_type": "BREAKEVEN|TRAILING_STOP|TP_PARTIAL|SL_ADJUST|TP_ADJUST|ENTRY_FILL|PENDING_ACTIVATED|OTHER" or null,
  "new_stop_loss": number or null,
  "new_take_profit_1": number or null,
  "new_take_profit_2": number or null,
  "new_take_profit_3": number or null,
  
  "close_reason": "TP_HIT|SL_HIT|MANUAL_CLOSE|BREAKEVEN|PARTIAL_CLOSE|EXPIRED|UNKNOWN" or null,
  "close_price": number or null,
  "pnl_pips": number or null,
  "pnl_percent": number or null,
  "pnl_amount": number or null,
  
  "is_partial_close": true|false,
  "running_count": 0,
  
  "extracted_text": "key text that led to this classification",
  "reasoning": "brief explanation of your decision"
}}

IMPORTANT RULES:
1. If this message refers to a previous signal (e.g., "TP1 hit", "SL moved to BE"), set is_new_signal=false and provide parent_message_id
2. Track the signal lifecycle: ENTRY → ACTIVE → MODIFIED* → CLOSED
3. For CLOSE phase, always determine close_reason (TP_HIT, SL_HIT, MANUAL_CLOSE, etc.)
4. Extract PnL when mentioned (pips, %, or currency amount)
5. Normalize symbols: GOLD→XAUUSD, US30→US30, SILVER→XAGUSD
6. If confidence < 0.5, this is likely not a trading signal
7. Use correlation_note to explain relationships (e.g., "This is TP1 hit notification for XAUUSD BUY from message 123")
"""
