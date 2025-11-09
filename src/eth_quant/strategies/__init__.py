"""Trading strategies for the eth_quant package."""

from __future__ import annotations

from importlib import import_module
from typing import Callable, Dict

import pandas as pd

StrategyFn = Callable[[pd.Series], pd.DataFrame]


def load_strategy(name: str) -> StrategyFn:
    """Dynamically import a strategy by name."""

    module = import_module(f"eth_quant.strategies.{name}")
    strategy = getattr(module, "generate_signals")
    return strategy


def available_strategies() -> Dict[str, StrategyFn]:
    """Return a mapping of available strategy names to callables."""

    names = ["mean_reversion", "momentum"]
    return {name: load_strategy(name) for name in names}


__all__ = ["load_strategy", "available_strategies", "StrategyFn"]
