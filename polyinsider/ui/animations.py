"""Lightweight animation helpers driven by the dashboard's render ticks.

Animations are *state*, not blocking loops: each animated element advances by a
small amount every render frame so the Rich Live display stays responsive and
interruptible.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import theme


@dataclass
class ScoreReveal:
    """Animates a flag's score counting up from 0 with a brief color pulse."""

    target: float
    started: float = field(default_factory=time.monotonic)
    duration: float = 0.9

    @property
    def progress(self) -> float:
        return min((time.monotonic() - self.started) / self.duration, 1.0)

    def current(self) -> float:
        # Ease-out so the count-up decelerates into the final value.
        p = self.progress
        eased = 1 - (1 - p) ** 3
        return self.target * eased

    def is_pulsing(self) -> bool:
        return self.progress < 1.0


SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def spinner_frame(period: float = 0.08) -> str:
    return SPINNER_FRAMES[int(time.monotonic() / period) % len(SPINNER_FRAMES)]


def pulse_style(base: str) -> str:
    """Blink between the base color and bright white for a 'just arrived' glow."""
    on = int(time.monotonic() * 6) % 2 == 0
    return f"reverse {base}" if on else base


def countdown_bar(remaining: float, total: float, width: int = 16) -> str:
    """A shrinking bar showing time until the next poll."""
    frac = max(0.0, min(remaining / total, 1.0)) if total else 0.0
    filled = int(frac * width)
    return "─" * (width - filled) + "[dim]" + "·" * filled + "[/dim]"
