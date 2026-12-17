"""Command-line interface: `polyinsider watch` and `polyinsider scan`."""

from __future__ import annotations

import asyncio
import csv
import json
import sys
from typing import Optional

# Ensure box-drawing/sparkline glyphs render on legacy Windows code pages.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass

import typer
from rich.console import Console
from rich.table import Table

from . import config as cfgmod
from .config import Config
from .detection.scorer import reason_text
from .monitor import Monitor
from .sources import DemoSource, LiveSource, Source
from .store import Store
from .ui import theme
from .ui.dashboard import Dashboard

app = typer.Typer(
    add_completion=False,
    help="Hunt for potential insiders on Polymarket: new wallets making large, "
         "high-conviction bets. (Heuristic — flags anomalies, not proof.)",
    rich_markup_mode="rich",
)
console = Console()


def _build_config(preset: str, min_trade: Optional[float], min_score: Optional[float],
                  new_days: Optional[float], interval: Optional[float],
                  webhook: Optional[str], db: Optional[str], demo: bool) -> Config:
    base = Config.from_env()
    if preset not in cfgmod.PRESETS:
        raise typer.BadParameter(f"unknown preset '{preset}'")
    base = base.override(**cfgmod.PRESETS[preset])
    return base.override(min_trade_usd=min_trade, min_score=min_score,
                         new_account_days=new_days, poll_interval=interval,
                         alert_webhook=webhook, db_path=db, demo=demo)


def _make_source(cfg: Config) -> tuple[Source, Config]:
    """Build the trade source and, for a replay, pin scoring to the capture time."""
    if not cfg.demo:
        return LiveSource(cfg), cfg
    source = DemoSource()
    return source, cfg.override(as_of=source.as_of)


@app.command()
def watch(
    preset: str = typer.Option("default", help="default | aggressive | conservative"),
    min_trade: Optional[float] = typer.Option(None, help="Min trade USD to consider."),
    min_score: Optional[float] = typer.Option(None, help="Min insider score to flag (0-100)."),
    new_days: Optional[float] = typer.Option(None, help="Account-age cutoff (days)."),
    interval: Optional[float] = typer.Option(None, help="Poll interval (seconds)."),
    webhook: Optional[str] = typer.Option(None, help="Webhook URL for alerts."),
    db: Optional[str] = typer.Option(None, help="SQLite file to persist flags."),
    demo: bool = typer.Option(False, "--demo", help="Replay bundled fixtures, no network."),
):
    """Live monitor: stream flagged wallets into an animated dashboard."""
    cfg = _build_config(preset, min_trade, min_score, new_days, interval, webhook, db, demo)
    if demo:
        # Stream a few captured trades per poll so the feed animates gradually.
        cfg = cfg.override(trades_per_poll=6, poll_interval=interval or 3.0)
    source, cfg = _make_source(cfg)
    monitor = Monitor(source, cfg, Store(cfg.db_path))
    try:
        asyncio.run(Dashboard(monitor, console).run())
    except KeyboardInterrupt:
        pass
    console.print(f"\n[cyan]Done.[/] Flagged {monitor.stats.flags} wallet(s) this session.")


@app.command()
def scan(
    preset: str = typer.Option("default", help="default | aggressive | conservative"),
    limit: int = typer.Option(500, help="How many recent trades to scan."),
    min_trade: Optional[float] = typer.Option(None),
    min_score: Optional[float] = typer.Option(None),
    new_days: Optional[float] = typer.Option(None),
    json_out: Optional[str] = typer.Option(None, "--json", help="Write results to JSON."),
    csv_out: Optional[str] = typer.Option(None, "--csv", help="Write results to CSV."),
    group: bool = typer.Option(True, "--group/--no-group",
                               help="Merge repeat buys by one wallet in one market."),
    demo: bool = typer.Option(False, "--demo", help="Replay bundled fixtures, no network."),
    fail_if_empty: bool = typer.Option(
        False, "--fail-if-empty",
        help="Exit non-zero when nothing is flagged (used by CI to guard the demo)."),
):
    """One-shot scan of recent trades; print a ranked report and exit."""
    cfg = _build_config(preset, min_trade, min_score, new_days, None, None, None, demo)
    cfg = cfg.override(trades_per_poll=limit)
    source, cfg = _make_source(cfg)
    monitor = Monitor(source, cfg, Store())

    with console.status("[cyan]Scanning recent trades…[/]", spinner="dots"):
        flags = asyncio.run(_scan(monitor, group))

    _print_report(flags, cfg)
    if json_out:
        _write_json(flags, json_out)
        console.print(f"[green]Wrote[/] {json_out}")
    if csv_out:
        _write_csv(flags, csv_out)
        console.print(f"[green]Wrote[/] {csv_out}")
    if fail_if_empty and not flags:
        raise typer.Exit(code=1)


async def _scan(monitor: Monitor, group: bool):
    try:
        return await monitor.scan_once(group=group)
    finally:
        await monitor.source.close()


def _print_report(flags: list, cfg: Config) -> None:
    console.print(theme.BANNER)
    if not flags:
        console.print("[yellow]No wallets cleared the threshold in this batch.[/] "
                      "Try [bold]--preset aggressive[/] or a larger [bold]--limit[/].")
        return
    t = Table(title=f"Potential insiders (score ≥ {cfg.min_score:.0f})",
              header_style="bold cyan", expand=True)
    for c in ["#", "score", "trader", "market", "bet", "USD", "age", "why", "profile"]:
        t.add_column(c, overflow="ellipsis", no_wrap=(c != "market"))
    for i, f in enumerate(flags, 1):
        tr, pr = f.trade, f.profile
        t.add_row(
            str(i),
            f"[bold {theme.score_color(f.score)}]{f.score:.0f}[/]",
            f"{pr.name[:14]} [dim]{theme.short_addr(tr.wallet)}[/]",
            tr.title[:38],
            f"{tr.side} {tr.outcome[:8]}",
            theme.money(tr.usd_value) + (f" [dim]×{f.trade_count}[/]" if f.trade_count > 1 else ""),
            theme.age_str(f.age_days),
            reason_text(f),
            theme.hyperlink("open", tr.profile_url),
        )
    console.print(t)
    console.print("[dim]Heuristic scores — anomalies worth a look, not proof of "
                  "insider trading.[/]")


def _rows(flags: list) -> list[dict]:
    out = []
    for f in flags:
        tr, pr = f.trade, f.profile
        out.append({
            "score": f.score, "severity": f.severity, "wallet": tr.wallet,
            "name": pr.name, "usd": round(tr.usd_value, 2), "trades": f.trade_count,
            "age_days": None if f.age_days == float("inf") else round(f.age_days, 2),
            "side": tr.side, "outcome": tr.outcome, "market": tr.title,
            "reason": reason_text(f), "profile_url": tr.profile_url,
            "market_url": tr.market_url, "tx_hash": tr.tx_hash,
            "breakdown": {k: round(v, 3) for k, v in f.breakdown.items()},
        })
    return out


def _write_json(flags: list, path: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(_rows(flags), fh, indent=2)


def _write_csv(flags: list, path: str) -> None:
    rows = _rows(flags)
    for r in rows:
        r.pop("breakdown", None)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()) if rows else [])
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    app()
