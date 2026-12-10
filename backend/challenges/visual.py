"""Harder perceptual families (procedurally generated, difficulty 1-5).

- shape_count:     count shapes of one type under rotation, occlusion, noise, clutter
- mental_rotation: are two polyominoes the same shape or mirror images?
- odd_one_out:     find the one shape that differs among near-identical ones
- brief_exposure:  an image is shown for 300-800 ms, then a question about it

All answers are multiple choice: {"choice": option_index}. Each generator
enforces a constraint that keeps the correct answer unambiguous (documented
per family and checked in tests/test_visual_families.py).
"""

import math
import random
from typing import Any, Dict, List, Set, Tuple

from challenges import render
from challenges.base import ChallengeFamily
from challenges.registry import register

SELF_TEST_MODES = frozenset({"self_test", "lab"})


class ChoiceFamily(ChallengeFamily):
    """Multiple-choice families: private {"correct_index": i}, answer {"choice": i}."""

    interaction = "choice"
    min_difficulty, max_difficulty, default_difficulty = 1, 5, 1
    modes = SELF_TEST_MODES

    def verify(self, challenge, answer, *, latency=None):
        choice = answer.get("choice") if isinstance(answer, dict) else None
        return isinstance(choice, int) and not isinstance(choice, bool) and choice == challenge.get("correct_index")

    def reference_answer(self, challenge):
        return {"choice": challenge["correct_index"]}


# --------------------------------------------------------------------------
# shape_count
# --------------------------------------------------------------------------

COUNT_LEVELS = {
    #    total, overlap, noise, clutter, rmin, rmax
    1: (5, False, 0, 0, 24, 32),
    2: (7, True, 6, 4, 22, 30),
    3: (9, True, 12, 8, 20, 28),
    4: (12, True, 18, 14, 18, 26),
    5: (14, True, 24, 20, 17, 24),
}
MIN_VISIBLE = 0.7  # every shape keeps >= 70% of its area visible


@register
class ShapeCountFamily(ChoiceFamily):
    name = "shape_count"
    title = "Count the shapes"
    description = "Count shapes of one type among rotated, overlapping, noisy distractors."
    deadlines = (9.0, 8.0, 7.0, 7.0, 6.0)
    SIZE = 320

    def build(self, rng, difficulty):
        total, overlap, noise, clutter, rmin, rmax = COUNT_LEVELS[difficulty]
        target = rng.choice(render.SHAPE_TYPES)
        others = [t for t in render.SHAPE_TYPES if t != target]
        n_target = rng.randint(1, min(6, total - 2))
        types = [target] * n_target + [rng.choice(others) for _ in range(total - n_target)]
        rng.shuffle(types)
        shapes = self._place(rng, types, overlap, rmin, rmax)

        img = render.new_canvas(self.SIZE, self.SIZE)
        render.draw_clutter(img, rng, clutter)
        from PIL import ImageDraw

        draw = ImageDraw.Draw(img)
        for s in shapes:
            draw.polygon(s["points"], fill=render.PALETTE[s["color"]], outline=render.OUTLINE, width=2)
        img = render.add_noise(img, rng, noise)

        options = render.count_options(rng, n_target)
        return (
            {
                "prompt_key": "shape_count",
                "prompt_params": {"shape": target},
                "images": [render.to_b64(img)],
                "options": [{"label": str(c)} for c in options],
            },
            {
                "correct_index": options.index(n_target),
                "count": n_target,
                "layout": [{k: s[k] for k in ("type", "cx", "cy", "r", "visible")} for s in shapes],
            },
        )

    def _place(self, rng, types, overlap, rmin, rmax):
        size = (self.SIZE, self.SIZE)
        for _attempt in range(40):
            shapes: List[Dict[str, Any]] = []
            ok = True
            for kind in types:
                placed = None
                for _ in range(300):
                    r = rng.uniform(rmin, rmax)
                    cx, cy = rng.uniform(r + 4, size[0] - r - 4), rng.uniform(r + 4, size[1] - r - 4)
                    near = [s for s in shapes if math.dist((cx, cy), (s["cx"], s["cy"])) < r + s["r"] + 6]
                    if near and not overlap:
                        continue
                    # no near-concentric stacking: centres stay apart
                    if any(math.dist((cx, cy), (s["cx"], s["cy"])) < 0.9 * max(r, s["r"]) for s in near):
                        continue
                    pts = render.polygon(kind, cx, cy, r, rng.uniform(0, 2 * math.pi))
                    mask = render.mask_of(pts, size)
                    # the new shape is on top; earlier overlapping shapes lose area
                    new_vis = {id(s): s["vis_mask"] & ~mask for s in near}
                    if any(new_vis[id(s)].sum() < MIN_VISIBLE * s["area"] for s in near):
                        continue
                    used = {s["color"] for s in near}
                    colors = [i for i in range(len(render.PALETTE)) if i not in used]
                    for s in near:
                        s["vis_mask"] = new_vis[id(s)]
                    placed = {"type": kind, "cx": cx, "cy": cy, "r": r, "points": pts, "mask": mask,
                              "vis_mask": mask.copy(), "area": int(mask.sum()), "color": rng.choice(colors)}
                    break
                if placed is None:
                    ok = False
                    break
                shapes.append(placed)
            if ok:
                for s in shapes:
                    s["visible"] = round(float(s["vis_mask"].sum() / s["area"]), 3)
                return shapes
        raise RuntimeError("could not place shapes")  # pragma: no cover - not reached in tests


# --------------------------------------------------------------------------
# mental_rotation
# --------------------------------------------------------------------------

Cell = Tuple[int, int]


def _normalize(cells) -> Tuple[Cell, ...]:
    mx = min(x for x, _ in cells)
    my = min(y for _, y in cells)
    return tuple(sorted((x - mx, y - my) for x, y in cells))


def _rot90(cells) -> Set[Cell]:
    return {(y, -x) for x, y in cells}


def _mirror(cells) -> Set[Cell]:
    return {(-x, y) for x, y in cells}


def rotations(cells) -> Set[Tuple[Cell, ...]]:
    out, cur = set(), set(cells)
    for _ in range(4):
        out.add(_normalize(cur))
        cur = _rot90(cur)
    return out


def is_chiral(cells) -> bool:
    """True if the mirror image is not a rotation of the shape (so 'same' vs
    'mirrored' always has exactly one right answer)."""
    return _normalize(_mirror(cells)) not in rotations(cells)


def random_polyomino(rng: random.Random, n: int) -> Set[Cell]:
    while True:
        cells = {(0, 0)}
        while len(cells) < n:
            x, y = rng.choice(sorted(cells))
            dx, dy = rng.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
            cells.add((x + dx, y + dy))
        if is_chiral(cells):
            return cells


ROTATION_LEVELS = {
    #    cells, angle step (deg, 0 = any), noise
    1: (5, 90, 0),
    2: (6, 45, 0),
    3: (7, 0, 0),
    4: (8, 0, 10),
    5: (9, 0, 18),
}


@register
class MentalRotationFamily(ChoiceFamily):
    name = "mental_rotation"
    title = "Mental rotation"
    description = "Is the right shape a rotation of the left one, or its mirror image?"
    deadlines = (10.0, 9.0, 8.0, 7.0, 6.0)
    PANEL = 200

    def build(self, rng, difficulty):
        n, step, noise = ROTATION_LEVELS[difficulty]
        cells = random_polyomino(rng, n)
        mirrored = rng.random() < 0.5
        a = self._angle(rng, step)
        diff = self._angle(rng, step, nonzero=True)
        left = self._draw(rng, cells, a, False, noise)
        right = self._draw(rng, cells, a + diff, mirrored, noise)
        return (
            {
                "prompt_key": "mental_rotation",
                "prompt_params": {},
                "images": [left, right],
                "options": [{"label_key": "same"}, {"label_key": "mirrored"}],
            },
            {"correct_index": 1 if mirrored else 0, "cells": [list(c) for c in sorted(cells)], "rotation_deg": round(diff, 1)},
        )

    @staticmethod
    def _angle(rng, step, nonzero=False):
        if step:
            k = rng.randint(1 if nonzero else 0, 360 // step - 1)
            return float(k * step)
        if nonzero:
            return rng.uniform(30, 330)
        return rng.uniform(0, 360)

    def _draw(self, rng, cells, angle_deg, mirror, noise):
        from PIL import ImageDraw

        img = render.new_canvas(self.PANEL, self.PANEL)
        draw = ImageDraw.Draw(img)
        xs = [x for x, _ in cells]
        ys = [y for _, y in cells]
        cx, cy = (min(xs) + max(xs) + 1) / 2, (min(ys) + max(ys) + 1) / 2
        span = max(max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)
        unit = 0.62 * self.PANEL / span / 1.25
        th = math.radians(angle_deg)
        for x, y in cells:
            corners = []
            for px, py in ((x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)):
                dx, dy = px - cx, py - cy
                if mirror:
                    dx = -dx
                rx = dx * math.cos(th) - dy * math.sin(th)
                ry = dx * math.sin(th) + dy * math.cos(th)
                corners.append((self.PANEL / 2 + rx * unit, self.PANEL / 2 + ry * unit))
            draw.polygon(corners, fill=(66, 165, 245), outline=(200, 220, 255), width=2)
        return render.to_b64(render.add_noise(img, rng, noise))


# --------------------------------------------------------------------------
# odd_one_out
# --------------------------------------------------------------------------

ODD_LEVELS = {
    #    items, radius change, rotate items, noise
    1: (4, 0.50, False, 0),
    2: (6, 0.40, True, 0),
    3: (9, 0.32, True, 8),
    4: (9, 0.26, True, 14),
    5: (12, 0.20, True, 20),
}


def cyclic_distance(a: List[float], b: List[float]) -> float:
    """Smallest max-abs difference between `a` and any cyclic shift of `b`."""
    n = len(a)
    return min(max(abs(a[i] - b[(i + s) % n]) for i in range(n)) for s in range(n))


@register
class OddOneOutFamily(ChoiceFamily):
    name = "odd_one_out"
    title = "Odd one out"
    description = "All shapes but one are identical (rotated); find the different one."
    deadlines = (10.0, 9.0, 8.0, 8.0, 7.0)
    ITEM = 110

    def build(self, rng, difficulty):
        n_items, delta, rotate, noise = ODD_LEVELS[difficulty]
        while True:
            k = rng.randint(6, 8)
            angles = [2 * math.pi * i / k + rng.uniform(-0.25, 0.25) * 2 * math.pi / k for i in range(k)]
            radii = [rng.uniform(0.55, 1.0) for _ in range(k)]
            v = rng.randrange(k)
            odd = list(radii)
            up = radii[v] + delta <= 1.15 and (radii[v] - delta < 0.3 or rng.random() < 0.5)
            odd[v] = radii[v] + delta if up else radii[v] - delta
            # unambiguous: no rotation of the base matches the odd shape closely
            if cyclic_distance(odd, radii) >= 0.6 * delta:
                break
        odd_index = rng.randrange(n_items)
        options = []
        for i in range(n_items):
            img = render.new_canvas(self.ITEM, self.ITEM)
            rot = rng.uniform(0, 2 * math.pi) if rotate else 0.0
            pts = render.radial_polygon(self.ITEM / 2, self.ITEM / 2, 42, odd if i == odd_index else radii, angles, rot)
            from PIL import ImageDraw

            ImageDraw.Draw(img).polygon(pts, fill=(255, 202, 40), outline=render.OUTLINE, width=2)
            options.append({"image": render.to_b64(render.add_noise(img, rng, noise))})
        return (
            {"prompt_key": "odd_one_out", "prompt_params": {}, "images": [], "options": options},
            {"correct_index": odd_index, "changed_vertex": v, "radius_change": delta},
        )


# --------------------------------------------------------------------------
# brief_exposure
# --------------------------------------------------------------------------

EXPOSURE_LEVELS = {
    #    shapes, exposure ms
    1: (3, 800),
    2: (4, 650),
    3: (5, 500),
    4: (6, 400),
    5: (8, 300),
}


@register
class BriefExposureFamily(ChoiceFamily):
    name = "brief_exposure"
    title = "Flash count"
    description = "Shapes flash for under a second; then say how many of one type there were."
    # deadline = exposure + 5 s to answer
    deadlines = tuple(ms / 1000 + 5.0 for _, ms in sorted(EXPOSURE_LEVELS.values(), key=lambda x: -x[1]))
    SIZE = 320

    def build(self, rng, difficulty):
        k, exposure = EXPOSURE_LEVELS[difficulty]
        target = rng.choice(render.SHAPE_TYPES)
        others = [t for t in render.SHAPE_TYPES if t != target]
        n_target = rng.randint(1, k - 1)
        types = [target] * n_target + [rng.choice(others) for _ in range(k - n_target)]
        rng.shuffle(types)
        img = render.new_canvas(self.SIZE, self.SIZE)
        from PIL import ImageDraw

        draw = ImageDraw.Draw(img)
        placed: List[Tuple[Tuple[float, float], float]] = []
        for kind in types:  # no overlap: every shape is fully visible
            for _ in range(500):
                r = rng.uniform(20, 28)
                c = (rng.uniform(r + 6, self.SIZE - r - 6), rng.uniform(r + 6, self.SIZE - r - 6))
                if render.far_enough(c, placed, r, 10):
                    break
            else:  # pragma: no cover
                raise RuntimeError("could not place shapes")
            placed.append((c, r))
            pts = render.polygon(kind, c[0], c[1], r, rng.uniform(0, 2 * math.pi))
            draw.polygon(pts, fill=render.PALETTE[rng.randrange(len(render.PALETTE))], outline=render.OUTLINE, width=2)
        options = render.count_options(rng, n_target)
        return (
            {
                "prompt_key": "brief_exposure",
                "prompt_params": {"shape": target},
                "images": [render.to_b64(img)],
                "exposure_ms": exposure,
                "options": [{"label": str(c)} for c in options],
            },
            {
                "correct_index": options.index(n_target),
                "count": n_target,
                "types": types,
                "layout": [{"cx": c[0], "cy": c[1], "r": r} for c, r in placed],
            },
        )


