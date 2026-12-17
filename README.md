# PolyInsider

A Polymarket wallet can split one large position across dozens of buys. PolyInsider groups those trades and flags newly active wallets making unusually large bets.

[![CI](https://github.com/pronag723/polyinsider/actions/workflows/ci.yml/badge.svg)](https://github.com/pronag723/polyinsider/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A terminal tool that watches Polymarket's public trade feed for the classic
fingerprint of someone trading on information the market doesn't have yet: a
**new wallet**, a **large bet**, **most of its money on one outcome**. Each
candidate gets a 0–100 insider score with a breakdown of *why*, and a clickable
link to the wallet's real Polymarket profile.

> ⚠️ **The score is a heuristic.** It surfaces statistical anomalies worth a
> look — not proof of insider trading. Every flag is a lead, not a verdict.

---

## See it work — no API key, no network

```bash
git clone https://github.com/pronag723/polyinsider.git
cd polyinsider
python -m pip install -e .
python -m polyinsider scan --demo
```

```
 ___      _      ___         _    _
| _ \___ | |_  _|_ _|_ _  __(_)__| |___ _ _
|  _/ _ \| | || || || ' \(_-< / _` / -_) '_|
|_| \___/|_|\_, |___|_||_/__/_\__,_\___|_|
            |__/  · Polymarket insider radar

                             Potential insiders (score ≥ 60)
┌───┬───────┬────────────────────────────┬─────────────────────────┬─────────┬────────────┬─────┬─────────────────────────────────────────┐
│ # │ score │ trader                     │ market                  │ bet     │ USD        │ age │ why                                     │
├───┼───────┼────────────────────────────┼─────────────────────────┼─────────┼────────────┼─────┼─────────────────────────────────────────┤
│ 1 │ 76    │ halvanicus 0x63cf…e4d0     │ Will AC Milan win on    │ BUY Yes │ $1.32M ×10 │ 2h  │ large bet, new account, high conviction │
│ 2 │ 64    │ Flaznorp 0x821d…cf16       │ Will FC Barcelona win   │ BUY Yes │ $156.7k ×5 │ 21d │ large bet, high conviction              │
│ 3 │ 61    │ KremlinGremlin 0xd4ca…38e9 │ Will United Russia (ER) │ BUY No  │ $16.0k     │ 1h  │ high conviction, new account            │
└───┴───────┴────────────────────────────┴─────────────────────────┴─────────┴────────────┴─────┴─────────────────────────────────────────┘
```

A wallet two hours old putting **$1.32M across ten executions** on one football
match. Every row in that table is a real on-chain trade — the bundled fixtures
are a recording of the live API, so the profile links open the actual wallets and
you can find those exact trades in their history.

For the animated version:

```bash
python -m polyinsider watch --demo
```

---

## How it decides

```
   /trades  ──filterAmount──►  large trades only
                                     │
                     ┌───────────────┴───────────────┐
                     ▼                               ▼
              /activity + /positions          trade size, side, market
              (volume, PnL, win rate,                 │
               first-ever activity)                   │
                     └───────────────┬───────────────┘
                                     ▼
                         ┌───────────────────────┐
                         │ size · newness ·      │
                         │ conviction ·          │──► 0–100 score + reasons
                         │ track record          │
                         └───────────────────────┘
                                     ▼
                     merge repeat buys → threshold → report
```

| Signal | Weight | Intuition |
|---|---|---|
| **Size** | 0.30 | Bigger absolute bet is more notable. Log-scaled, saturating at $100k so a $2M bet doesn't drown everything else out. |
| **Newness** | 0.30 | A wallet younger than the cutoff is suspicious; falls off linearly to zero at 30 days. |
| **Conviction** | 0.25 | This position as a share of the wallet's entire lifetime volume. A wallet whose one big trade *is* its history scores 1.0. |
| **Track record** | 0.15 | Unusual win rate or realized PnL on a thin history — the "too good to be luck" term. |

Three implementation details do most of the work:

**Ask the API for big trades, don't filter locally.** The raw feed is dominated
by sub-$10 trades — a 5,000-row pull covers about *six minutes* of tape and
typically contains one trade worth $5k or more. `filterType=CASH&filterAmount=N`
pushes the size filter server-side, which is the difference between scanning
minutes of history and scanning days of it.

**Account age needs the ASC probe.** `/activity` returns newest-first, capped at
500 rows, so its oldest row is just the oldest of a recent slice — for an active
wallet that looks like an account born last Tuesday. `sortDirection=ASC&limit=1`
returns the wallet's genuine first-ever action in one request. That single
parameter is the difference between a working age signal and a random number.

**Merge before thresholding, not after.** A wallet building a large position
walks the order book, and that comes back as five or ten separate executions in
the same minute. Scored individually they are five near-identical rows that each
look unremarkable; merged into the position they actually form, they clear the
bar. Grouping happens *before* the score threshold is applied — the AC Milan row
above is one position, not ten findings.

---

## Usage

```bash
python -m polyinsider watch                 # live dashboard, streams flags as they appear
python -m polyinsider scan --limit 500      # one-shot ranked report, then exit
python -m polyinsider scan --json flags.json --csv flags.csv
```

| Option | Default | Meaning |
|---|---|---|
| `--preset` | `default` | `default` / `aggressive` (catch more, noisier) / `conservative` |
| `--min-trade` | `10000` | Ignore trades below this USDC value |
| `--min-score` | `60` | Flag at or above this score |
| `--new-days` | `30` | Account-age cutoff for the newness signal |
| `--limit` | `500` | Trades per scan |
| `--group / --no-group` | grouped | Merge repeat buys by one wallet in one market |
| `--demo` | off | Replay bundled fixtures, no network |
| `--webhook URL` | — | POST every flag to a Discord/Slack-style webhook |
| `--db file.sqlite` | — | Persist flags to SQLite for later review |

Every option also reads from an environment variable: `POLYINSIDER_MIN_TRADE_USD`,
`POLYINSIDER_MIN_SCORE`, `POLYINSIDER_NEW_ACCOUNT_DAYS`, `POLYINSIDER_WEBHOOK`,
`POLYINSIDER_DB`.

### Keyboard controls in `watch`

| Key | Action |
|---|---|
| `↑` `↓` / `k` `j` | Move the selection |
| `Enter` | Toggle the detail panel — signal bars, wallet stats, links |
| `o` | Open the selected wallet's Polymarket profile |
| `p` | Pause / resume polling |
| `q` | Quit |

---

## The demo used to be broken, and that's the interesting part

`WalletProfile.age_days` measured age from `datetime.now()`. Correct for live
monitoring — and it quietly destroyed the demo. The fixtures were captured on one
day; as the calendar advanced, every recorded wallet aged past the "new account"
cutoff, the newness signal went to zero for all of them, every score fell under
the threshold, and `scan --demo` printed *"No wallets cleared the threshold"*
forever. No crash, no error, no test failure — the feature just stopped existing.

The fix is that ages are now measured against an **explicit reference time**
(`Config.now()`), which a replay pins to the capture timestamp and a live run
leaves as the wall clock. `tests/test_demo.py` asserts the demo finds wallets,
that flagged ages are actually below the cutoff, and that pinning the clock
changes the answer — so the silent version of this bug cannot come back.

Bugs that make software *wrong* announce themselves. Bugs that make software
*empty* don't.

---

## Fixtures are a recording, not a mock

`sample_data/` holds a real capture of the live API, produced by a script that
ships with the repo:

```bash
python scripts/capture_fixtures.py --min-usd 10000 --trades 120
```

It pulls large trades, then each wallet's activity, positions and first-ever
action, keeping only the fields the parsers read — the API returns ~40 fields per
row including image URLs and profile blobs, and storing those verbatim made the
fixture set 24 MB. Trimmed, it is 4 MB, and the demo is reproducible instead of
being a mystery blob in git.

---

## Development

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

```
38 passed in 1.06s
```

```
polyinsider/
├── api/             # httpx client (retry, 429 backoff, TTL cache) + typed Data API wrappers
├── detection/
│   ├── signals.py   # four pure [0,1] signal functions
│   ├── scorer.py    # weighted combination + human-readable reasons
│   ├── aggregate.py # merge repeat buys into one position
│   └── wallet_profile.py
├── ui/              # rich dashboard, theme, score animations
├── models.py        # defensive parsing — a renamed API field degrades, never crashes
├── monitor.py       # poll → filter → profile → score → dedupe → emit
├── sources.py       # LiveSource (network) and DemoSource (fixture replay)
└── config.py        # thresholds, presets, the reference clock
scripts/
└── capture_fixtures.py
```

Signals are pure functions of `(trade, profile, config)`, which is why scoring is
testable without touching the network, and why `DemoSource` and `LiveSource` are
interchangeable behind one `Source` protocol.

---

## Caveats

- Polymarket exposes no account *registration* date. Age is the wallet's earliest
  recorded activity — a genuine lower bound, not a signup date.
- The public API documents no rate limits; the client caches, honours `Retry-After`
  on 429, and keeps the monitor loop alive through transient errors.
- Reads only public on-chain data. Places no trades, needs no wallet, no key.

## License

[MIT](LICENSE).
