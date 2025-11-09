"""Command line interface for eth_quant."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Optional

import pandas as pd

from . import monitor
from .strategies import available_strategies, load_strategy


@dataclass
class TradeResult:
    """Summary of a paper trading session."""

    ending_equity: float
    trades_executed: int
    cumulative_return: float


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(level=level, format="%(asctime)s - %(levelname)s - %(message)s")


def _load_prices(csv_path: Path) -> pd.Series:
    df = pd.read_csv(csv_path)
    timestamp_column = next((col for col in df.columns if "time" in col.lower()), None)
    if timestamp_column:
        df[timestamp_column] = pd.to_datetime(df[timestamp_column])
        df = df.set_index(timestamp_column)
    price_column = next((col for col in df.columns if "price" in col.lower()), df.columns[-1])
    prices = df[price_column].astype(float)
    prices.name = "price"
    return prices


async def _run_monitor(symbol: str, duration: Optional[float]) -> monitor.LatencyTracker:
    def _printer(update: monitor.PriceUpdate) -> None:
        latency = update.latency
        mean_latency = update_monitor.latency_tracker.mean()
        print(
            f"{update.received_time:%Y-%m-%d %H:%M:%S} "
            f"price={update.price:.2f} latency={latency:.3f}s "
            f"mean_latency={(mean_latency or 0):.3f}s",
            flush=True,
        )

    update_monitor = monitor.EthPriceMonitor(symbol=symbol)
    update_monitor.add_callback(_printer)
    task = asyncio.create_task(update_monitor.run())
    try:
        if duration:
            await asyncio.sleep(duration)
            update_monitor.stop()
        await task
    finally:
        if not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
    return update_monitor.latency_tracker


def _backtest(strategy_names: Iterable[str], prices: pd.Series) -> pd.DataFrame:
    results = []
    returns = prices.pct_change().fillna(0.0)
    for name in strategy_names:
        strategy_fn = load_strategy(name)
        signals = strategy_fn(prices)
        position = signals["signal"].shift().fillna(0.0)
        pnl = position * returns
        cumulative = (1 + pnl).cumprod() - 1
        results.append(
            pd.DataFrame(
                {
                    "strategy": name,
                    "equity_curve": (1 + pnl).cumprod(),
                    "cumulative_return": cumulative,
                },
                index=signals.index,
            )
        )
    return pd.concat(results, axis=0)


def _paper_trade(prices: pd.Series, signals: pd.DataFrame, initial_cash: float = 10_000.0) -> TradeResult:
    cash = initial_cash
    position = 0.0
    trades = 0
    last_price = None

    for timestamp, row in signals.iterrows():
        price = row["price"]
        signal = row["signal"]
        if last_price is not None:
            cash += position * (price - last_price)
        desired_position = signal
        if desired_position != position:
            position = desired_position
            trades += 1
        last_price = price

    final_price = last_price if last_price is not None else prices.iloc[-1]
    ending_equity = cash + position * final_price
    cumulative_return = (ending_equity / initial_cash) - 1
    return TradeResult(ending_equity=ending_equity, trades_executed=trades, cumulative_return=cumulative_return)


def monitor_command(args: argparse.Namespace) -> None:
    configure_logging(args.verbose)

    if sys.platform == "darwin":
        asyncio.set_event_loop_policy(asyncio.DefaultEventLoopPolicy())

    try:
        asyncio.run(_run_monitor(symbol=args.symbol, duration=args.duration))
    except KeyboardInterrupt:
        print("Interrupted. Shutting down monitor.")


def backtest_command(args: argparse.Namespace) -> None:
    prices = _load_prices(Path(args.csv))
    strategy_names = args.strategy or list(available_strategies().keys())
    equity = _backtest(strategy_names, prices)
    final = equity.groupby("strategy").tail(1)
    for _, row in final.iterrows():
        print(
            f"Strategy {row['strategy']} final equity {row['equity_curve']:.3f} "
            f"cumulative return {row['cumulative_return']:.2%}"
        )

    if args.plot:
        import matplotlib.pyplot as plt

        for name in strategy_names:
            curve = equity[equity["strategy"] == name]["equity_curve"]
            curve.plot(label=name)
        plt.title("Equity Curves")
        plt.legend()
        plt.xlabel("Time")
        plt.ylabel("Equity (relative)")
        plt.show()


def trade_command(args: argparse.Namespace) -> None:
    prices = _load_prices(Path(args.csv))
    strategy_fn = load_strategy(args.strategy)
    signals = strategy_fn(prices)
    result = _paper_trade(prices, signals, initial_cash=args.initial_capital)
    print(
        f"Paper trading completed with {result.trades_executed} trades. "
        f"Ending equity: {result.ending_equity:.2f} "
        f"({result.cumulative_return:.2%})."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ETH quant toolkit CLI")
    parser.add_argument("--verbose", action="store_true", help="Enable verbose logging")

    subparsers = parser.add_subparsers(dest="command")

    monitor_parser = subparsers.add_parser("monitor", help="Stream live ETH/USDT prices")
    monitor_parser.add_argument("--symbol", default="ethusdt", help="Trading pair symbol")
    monitor_parser.add_argument(
        "--duration", type=float, default=None, help="Duration in seconds to run the monitor"
    )
    monitor_parser.set_defaults(func=monitor_command)

    strategies = list(available_strategies().keys())

    backtest_parser = subparsers.add_parser("backtest", help="Backtest strategies on CSV data")
    backtest_parser.add_argument("csv", help="Path to CSV file containing historical prices")
    backtest_parser.add_argument(
        "--strategy",
        action="append",
        choices=strategies,
        help="Strategy to run (can be specified multiple times). Defaults to all.",
    )
    backtest_parser.add_argument("--plot", action="store_true", help="Display matplotlib equity curve plot")
    backtest_parser.set_defaults(func=backtest_command)

    trade_parser = subparsers.add_parser("trade", help="Run a paper-trading loop on CSV data")
    trade_parser.add_argument("csv", help="Path to CSV file containing historical prices")
    trade_parser.add_argument("--strategy", choices=strategies, default=strategies[0])
    trade_parser.add_argument(
        "--initial-capital", dest="initial_capital", type=float, default=10_000.0
    )
    trade_parser.set_defaults(func=trade_command)

    return parser


def main(argv: Optional[List[str]] = None) -> None:
    if argv is None:
        argv = sys.argv[1:]

    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "func"):
        parser.print_help()
        return

    args.func(args)


if __name__ == "__main__":  # pragma: no cover
    main()
