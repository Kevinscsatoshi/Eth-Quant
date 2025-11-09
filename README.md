# Eth-Quant

Eth-Quant is a lightweight toolkit for monitoring ETH prices in real time, backtesting
simple strategies, and running macOS-friendly paper trading loops.

## macOS Environment Setup

```bash
# Install Python and virtualenv tooling via Homebrew
brew install python@3.11 git
python3 -m pip install --user virtualenv

# Clone and enter the repository
git clone https://github.com/your-org/eth-quant.git
cd eth-quant

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install package with CLI entry point
pip install -e .[dev]
```

> **Troubleshooting Homebrew setup:** If Homebrew prints `You have not agreed to the Xcode
> license` while running the first command, accept it with
> `sudo xcodebuild -license accept` and then rerun the installation.

To upgrade dependencies later, re-run `pip install -e .` inside the virtual
environment.

## CLI Usage

The package installs the `eth-quant` command line interface. Run
`eth-quant --help` to see available commands.

### Monitor live prices

```bash
eth-quant monitor --symbol ethusdt --duration 60
```

This command connects to Binance's real-time WebSocket feed, prints price
updates, and reports latency statistics. Omit `--duration` to stream until you
press <kbd>Ctrl</kbd>+<kbd>C</kbd>.

### Backtest strategies on CSV data

```bash
eth-quant backtest data/eth_prices.csv --strategy mean_reversion --strategy momentum --plot
```

The CLI loads the CSV file (expecting a price column) into pandas, applies the
selected strategies, prints summary statistics, and optionally plots the equity
curves.

### Paper trade using historical data

```bash
eth-quant trade data/eth_prices.csv --strategy momentum --initial-capital 20000
```

This mode replays the CSV file row-by-row, evaluates the chosen strategy's
signals, and simulates position changes to report the ending equity.

## Extending Strategies

New strategies can be added by creating a module under
`src/eth_quant/strategies/` that defines a `generate_signals(prices: pd.Series)
-> pd.DataFrame` function. The returned DataFrame must include at least two
columns:

- `price`: the input series (or a derived version).
- `signal`: numeric values representing the desired position (-1 for short, 0
  for flat, +1 for long).

Once implemented, register the strategy name in
`src/eth_quant/strategies/__init__.py` so it becomes available through the CLI.

## Development Notes

- The WebSocket monitor automatically reconnects with exponential backoff and
  tracks latency percentiles to help you reason about data quality.
- The CLI configures asyncio to use a macOS-compatible event loop policy when
  needed, making `eth-quant monitor` resilient to the default loop differences
  on Darwin-based systems.

Feel free to fork the project and tailor the strategies or CLI workflows to
match your trading experiments.
