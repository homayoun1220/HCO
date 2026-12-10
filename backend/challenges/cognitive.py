"""Stroop conflict and visual search families."""

import math

from PIL import ImageDraw

from challenges import render, traces
from challenges.base import ChallengeFamily
from challenges.registry import register
from challenges.visual import SELF_TEST_MODES, ChoiceFamily

COLORS = {
    "red": (239, 83, 80),
    "blue": (66, 165, 245),
    "green": (102, 187, 106),
    "yellow": (255, 202, 40),
    "purple": (171, 71, 188),
}
COLOR_ORDER = ["red", "blue", "green", "yellow", "purple"]

STROOP_LEVELS = {
    #    colours, P(incongruent), rule switching
    1: (3, 0.3, False),
    2: (4, 0.5, False),
    3: (4, 0.7, True),
    4: (5, 0.8, True),
    5: (5, 0.9, True),
}


@register
class StroopFamily(ChoiceFamily):
    name = "stroop"
    accessibility = {'keyboard': True, 'screen_reader': False, 'color_independent': False, 'motion_free': True, 'note': 'Cannot be made accessible to colour-blind people: naming the ink colour is the task.'}
    title = "Colour conflict (Stroop)"
    description = "A colour word printed in another colour: name the ink (or the word, when asked)."
    deadlines = (3.5, 3.0, 2.8, 2.4, 2.0)

    def build(self, rng, difficulty):
        n, p_incongruent, switching = STROOP_LEVELS[difficulty]
        palette = COLOR_ORDER[:n]
        word = rng.choice(palette)
        if rng.random() < p_incongruent:
            ink = rng.choice([c for c in palette if c != word])
        else:
            ink = word
        rule = rng.choice(["ink", "word"]) if switching else "ink"
        options = list(palette)
        rng.shuffle(options)
        answer = ink if rule == "ink" else word
        return (
            {
                "prompt_key": f"stroop_{rule}",
                "prompt_params": {},
                "images": [],
                # The client prints t(word) in the ink colour.
                "stimulus": {"type": "word", "word": word, "ink": ink, "ink_rgb": list(COLORS[ink])},
                "options": [{"color_key": c} for c in options],
            },
            {"correct_index": options.index(answer), "rule": rule, "congruent": word == ink},
        )


SEARCH_LEVELS = {
    #    items, noise
    1: (8, 0),
    2: (16, 0),
    3: (24, 0),
    4: (32, 10),
    5: (40, 16),
}
SEARCH_SIZE = 360
BAR = 22  # bar length in px
TAP_RADIUS = 24


def _letter(draw, kind, cx, cy, rot, colour):
    """T: stem meets the middle of the bar. L: bars meet at an end."""
    h = BAR / 2
    if kind == "T":
        segs = [((-h, -h), (h, -h)), ((0, -h), (0, h))]
    else:
        segs = [((-h, -h), (-h, h)), ((-h, h), (h, h))]
    c, s = math.cos(rot), math.sin(rot)
    for (x0, y0), (x1, y1) in segs:
        p0 = (cx + x0 * c - y0 * s, cy + x0 * s + y0 * c)
        p1 = (cx + x1 * c - y1 * s, cy + x1 * s + y1 * c)
        draw.line([p0, p1], fill=colour, width=4)


@register
class VisualSearchFamily(ChallengeFamily):
    name = "visual_search"
    accessibility = {'keyboard': True, 'screen_reader': False, 'color_independent': True, 'motion_free': True, 'note': 'Visual search: keyboard users move a cursor with the arrow keys; not possible without sight.'}
    title = "Find the T"
    description = "Tap the single T among rotated Ls."
    interaction = "tap"
    min_difficulty, max_difficulty, default_difficulty = 1, 5, 1
    modes = SELF_TEST_MODES
    deadlines = (8.0, 7.0, 7.0, 6.0, 6.0)

    def build(self, rng, difficulty):
        n, noise = SEARCH_LEVELS[difficulty]
        cols = math.ceil(math.sqrt(n * 1.3))
        cell = SEARCH_SIZE / cols
        cells = rng.sample(range(cols * cols), n)  # one item per cell: no overlaps
        target_slot = rng.randrange(n)
        img = render.new_canvas(SEARCH_SIZE, SEARCH_SIZE)
        draw = ImageDraw.Draw(img)
        target = None
        for i, cidx in enumerate(cells):
            r, c = divmod(cidx, cols)
            jitter = max(0.0, (cell - BAR * 1.5) / 2)
            cx = (c + 0.5) * cell + rng.uniform(-jitter, jitter)
            cy = (r + 0.5) * cell + rng.uniform(-jitter, jitter)
            kind = "T" if i == target_slot else "L"
            _letter(draw, kind, cx, cy, rng.choice([0, 0.5, 1.0, 1.5]) * math.pi, (230, 230, 240))
            if kind == "T":
                target = (cx, cy)
        img = render.add_noise(img, rng, noise)
        return (
            {
                "prompt_key": "visual_search",
                "prompt_params": {},
                "images": [render.to_b64(img)],
                "canvas": {"w": SEARCH_SIZE, "h": SEARCH_SIZE},
            },
            {"target": {"x": target[0], "y": target[1]}, "tap_radius": TAP_RADIUS, "items": n},
        )

    def verify(self, challenge, answer, *, latency=None):
        tapped = traces.taps(answer)
        if not tapped:
            return False
        first = tapped[0]  # only the first tap counts
        t = challenge["target"]
        return math.dist((first["x"], first["y"]), (t["x"], t["y"])) <= challenge["tap_radius"]

    def reference_answer(self, challenge):
        t = challenge["target"]
        return {"taps": [{"t": 900, "x": t["x"], "y": t["y"]}]}
