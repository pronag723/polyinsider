"""Data models with defensive parsing of the Polymarket Data API responses.

Field names below are confirmed against live responses (June 2026). All parsers
tolerate missing/renamed keys so a schema change degrades gracefully rather than
crashing the monitor loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import config


def _f(d: dict, *keys, default=0.0) -> float:
    """First present key coerced to float, else default."""
    for k in keys:
        v = d.get(k)
        if v is not None and v != "":
            try:
                return float(v)
            except (TypeError, ValueError):
                continue
    return default


def _s(d: dict, *keys, default="") -> str:
    for k in keys:
        v = d.get(k)
        if v:
            return str(v)
    return default


@dataclass
class Trade:
    """A single execution from GET /trades."""

    wallet: str
    side: str
    condition_id: str
    asset: str
    size: float           # number of shares
    price: float          # price per share (0..1)
    timestamp: int        # unix seconds
    title: str
    event_slug: str
    outcome: str
    name: str             # display name / pseudonym
    tx_hash: str

    @property
    def usd_value(self) -> float:
        """USDC value of the trade = shares * price-per-share."""
        return self.size * self.price

    @property
    def when(self) -> datetime:
        return datetime.fromtimestamp(self.timestamp, tz=timezone.utc)

    @property
    def profile_url(self) -> str:
        return config.PROFILE_URL.format(address=self.wallet)

    @property
    def market_url(self) -> str:
        return config.EVENT_URL.format(slug=self.event_slug or "")

    @classmethod
    def parse(cls, d: dict) -> "Trade":
        return cls(
            wallet=_s(d, "proxyWallet", "user").lower(),
            side=_s(d, "side"),
            condition_id=_s(d, "conditionId"),
            asset=_s(d, "asset"),
            size=_f(d, "size"),
            price=_f(d, "price"),
            timestamp=int(_f(d, "timestamp")),
            title=_s(d, "title"),
            event_slug=_s(d, "eventSlug", "slug"),
            outcome=_s(d, "outcome"),
            name=_s(d, "name", "pseudonym", default="anon"),
            tx_hash=_s(d, "transactionHash"),
        )


@dataclass
class Activity:
    """A row from GET /activity (TRADE / REDEEM / SPLIT / MERGE / ...)."""

    wallet: str
    timestamp: int
    type: str
    usd_size: float

    @classmethod
    def parse(cls, d: dict) -> "Activity":
        return cls(
            wallet=_s(d, "proxyWallet", "user").lower(),
            timestamp=int(_f(d, "timestamp")),
            type=_s(d, "type"),
            usd_size=_f(d, "usdcSize", "size"),
        )


@dataclass
class Position:
    """A row from GET /positions."""

    condition_id: str
    title: str
    initial_value: float
    current_value: float
    cash_pnl: float
    realized_pnl: float
    redeemable: bool

    @property
    def resolved(self) -> bool:
        # A position is effectively settled once it is redeemable or worth ~nothing.
        return self.redeemable or self.current_value == 0

    @classmethod
    def parse(cls, d: dict) -> "Position":
        return cls(
            condition_id=_s(d, "conditionId"),
            title=_s(d, "title"),
            initial_value=_f(d, "initialValue"),
            current_value=_f(d, "currentValue"),
            cash_pnl=_f(d, "cashPnl"),
            realized_pnl=_f(d, "realizedPnl"),
            redeemable=bool(d.get("redeemable")),
        )


@dataclass
class WalletProfile:
    """Derived statistics for a wallet, used by the scorer."""

    wallet: str
    name: str = "anon"
    first_seen: int | None = None       # unix seconds of earliest known activity
    total_volume: float = 0.0           # cumulative USDC traded
    markets_traded: int = 0
    realized_pnl: float = 0.0
    win_rate: float = 0.0               # fraction of resolved positions in profit (0..1)
    resolved_positions: int = 0
    profiled_at: float = 0.0            # monotonic-ish wall time of last profiling

    def age_days_at(self, now_ts: float) -> float:
        """Account age in days as of ``now_ts`` (unix seconds).

        Ages are always measured against an explicit reference time so that
        replaying captured fixtures gives the same answer today as it did on
        the day of capture. ``inf`` means the first-seen timestamp is unknown.
        """
        if not self.first_seen:
            return float("inf")
        return max((now_ts - self.first_seen) / 86_400.0, 0.0)

    @property
    def age_days(self) -> float:
        """Age against the current wall clock (live monitoring)."""
        return self.age_days_at(datetime.now(tz=timezone.utc).timestamp())

    @property
    def profile_url(self) -> str:
        return config.PROFILE_URL.format(address=self.wallet)


@dataclass
class Flag:
    """A flagged wallet/trade with its computed score and reason breakdown."""

    trade: Trade
    profile: WalletProfile
    score: float                        # 0..100
    breakdown: dict[str, float] = field(default_factory=dict)  # signal -> 0..1
    flagged_at: float = 0.0
    age_days: float = float("inf")      # wallet age at scoring time (see Config.now)
    trade_count: int = 1                # executions merged into this flag

    @property
    def severity(self) -> str:
        if self.score >= 80:
            return "critical"
        if self.score >= 65:
            return "high"
        return "elevated"
