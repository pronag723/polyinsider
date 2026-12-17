"""Collapse repeat buys into one flag per wallet per market.

A wallet taking a large position rarely does it in one execution — the order
walks the book and comes back as four or five separate trades within the same
minute. Scored individually they produce four near-identical rows that look like
four findings but are one. Merging them also *sharpens* the signal: the position
is judged on its full size rather than on whichever slice happened to be largest.
"""

from __future__ import annotations

from dataclasses import replace

from ..config import Config
from ..models import Flag, Trade
from .scorer import score_wallet


def merge_trades(trades: list[Trade]) -> Trade:
    """Combine executions in one market into a single synthetic position.

    Size is the sum; price is the size-weighted average, so ``usd_value`` equals
    the total USDC committed. The representative trade keeps the earliest
    timestamp (when the position started) and the first transaction hash.
    """
    if len(trades) == 1:
        return trades[0]
    total_size = sum(t.size for t in trades)
    total_usd = sum(t.usd_value for t in trades)
    first = min(trades, key=lambda t: t.timestamp)
    avg_price = (total_usd / total_size) if total_size else first.price
    return replace(first, size=total_size, price=avg_price)


def merge_flags(flags: list[Flag], cfg: Config) -> list[Flag]:
    """Group flags by (wallet, market, side, outcome) and re-score the total.

    Re-scoring rather than picking the max matters: the size and conviction
    signals are both functions of trade value, so the merged position can clear
    the threshold when no individual slice did.
    """
    groups: dict[tuple[str, str, str, str], list[Flag]] = {}
    for flag in flags:
        key = (
            flag.trade.wallet,
            flag.trade.condition_id,
            flag.trade.side,
            flag.trade.outcome,
        )
        groups.setdefault(key, []).append(flag)

    merged: list[Flag] = []
    for members in groups.values():
        if len(members) == 1:
            merged.append(members[0])
            continue
        combined = merge_trades([m.trade for m in members])
        flag = score_wallet(combined, members[0].profile, cfg)
        flag.trade_count = len(members)
        flag.flagged_at = min(m.flagged_at for m in members)
        merged.append(flag)

    merged.sort(key=lambda f: f.score, reverse=True)
    return merged
