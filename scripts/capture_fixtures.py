"""Capture a fresh demo fixture set from the live Polymarket Data API.

The bundled ``sample_data/`` is a real recording, not synthetic data: every
trade in it is an actual on-chain execution, and each wallet's profile link
leads to that wallet's real Polymarket page. This script is how the recording
is made, so the demo is reproducible rather than a mystery blob in git.

    python scripts/capture_fixtures.py --min-usd 10000 --trades 120

What it writes to ``sample_data/``:

    trades.json      the captured large trades (newest first)
    activity.json    wallet -> trimmed activity rows (for volume)
    positions.json   wallet -> trimmed position rows (for PnL / win rate)
    first_seen.json  wallet -> earliest activity timestamp (for account age)

Only the fields the parsers actually read are kept. The API returns ~40 fields
per row including image URLs and profile blobs; storing them verbatim produced a
24 MB fixture set, which is not something anyone should have to clone.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

import httpx

DATA_API = "https://data-api.polymarket.com"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (polyinsider fixture capture)",
    "Accept": "application/json",
}
SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"

# Only these keys are read by polyinsider.models — everything else is dropped.
TRADE_KEYS = (
    "proxyWallet", "side", "conditionId", "asset", "size", "price",
    "timestamp", "title", "eventSlug", "outcome", "name", "transactionHash",
)
ACTIVITY_KEYS = ("proxyWallet", "timestamp", "type", "usdcSize")
POSITION_KEYS = (
    "conditionId", "title", "initialValue", "currentValue",
    "cashPnl", "realizedPnl", "redeemable",
)


def _trim(row: dict, keys: tuple[str, ...]) -> dict:
    return {k: row[k] for k in keys if k in row}


async def _get(client: httpx.AsyncClient, path: str, params: dict) -> list:
    resp = await client.get(f"{DATA_API}{path}", params=params)
    resp.raise_for_status()
    data = resp.json()
    if isinstance(data, dict):
        return data.get("data") or []
    return data or []


async def capture(min_usd: float, want_trades: int, activity_limit: int) -> None:
    async with httpx.AsyncClient(headers=HEADERS, timeout=30.0) as client:
        print(f"Fetching trades >= ${min_usd:,.0f} …")
        trades: list[dict] = []
        seen_tx: set[str] = set()
        offset = 0
        while len(trades) < want_trades:
            page = await _get(
                client,
                "/trades",
                {
                    "limit": 500,
                    "offset": offset,
                    "filterType": "CASH",
                    "filterAmount": min_usd,
                },
            )
            if not page:
                break
            for row in page:
                tx = row.get("transactionHash")
                if tx and tx in seen_tx:
                    continue
                if tx:
                    seen_tx.add(tx)
                trades.append(_trim(row, TRADE_KEYS))
            offset += 500
            print(f"  … {len(trades)} trades")
        trades = trades[:want_trades]

        wallets = sorted({t["proxyWallet"].lower() for t in trades if t.get("proxyWallet")})
        print(f"Profiling {len(wallets)} wallets …")

        activity: dict[str, list] = {}
        positions: dict[str, list] = {}
        first_seen: dict[str, int] = {}

        for i, wallet in enumerate(wallets, 1):
            acts, poss, oldest = await asyncio.gather(
                _get(client, "/activity", {"user": wallet, "limit": activity_limit}),
                _get(client, "/positions", {"user": wallet, "limit": 500}),
                _get(client, "/activity", {"user": wallet, "limit": 1, "sortDirection": "ASC"}),
            )
            activity[wallet] = [_trim(a, ACTIVITY_KEYS) for a in acts]
            positions[wallet] = [_trim(p, POSITION_KEYS) for p in poss]
            if oldest and oldest[0].get("timestamp"):
                first_seen[wallet] = int(oldest[0]["timestamp"])
            print(f"  [{i}/{len(wallets)}] {wallet} "
                  f"activity={len(acts)} positions={len(poss)}")

    SAMPLE_DIR.mkdir(exist_ok=True)
    for name, payload in (
        ("trades.json", trades),
        ("activity.json", activity),
        ("positions.json", positions),
        ("first_seen.json", first_seen),
    ):
        path = SAMPLE_DIR / name
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        print(f"wrote {path.name}  ({path.stat().st_size / 1024:,.0f} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--min-usd", type=float, default=10_000.0,
                        help="only capture trades worth at least this much (default 10000)")
    parser.add_argument("--trades", type=int, default=120,
                        help="how many trades to capture (default 120)")
    parser.add_argument("--activity-limit", type=int, default=500,
                        help="activity rows per wallet (default 500)")
    args = parser.parse_args()
    asyncio.run(capture(args.min_usd, args.trades, args.activity_limit))


if __name__ == "__main__":
    main()
