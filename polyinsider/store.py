"""In-memory dedupe + optional SQLite persistence of flags and profiles."""

from __future__ import annotations

import sqlite3
import time
from contextlib import closing

from .models import Flag, WalletProfile


class Store:
    """Tracks seen transactions/wallets and (optionally) persists flag history."""

    def __init__(self, db_path: str | None = None) -> None:
        self._seen_tx: set[str] = set()
        self._profiles: dict[str, WalletProfile] = {}
        self._db = sqlite3.connect(db_path) if db_path else None
        if self._db:
            self._init_db()

    # --- dedupe ---
    def is_new_tx(self, tx_hash: str) -> bool:
        if not tx_hash or tx_hash in self._seen_tx:
            return False
        self._seen_tx.add(tx_hash)
        return True

    def cached_profile(self, wallet: str, max_age: float) -> WalletProfile | None:
        p = self._profiles.get(wallet)
        if p and (time.time() - p.profiled_at) <= max_age:
            return p
        return None

    def remember_profile(self, profile: WalletProfile) -> None:
        self._profiles[profile.wallet] = profile

    # --- persistence ---
    def _init_db(self) -> None:
        with closing(self._db.cursor()) as cur:
            cur.execute(
                """CREATE TABLE IF NOT EXISTS flags (
                    flagged_at REAL, wallet TEXT, name TEXT, score REAL,
                    usd REAL, age_days REAL, title TEXT, outcome TEXT,
                    market_url TEXT, profile_url TEXT, tx_hash TEXT UNIQUE
                )"""
            )
            self._db.commit()

    def record_flag(self, flag: Flag) -> None:
        if not self._db:
            return
        t, p = flag.trade, flag.profile
        with closing(self._db.cursor()) as cur:
            cur.execute(
                "INSERT OR IGNORE INTO flags VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (flag.flagged_at, t.wallet, p.name, flag.score, t.usd_value,
                 flag.age_days, t.title, t.outcome, t.market_url, t.profile_url,
                 t.tx_hash),
            )
            self._db.commit()

    def close(self) -> None:
        if self._db:
            self._db.close()
