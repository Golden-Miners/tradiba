from __future__ import annotations

from typing import Any, Mapping

from tradiba.market_structure.narrative import MarketNarrative
from .manager import StrategyManager
from .resolver import ConflictResolver
from .models import TradingSignal
from .validation import SignalValidationEngine, SignalValidationResult


class StrategyEngine:
    def __init__(
        self,
        manager: StrategyManager,
        resolver: ConflictResolver,
        validator: SignalValidationEngine | None = None,
    ):
        self.manager = manager
        self.conflicts = resolver
        self.validator = validator or SignalValidationEngine()
        self.last_validation_results: tuple[SignalValidationResult, ...] = ()

    def process(
        self,
        narrative: MarketNarrative,
        *,
        now=None,
        market_data: Mapping[str, Any] | None = None,
    ) -> list[TradingSignal]:
        signals = self.manager.evaluate(narrative)
        signals = self.conflicts.resolve(signals)
        signals, rejected = self.validator.validate_many(
            signals,
            now=now,
            market_data=market_data,
        )
        self.last_validation_results = tuple(rejected)
        signals.sort(key=lambda s: (s.symbol, s.timeframe, s.side.name, s.strategy))
        return signals
