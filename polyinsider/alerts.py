"""Optional outbound alerts (Discord/Slack-style webhook) for high-score flags."""

from __future__ import annotations

import httpx

from .detection.scorer import reason_text
from .models import Flag


def format_message(flag: Flag) -> str:
    tr, pr = flag.trade, flag.profile
    age = "?" if flag.age_days == float("inf") else f"{flag.age_days:.0f}d"
    return (
        f"🚨 Insider score {flag.score:.0f}/100 ({flag.severity})\n"
        f"Trader: {pr.name} ({tr.wallet})\n"
        f"Bet: {tr.side} {tr.outcome} · ${tr.usd_value:,.0f} · account age {age}\n"
        f"Why: {reason_text(flag)}\n"
        f"Market: {tr.title}\n"
        f"Profile: {tr.profile_url}\n"
        f"Market page: {tr.market_url}"
    )


async def send_webhook(url: str, flag: Flag) -> None:
    """POST a flag to a webhook. Fire-and-forget; failures are swallowed."""
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            await c.post(url, json={"content": format_message(flag)})
    except Exception:
        pass
