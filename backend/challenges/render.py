"""Shared drawing helpers for image-based challenge families.

Everything takes an explicit random.Random so images are reproducible.
"""

import base64
import io
import math
import random
from typing import Iterable, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw

Point = Tuple[float, float]

BACKGROUND = (18, 18, 26)
OUTLINE = (10, 10, 14)
PALETTE = [
    (239, 83, 80),    # red
    (66, 165, 245),   # blue
    (102, 187, 106),  # green
    (255, 202, 40),   # yellow
    (171, 71, 188),   # purple
    (255, 138, 101),  # orange
    (38, 198, 218),   # cyan
    (236, 64, 122),   # pink
]

SHAPE_TYPES = ["circle", "triangle", "square", "star"]


def polygon(kind: str, cx: float, cy: float, r: float, angle: float) -> List[Point]:
    """Vertices of a shape of circumradius r, rotated by `angle` radians."""
    if kind == "circle":
        n, radii = 40, [r] * 40
    elif kind == "triangle":
        n, radii = 3, [r] * 3
    elif kind == "square":
        n, radii = 4, [r] * 4
    elif kind == "star":
        n, radii = 10, [r if i % 2 == 0 else r * 0.45 for i in range(10)]
    else:
        raise ValueError(kind)
    return [
        (cx + radii[i] * math.cos(angle + 2 * math.pi * i / n - math.pi / 2),
         cy + radii[i] * math.sin(angle + 2 * math.pi * i / n - math.pi / 2))
        for i in range(n)
    ]


def radial_polygon(cx: float, cy: float, scale: float, radii: Sequence[float],
                   angles: Sequence[float], rotation: float, mirror: bool = False) -> List[Point]:
    pts = []
    for r, a in zip(radii, angles):
        a = -a if mirror else a
        pts.append((cx + scale * r * math.cos(a + rotation), cy + scale * r * math.sin(a + rotation)))
    return pts


def new_canvas(w: int, h: int) -> Image.Image:
    return Image.new("RGB", (w, h), BACKGROUND)


def mask_of(points: Sequence[Point], size: Tuple[int, int]) -> np.ndarray:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).polygon(list(points), fill=255)
    return np.array(m) > 0


def visible_fractions(masks: List[np.ndarray]) -> List[float]:
    """Visible area fraction of each mask when drawn in order (later on top)."""
    fractions = []
    for i, m in enumerate(masks):
        area = m.sum()
        covered = np.zeros_like(m)
        for later in masks[i + 1:]:
            covered |= later
        fractions.append(float((m & ~covered).sum() / area) if area else 0.0)
    return fractions


def draw_clutter(img: Image.Image, rng: random.Random, n_lines: int) -> None:
    draw = ImageDraw.Draw(img)
    w, h = img.size
    for _ in range(n_lines):
        x0, y0 = rng.uniform(0, w), rng.uniform(0, h)
        length = rng.uniform(10, 40)
        a = rng.uniform(0, math.pi)
        g = rng.randint(70, 130)
        draw.line([(x0, y0), (x0 + length * math.cos(a), y0 + length * math.sin(a))], fill=(g, g, g), width=1)


def add_noise(img: Image.Image, rng: random.Random, sigma: float) -> Image.Image:
    """Sparse speckle noise; `sigma` sets its strength (density = sigma/400).

    Speckle instead of per-pixel Gaussian noise keeps PNGs small (~20-35 KB
    instead of ~300 KB) while still degrading the image for humans and models.
    """
    if sigma <= 0:
        return img
    np_rng = np.random.default_rng(rng.getrandbits(64))
    arr = np.array(img)
    mask = np_rng.random(arr.shape[:2]) < sigma / 400
    arr[mask] = np_rng.integers(40, 200, (int(mask.sum()), 1), dtype=np.uint8)
    return Image.fromarray(arr)


def to_b64(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def count_options(rng: random.Random, correct: int, n: int = 4) -> List[int]:
    """n distinct non-negative counts including `correct`, shuffled."""
    pool = [c for c in range(max(0, correct - 3), correct + 4) if c != correct]
    rng.shuffle(pool)
    opts = sorted([correct] + pool[: n - 1])
    rng.shuffle(opts)
    return opts


def far_enough(p: Point, others: Iterable[Tuple[Point, float]], r: float, gap: float) -> bool:
    return all(math.dist(p, q) >= r + rq + gap for q, rq in others)
