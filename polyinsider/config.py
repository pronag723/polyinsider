"""Configuration and tunable thresholds for the insider detector."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field, replace


# --- API endpoints (public, no auth required) ---
DATA_API = "https://data-api.polymarket.com"
GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_API = "https://clob.polymarket.com"

PROFILE_URL = "https://polymarket.com/profile/{address}"
EVENT_URL = "https://polymarket.com/event/{slug}"


@dataclass
class Weights:
    """Relative importance of each detection signal (need not sum to 1)."""

    size: float = 0.30
    newness: float = 0.30
    conviction: float = 0.25
    track_record: float = 0.15

    def total(self) -> float:
        return self.size + self.newness + self.conviction + self.track_record


@dataclass
class Config:
    """Runtime configuration, built from defaults -> env -> CLI overrides."""

    # Detection thresholds
    min_trade_usd: float = 10_000.0      # ignore trades smaller than this (USDC value)
    new_account_days: float = 30.0       # accounts younger than this are "new"
    min_score: float = 60.0             # flag wallets at/above this score (0-100)

    # Signal shaping
    size_saturation_usd: float = 100_000.0  # trade size at which the size signal ~= 1.0
    big_pnl_usd: float = 25_000.0           # realized PnL treated as a strong track record

    # Polling
    poll_interval: float = 15.0          # seconds between /trades polls
    trades_per_poll: int = 500           # trades pulled each poll
    activity_lookback: int = 1000        # activity rows fetched to estimate first-seen
    reprofile_after: float = 3600.0      # re-profile a wallet at most this often (s)

    weights: Weights = field(default_factory=Weights)

    # Behaviour
    demo: bool = False                   # replay sample_data fixtures instead of network
    as_of: float | None = None           # freeze "now" (unix s); None = wall clock
    db_path: str | None = None           # optional SQLite history file
    alert_webhook: str | None = None     # POST flags here (Discord/Slack-style)

    @classmethod
    def from_env(cls) -> "Config":
        cfg = cls()
        env = os.environ.get
        if v := env("POLYINSIDER_MIN_TRADE_USD"):
            cfg.min_trade_usd = float(v)
        if v := env("POLYINSIDER_MIN_SCORE"):
            cfg.min_score = float(v)
        if v := env("POLYINSIDER_NEW_ACCOUNT_DAYS"):
            cfg.new_account_days = float(v)
        if v := env("POLYINSIDER_WEBHOOK"):
            cfg.alert_webhook = v
        if v := env("POLYINSIDER_DB"):
            cfg.db_path = v
        return cfg

    def now(self) -> float:
        """The reference time all age calculations are measured against.

        Live runs use the wall clock. Replaying captured fixtures pins this to
        the capture time, so a recording made in June still reproduces the same
        account ages — and therefore the same scores — a year later.
        """
        return self.as_of if self.as_of is not None else time.time()

    def override(self, **kwargs) -> "Config":
        """Return a copy with the given non-None fields replaced."""
        clean = {k: v for k, v in kwargs.items() if v is not None}
        return replace(self, **clean)


# --- Threshold presets ---
PRESETS: dict[str, dict] = {
    "default": {},
    "aggressive": {"min_trade_usd": 5_000.0, "min_score": 45.0, "new_account_days": 60.0},
    "conservative": {"min_trade_usd": 25_000.0, "min_score": 75.0, "new_account_days": 14.0},
}
