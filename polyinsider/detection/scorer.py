"""Combine signals into a 0-100 insider score with a reason breakdown."""

from __future__ import annotations

import time

from ..config import Config
from ..models import Flag, Trade, WalletProfile
from . import signals


def score_wallet(trade: Trade, profile: WalletProfile, cfg: Config) -> Flag:
    """Compute the weighted insider score for a trade + wallet profile."""
    breakdown = {
        "size": signals.size_signal(trade, cfg),
        "newness": signals.newness_signal(profile, cfg),
        "conviction": signals.conviction_signal(trade, profile),
        "track_record": signals.track_record_signal(profile, cfg),
    }
    w = cfg.weights
    weighted = (
        breakdown["size"] * w.size
        + breakdown["newness"] * w.newness
        + breakdown["conviction"] * w.conviction
        + breakdown["track_record"] * w.track_record
    )
    total_w = w.total() or 1.0
    score = 100.0 * weighted / total_w

    return Flag(
        trade=trade,
        profile=profile,
        score=round(score, 1),
        breakdown=breakdown,
        flagged_at=time.time(),
        age_days=profile.age_days_at(cfg.now()),
    )


def reason_text(flag: Flag) -> str:
    """Short human-readable explanation of the top contributing signals."""
    labels = {
        "size": "large bet",
        "newness": "new account",
        "conviction": "high conviction",
        "track_record": "strong track record",
    }
    ranked = sorted(flag.breakdown.items(), key=lambda kv: kv[1], reverse=True)
    top = [labels[k] for k, v in ranked if v >= 0.4][:3]
    return ", ".join(top) if top else "borderline signals"
