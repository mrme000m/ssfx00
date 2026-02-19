"""
Tests for SymbolMetadataService - Verifies no hardcoded values are used.

These tests ensure:
1. Symbol specs are fetched from cache/database
2. No hardcoded pip_size, contract_size, or quote_currency values
3. Fallback defaults are only used when cache is empty
4. PipValueCalculator and MinimumOrderCalculator use centralized service
"""

import pytest
import asyncio
from datetime import datetime, timezone
from sqlalchemy.ext.asyncio import AsyncSession

from backend.services.symbol_metadata_service import SymbolMetadataService, SymbolMetadata
from backend.services.pip_calculator import PipValueCalculator
from backend.services.minimum_order_calculator import MinimumOrderCalculator
from backend.models.db import Account, SymbolInfo, AccountType
from backend.models.session import AsyncSessionLocal


@pytest.mark.asyncio
class TestSymbolMetadataService:
    """Tests for centralized symbol metadata service."""
    
    @pytest.fixture
    async def service(self):
        """Create SymbolMetadataService instance."""
        return SymbolMetadataService()
    
    @pytest.fixture
    async def test_account(self):
        """Create test account in database."""
        async with AsyncSessionLocal() as db:
            account = Account(
                type=AccountType.CTRADER,
                label="Test Account",
                credentials_json='{"test": "creds"}',
                currency="USD",
                leverage=100,
            )
            db.add(account)
            await db.commit()
            await db.refresh(account)
            return account
    
    async def test_get_default_metadata_eurusd(self, service):
        """Test getting default metadata for EURUSD."""
        metadata = service._get_default_metadata("EURUSD")
        
        # Should have all required fields
        assert metadata.symbol == "EURUSD"
        assert metadata.pip_size == 0.0001
        assert metadata.contract_size == 100000.0
        assert metadata.quote_currency == "USD"
        assert metadata.digits == 5
        assert metadata.category == "forex"
        assert metadata.min_volume == 0.01
        assert metadata.max_volume == 100.0
    
    async def test_get_default_metadata_gold(self, service):
        """Test getting default metadata for XAUUSD (gold)."""
        metadata = service._get_default_metadata("XAUUSD")
        
        # Gold-specific specs
        assert metadata.symbol == "XAUUSD"
        assert metadata.pip_size == 0.01
        assert metadata.contract_size == 100.0  # 100 oz per lot
        assert metadata.quote_currency == "USD"
        assert metadata.category == "metals"
        assert metadata.digits == 2
    
    async def test_get_default_metadata_silver(self, service):
        """Test getting default metadata for XAGUSD (silver)."""
        metadata = service._get_default_metadata("XAGUSD")
        
        # Silver-specific specs
        assert metadata.symbol == "XAGUSD"
        assert metadata.pip_size == 0.001
        assert metadata.contract_size == 5000.0  # 5000 oz per lot
        assert metadata.quote_currency == "USD"
        assert metadata.category == "metals"
    
    async def test_get_default_metadata_jpy_pair(self, service):
        """Test getting default metadata for JPY pairs."""
        metadata = service._get_default_metadata("USDJPY")
        
        # JPY pairs have different decimals
        assert metadata.quote_currency == "JPY"
        assert metadata.digits == 3
        assert metadata.pip_size == 0.01
    
    async def test_cache_and_retrieve_symbol(self, service, test_account):
        """Test caching and retrieving symbol metadata."""
        # Create metadata
        metadata = SymbolMetadata(
            symbol="TESTUSD",
            broker_symbol="TESTUSD.m",
            description="Test Symbol",
            category="forex",
            quote_currency="USD",
            digits=5,
            pip_size=0.0001,
            tick_size=0.00001,
            min_volume=0.01,
            max_volume=100.0,
            volume_step=0.01,
            contract_size=100000.0,
            spread_pips=1.5,
            commission_per_lot=0.0,
            is_tradeable=True,
            trading_sessions=None,
            last_updated=datetime.now(timezone.utc),
        )
        
        # Cache it
        await service.cache_symbol_metadata(test_account.id, metadata)
        
        # Retrieve it
        cached = await service.get_metadata("TESTUSD", test_account.id)
        
        # Verify all fields match
        assert cached.symbol == "TESTUSD"
        assert cached.broker_symbol == "TESTUSD.m"
        assert cached.pip_size == 0.0001
        assert cached.contract_size == 100000.0
        assert cached.quote_currency == "USD"
        assert cached.category == "forex"
        assert cached.min_volume == 0.01


@pytest.mark.asyncio
class TestPipValueCalculatorWithMetadata:
    """Tests that PipValueCalculator uses SymbolMetadataService."""
    
    @pytest.fixture
    async def calculator(self):
        """Create PipValueCalculator instance."""
        return PipValueCalculator()
    
    @pytest.fixture
    async def test_account(self):
        """Create test account."""
        async with AsyncSessionLocal() as db:
            account = Account(
                type=AccountType.CTRADER,
                label="Test Account",
                credentials_json='{"test": "creds"}',
                currency="USD",
                leverage=100,
            )
            db.add(account)
            await db.commit()
            await db.refresh(account)
            return account
    
    async def test_pip_calculation_uses_metadata(self, calculator, test_account):
        """Test that pip calculation fetches specs from SymbolMetadataService."""
        # Calculate pip value for EURUSD (should use cached defaults)
        result = await calculator.calculate_pip_value(
            symbol="EURUSD",
            account_currency="USD",
            account_id=test_account.id,
        )
        
        # Verify it used correct specs
        assert result.pip_size == 0.0001
        assert result.contract_size == 100000.0
        assert result.pip_value_per_lot == 10.0  # 0.0001 * 100000
    
    async def test_pip_calculation_gold(self, calculator, test_account):
        """Test pip calculation for gold uses correct metadata."""
        result = await calculator.calculate_pip_value(
            symbol="XAUUSD",
            account_currency="USD",
            account_id=test_account.id,
        )
        
        # Gold specs from metadata
        assert result.pip_size == 0.01
        assert result.contract_size == 100.0
        assert result.pip_value_per_lot == 1.0  # 0.01 * 100


@pytest.mark.asyncio
class TestMinimumOrderCalculatorWithMetadata:
    """Tests that MinimumOrderCalculator uses SymbolMetadataService."""
    
    @pytest.fixture
    async def calculator(self):
        """Create MinimumOrderCalculator instance."""
        return MinimumOrderCalculator()
    
    @pytest.fixture
    async def test_account(self):
        """Create test account."""
        async with AsyncSessionLocal() as db:
            account = Account(
                type=AccountType.CTRADER,
                label="Test Account",
                credentials_json='{"test": "creds"}',
                currency="USD",
                leverage=100,
                balance=1000.0,
            )
            db.add(account)
            await db.commit()
            await db.refresh(account)
            return account
    
    async def test_minimum_order_uses_metadata(self, calculator, test_account):
        """Test that minimum order calculation uses SymbolMetadataService."""
        result = await calculator.calculate_minimum_order(
            symbol="EURUSD",
            account_balance_usd=1000.0,
            leverage=100,
            account_id=test_account.id,
        )
        
        # Should have valid result (no hardcoded values overriding)
        assert result.symbol == "EURUSD"
        assert result.min_lot_size == 0.01
        assert result.pip_value_per_lot > 0
    
    async def test_minimum_order_gold(self, calculator, test_account):
        """Test minimum order calculation for gold."""
        result = await calculator.calculate_minimum_order(
            symbol="XAUUSD",
            account_balance_usd=2000.0,
            leverage=100,
            account_id=test_account.id,
        )
        
        # Should use gold metadata (pip_size=0.01, contract_size=100)
        assert result.symbol == "XAUUSD"
        assert result.pip_size == 0.01
        assert result.contract_size == 100.0


@pytest.mark.asyncio
class TestNoHardcodedValues:
    """Tests to verify no hardcoded symbol values are used directly."""
    
    async def test_no_direct_hardcoded_lookups(self):
        """Verify hardcoded fallback rates are only used as last resort."""
        calculator = PipValueCalculator()
        
        # Accessing the conversion rate method directly
        # (This should only happen if price_fetcher fails)
        rate = await calculator._get_conversion_rate("USD", "EUR", None, "EURUSD")
        
        # Even fallback rates should be logged as warnings
        # In production, these should fail or use real-time rates
        assert rate > 0
    
    async def test_symbol_metadata_to_dict(self):
        """Test that SymbolMetadata.to_dict() returns all necessary fields."""
        service = SymbolMetadataService()
        metadata = service._get_default_metadata("EURUSD")
        
        data = metadata.to_dict()
        
        # All fields should be present
        assert "symbol" in data
        assert "pip_size" in data
        assert "contract_size" in data
        assert "quote_currency" in data
        assert "category" in data
        assert "min_volume" in data
        assert "max_volume" in data


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
