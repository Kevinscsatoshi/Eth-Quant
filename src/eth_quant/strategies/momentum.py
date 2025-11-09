"""Momentum-based trading strategy."""

from __future__ import annotations

import pandas as pd


def generate_signals(prices: pd.Series, lookback: int = 14) -> pd.DataFrame:
    """Generate momentum signals from price series.

    Parameters
    ----------
    prices:
        Series of prices indexed by datetime.
    lookback:
        Number of periods used to compute momentum.
    """

    if prices.empty:
        return pd.DataFrame({"price": prices, "signal": pd.Series(dtype=float)})

    returns = prices.pct_change()
    momentum = returns.rolling(window=lookback, min_periods=lookback // 2).mean()

    signals = pd.Series(0, index=prices.index, dtype=float)
    signals[momentum > 0] = 1.0
    signals[momentum < 0] = -1.0

    return pd.DataFrame({"price": prices, "signal": signals, "momentum": momentum})
