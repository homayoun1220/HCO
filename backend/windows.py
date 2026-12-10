"""Participation windows: time is cut into fixed-length windows d = floor(t / W).

A challenge is bound to the window it was issued in (crypto.binding_tag).
"""

import os
import time
from typing import Optional, Tuple

WINDOW_SECONDS = int(os.environ.get("HCO_WINDOW_SECONDS", "3600"))


def current_window(now: Optional[float] = None) -> int:
    return int((time.time() if now is None else now) // WINDOW_SECONDS)


def window_bounds(window: int) -> Tuple[float, float]:
    start = window * WINDOW_SECONDS
    return float(start), float(start + WINDOW_SECONDS)
