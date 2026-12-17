from polyinsider.detection.scorer import reason_text, score_wallet

from .conftest import make_profile, make_trade


def test_classic_insider_scores_high(cfg):
    """New wallet, huge bet, all-in, no track record -> should clear the bar."""
    trade = make_trade(80_000)
    profile = make_profile(age_days=2, volume=0)
    flag = score_wallet(trade, profile, cfg)
    assert flag.score >= cfg.min_score
    assert 0 <= flag.score <= 100


def test_boring_old_small_wallet_scores_low(cfg):
    trade = make_trade(6_000)
    profile = make_profile(age_days=900, volume=5_000_000)
    flag = score_wallet(trade, profile, cfg)
    assert flag.score < cfg.min_score


def test_breakdown_keys_present(cfg):
    flag = score_wallet(make_trade(10_000), make_profile(age_days=5), cfg)
    assert set(flag.breakdown) == {"size", "newness", "conviction", "track_record"}


def test_reason_text_mentions_new_account(cfg):
    flag = score_wallet(make_trade(80_000), make_profile(age_days=1, volume=0), cfg)
    assert "new account" in reason_text(flag)


def test_score_bounded(cfg):
    flag = score_wallet(make_trade(1e9), make_profile(age_days=0, volume=0,
                        win_rate=1.0, resolved=10, pnl=1e7), cfg)
    assert flag.score <= 100
