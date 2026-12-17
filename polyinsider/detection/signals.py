"""Individual detection signals. Each returns a value in [0, 1].

A signal of 1.0 means "maximally suspicious on this axis"; 0.0 means "not at all".
Signals are intentionally simple, monotonic and independently testable.
"""

from __future__ import annotations

import math

from ..config import Config
from ..models import Trade, WalletProfile


def size_signal(trade: Trade, cfg: Config) -> float:
    """Bigger absolute bets are more notable. Log-scaled and saturating.

    0 at the min threshold, ~1 at `size_saturation_usd`.
    """
    usd = trade.usd_value
    lo, hi = cfg.min_trade_usd, cfg.size_saturation_usd
    if usd <= lo:
        return 0.0
    if usd >= hi:
        return 1.0
    # Logarithmic ramp between threshold and saturation.
    return math.log(usd / lo) / math.log(hi / lo)


def newness_signal(profile: WalletProfile, cfg: Config) -> float:
    """Younger accounts are more suspicious. Linear falloff to 0 at the cutoff.

    Age 0 -> 1.0, age == new_account_days -> 0.0, older -> 0.0.
    """
    age = profile.age_days_at(cfg.now())
    if not math.isfinite(age):
        return 0.0
    cutoff = cfg.new_account_days
    if age >= cutoff:
        return 0.0
    return 1.0 - (age / cutoff)


def conviction_signal(trade: Trade, profile: WalletProfile) -> float:
    """Share of the wallet's lifetime volume committed in this single trade.

    A brand-new wallet whose one big trade *is* most of its activity scores high.
    """
    vol = profile.total_volume
    if vol <= 0:
        return 1.0  # only activity we know of is this trade -> maximal conviction
    ratio = trade.usd_value / vol
    return max(0.0, min(ratio, 1.0))


def track_record_signal(profile: WalletProfile, cfg: Config) -> float:
    """High win-rate and/or large realized PnL despite a thin history.

    Combines win-rate with a saturating PnL term. Wallets with no resolved
    markets yet score 0 (no evidence either way).
    """
    if profile.resolved_positions == 0:
        return 0.0
    # Win-rate above 50% is the interesting part; rescale [0.5,1] -> [0,1].
    wr = max(0.0, (profile.win_rate - 0.5) / 0.5)
    pnl = max(0.0, profile.realized_pnl)
    pnl_term = pnl / (pnl + cfg.big_pnl_usd) if pnl > 0 else 0.0  # 0..1, saturating
    return max(wr, pnl_term)
