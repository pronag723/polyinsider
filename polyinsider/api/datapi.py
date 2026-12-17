"""Typed wrappers around the Polymarket Data API endpoints."""

from __future__ import annotations

from .. import config
from ..models import Activity, Position, Trade
from .client import ApiClient


class DataApi:
    def __init__(self, client: ApiClient) -> None:
        self._c = client

    async def trades(self, *, user: str | None = None, limit: int = 500,
                     offset: int = 0, taker_only: bool = False,
                     min_cash: float | None = None) -> list[Trade]:
        """Recent executions, newest first.

        ``min_cash`` filters by USDC value **server-side**. This matters more
        than it looks: the raw feed is dominated by sub-$10 trades — a 5,000-row
        pull covers about six minutes of tape and typically contains a single
        trade worth $5k or more. Asking the API for large trades directly is the
        difference between scanning minutes of history and scanning days of it.
        """
        params: dict = {"limit": limit, "offset": offset}
        if user:
            params["user"] = user
        if taker_only:
            params["takerOnly"] = "true"
        if min_cash and min_cash > 0:
            params["filterType"] = "CASH"
            params["filterAmount"] = min_cash
        rows = await self._c.get_json(f"{config.DATA_API}/trades", params, cache=False)
        return [Trade.parse(r) for r in _as_list(rows)]

    async def activity(self, user: str, *, limit: int = 500,
                       offset: int = 0) -> list[Activity]:
        params = {"user": user, "limit": limit, "offset": offset}
        rows = await self._c.get_json(f"{config.DATA_API}/activity", params)
        return [Activity.parse(r) for r in _as_list(rows)]

    async def first_activity_ts(self, user: str) -> int | None:
        """Return the wallet's genuine earliest activity timestamp (or None).

        Critical: the regular /activity call returns newest-first capped at 500
        rows, so for active wallets its oldest row is just the oldest of the
        recent slice. ``sortDirection=ASC&limit=1`` returns the actual oldest
        activity in a single request — this is the only reliable account-age
        proxy.
        """
        params = {"user": user, "limit": 1, "sortDirection": "ASC"}
        rows = await self._c.get_json(f"{config.DATA_API}/activity", params)
        rows = _as_list(rows)
        if not rows:
            return None
        ts = rows[0].get("timestamp")
        try:
            return int(ts) if ts else None
        except (TypeError, ValueError):
            return None

    async def positions(self, user: str, *, limit: int = 500) -> list[Position]:
        params = {"user": user, "limit": limit}
        rows = await self._c.get_json(f"{config.DATA_API}/positions", params)
        return [Position.parse(r) for r in _as_list(rows)]


def _as_list(rows) -> list:
    """The Data API returns a bare JSON array; tolerate a wrapped {data:[...]}."""
    if isinstance(rows, dict):
        return rows.get("data") or rows.get("history") or []
    return rows or []
