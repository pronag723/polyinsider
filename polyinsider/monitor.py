"""The polling loop: poll -> filter -> profile -> score -> dedupe -> emit flags."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import AsyncIterator

from . import alerts
from .config import Config
from .detection.aggregate import merge_flags
from .detection.scorer import score_wallet
from .models import Flag, Trade
from .sources import Source
from .store import Store


@dataclass
class Stats:
    polls: int = 0
    trades_seen: int = 0
    candidates: int = 0      # trades over the size threshold
    wallets_profiled: int = 0
    flags: int = 0
    api_errors: int = 0
    last_error: str = ""
    flag_times: list[float] = field(default_factory=list)


class Monitor:
    def __init__(self, source: Source, cfg: Config, store: Store | None = None) -> None:
        self.source = source
        self.cfg = cfg
        self.store = store or Store(cfg.db_path)
        self.stats = Stats()
        self.paused = False

    async def stream(self) -> AsyncIterator[Flag]:
        """Yield Flags forever (until cancelled). Honours `self.paused`."""
        while True:
            if self.paused:
                await asyncio.sleep(0.3)
                continue
            try:
                async for flag in self._poll_once():
                    yield flag
            except Exception as exc:  # keep the loop alive on transient errors
                self.stats.api_errors += 1
                self.stats.last_error = f"{type(exc).__name__}: {exc}"
            await asyncio.sleep(self.cfg.poll_interval)

    async def _fresh_candidates(self) -> list[Trade]:
        """Unseen trades from this poll that clear the size threshold."""
        self.stats.polls += 1
        trades = await self.source.trades(self.cfg.trades_per_poll)
        self.stats.trades_seen += len(trades)

        out = []
        for trade in trades:
            if not self.store.is_new_tx(trade.tx_hash):
                continue
            if trade.usd_value < self.cfg.min_trade_usd:
                continue
            self.stats.candidates += 1
            out.append(trade)
        return out

    async def _score(self, trade: Trade) -> Flag:
        """Profile the wallet (cached) and score the trade. No thresholding."""
        profile = self.store.cached_profile(trade.wallet, self.cfg.reprofile_after)
        if profile is None:
            profile = await self.source.profile(trade.wallet, trade.name)
            self.store.remember_profile(profile)
            self.stats.wallets_profiled += 1
        return score_wallet(trade, profile, self.cfg)

    def _accept(self, flag: Flag) -> None:
        """Record a flag that cleared the threshold and fire any alert."""
        self.stats.flags += 1
        self.stats.flag_times.append(flag.flagged_at)
        self.store.record_flag(flag)
        if self.cfg.alert_webhook:
            asyncio.create_task(alerts.send_webhook(self.cfg.alert_webhook, flag))

    async def _poll_once(self) -> AsyncIterator[Flag]:
        for trade in await self._fresh_candidates():
            flag = await self._score(trade)
            if flag.score >= self.cfg.min_score:
                self._accept(flag)
                yield flag

    async def scan_once(self, *, group: bool = True) -> list[Flag]:
        """One-shot scan: pull a single batch and return all flags, ranked.

        Grouping happens *before* the score threshold is applied, not after. A
        wallet that builds a $200k position in five executions produces five
        trades that may each look unremarkable; the position they add up to is
        the thing worth flagging.
        """
        scored = [await self._score(t) for t in await self._fresh_candidates()]
        if group:
            scored = merge_flags(scored, self.cfg)

        flags = [f for f in scored if f.score >= self.cfg.min_score]
        for flag in flags:
            self._accept(flag)
        flags.sort(key=lambda f: f.score, reverse=True)
        return flags
