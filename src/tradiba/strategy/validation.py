from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
from typing import Any, Mapping

from .models import SignalSide, TradingSignal


@dataclass(frozen=True, slots=True)
class SignalValidationPolicy:
    """Deterministic quality gates applied before a signal is surfaced."""

    min_risk_reward: float = 1.5
    max_signal_age: timedelta = timedelta(minutes=15)
    max_future_skew: timedelta = timedelta(seconds=5)
    max_entry_deviation: float = 0.02
    allowed_symbols: frozenset[str] = frozenset(
        {
            "XAUUSD",
            "XAGUSD",
            "EURUSD",
            "GBPUSD",
            "USDJPY",
            "USDCHF",
            "USDCAD",
            "AUDUSD",
            "NZDUSD",
        }
    )
    require_market_data: bool = False


@dataclass(frozen=True, slots=True)
class SignalValidationResult:
    signal: TradingSignal
    accepted: bool
    reasons: tuple[str, ...]
    risk_reward: float | None = None
    market_price: float | None = None


class SignalValidationEngine:
    """Pure, deterministic validator for strategy-generated trading signals."""

    def __init__(self, policy: SignalValidationPolicy | None = None) -> None:
        self.policy = policy or SignalValidationPolicy()
        self._seen: set[tuple[str, str, str, str, float, float, float]] = set()

    def validate(
        self,
        signal: TradingSignal,
        *,
        now: datetime | None = None,
        market_data: Mapping[str, Any] | None = None,
    ) -> SignalValidationResult:
        now = now or datetime.now(timezone.utc)
        reasons: list[str] = []
        risk_reward: float | None = None
        market_price: float | None = None

        if not signal.strategy.strip():
            reasons.append("missing_strategy")
        if signal.symbol not in self.policy.allowed_symbols:
            reasons.append("unsupported_symbol")
        if not signal.timeframe.strip():
            reasons.append("missing_timeframe")
        if not 0 <= signal.confidence <= 100:
            reasons.append("invalid_confidence")

        prices = (signal.entry, signal.stop_loss, signal.take_profit)
        if not all(math.isfinite(value) and value > 0 for value in prices):
            reasons.append("invalid_price_levels")
        else:
            if signal.side is SignalSide.BUY:
                valid_geometry = signal.stop_loss < signal.entry < signal.take_profit
            else:
                valid_geometry = signal.take_profit < signal.entry < signal.stop_loss

            if not valid_geometry:
                reasons.append("invalid_price_geometry")
            else:
                risk = abs(signal.entry - signal.stop_loss)
                reward = abs(signal.take_profit - signal.entry)
                risk_reward = reward / risk if risk > 0 else None
                if risk_reward is None or risk_reward < self.policy.min_risk_reward:
                    reasons.append("insufficient_risk_reward")

        if signal.created_at.tzinfo is None:
            reasons.append("naive_timestamp")
        else:
            created_at = signal.created_at.astimezone(timezone.utc)
            age = now.astimezone(timezone.utc) - created_at
            if age < -self.policy.max_future_skew:
                reasons.append("future_timestamp")
            elif age > self.policy.max_signal_age:
                reasons.append("stale_signal")

        key = (
            signal.strategy,
            signal.symbol,
            signal.timeframe,
            signal.side.value,
            signal.entry,
            signal.stop_loss,
            signal.take_profit,
        )
        if key in self._seen:
            reasons.append("duplicate_signal")

        if market_data is None:
            if self.policy.require_market_data:
                reasons.append("market_data_unavailable")
        else:
            snapshot = market_data.get(signal.symbol)
            if snapshot is None:
                reasons.append("market_data_unavailable")
            else:
                market_price = self._market_price(snapshot)
                if market_price is None or not math.isfinite(market_price) or market_price <= 0:
                    reasons.append("invalid_market_price")
                else:
                    deviation = abs(signal.entry - market_price) / market_price
                    if deviation > self.policy.max_entry_deviation:
                        reasons.append("entry_too_far_from_market")

        accepted = not reasons
        if accepted:
            self._seen.add(key)

        return SignalValidationResult(
            signal=signal,
            accepted=accepted,
            reasons=tuple(reasons),
            risk_reward=risk_reward,
            market_price=market_price,
        )

    def validate_many(
        self,
        signals: list[TradingSignal],
        *,
        now: datetime | None = None,
        market_data: Mapping[str, Any] | None = None,
    ) -> tuple[list[TradingSignal], list[SignalValidationResult]]:
        accepted: list[TradingSignal] = []
        rejected: list[SignalValidationResult] = []
        for signal in signals:
            result = self.validate(signal, now=now, market_data=market_data)
            if result.accepted:
                accepted.append(signal)
            else:
                rejected.append(result)
        return accepted, rejected

    @staticmethod
    def _market_price(snapshot: Any) -> float | None:
        if isinstance(snapshot, (int, float)):
            return float(snapshot)
        if isinstance(snapshot, Mapping):
            value = snapshot.get("price", snapshot.get("last"))
            return float(value) if isinstance(value, (int, float)) else None
        value = getattr(snapshot, "last", None)
        return float(value) if isinstance(value, (int, float)) else None
