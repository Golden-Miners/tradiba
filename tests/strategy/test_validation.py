from datetime import datetime, timedelta, timezone

from tradiba.strategy.models import SignalSide, SignalStrength, TradingSignal
from tradiba.strategy.validation import SignalValidationEngine, SignalValidationPolicy


NOW = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)


def make_signal(**overrides) -> TradingSignal:
    values = {
        "strategy": "momentum",
        "symbol": "XAUUSD",
        "timeframe": "M15",
        "side": SignalSide.BUY,
        "strength": SignalStrength.STRONG,
        "confidence": 80,
        "entry": 100.0,
        "stop_loss": 98.0,
        "take_profit": 104.0,
        "created_at": NOW,
        "metadata": {},
    }
    values.update(overrides)
    return TradingSignal(**values)


def test_accepts_valid_signal_and_calculates_risk_reward() -> None:
    result = SignalValidationEngine().validate(make_signal(), now=NOW)

    assert result.accepted
    assert result.reasons == ()
    assert result.risk_reward == 2.0


def test_rejects_wrong_price_geometry_for_buy() -> None:
    result = SignalValidationEngine().validate(
        make_signal(stop_loss=101.0),
        now=NOW,
    )

    assert not result.accepted
    assert "invalid_price_geometry" in result.reasons


def test_rejects_insufficient_risk_reward() -> None:
    result = SignalValidationEngine().validate(
        make_signal(take_profit=100.5),
        now=NOW,
    )

    assert not result.accepted
    assert "insufficient_risk_reward" in result.reasons


def test_rejects_stale_signal() -> None:
    result = SignalValidationEngine().validate(
        make_signal(created_at=NOW - timedelta(minutes=16)),
        now=NOW,
    )

    assert not result.accepted
    assert "stale_signal" in result.reasons


def test_rejects_unsupported_symbol() -> None:
    result = SignalValidationEngine().validate(
        make_signal(symbol="BTCUSD"),
        now=NOW,
    )

    assert not result.accepted
    assert "unsupported_symbol" in result.reasons


def test_rejects_entry_too_far_from_market() -> None:
    result = SignalValidationEngine().validate(
        make_signal(entry=110.0, stop_loss=106.0, take_profit=118.0),
        now=NOW,
        market_data={"XAUUSD": {"price": 100.0}},
    )

    assert not result.accepted
    assert "entry_too_far_from_market" in result.reasons
    assert result.market_price == 100.0


def test_rejects_duplicate_after_first_acceptance() -> None:
    engine = SignalValidationEngine()
    signal = make_signal()

    first = engine.validate(signal, now=NOW)
    second = engine.validate(signal, now=NOW)

    assert first.accepted
    assert not second.accepted
    assert "duplicate_signal" in second.reasons


def test_market_data_can_be_required_by_policy() -> None:
    engine = SignalValidationEngine(
        SignalValidationPolicy(require_market_data=True),
    )

    result = engine.validate(make_signal(), now=NOW)

    assert not result.accepted
    assert "market_data_unavailable" in result.reasons
