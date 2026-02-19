import math

from backend.services.ctrader_executor import _normalize_lots_for_symbol


class DummySymbol:
    """Minimal stub matching the attrs used by _normalize_lots_for_symbol."""

    def __init__(self, *, min_lots: float, max_lots: float, step_lots: float):
        self._min_lots = min_lots
        self._max_lots = max_lots
        self._step_lots = step_lots

    def volume_constraints_lots(self):
        return (self._min_lots, self._max_lots, self._step_lots)

    def lots_to_protocol_volume(self, lots: float) -> int:
        # not used in asserts; just provide something plausible
        return int(round(lots * 100000))


def test_normalize_lots_respects_min_max_and_step():
    sym = DummySymbol(min_lots=0.01, max_lots=2.0, step_lots=0.01)

    lots, meta = _normalize_lots_for_symbol(sym, 0.001)
    assert math.isclose(lots, 0.01)
    assert meta["min_lots"] == 0.01

    lots, meta = _normalize_lots_for_symbol(sym, 2.5)
    assert math.isclose(lots, 2.0)
    assert meta["max_lots"] == 2.0

    lots, _ = _normalize_lots_for_symbol(sym, 0.037)
    # snaps to nearest 0.01
    assert math.isclose(lots, 0.04)
