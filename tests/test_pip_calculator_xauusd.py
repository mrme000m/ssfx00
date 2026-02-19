import pytest

from backend.services.pip_calculator import PipValueCalculator


@pytest.mark.asyncio
async def test_xauusd_pip_value_with_contract_size_100_is_one_usd_per_pip():
    calc = PipValueCalculator()
    result = await calc.calculate_pip_value(
        symbol="XAUUSD",
        account_currency="USD",
        contract_size=100.0,
        pip_size=0.01,
        current_price=2500.0,
    )
    assert result.pip_value_per_lot == pytest.approx(1.0)
