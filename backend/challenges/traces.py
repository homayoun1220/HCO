"""Helpers for families answered with an interaction trace.

Answer format: {"taps": [{"t": ms_since_task_shown, "x": float, "y": float}, ...]}
with x, y in the task's canvas coordinates (public "canvas": {"w", "h"}).
"""

import math
from typing import Any, Dict, List, Optional


def taps(answer: Any, limit: int = 64) -> List[Dict[str, float]]:
    """Validated taps (finite numbers only), in the order given, at most `limit`."""
    raw = answer.get("taps") if isinstance(answer, dict) else None
    if not isinstance(raw, list):
        return []
    out = []
    for tap in raw[:limit]:
        if not isinstance(tap, dict):
            return []
        try:
            t, x, y = float(tap["t"]), float(tap["x"]), float(tap["y"])
        except (KeyError, TypeError, ValueError):
            return []
        if not all(math.isfinite(v) for v in (t, x, y)):
            return []
        out.append({"t": t, "x": x, "y": y})
    return out


def nearest(point, centres, max_dist: float) -> Optional[int]:
    best, best_d = None, max_dist
    for i, c in enumerate(centres):
        d = math.dist(point, c)
        if d <= best_d:
            best, best_d = i, d
    return best
