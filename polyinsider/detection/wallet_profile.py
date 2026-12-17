"""Build a WalletProfile from /activity and /positions data.

The Polymarket API does not expose an account "registration" date, so we
approximate first-seen by the earliest timestamp across the wallet's recent
activity. With activity sorted newest-first, this is a *lower bound* on age for
very active wallets — documented as a heuristic.
"""

from __future__ import annotations

import time

from ..api.datapi import DataApi
from ..models import Activity, Position, WalletProfile


def build_profile(wallet: str, name: str, activity: list[Activity],
                  positions: list[Position],
                  first_seen: int | None = None) -> WalletProfile:
    """Pure function: derive a profile from already-fetched data (easy to test).

    ``first_seen`` should come from the dedicated ``first_activity_ts`` API call
    — the min over ``activity`` is only an upper bound on first activity because
    the activity endpoint is capped at 500 newest rows.
    """
    if first_seen is None:
        # Fall back to the recent-batch min only if no authoritative value was
        # provided. Documented as unreliable for active wallets.
        first_seen = min((a.timestamp for a in activity if a.timestamp), default=None)
    total_volume = sum(a.usd_size for a in activity if a.type == "TRADE")
    markets = {a for a in (p.condition_id for p in positions) if a}

    resolved = [p for p in positions if p.resolved]
    wins = sum(1 for p in resolved if (p.realized_pnl or p.cash_pnl) > 0)
    win_rate = (wins / len(resolved)) if resolved else 0.0
    realized_pnl = sum(p.realized_pnl or p.cash_pnl for p in positions)

    return WalletProfile(
        wallet=wallet.lower(),
        name=name or "anon",
        first_seen=first_seen,
        total_volume=total_volume,
        markets_traded=len(markets),
        realized_pnl=realized_pnl,
        win_rate=win_rate,
        resolved_positions=len(resolved),
        profiled_at=time.time(),
    )


async def fetch_profile(api: DataApi, wallet: str, name: str, *,
                        activity_limit: int = 500) -> WalletProfile:
    """Fetch /activity + /positions + true first-activity, then build a profile.

    Three concurrent API calls — the ASC-sorted first-activity probe is what
    actually pins down account age; the other two give volume/PnL/win-rate.
    """
    import asyncio
    activity, positions, first_seen = await asyncio.gather(
        api.activity(wallet, limit=activity_limit),
        api.positions(wallet),
        api.first_activity_ts(wallet),
    )
    return build_profile(wallet, name, activity, positions, first_seen=first_seen)
