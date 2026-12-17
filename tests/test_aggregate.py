from dataclasses import replace

from polyinsider.detection.aggregate import merge_flags, merge_trades
from polyinsider.detection.scorer import score_wallet

from .conftest import make_profile, make_trade


def _slice(usd: float, *, tx: str, ts: int, price: float = 0.5, outcome: str = "Yes"):
    return replace(make_trade(usd, price=price), tx_hash=tx, timestamp=ts,
                   outcome=outcome)


def test_merge_trades_sums_value_and_keeps_earliest_timestamp():
    merged = merge_trades([
        _slice(30_000, tx="0x1", ts=200),
        _slice(20_000, tx="0x2", ts=100),
    ])
    assert merged.usd_value == 50_000
    assert merged.timestamp == 100


def test_merge_trades_uses_size_weighted_price():
    merged = merge_trades([
        _slice(10_000, tx="0x1", ts=100, price=0.10),   # 100_000 shares
        _slice(10_000, tx="0x2", ts=101, price=0.50),   # 20_000 shares
    ])
    assert merged.size == 120_000
    assert merged.usd_value == 20_000
    assert 0.10 < merged.price < 0.50


def test_single_trade_passes_through_unchanged():
    only = _slice(10_000, tx="0x1", ts=100)
    assert merge_trades([only]) is only


def test_repeat_buys_collapse_into_one_flag(cfg):
    profile = make_profile(age_days=1, volume=0)
    flags = [
        score_wallet(_slice(20_000, tx=f"0x{i}", ts=100 + i), profile, cfg)
        for i in range(4)
    ]
    merged = merge_flags(flags, cfg)
    assert len(merged) == 1
    assert merged[0].trade_count == 4
    assert merged[0].trade.usd_value == 80_000


def test_merged_position_scores_at_least_as_high(cfg):
    """Judging the whole position, not one slice, can only sharpen the signal."""
    profile = make_profile(age_days=1, volume=0)
    flags = [
        score_wallet(_slice(15_000, tx=f"0x{i}", ts=100 + i), profile, cfg)
        for i in range(3)
    ]
    merged = merge_flags(flags, cfg)
    assert merged[0].score >= max(f.score for f in flags)


def test_opposite_sides_are_not_merged(cfg):
    profile = make_profile(age_days=1, volume=0)
    yes = score_wallet(_slice(20_000, tx="0x1", ts=100, outcome="Yes"), profile, cfg)
    no = score_wallet(_slice(20_000, tx="0x2", ts=101, outcome="No"), profile, cfg)
    assert len(merge_flags([yes, no], cfg)) == 2


def test_different_wallets_are_not_merged(cfg):
    profile = make_profile(age_days=1, volume=0)
    a = score_wallet(_slice(20_000, tx="0x1", ts=100), profile, cfg)
    b = score_wallet(replace(_slice(20_000, tx="0x2", ts=101), wallet="0xother"),
                     profile, cfg)
    assert len(merge_flags([a, b], cfg)) == 2


def test_result_is_sorted_by_score(cfg):
    profile = make_profile(age_days=1, volume=0)
    small = score_wallet(_slice(11_000, tx="0x1", ts=100), profile, cfg)
    big = score_wallet(replace(_slice(90_000, tx="0x2", ts=101),
                               condition_id="0xother"), profile, cfg)
    merged = merge_flags([small, big], cfg)
    assert [f.score for f in merged] == sorted(
        [f.score for f in merged], reverse=True
    )
