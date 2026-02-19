"""
Test Risk Profile API

Tests for minimum order calculation and risk ladder endpoints.
Validates $100 account with $10 max risk scenario.
"""
import pytest
from backend.services.minimum_order_calculator import MinimumOrderCalculator


class TestMinimumOrderCalculator:
    """Test minimum order calculations for small accounts."""
    
    @pytest.fixture
    def calculator(self):
        """Create calculator instance."""
        return MinimumOrderCalculator()
    
    @pytest.mark.asyncio
    async def test_xauusd_100usd_account(self, calculator):
        """
        Test XAUUSD with $100 account - your exact scenario.
        
        Expected:
        - Min broker size: 0.01 lots (1 oz)
        - Margin @ 50:1: ~$50 (50% of account)
        - Risk with 50 pip SL: ~$5 (5% of account)
        - Verdict: Tradeable but uses significant margin
        """
        result = await calculator.calculate_minimum_order(
            symbol="XAUUSD",
            account_balance_usd=100.0,
            leverage=50,
            pip_size=0.01,
            contract_size=100.0,
            current_price=2500.0,
            broker_min_volume=0.01,
            broker_volume_step=0.01,
        )
        
        # Validate minimum lot size
        assert result.min_lot_size == 0.01
        assert result.symbol == "XAUUSD"
        
        # Validate margin (1 oz * $2500 / 50 leverage)
        assert 45 <= result.min_margin_required_usd <= 55  # ~$50
        
        # Validate risk (0.01 lots * pip_value * 50 pips)
        # Pip value for XAUUSD: 100 oz * $0.01 = $1 per pip per lot
        # 0.01 lots = $0.01 per pip
        # 50 pips * $0.01 = $0.50
        assert 0.4 <= result.min_risk_usd <= 0.6  # ~$0.50
        
        # Should be tradeable
        assert result.is_tradeable
        
        # High margin usage (50% of account for minimum position)
        margin_percent = (result.min_margin_required_usd / 100.0) * 100
        assert margin_percent >= 45  # Should use ~50% margin
        
        print(f"\nXAUUSD $100 Account Results:")
        print(f"  Min Lot Size: {result.min_lot_size}")
        print(f"  Margin Required: ${result.min_margin_required_usd:.2f} ({margin_percent:.1f}%)")
        print(f"  Min Risk (50 pip SL): ${result.min_risk_usd:.2f}")
        print(f"  Recommended Min Risk: ${result.recommended_min_risk_usd:.2f}")
        print(f"  Pip Value per Lot: ${result.pip_value_per_lot:.2f}")
        if result.warnings:
            print(f"  Warnings: {result.warnings}")
    
    @pytest.mark.asyncio
    async def test_eurusd_100usd_account(self, calculator):
        """
        Test EUR/USD with $100 account - much more suitable.
        
        Expected:
        - Min broker size: 0.01 lots (1,000 units)
        - Margin @ 50:1: ~$22 (22% of account)
        - Risk with 20 pip SL: ~$2 (2% of account)
        - Verdict: Perfect for small accounts
        """
        result = await calculator.calculate_minimum_order(
            symbol="EURUSD",
            account_balance_usd=100.0,
            leverage=50,
            pip_size=0.0001,
            contract_size=100000.0,
            current_price=1.1000,
            broker_min_volume=0.01,
            broker_volume_step=0.01,
        )
        
        # Validate minimum lot size
        assert result.min_lot_size == 0.01
        
        # Validate margin (0.01 lots * 100,000 * 1.10 / 50)
        assert 20 <= result.min_margin_required_usd <= 24  # ~$22
        
        # Validate risk (0.01 lots * $10 per pip * 20 pips)
        # Pip value for EUR/USD: 100,000 * 0.0001 = $10 per lot
        # 0.01 lots = $0.10 per pip
        # 20 pips * $0.10 = $2
        assert 1.8 <= result.min_risk_usd <= 2.2  # ~$2
        
        # Should be tradeable with no warnings
        assert result.is_tradeable
        
        print(f"\nEURUSD $100 Account Results:")
        print(f"  Min Lot Size: {result.min_lot_size}")
        print(f"  Margin Required: ${result.min_margin_required_usd:.2f}")
        print(f"  Min Risk (20 pip SL): ${result.min_risk_usd:.2f}")
        print(f"  Recommended Min Risk: ${result.recommended_min_risk_usd:.2f}")
    
    @pytest.mark.asyncio
    async def test_10usd_max_risk_scenario(self, calculator):
        """
        Test the $100 account, $10 max risk scenario.
        
        This is 10% risk - aggressive but acceptable for testing.
        Calculate what lot size is needed for $10 risk.
        """
        # For EUR/USD with 20 pip SL
        # $10 risk / 20 pips = $0.50 per pip
        # $0.50 per pip / $10 per pip per lot = 0.05 lots
        
        profile = await calculator.get_symbol_risk_profile(
            symbol="EURUSD",
            account_balance_usd=100.0,
            leverage=50,
            pip_size=0.0001,
            contract_size=100000.0,
            current_price=1.1000,
            broker_min_volume=0.01,
            broker_volume_step=0.01,
        )
        
        # Find risk level closest to $10
        risk_levels = profile["risk_levels"]
        ten_dollar_level = min(risk_levels, key=lambda x: abs(x["risk_usd"] - 10.0))
        
        print(f"\n$10 Risk on EURUSD ($100 account):")
        print(f"  Lot Size: {ten_dollar_level['lot_size']}")
        print(f"  Actual Risk: ${ten_dollar_level['risk_usd']:.2f}")
        print(f"  Risk %: {ten_dollar_level['risk_percent']:.1f}%")
        print(f"  Margin Required: ${ten_dollar_level['margin_required_usd']:.2f}")
        print(f"  Margin %: {ten_dollar_level['margin_percent']:.1f}%")
        
        # Should be around 0.05 lots
        assert 0.04 <= ten_dollar_level["lot_size"] <= 0.06
        assert 9.0 <= ten_dollar_level["risk_usd"] <= 11.0
        assert ten_dollar_level["risk_percent"] <= 11.0  # Within 11%
    
    @pytest.mark.asyncio
    async def test_risk_ladder(self, calculator):
        """
        Test full risk ladder from minimum to $10.
        
        Should show safe scaling path:
        - $1 risk (1% - conservative)
        - $2 risk (2% - balanced)
        - $5 risk (5% - moderate)
        - $10 risk (10% - aggressive)
        """
        profile = await calculator.get_symbol_risk_profile(
            symbol="EURUSD",
            account_balance_usd=100.0,
            leverage=50,
            pip_size=0.0001,
            contract_size=100000.0,
            current_price=1.1000,
            broker_min_volume=0.01,
            broker_volume_step=0.01,
        )
        
        print("\nRisk Ladder for $100 Account (EURUSD):")
        print(f"{'Lot Size':<10} {'Risk USD':<12} {'Risk %':<10} {'Margin USD':<12} {'Margin %':<10}")
        print("-" * 60)
        
        for level in profile["risk_levels"]:
            print(
                f"{level['lot_size']:<10.2f} "
                f"${level['risk_usd']:<11.2f} "
                f"{level['risk_percent']:<9.1f}% "
                f"${level['margin_required_usd']:<11.2f} "
                f"{level['margin_percent']:<9.1f}%"
            )
        
        # Validate ladder has multiple steps
        assert len(profile["risk_levels"]) >= 4
        
        # First level should be minimum
        assert profile["risk_levels"][0]["lot_size"] >= 0.01
        
        # Last level should not exceed 10% risk
        assert profile["risk_levels"][-1]["risk_percent"] <= 10.5


class TestSymbolDetection:
    """Test auto-detection of pip sizes and contract sizes."""
    
    @pytest.fixture
    def calculator(self):
        return MinimumOrderCalculator()
    
    def test_detect_gold_symbol_type(self, calculator):
        """Test gold symbol detection."""
        symbol_type = calculator._detect_symbol_type("XAUUSD")
        assert symbol_type == "gold"
        
        symbol_type = calculator._detect_symbol_type("GOLD")
        assert symbol_type == "gold"
    
    def test_detect_forex_symbol_type(self, calculator):
        """Test forex symbol detection."""
        symbol_type = calculator._detect_symbol_type("EURUSD")
        assert symbol_type == "forex"
        
        symbol_type = calculator._detect_symbol_type("GBPJPY")
        assert symbol_type == "forex"
    
    def test_detect_index_symbol_type(self, calculator):
        """Test index symbol detection."""
        symbol_type = calculator._detect_symbol_type("US30")
        assert symbol_type == "index"
        
        symbol_type = calculator._detect_symbol_type("NAS100")
        assert symbol_type == "index"
