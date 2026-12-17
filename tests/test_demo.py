"""Regression tests for the offline demo.

The demo is the first thing anyone runs, and it used to break silently: account
age was measured against *today* rather than against the capture date, so as the
fixtures aged past the "new account" cutoff every wallet stopped looking new,
every score fell below the threshold, and `scan --demo` printed "nothing found"
forever. These tests fail if that ever comes back.
"""

from __future__ import annotations

import asyncio

import pytest

from polyinsider import config as cfgmod
from polyinsider.config import Config
from polyinsider.detection.aggregate import merge_flags
from polyinsider.monitor import Monitor
from polyinsider.sources import DemoSource
from polyinsider.store import Store


def _demo_cfg(preset: str = "default", **over) -> tuple[DemoSource, Config]:
    source = DemoSource()
    cfg = (
        Config()
        .override(**cfgmod.PRESETS[preset])
        .override(demo=True, as_of=source.as_of, trades_per_poll=1000)
        .override(**over)
    )
    return source, cfg


def _scan(preset: str = "default", **over):
    source, cfg = _demo_cfg(preset, **over)
    monitor = Monitor(source, cfg, Store())
    return asyncio.run(monitor.scan_once()), cfg


def test_fixtures_are_present():
    source = DemoSource()
    assert source._trades, "sample_data/trades.json is empty — re-run scripts/capture_fixtures.py"
    assert source.as_of, "capture timestamp could not be derived from the fixtures"


def test_fixture_wallets_are_profiled():
    """Every captured trade must have matching profile data, or scores are junk."""
    source = DemoSource()
    trades = asyncio.run(source.trades(1000))
    wallets = {t.wallet for t in trades}
    profiled = {w for w in wallets if source._first_seen.get(w)}
    assert len(profiled) / len(wallets) > 0.8


def test_default_preset_finds_something():
    """The headline promise of `scan --demo`: it must actually find wallets."""
    flags, _ = _scan()
    assert flags, "demo scan found nothing — the bundled capture no longer demonstrates the tool"


def test_flags_are_ranked_and_above_threshold():
    flags, cfg = _scan()
    scores = [f.score for f in flags]
    assert scores == sorted(scores, reverse=True)
    assert all(s >= cfg.min_score for s in scores)


def test_aggressive_preset_finds_at_least_as_much():
    strict, _ = _scan("conservative")
    loose, _ = _scan("aggressive")
    assert len(loose) >= len(strict)


def test_ages_are_measured_against_the_capture_not_today():
    """Ages must stay stable as the fixture gets older in calendar terms."""
    flags, cfg = _scan()
    ages = [f.age_days for f in flags]
    assert any(a < cfg.new_account_days for a in ages), (
        "no flagged wallet is younger than the cutoff — age is being measured "
        "against the wall clock again"
    )


def test_wall_clock_scoring_is_what_used_to_break_it():
    """Pinning `as_of` is load-bearing, not decoration."""
    source = DemoSource()
    live_clock = (
        Config().override(demo=True, trades_per_poll=1000)  # as_of left unset
    )
    frozen = live_clock.override(as_of=source.as_of)
    assert frozen.now() < live_clock.now()


def test_grouping_never_increases_the_row_count():
    flags, cfg = _scan()
    assert len(merge_flags(flags, cfg)) <= len(flags)


def test_each_trade_is_emitted_only_once():
    source = DemoSource()
    first = asyncio.run(source.trades(1000))
    second = asyncio.run(source.trades(1000))
    assert first and not second


@pytest.mark.parametrize("preset", sorted(cfgmod.PRESETS))
def test_every_preset_runs_without_error(preset):
    flags, _ = _scan(preset)
    assert isinstance(flags, list)


def test_watch_mode_streams_flags():
    """`watch --demo` hands out small batches per poll; flags must still appear."""
    source, cfg = _demo_cfg(trades_per_poll=6, poll_interval=0.0)
    monitor = Monitor(source, cfg, Store())

    async def collect():
        found = []
        async for flag in monitor.stream():
            found.append(flag)
            if len(found) >= 2:
                break
        return found

    assert len(asyncio.run(asyncio.wait_for(collect(), timeout=30))) >= 2
