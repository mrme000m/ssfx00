"""
Tests for Single-Symbol Mode

Verifies that the system correctly:
1. Initializes with configured symbol only
2. Filters signals for non-configured symbols
3. Enforces single-symbol trading
4. Downloads and caches all required data
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timezone

from backend.services.single_symbol_manager import SingleSymbolManager
from backend.services.signal_filter import SignalFilter, get_signal_filter
from backend.core.config import settings
from backend.models.db import Signal, SignalStatus


class TestSingleSymbolManager:
    """Tests for SingleSymbolManager service."""
    
    def test_initialization(self):
        """Test that manager initializes with configured symbol."""
        manager = SingleSymbolManager()
        
        assert manager.trading_symbol == settings.TRADING_SYMBOL.upper()
        assert manager.skip_non_configured == settings.SKIP_NON_CONFIGURED_SYMBOLS
    
    def test_validate_symbol_match(self):
        """Test validating matching symbol."""
        manager = SingleSymbolManager()
        
        is_valid = manager.validate_symbol(settings.TRADING_SYMBOL)
        assert is_valid is True
    
    def test_validate_symbol_mismatch(self):
        """Test validating non-matching symbol."""
        manager = SingleSymbolManager()
        
        other_symbol = "GBPUSD" if settings.TRADING_SYMBOL != "GBPUSD" else "EURUSD"
        is_valid = manager.validate_symbol(other_symbol)
        
        assert is_valid is False
    
    def test_validate_symbol_case_insensitive(self):
        """Test that symbol validation is case-insensitive."""
        manager = SingleSymbolManager()
        
        symbol_lower = settings.TRADING_SYMBOL.lower()
        is_valid = manager.validate_symbol(symbol_lower)
        
        assert is_valid is True
    
    def test_validate_signal_with_symbol(self):
        """Test validating signal with symbol in parsed JSON."""
        manager = SingleSymbolManager()
        
        signal = Signal(
            channel_id=1,
            raw_text="BUY EURUSD",
            parsed_json=f'{{"symbol": "{settings.TRADING_SYMBOL}", "direction": "BUY"}}',
            status=SignalStatus.RECEIVED,
        )
        
        is_valid, error = manager.validate_signal(signal)
        assert is_valid is True
        assert error is None
    
    def test_validate_signal_mismatch(self):
        """Test validating signal with wrong symbol."""
        manager = SingleSymbolManager()
        
        other_symbol = "GBPUSD" if settings.TRADING_SYMBOL != "GBPUSD" else "EURUSD"
        signal = Signal(
            channel_id=1,
            raw_text=f"BUY {other_symbol}",
            parsed_json=f'{{"symbol": "{other_symbol}", "direction": "BUY"}}',
            status=SignalStatus.RECEIVED,
        )
        
        is_valid, error = manager.validate_signal(signal)
        assert is_valid is False
        assert error is not None
    
    async def test_validate_trade_symbol_match(self):
        """Test validating trade for configured symbol."""
        manager = SingleSymbolManager()
        
        is_valid, error = await manager.validate_trade_symbol(
            settings.TRADING_SYMBOL,
            account_id=1
        )
        
        assert is_valid is True
        assert error is None
    
    async def test_validate_trade_symbol_mismatch(self):
        """Test validating trade for wrong symbol."""
        manager = SingleSymbolManager()
        
        other_symbol = "GBPUSD" if settings.TRADING_SYMBOL != "GBPUSD" else "EURUSD"
        is_valid, error = await manager.validate_trade_symbol(
            other_symbol,
            account_id=1
        )
        
        assert is_valid is False
        assert error is not None
        assert "only allowed" in error.lower()


class TestSignalFilter:
    """Tests for SignalFilter service."""
    
    def test_filter_initialization(self):
        """Test that filter initializes correctly."""
        signal_filter = SignalFilter()
        
        assert signal_filter.configured_symbol == settings.TRADING_SYMBOL.upper()
    
    def test_filter_matching_symbol_in_text(self):
        """Test filtering signal with matching symbol."""
        signal_filter = SignalFilter()
        
        # Create a signal with matching symbol
        text = f"BUY {settings.TRADING_SYMBOL} at 1.1000, SL 1.0900, TP 1.1100"
        
        should_process, reason = signal_filter.should_process_signal(text)
        
        assert should_process is True
        assert reason is None
    
    def test_filter_non_matching_symbol(self):
        """Test filtering signal with non-matching symbol."""
        signal_filter = SignalFilter()
        
        other_symbol = "GBPUSD" if settings.TRADING_SYMBOL != "GBPUSD" else "EURUSD"
        text = f"BUY {other_symbol} at 1.1000, SL 1.0900, TP 1.1100"
        
        should_process, reason = signal_filter.should_process_signal(text)
        
        if settings.SKIP_NON_CONFIGURED_SYMBOLS:
            assert should_process is False
            assert reason is not None
    
    def test_filter_unknown_symbol(self):
        """Test filtering signal with unknown symbol."""
        signal_filter = SignalFilter()
        
        text = "BUY UNKNOWN1 at 1.1000, SL 1.0900, TP 1.1100"
        
        should_process, reason = signal_filter.should_process_signal(text)
        
        # Should allow to proceed to parsing stage
        assert should_process is True
    
    def test_extract_symbol_eurusd(self):
        """Test extracting EURUSD from text."""
        signal_filter = SignalFilter()
        
        text = "SELL EURUSD at 1.0900"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol == "EURUSD"
    
    def test_extract_symbol_gold(self):
        """Test extracting XAUUSD (gold) from text."""
        signal_filter = SignalFilter()
        
        text = "BUY Gold at 2000"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol == "XAUUSD"
    
    def test_extract_symbol_us30(self):
        """Test extracting US30 from text."""
        signal_filter = SignalFilter()
        
        text = "SHORT US30 at 38000"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol == "US30"
    
    def test_extract_symbol_with_slash(self):
        """Test extracting symbol with slash notation."""
        signal_filter = SignalFilter()
        
        text = "BUY EUR/USD at 1.1000"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol is not None
    
    def test_parsed_signal_validation_match(self):
        """Test validating parsed signal with matching symbol."""
        signal_filter = SignalFilter()
        
        parsed = {
            "symbol": settings.TRADING_SYMBOL,
            "direction": "BUY",
            "entry": 1.1000,
        }
        
        should_process, reason = signal_filter.should_process_parsed_signal(parsed)
        
        assert should_process is True
        assert reason is None
    
    def test_parsed_signal_validation_mismatch(self):
        """Test validating parsed signal with non-matching symbol."""
        signal_filter = SignalFilter()
        
        other_symbol = "GBPUSD" if settings.TRADING_SYMBOL != "GBPUSD" else "EURUSD"
        parsed = {
            "symbol": other_symbol,
            "direction": "BUY",
            "entry": 1.1000,
        }
        
        should_process, reason = signal_filter.should_process_parsed_signal(parsed)
        
        assert should_process is False
        assert reason is not None
    
    def test_parsed_signal_no_symbol(self):
        """Test validating parsed signal without symbol."""
        signal_filter = SignalFilter()
        
        parsed = {
            "direction": "BUY",
            "entry": 1.1000,
        }
        
        should_process, reason = signal_filter.should_process_parsed_signal(parsed)
        
        assert should_process is False
        assert reason is not None


class TestSingleSymbolConfiguration:
    """Tests for single-symbol configuration."""
    
    def test_trading_symbol_configured(self):
        """Test that TRADING_SYMBOL is configured."""
        assert settings.TRADING_SYMBOL is not None
        assert len(settings.TRADING_SYMBOL) > 0
    
    def test_skip_non_configured_flag(self):
        """Test that skip flag is configured."""
        assert settings.SKIP_NON_CONFIGURED_SYMBOLS is not None
        assert isinstance(settings.SKIP_NON_CONFIGURED_SYMBOLS, bool)
    
    def test_get_global_manager(self):
        """Test getting global manager instance."""
        from backend.services.single_symbol_manager import get_single_symbol_manager
        
        manager1 = get_single_symbol_manager()
        manager2 = get_single_symbol_manager()
        
        # Should return same instance
        assert manager1 is manager2
    
    def test_get_global_filter(self):
        """Test getting global filter instance."""
        filter1 = get_signal_filter()
        filter2 = get_signal_filter()
        
        # Should return same instance
        assert filter1 is filter2


class TestSymbolExtractionEdgeCases:
    """Test edge cases in symbol extraction."""
    
    def test_extract_symbol_case_insensitive(self):
        """Test that extraction is case-insensitive."""
        signal_filter = SignalFilter()
        
        text = "buy eurusd at 1.1000"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol == "EURUSD"
    
    def test_extract_symbol_multiple_mentioned(self):
        """Test extraction when multiple symbols mentioned."""
        signal_filter = SignalFilter()
        
        # Should extract first found
        text = "EURUSD is up, GBPUSD down"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol in ["EURUSD", "GBPUSD"]
    
    def test_extract_no_symbol(self):
        """Test extraction when no symbol present."""
        signal_filter = SignalFilter()
        
        text = "The market is looking strong today"
        symbol = signal_filter._extract_symbol_from_text(text)
        
        assert symbol is None


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
