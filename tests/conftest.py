import time

import pytest

from polyinsider.config import Config
from polyinsider.models import Trade, WalletProfile


@pytest.fixture
def cfg() -> Config:
    return Config()


def make_trade(usd: float, *, price: float = 0.5) -> Trade:
    return Trade(
        wallet="0xabc", side="BUY", condition_id="0xcond", asset="1",
        size=usd / price, price=price, timestamp=int(time.time()),
        title="Will X happen?", event_slug="will-x-happen", outcome="Yes",
        name="tester", tx_hash="0xtx",
    )


def make_profile(*, age_days: float, volume: float = 0.0, win_rate: float = 0.0,
                 resolved: int = 0, pnl: float = 0.0) -> WalletProfile:
    first_seen = int(time.time() - age_days * 86_400) if age_days != float("inf") else None
    return WalletProfile(
        wallet="0xabc", name="tester", first_seen=first_seen,
        total_volume=volume, win_rate=win_rate, resolved_positions=resolved,
        realized_pnl=pnl, profiled_at=time.time(),
    )
