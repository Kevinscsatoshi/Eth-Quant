"""Mean reversion strategy for ETH prices."""

from __future__ import annotations

import pandas as pd


def generate_signals(prices: pd.Series, window: int = 20, z_threshold: float = 1.5) -> pd.DataFrame:
    """Generate trading signals using a simple mean-reversion heuristic.

    Parameters
    ----------
    prices:
        A ``pd.Series`` indexed by datetime containing price data.
    window:
        Rolling window size for computing the moving average.
    z_threshold:
        Number of standard deviations from the mean required to trigger a
        contrarian signal.
    """

    if prices.empty:
        return pd.DataFrame({"price": prices, "signal": pd.Series(dtype=float)})

    rolling_mean = prices.rolling(window=window, min_periods=window // 2).mean()
    rolling_std = prices.rolling(window=window, min_periods=window // 2).std()
    z_scores = (prices - rolling_mean) / rolling_std

    signals = pd.Series(0, index=prices.index, dtype=float)
    signals[z_scores > z_threshold] = -1.0  # Price above average -> sell
    signals[z_scores < -z_threshold] = 1.0  # Price below average -> buy

    return pd.DataFrame({"price": prices, "signal": signals, "z_score": z_scores})
