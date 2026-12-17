"""Colors, styles and small formatting helpers for the console UI."""

from __future__ import annotations

from rich.text import Text

# Severity -> color
SEVERITY_COLOR = {
    "critical": "bold red",
    "high": "bold dark_orange",
    "elevated": "yellow",
}

SIGNAL_LABEL = {
    "size": "Size",
    "newness": "New",
    "conviction": "Conv",
    "track_record": "Record",
}

BANNER = r"""[bold cyan]
  ___      _      ___         _    _
 | _ \___ | |_  _|_ _|_ _  __(_)__| |___ _ _
 |  _/ _ \| | || || || ' \(_-< / _` / -_) '_|
 |_| \___/|_|\_, |___|_||_/__/_\__,_\___|_|
             |__/[/bold cyan] [dim]· Polymarket insider radar[/dim]"""


def score_color(score: float) -> str:
    if score >= 80:
        return "bright_red"
    if score >= 65:
        return "dark_orange"
    if score >= 50:
        return "yellow"
    return "green"


def severity_badge(severity: str) -> Text:
    glyph = {"critical": "●●●", "high": "●●", "elevated": "●"}.get(severity, "·")
    return Text(glyph, style=SEVERITY_COLOR.get(severity, "white"))


def money(value: float) -> str:
    if value >= 1_000_000:
        return f"${value/1_000_000:.2f}M"
    if value >= 1_000:
        return f"${value/1_000:.1f}k"
    return f"${value:,.0f}"


def age_str(days: float) -> str:
    if days != days or days == float("inf"):
        return "?"
    if days < 1:
        return f"{days*24:.0f}h"
    if days < 30:
        return f"{days:.0f}d"
    if days < 365:
        return f"{days/30:.0f}mo"
    return f"{days/365:.1f}y"


def short_addr(addr: str) -> str:
    return f"{addr[:6]}…{addr[-4:]}" if len(addr) > 12 else addr


def sparkline(values: list[float], width: int = 24) -> str:
    """A tiny unicode sparkline from a series of values."""
    blocks = "▁▂▃▄▅▆▇█"
    if not values:
        return "·" * width
    series = values[-width:]
    lo, hi = min(series), max(series)
    span = (hi - lo) or 1.0
    return "".join(blocks[int((v - lo) / span * (len(blocks) - 1))] for v in series)


def hyperlink(label: str, url: str) -> Text:
    return Text(label, style=f"link {url} underline cyan") if url else Text(label)
