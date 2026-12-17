"""Parse captured live fixtures without errors (schema-drift guard)."""

import json
from pathlib import Path

import pytest

from polyinsider.models import Activity, Position, Trade

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data"


@pytest.mark.skipif(not (SAMPLE / "trades.json").exists(), reason="no fixtures")
def test_parse_trades():
    rows = json.loads((SAMPLE / "trades.json").read_text())
    trades = [Trade.parse(r) for r in rows]
    assert trades and all(t.wallet.startswith("0x") for t in trades)
    assert all(t.usd_value >= 0 for t in trades)


@pytest.mark.skipif(not (SAMPLE / "activity.json").exists(), reason="no fixtures")
def test_parse_activity():
    data = json.loads((SAMPLE / "activity.json").read_text())
    for rows in data.values():
        for r in rows:
            a = Activity.parse(r)
            assert a.timestamp > 0


@pytest.mark.skipif(not (SAMPLE / "positions.json").exists(), reason="no fixtures")
def test_parse_positions():
    data = json.loads((SAMPLE / "positions.json").read_text())
    for rows in data.values():
        for r in rows:
            Position.parse(r)  # must not raise
