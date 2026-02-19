"""
Signal Filter Service

Filters signals based on single-symbol mode configuration.
Only allows processing of signals that match the configured trading symbol.
"""

import logging
import json
from typing import Optional

from backend.core.config import settings
from backend.services.single_symbol_manager import get_single_symbol_manager
from backend.models.db import Signal, SignalStatus

logger = logging.getLogger(__name__)


class SignalFilter:
    """
    Filters incoming signals to match configured trading symbol.
    
    In single-symbol mode:
    - Only processes signals for the configured symbol
    - Automatically skips signals for other symbols
    - Logs skipped signals for audit trail
    """
    
    def __init__(self):
        self.single_symbol_mgr = get_single_symbol_manager()
        self.configured_symbol = settings.TRADING_SYMBOL.upper()
    
    def should_process_signal(self, raw_text: str) -> tuple[bool, Optional[str]]:
        """
        Determine if a signal should be processed based on symbol.
        
        Args:
            raw_text: Raw signal message text
        
        Returns:
            Tuple of (should_process, reason_if_skip)
        """
        # Try to extract symbol from message
        extracted_symbol = self._extract_symbol_from_text(raw_text)
        
        if not extracted_symbol:
            # Could not extract symbol - allow to proceed to parsing stage
            logger.debug("Could not extract symbol from signal, will attempt parsing")
            return True, None
        
        # Check if symbol matches configured symbol
        extracted_upper = extracted_symbol.upper()
        if extracted_upper != self.configured_symbol:
            reason = f"Signal is for {extracted_symbol}, not {self.configured_symbol}"
            logger.warning(f"Skipping signal: {reason}")
            return False, reason
        
        return True, None
    
    def should_process_parsed_signal(self, parsed_data: dict) -> tuple[bool, Optional[str]]:
        """
        Determine if a parsed signal should be processed.
        
        Args:
            parsed_data: Parsed signal data dict
        
        Returns:
            Tuple of (should_process, reason_if_skip)
        """
        symbol = parsed_data.get("symbol", "").upper()
        
        if not symbol:
            # No symbol in parsed data - skip
            reason = "Parsed signal has no symbol"
            logger.warning(f"Skipping signal: {reason}")
            return False, reason
        
        if symbol != self.configured_symbol:
            reason = f"Signal is for {symbol}, not {self.configured_symbol}"
            logger.warning(f"Skipping signal: {reason}")
            return False, reason
        
        return True, None
    
    async def validate_signal_object(self, signal: Signal) -> tuple[bool, Optional[str]]:
        """
        Validate that a Signal object is for the configured symbol.
        
        Args:
            signal: Signal database object
        
        Returns:
            Tuple of (is_valid, error_message)
        """
        # Try to extract from parsed JSON first
        if signal.parsed_json:
            try:
                parsed = json.loads(signal.parsed_json)
                symbol = parsed.get("symbol", "").upper()
                
                if symbol:
                    if symbol != self.configured_symbol:
                        reason = f"Signal is for {symbol}, not configured {self.configured_symbol}"
                        return False, reason
                    return True, None
            except json.JSONDecodeError:
                logger.debug("Could not parse signal JSON")
        
        # Try to extract from raw text
        extracted = self._extract_symbol_from_text(signal.raw_text)
        if extracted:
            if extracted.upper() != self.configured_symbol:
                reason = f"Signal is for {extracted}, not configured {self.configured_symbol}"
                return False, reason
        
        # If we can't determine symbol, allow to proceed
        return True, None
    
    def _extract_symbol_from_text(self, text: str) -> Optional[str]:
        """
        Try to extract trading symbol from raw signal text.
        
        Looks for common patterns:
        - "EURUSD" or "EUR/USD"
        - "Gold" or "XAUUSD"
        - "US30" or "DJI"
        etc.
        """
        text_upper = text.upper()
        
        # Common forex pairs
        forex_pairs = [
            "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD",
            "AUDUSD", "NZDUSD", "NZDJPY", "GBPJPY", "EURJPY",
            "EURGBP", "EURCHF", "EURCAD", "AUDNZD", "AUDJPY",
            "CADCHF", "CADJPY", "CHFJPY", "GBPCHF",
        ]
        
        # Precious metals
        metals = ["XAUUSD", "GOLD", "XAGUSD", "SILVER"]
        
        # Indices
        indices = ["US30", "NAS100", "SPX500", "UK100", "GER30", "EU50", "JPN225"]
        
        # Commodities
        commodities = ["BRENT", "WTI", "OIL", "NATGAS"]
        
        all_symbols = forex_pairs + metals + indices + commodities
        
        for symbol in all_symbols:
            # Check for exact match or with slash notation
            if symbol in text_upper or symbol.replace("USD", "/USD") in text_upper:
                return symbol
            
            # Check for special cases
            if "GOLD" in text_upper and "XAU" not in text_upper:
                return "XAUUSD"
            if "SILVER" in text_upper and "XAG" not in text_upper:
                return "XAGUSD"
            if "OIL" in text_upper and "WTI" not in text_upper:
                return "WTI"
        
        return None
    
    def log_skip_reason(self, reason: str, raw_text: str = "") -> None:
        """Log why a signal was skipped."""
        logger.warning(f"⏭️  Skipped signal: {reason}")
        if raw_text and len(raw_text) < 200:
            logger.debug(f"   Message: {raw_text[:200]}")


# Global instance
_signal_filter: Optional[SignalFilter] = None


def get_signal_filter() -> SignalFilter:
    """Get or create the global SignalFilter instance."""
    global _signal_filter
    if _signal_filter is None:
        _signal_filter = SignalFilter()
    return _signal_filter
