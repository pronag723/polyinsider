import math

import pytest

from polyinsider.detection import signals

from .conftest import make_profile, make_trade


def test_size_signal_below_threshold_is_zero(cfg):
    assert signals.size_signal(make_trade(cfg.min_trade_usd - 1), cfg) == 0.0


def test_size_signal_saturates_at_one(cfg):
    assert signals.size_signal(make_trade(cfg.size_saturation_usd * 2), cfg) == 1.0


def test_size_signal_monotonic(cfg):
    a = signals.size_signal(make_trade(cfg.min_trade_usd * 1.2), cfg)
    b = signals.size_signal(make_trade(cfg.size_saturation_usd * 0.5), cfg)
    assert 0 < a < b < 1


def test_newness_signal_new_vs_old(cfg):
    assert signals.newness_signal(make_profile(age_days=0), cfg) == pytest.approx(1.0, abs=1e-3)
    assert signals.newness_signal(make_profile(age_days=cfg.new_account_days), cfg) == 0.0
    assert signals.newness_signal(make_profile(age_days=1000), cfg) == 0.0


def test_newness_unknown_age_is_zero(cfg):
    assert signals.newness_signal(make_profile(age_days=float("inf")), cfg) == 0.0


def test_conviction_all_in_when_no_history(cfg):
    t = make_trade(10_000)
    assert signals.conviction_signal(t, make_profile(age_days=1, volume=0)) == 1.0


def test_conviction_fraction_of_volume(cfg):
    t = make_trade(10_000)
    p = make_profile(age_days=1, volume=40_000)
    assert math.isclose(signals.conviction_signal(t, p), 0.25)


def test_track_record_zero_without_resolved(cfg):
    assert signals.track_record_signal(make_profile(age_days=1), cfg) == 0.0


def test_track_record_high_winrate(cfg):
    p = make_profile(age_days=2, win_rate=1.0, resolved=5)
    assert signals.track_record_signal(p, cfg) == 1.0
