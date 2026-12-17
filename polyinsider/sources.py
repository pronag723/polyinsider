"""Trade/profile sources: live API or offline fixture replay (demo mode)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from .api.client import ApiClient
from .api.datapi import DataApi
from .config import Config
from .detection.wallet_profile import build_profile, fetch_profile
from .models import Activity, Position, Trade, WalletProfile

SAMPLE_DIR = Path(__file__).resolve().parent.parent / "sample_data"


class Source(Protocol):
    as_of: float | None

    async def trades(self, limit: int) -> list[Trade]: ...
    async def profile(self, wallet: str, name: str) -> WalletProfile: ...
    async def close(self) -> None: ...


class LiveSource:
    """Hits the real Polymarket Data API."""

    as_of: float | None = None  # live data is always "now"

    def __init__(self, cfg: Config) -> None:
        self._client = ApiClient()
        self._api = DataApi(self._client)
        self._cfg = cfg

    async def trades(self, limit: int) -> list[Trade]:
        # Let the API do the size filtering; see DataApi.trades.
        return await self._api.trades(limit=limit, min_cash=self._cfg.min_trade_usd)

    async def profile(self, wallet: str, name: str) -> WalletProfile:
        return await fetch_profile(self._api, wallet, name,
                                   activity_limit=self._cfg.activity_lookback)

    async def close(self) -> None:
        await self._client.aclose()


class DemoSource:
    """Replay local fixtures. The public sample uses fictional wallets and trades."""

    def __init__(self) -> None:
        self._trades = [Trade.parse(r) for r in _load("trades.json")]
        self._activity: dict = _load("activity.json")
        self._positions: dict = _load("positions.json")
        self._first_seen: dict = _load("first_seen.json")  # wallet -> earliest ts
        self._cursor = 0

    @property
    def as_of(self) -> float | None:
        """When this fixture set was captured (unix seconds), or None if empty.

        Account age is age *relative to the capture*, so the replay must be
        scored against this timestamp rather than today's date — otherwise every
        wallet in the recording silently ages past the "new account" cutoff and
        the demo goes quiet. Taken as the newest trade in the capture.
        """
        stamps = [t.timestamp for t in self._trades if t.timestamp]
        return float(max(stamps)) if stamps else None

    async def trades(self, limit: int) -> list[Trade]:
        # Emit each captured trade exactly once across the whole session.
        # A small `limit` (watch) hands out a chunk per poll for the streaming
        # feel; a large `limit` (scan) returns everything that's left.
        if self._cursor >= len(self._trades):
            return []
        n = min(limit, len(self._trades) - self._cursor)
        batch = self._trades[self._cursor:self._cursor + n]
        self._cursor += n
        return batch

    async def profile(self, wallet: str, name: str) -> WalletProfile:
        acts = [Activity.parse(r) for r in self._activity.get(wallet, [])]
        poss = [Position.parse(r) for r in self._positions.get(wallet, [])]
        first_seen = self._first_seen.get(wallet)
        if not acts and first_seen is None:
            return WalletProfile(wallet=wallet, name=name, first_seen=None,
                                 total_volume=0.0)
        return build_profile(wallet, name, acts, poss, first_seen=first_seen)

    async def close(self) -> None:
        return None


def _load(name: str):
    path = SAMPLE_DIR / name
    if not path.exists():
        return [] if name.endswith("trades.json") else {}
    return json.loads(path.read_text(encoding="utf-8"))
