"""Animated live dashboard built on rich.Live, with keyboard navigation.

Three concurrent asyncio tasks cooperate:
  * `_consume`  — pulls Flags from the Monitor and appends them with a reveal anim
  * `_keys`     — reads keystrokes (blocking readchar run in a thread executor)
  * `_render`   — repaints the screen ~12x/second so animations stay smooth
"""

from __future__ import annotations

import asyncio
import time
import webbrowser

from rich.align import Align
from rich.console import Console, Group
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from ..detection.scorer import reason_text
from ..monitor import Monitor
from . import animations as anim
from . import theme

try:
    import readchar
    from readchar import key as KEY
    _HAS_KEYS = True
except Exception:  # readchar unavailable (e.g. non-tty CI) -> no nav, still renders
    _HAS_KEYS = False

REFRESH_HZ = 12
MAX_ROWS = 200


class Dashboard:
    def __init__(self, monitor: Monitor, console: Console | None = None) -> None:
        self.monitor = monitor
        self.console = console or Console()
        self.flags: list = []                # newest first
        self.reveals: dict[str, anim.ScoreReveal] = {}
        self.selected = 0
        self.mode = "feed"                   # "feed" | "detail"
        self.status = "starting…"
        self._next_poll = time.monotonic() + monitor.cfg.poll_interval
        self._running = True

    # --- lifecycle ---
    async def run(self) -> None:
        with Live(self._render(), console=self.console, screen=True,
                  refresh_per_second=REFRESH_HZ, transient=False) as live:
            tasks = [
                asyncio.create_task(self._consume()),
                asyncio.create_task(self._render_loop(live)),
            ]
            if _HAS_KEYS:
                tasks.append(asyncio.create_task(self._keys()))
            try:
                while self._running:
                    await asyncio.sleep(0.1)
            finally:
                for t in tasks:
                    t.cancel()
                await self.monitor.source.close()

    async def _consume(self) -> None:
        self.status = "scanning"
        async for flag in self.monitor.stream():
            self.flags.insert(0, flag)
            self.reveals[flag.trade.tx_hash] = anim.ScoreReveal(flag.score)
            if len(self.flags) > MAX_ROWS:
                self.flags.pop()
            if self.selected and self.mode == "feed":
                self.selected += 1  # keep the user's selection pinned to its row
            self._next_poll = time.monotonic() + self.monitor.cfg.poll_interval

    async def _render_loop(self, live: Live) -> None:
        while self._running:
            live.update(self._render())
            await asyncio.sleep(1 / REFRESH_HZ)

    # --- keyboard ---
    async def _keys(self) -> None:
        loop = asyncio.get_event_loop()
        while self._running:
            ch = await loop.run_in_executor(None, readchar.readkey)
            self._handle_key(ch)

    def _handle_key(self, ch: str) -> None:
        if ch in ("q", "Q", "\x03"):
            self._running = False
        elif ch in (KEY.UP, "k"):
            self.selected = max(0, self.selected - 1)
        elif ch in (KEY.DOWN, "j"):
            self.selected = min(max(len(self.flags) - 1, 0), self.selected + 1)
        elif ch in (KEY.ENTER, "\r", "\n"):
            self.mode = "detail" if self.mode == "feed" else "feed"
        elif ch in (KEY.ESC,):
            self.mode = "feed"
        elif ch in ("o", "O"):
            self._open_selected()
        elif ch in ("p", "P"):
            self.monitor.paused = not self.monitor.paused
            self.status = "paused" if self.monitor.paused else "scanning"

    def _open_selected(self) -> None:
        if self.flags:
            try:
                webbrowser.open(self.flags[self.selected].trade.profile_url)
            except Exception:
                pass

    # --- rendering ---
    def _render(self):
        layout = Layout()
        layout.split_column(
            Layout(self._header(), size=9, name="header"),
            Layout(name="body"),
            Layout(self._footer(), size=3, name="footer"),
        )
        if self.mode == "detail" and self.flags:
            layout["body"].update(self._detail_panel())
        else:
            layout["body"].update(self._feed_table())
        return layout

    def _header(self):
        s = self.monitor.stats
        spin = anim.spinner_frame()
        state = self.status.upper()
        line = Text.assemble(
            (f"{spin} ", "cyan"),
            (f"{state}", "bold green" if state == "SCANNING" else "bold yellow"),
            ("   polls ", "dim"), (str(s.polls), "white"),
            ("  trades ", "dim"), (str(s.trades_seen), "white"),
            ("  candidates ", "dim"), (str(s.candidates), "white"),
            ("  flags ", "dim"), (str(s.flags), "bold red"),
        )
        if s.api_errors:
            line.append(f"   ⚠ {s.api_errors} api err", style="red")
        return Panel(Group(Text.from_markup(theme.BANNER), line),
                     border_style="cyan", padding=(0, 1))

    def _feed_table(self):
        t = Table(expand=True, header_style="bold cyan", border_style="grey23",
                  pad_edge=False)
        for col, just in [("", "center"), ("time", "left"), ("score", "right"),
                          ("trader", "left"), ("market", "left"),
                          ("bet", "left"), ("USD", "right"), ("age", "right"),
                          ("why", "left")]:
            t.add_column(col, justify=just, no_wrap=True, overflow="ellipsis",
                         ratio=3 if col == "market" else (2 if col == "why" else None))

        if not self.flags:
            t.add_row("", "", "", Text("waiting for the first flag…", style="dim"),
                      "", "", "", "", "")
        for i, flag in enumerate(self.flags[:MAX_ROWS]):
            t.add_row(*self._row(flag, selected=(i == self.selected)),
                      style="on grey15" if i == self.selected else None)
        return Panel(t, title="[bold]flagged wallets[/bold]",
                     subtitle="[dim]↑/↓ select · enter detail · o open · p pause · q quit[/dim]",
                     border_style="grey35")

    def _row(self, flag, *, selected: bool):
        tr, pr = flag.trade, flag.profile
        reveal = self.reveals.get(tr.tx_hash)
        shown = reveal.current() if reveal else flag.score
        col = theme.score_color(flag.score)
        style = anim.pulse_style(col) if reveal and reveal.is_pulsing() else f"bold {col}"
        score_txt = Text(f"{shown:4.0f}", style=style)
        when = tr.when.strftime("%H:%M:%S")
        trader = Text.assemble((pr.name[:14] or "anon", "white"),
                               (f"  {theme.short_addr(tr.wallet)}", "dim"))
        bet = Text.assemble((tr.side, "green" if tr.side == "BUY" else "red"),
                            (f" {tr.outcome[:10]}", "magenta"))
        marker = theme.severity_badge(flag.severity)
        return (marker, Text(when, style="dim"), score_txt, trader,
                Text(tr.title[:40], style="white"), bet,
                Text(theme.money(tr.usd_value), style="bold cyan"),
                Text(theme.age_str(flag.age_days),
                     style="bold red" if flag.age_days < self.monitor.cfg.new_account_days else "dim"),
                Text(reason_text(flag), style="italic dim"))

    def _detail_panel(self):
        flag = self.flags[self.selected]
        tr, pr = flag.trade, flag.profile
        bars = Table.grid(padding=(0, 1))
        bars.add_column(justify="right")
        bars.add_column()
        bars.add_column(justify="right")
        for name, val in flag.breakdown.items():
            filled = int(val * 24)
            bar = Text("█" * filled + "░" * (24 - filled),
                       style=theme.score_color(val * 100))
            bars.add_row(Text(theme.SIGNAL_LABEL[name], style="cyan"),
                         bar, Text(f"{val*100:.0f}%", style="white"))

        info = Table.grid(padding=(0, 2))
        info.add_column(style="dim", justify="right")
        info.add_column(style="white")
        rows = [
            ("trader", f"{pr.name}  ({theme.short_addr(tr.wallet)})"),
            ("insider score", f"[bold {theme.score_color(flag.score)}]{flag.score:.0f}/100[/]  ({flag.severity})"),
            ("market", tr.title),
            ("bet", f"{tr.side} {tr.outcome} @ {tr.price:.2f}"),
            ("trade size", f"{theme.money(tr.usd_value)}  ({tr.size:,.0f} shares)"),
            ("account age", theme.age_str(flag.age_days)),
            ("lifetime volume", theme.money(pr.total_volume)),
            ("markets traded", str(pr.markets_traded)),
            ("realized PnL", theme.money(pr.realized_pnl)),
            ("win rate", f"{pr.win_rate*100:.0f}%  ({pr.resolved_positions} resolved)"),
        ]
        for k, v in rows:
            info.add_row(k, Text.from_markup(str(v)))

        links = Table.grid(padding=(0, 2))
        links.add_row(theme.hyperlink("→ wallet profile", tr.profile_url))
        links.add_row(theme.hyperlink("→ market page", tr.market_url))

        body = Group(info, Text(""), Panel(bars, title="signal breakdown",
                     border_style="grey35"), Text(""), links)
        return Panel(body, title=f"[bold]{pr.name}[/] · insider detail",
                     subtitle="[dim]enter/esc back · o open profile · q quit[/dim]",
                     border_style=theme.SEVERITY_COLOR.get(flag.severity, "cyan"))

    def _footer(self):
        s = self.monitor.stats
        # Flag-rate sparkline over the last minute, bucketed per 5s.
        now = time.time()
        buckets = [0.0] * 12
        for ft in s.flag_times:
            idx = int((now - ft) / 5)
            if 0 <= idx < 12:
                buckets[11 - idx] += 1
        spark = theme.sparkline(buckets, width=12)
        remaining = max(0.0, self._next_poll - time.monotonic())
        bar = anim.countdown_bar(remaining, self.monitor.cfg.poll_interval)
        text = Text.from_markup(
            f"[dim]flag rate[/] [cyan]{spark}[/]   "
            f"[dim]next poll[/] {bar}   "
            f"[dim]threshold[/] score≥[bold]{self.monitor.cfg.min_score:.0f}[/] "
            f"size≥[bold]{theme.money(self.monitor.cfg.min_trade_usd)}[/]"
        )
        return Panel(Align.left(text), border_style="grey23", padding=(0, 1))
