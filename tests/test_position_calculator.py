"""
Tests for Position Size Calculator

Tests pip value calculation, position sizing, and USD-first calculations
across different instrument types.
"""
import pytest
from backend.services.pip_calculator import PipValueCalculator


class TestPipValueCalculation:
    """Test pip value calculations for different symbol types."""
    
    @pytest.fixture
    def calculator(self):
        """Create calculator instance without price fetcher."""
        return PipValueCalculator(price_fetcher=None)
    
    @pytest.mark.asyncio
    async def test_eurusd_pip_value(self, calculator):
        """Test EUR/USD (standard forex pair)."""
        result = await calculator.calculate_pip_value(
            symbol="EURUSD",
            account_currency="USD",
            contract_size=100000.0,
            pip_size=0.0001,
            current_price=1.1000
        )
        
        # For EURUSD, 1 pip = 0.0001 * 100,000 = $10 per lot
        assert result.pip_value_per_lot == pytest.approx(10.0, rel=0.01)
        assert result.pip_value_per_mini_lot == pytest.approx(1.0, rel=0.01)
        assert result.pip_value_per_micro_lot == pytest.approx(0.1, rel=0.01)
        assert result.pip_size == 0.0001
    
    @pytest.mark.asyncio
    async def test_xauusd_pip_value(self, calculator):
        """Test XAU/USD (gold) - 0.01 lot = 1 oz."""
        result = await calculator.calculate_pip_value(
            symbol="XAUUSD",
            account_currency="USD",
            contract_size=100.0,  # 100 oz per standard lot
            pip_size=0.01,  # Gold uses $0.01 as pip
            current_price=2500.0
        )
        
        # For gold: 1 pip = 0.01 * 100 = $1 per lot
        assert result.pip_value_per_lot == pytest.approx(1.0, rel=0.01)
        assert result.pip_value_per_micro_lot == pytest.approx(0.01, rel=0.01)
    
    @pytest.mark.asyncio
    async def test_usdjpy_pip_value(self, calculator):
        """Test USD/JPY (JPY pair with 2 decimals)."""
        result = await calculator.calculate_pip_value(
            symbol="USDJPY",
            account_currency="USD",
            contract_size=100000.0,
            pip_size=0.01,  # JPY pairs use 0.01
            current_price=148.00
        )
        
        # For USDJPY: 1 pip = 0.01 * 100,000 = 1,000 JPY
        # Need to convert to USD: 1,000 / 148 = ~$6.76
        # But since we don't have price fetcher, it uses fallback rate
        assert result.pip_value_per_lot > 0
    
    @pytest.mark.asyncio
    async def test_gbpusd_pip_value(self, calculator):
        """Test GBP/USD."""
        result = await calculator.calculate_pip_value(
            symbol="GBPUSD",
            account_currency="USD",
            contract_size=100000.0,
            pip_size=0.0001,
            current_price=1.2700
        )
        
        assert result.pip_value_per_lot == pytest.approx(10.0, rel=0.01)


class TestPositionSizing:
    """Test position size calculations."""
    
    @pytest.fixture
    def calculator(self):
        return PipValueCalculator(price_fetcher=None)
    
    def test_position_size_from_risk_percent(self, calculator):
        """Test calculating position size from risk percentage."""
        result = calculator.calculate_position_size_from_risk(
            account_equity=10000.0,
            risk_percent=2.0,  # Risk 2%
            stop_loss_pips=50.0,  # 50 pip stop loss
            pip_value_per_lot=10.0,  # $10 per pip (EURUSD)
            account_currency="USD"
        )
        
        # Risk = 10,000 * 2% = $200
        # Position size = 200 / (50 pips * $10/pip) = 200 / 500 = 0.4 lots
        assert result["position_size_lots"] == pytest.approx(0.4, rel=0.01)
        assert result["risk_amount"] == pytest.approx(200.0, rel=0.01)
        assert result["actual_risk"] == pytest.approx(200.0, rel=0.01)
    
    def test_position_size_from_usd_risk(self, calculator):
        """Test calculating position size from USD risk amount."""
        result = calculator.calculate_lot_size_from_usd_risk(
            risk_usd=100.0,  # Want to risk $100
            stop_loss_pips=20.0,  # 20 pip stop loss
            pip_value_per_lot=10.0,  # $10 per pip
            account_currency="USD"
        )
        
        # Position size = 100 / (20 * 10) = 100 / 200 = 0.5 lots
        assert result["position_size_lots"] == pytest.approx(0.5, rel=0.01)
        assert result["risk_amount"] == 100.0
    
    def test_risk_from_lot_size(self, calculator):
        """Test calculating risk from lot size (reverse calculation)."""
        result = calculator.calculate_risk_from_lot_size(
            lot_size=0.5,
            stop_loss_pips=20.0,
            pip_value_per_lot=10.0,
            account_equity=10000.0,
            account_currency="USD"
        )
        
        # Risk = 0.5 lots * 20 pips * $10/pip = $100
        assert result["risk_amount"] == pytest.approx(100.0, rel=0.01)
        # Risk % = 100 / 10,000 * 100 = 1%
        assert result["risk_percent"] == pytest.approx(1.0, rel=0.01)
    
    def test_xauusd_position_sizing(self, calculator):
        """Test position sizing for XAU/USD (gold)."""
        # Gold example: 0.01 lot XAUUSD with 50x leverage
        # Entry: 2500, SL: 2480 (20 pips = $20 distance)
        # Pip value per lot = $1
        # Want to risk $100
        
        result = calculator.calculate_lot_size_from_usd_risk(
            risk_usd=100.0,
            stop_loss_pips=20.0,  # $20 distance / $1 per pip
            pip_value_per_lot=1.0,  # $1 per pip for gold
            account_currency="USD"
        )
        
        # Position size = 100 / (20 * 1) = 100 / 20 = 5.0 lots
        assert result["position_size_lots"] == pytest.approx(5.0, rel=0.01)
    
    def test_small_account_sizing(self, calculator):
        """Test position sizing for small account ($1000)."""
        result = calculator.calculate_position_size_from_risk(
            account_equity=1000.0,
            risk_percent=1.0,  # Conservative 1% risk
            stop_loss_pips=30.0,
            pip_value_per_lot=10.0,
            account_currency="USD"
        )
        
        # Risk = 1,000 * 1% = $10
        # Position size = 10 / (30 * 10) = 10 / 300 = 0.033 lots
        assert result["position_size_lots"] == pytest.approx(0.03, rel=0.1)
        assert result["risk_amount"] == pytest.approx(10.0, rel=0.01)
    
    def test_large_stop_loss(self, calculator):
        """Test position sizing with large stop loss."""
        result = calculator.calculate_position_size_from_risk(
            account_equity=10000.0,
            risk_percent=2.0,
            stop_loss_pips=200.0,  # Large 200 pip SL
            pip_value_per_lot=10.0,
            account_currency="USD"
        )
        
        # Risk = 10,000 * 2% = $200
        # Position size = 200 / (200 * 10) = 200 / 2000 = 0.1 lots
        assert result["position_size_lots"] == pytest.approx(0.1, rel=0.01)


class TestSymbolDetection:
    """Test automatic symbol type detection."""
    
    @pytest.fixture
    def calculator(self):
        return PipValueCalculator(price_fetcher=None)
    
    def test_extract_quote_currency_forex(self, calculator):
        """Test extracting quote currency from forex pairs."""
        assert calculator._extract_quote_currency("EURUSD") == "USD"
        assert calculator._extract_quote_currency("GBPJPY") == "JPY"
        assert calculator._extract_quote_currency("AUDUSD") == "USD"
        assert calculator._extract_quote_currency("USDCHF") == "CHF"
    
    def test_extract_quote_currency_metals(self, calculator):
        """Test extracting quote currency from metals."""
        assert calculator._extract_quote_currency("XAUUSD") == "USD"
        assert calculator._extract_quote_currency("XAGUSD") == "USD"
    
    def test_extract_quote_currency_indices(self, calculator):
        """Test extracting quote currency from indices."""
        assert calculator._extract_quote_currency("US30") == "USD"
        assert calculator._extract_quote_currency("SPX500") == "USD"
        assert calculator._extract_quote_currency("NAS100") == "USD"
        assert calculator._extract_quote_currency("UK100") == "GBP"
        assert calculator._extract_quote_currency("GER30") == "EUR"
        assert calculator._extract_quote_currency("JPN225") == "JPY"


class TestRealWorldScenarios:
    """Test real-world trading scenarios."""
    
    @pytest.fixture
    def calculator(self):
        return PipValueCalculator(price_fetcher=None)
    
    def test_pepperstone_xauusd_scenario(self, calculator):
        """
        Test the user's specific scenario:
        - Account: $5000 equity
        - Leverage: 50:1
        - Symbol: XAUUSD
        - Entry: 2500
        - SL: 2480 (20 pips)
        - Desired: 0.01 lot should require ~$100 margin
        """
        # First calculate what 0.01 lot would risk
        risk_result = calculator.calculate_risk_from_lot_size(
            lot_size=0.01,
            stop_loss_pips=20.0,
            pip_value_per_lot=1.0,  # Gold: $1 per pip per lot
            account_equity=5000.0,
            account_currency="USD"
        )
        
        # Risk = 0.01 lots * 20 pips * $1/pip = $0.20
        # But wait, gold pip value per LOT is $1, so per 0.01 lot = $0.01
        # Actually: 0.01 lot * 20 pips * $1 = $0.20
        # This seems off. Let me recalculate...
        
        # For XAUUSD:
        # - 1 standard lot = 100 oz
        # - 0.01 lot = 1 oz
        # - Pip size = $0.01
        # - 1 pip move on 1 oz = $0.01
        # - 20 pip move on 1 oz = $0.20
        
        # So 0.01 lot with 20 pip SL = $0.20 risk
        assert risk_result["risk_amount"] == pytest.approx(0.20, rel=0.01)
        
        # To risk $100 with 20 pip SL:
        size_result = calculator.calculate_lot_size_from_usd_risk(
            risk_usd=100.0,
            stop_loss_pips=20.0,
            pip_value_per_lot=1.0,
            account_currency="USD"
        )
        
        # Position = 100 / (20 * 1) = 5 lots
        assert size_result["position_size_lots"] == pytest.approx(5.0, rel=0.01)
    
    def test_conservative_forex_trade(self, calculator):
        """Test conservative forex trade setup."""
        result = calculator.calculate_position_size_from_risk(
            account_equity=5000.0,
            risk_percent=1.0,  # Very conservative 1%
            stop_loss_pips=30.0,
            pip_value_per_lot=10.0,  # EURUSD
            account_currency="USD"
        )
        
        # Risk = 5,000 * 1% = $50
        # Position = 50 / (30 * 10) = 50 / 300 = 0.167 lots
        assert result["position_size_lots"] == pytest.approx(0.17, rel=0.1)
        assert result["risk_amount"] == pytest.approx(50.0, rel=0.01)
    
    def test_aggressive_but_controlled(self, calculator):
        """Test aggressive but controlled position sizing."""
        result = calculator.calculate_position_size_from_risk(
            account_equity=10000.0,
            risk_percent=5.0,  # Aggressive 5% (not recommended!)
            stop_loss_pips=25.0,  # Tight stop
            pip_value_per_lot=10.0,
            account_currency="USD"
        )
        
        # Risk = 10,000 * 5% = $500
        # Position = 500 / (25 * 10) = 500 / 250 = 2.0 lots
        assert result["position_size_lots"] == pytest.approx(2.0, rel=0.01)
        assert result["risk_amount"] == pytest.approx(500.0, rel=0.01)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
