"""
Signal Lifecycle Parser with Vertex AI Gemini Context-Aware Analysis.

This service uses Google Vertex AI Gemini to analyze signals in context,
tracking their complete lifecycle through multiple messages.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.models.db import Signal, Channel
from backend.schemas.signal_lifecycle import (
    SignalLifecycleContext,
    ContextWindow,
    MessageContext,
    SignalIntent,
    SignalPhase,
    VERTEX_LIFECYCLE_PROMPT,
)
from backend.services.symbol_normalizer import normalize_symbol

logger = logging.getLogger(__name__)


class SignalLifecycleParser:
    """
    Context-aware signal parser using Vertex AI Gemini.
    
    Maintains a sliding window of recent messages to understand
    signal lifecycle across multiple updates.
    """
    
    def __init__(self, window_size: int = 10):
        """
        Initialize the lifecycle parser.
        
        Args:
            window_size: Number of recent messages to include in context
        """
        self.window_size = window_size
        self._validate_config()
    
    def _validate_config(self) -> None:
        """Validate that Vertex AI is properly configured."""
        if not settings.VERTEX_PROJECT_ID or not settings.VERTEX_LOCATION:
            raise ValueError(
                "Vertex AI not configured. Set VERTEX_PROJECT_ID and VERTEX_LOCATION in .env"
            )
        
        has_api_key = bool(settings.VERTEX_API_KEY)
        has_service_account = bool(
            settings.VERTEX_SERVICE_ACCOUNT_FILE or 
            os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
        )
        
        if not has_api_key and not has_service_account:
            raise ValueError(
                "Vertex AI authentication not configured. "
                "Set either VERTEX_API_KEY or VERTEX_SERVICE_ACCOUNT_FILE"
            )
    
    async def parse_with_context(
        self,
        current_message: dict,
        channel_id: int,
        db: AsyncSession,
    ) -> SignalLifecycleContext:
        """
        Parse a message with full context from previous messages.
        
        Args:
            current_message: Dict with keys: message_id, timestamp, text, is_edit, reply_to_message_id
            channel_id: Database ID of the channel
            db: Database session
            
        Returns:
            SignalLifecycleContext with full analysis
        """
        # Build context window
        context = await self._build_context_window(
            current_message=current_message,
            channel_id=channel_id,
            db=db,
        )
        
        # Call Vertex AI
        lifecycle_data = await self._call_vertex_with_context(context)
        
        if not lifecycle_data:
            # Fallback: treat as standalone message
            logger.warning("Vertex AI context parsing failed, treating as standalone")
            return self._create_fallback_context(current_message)
        
        # Normalize symbol if present
        if lifecycle_data.symbol:
            lifecycle_data.symbol = normalize_symbol(lifecycle_data.symbol)
        
        return lifecycle_data
    
    async def _build_context_window(
        self,
        current_message: dict,
        channel_id: int,
        db: AsyncSession,
    ) -> ContextWindow:
        """
        Build a context window of recent messages from the channel.
        
        Args:
            current_message: Current message being analyzed
            channel_id: Channel database ID
            db: Database session
            
        Returns:
            ContextWindow with last N messages including current
        """
        current_timestamp = current_message["timestamp"]
        
        # Fetch last N messages from database (excluding current)
        # Look back up to 24 hours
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
            .order_by(Signal.received_at.desc())
            .limit(self.window_size - 1)  # -1 to leave room for current
        )
        
        previous_signals = list(result.scalars().all())
        previous_signals.reverse()  # Oldest first
        
        # Build message contexts
        messages: list[MessageContext] = []
        
        for sig in previous_signals:
            messages.append(MessageContext(
                message_id=sig.telegram_message_id or 0,
                timestamp=sig.received_at,
                text=sig.raw_text,
                is_edit=sig.is_edit,
                reply_to_message_id=sig.telegram_reply_to_message_id,
            ))
        
        # Add current message
        current_index = len(messages)
        messages.append(MessageContext(
            message_id=current_message["message_id"],
            timestamp=current_message["timestamp"],
            text=current_message["text"],
            is_edit=current_message.get("is_edit", False),
            reply_to_message_id=current_message.get("reply_to_message_id"),
        ))
        
        return ContextWindow(
            messages=messages,
            current_message_index=current_index,
        )
    
    async def _call_vertex_with_context(
        self,
        context: ContextWindow,
    ) -> Optional[SignalLifecycleContext]:
        """
        Call Vertex AI Gemini with context window for lifecycle analysis.
        
        Args:
            context: Context window with messages
            
        Returns:
            Parsed SignalLifecycleContext or None if failed
        """
        # Build prompt
        current_msg = context.messages[context.current_message_index]
        
        # Format context messages
        context_messages_str = ""
        for i, msg in enumerate(context.messages[:-1]):  # All except current
            context_messages_str += f"\n[Message {msg.message_id} @ {msg.timestamp}]\n{msg.text}\n"
            if msg.reply_to_message_id:
                context_messages_str += f"(Reply to message {msg.reply_to_message_id})\n"
        
        prompt = VERTEX_LIFECYCLE_PROMPT.format(
            window_size=len(context.messages),
            context_messages=context_messages_str,
            current_message_id=current_msg.message_id,
            current_timestamp=current_msg.timestamp,
            current_text=current_msg.text,
        )
        
        # Call Vertex AI (use existing methods from signal_parser.py)
        if settings.VERTEX_API_KEY:
            response_text = await self._run_vertex_api_key(prompt)
        else:
            response_text = await self._run_vertex_sdk(prompt)
        
        if not response_text:
            return None
        
        # Parse JSON response
        try:
            # Strip markdown code fences if present
            raw = response_text.strip()
            if raw.startswith("```"):
                import re
                raw = re.sub(r"^```(?:json)?\s*", "", raw)
                raw = re.sub(r"\s*```$", "", raw)
            
            data = json.loads(raw)
            
            # Convert to Pydantic model
            lifecycle = SignalLifecycleContext(**data)
            return lifecycle
            
        except json.JSONDecodeError as e:
            logger.warning("Vertex AI returned invalid JSON: %s", str(e))
            logger.debug("Response: %s", response_text[:500])
            return None
        except Exception as e:
            logger.exception("Failed to parse Vertex AI response")
            return None
    
    async def _run_vertex_api_key(self, prompt: str) -> Optional[str]:
        """Call Vertex AI using API key (REST API)."""
        import aiohttp
        
        project = settings.VERTEX_PROJECT_ID
        location = settings.VERTEX_LOCATION
        api_key = settings.VERTEX_API_KEY
        model = settings.VERTEX_MODEL or "gemini-2.0-flash"
        
        url = f"https://aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/publishers/google/models/{model}:generateContent"
        
        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}]
                }
            ],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 1000,  # Larger for lifecycle context
            }
        }
        
        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key,
        }
        
        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:
                    if response.status == 429:
                        logger.warning("Vertex API rate limit exceeded")
                        return None
                    
                    if response.status != 200:
                        error_text = await response.text()
                        logger.warning("Vertex API error %d: %s", response.status, error_text[:200])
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
            logger.warning("Vertex API request failed: %s", str(e)[:200])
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
                    temperature=0.1,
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
            logger.warning("Vertex SDK request timed out")
            return None
        except Exception as e:
            logger.warning("Vertex SDK request failed: %s", str(e)[:200])
            return None
    
    def _create_fallback_context(self, message: dict) -> SignalLifecycleContext:
        """Create a minimal context when Vertex AI fails."""
        return SignalLifecycleContext(
            intent=SignalIntent.UNKNOWN,
            phase=SignalPhase.ENTRY,
            confidence=0.0,
            is_new_signal=True,
            parent_message_id=None,
            correlation_note="Fallback: Vertex AI parsing failed",
            symbol=None,
            direction=None,
            entry_price=None,
            stop_loss=None,
            take_profit_1=None,
            take_profit_2=None,
            take_profit_3=None,
            order_type=None,
            extracted_text=message["text"][:200],
            reasoning="Fallback mode - no AI analysis available",
        )


# ── Helper Functions ──────────────────────────────────────────────────


async def find_parent_signal(
    lifecycle: SignalLifecycleContext,
    channel_id: int,
    db: AsyncSession,
) -> Optional[int]:
    """
    Find the parent signal ID based on lifecycle context.
    
    Args:
        lifecycle: Parsed lifecycle context
        channel_id: Channel database ID
        db: Database session
        
    Returns:
        Parent signal database ID or None
    """
    if lifecycle.is_new_signal:
        return None
    
    # Strategy 1: Use parent_message_id if provided by AI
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
    
    # Strategy 2: Find most recent signal with matching symbol/direction
    if lifecycle.symbol and lifecycle.direction:
        # Look back up to 48 hours for matching signal
        lookback = datetime.now(timezone.utc) - timedelta(hours=48)
        
        result = await db.execute(
            select(Signal.id)
            .where(
                and_(
                    Signal.channel_id == channel_id,
                    Signal.received_at >= lookback,
                    Signal.message_intent == "ENTRY",
                )
            )
            .order_by(Signal.received_at.desc())
        )
        
        candidates = result.scalars().all()
        
        for candidate_id in candidates:
            # Check parsed_json for symbol/direction match
            candidate_result = await db.execute(
                select(Signal).where(Signal.id == candidate_id)
            )
            candidate = candidate_result.scalar_one_or_none()
            
            if candidate and candidate.parsed_json:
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
