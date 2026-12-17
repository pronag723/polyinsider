# PolyInsider

A trader can split a large position across dozens of smaller buys. PolyInsider groups repeat purchases on Polymarket and ranks the wallets behind them. Each result shows how trade size, account age, concentration and past performance contributed to the score.

## Run a scan

From the repository root, with Python 3.10 or newer:

```sh
python -m pip install -e ".[dev]"
python -m polyinsider scan --demo
```

The demo runs offline with four fictional wallets. For a live scan of public trades, run `python -m polyinsider scan`. A high score tells you which trades stand out. The trader's motives are unknown.

## Why the clock matters

A saved trade from a one-day-old wallet should still look like a trade from a one-day-old wallet when you replay it next year. The [demo source](polyinsider/sources.py) uses the newest timestamp in the sample as its clock. The [regression tests](tests/test_demo.py) check that the age calculation stays stable over time.

## Explore the code

- [Grouping](polyinsider/detection/aggregate.py) combines repeat purchases.
- [Signals](polyinsider/detection/signals.py) calculate each part of the score.
- [Scoring](polyinsider/detection/scorer.py) ranks the signals and explains each flag.

Run the test suite with `python -m pytest -q`.

[MIT license](LICENSE)