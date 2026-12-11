"""Time-based families: multiple-object tracking, sequence memory, reaction.

These are rendered and animated by the client from data in the public
payload, so (like the v1 dot-tracking task) a script reading the payload
could answer them. They measure human throughput under time pressure;
analysis/ai_benchmark.py tests models on rendered frames instead.
"""

import math

from challenges import traces
from challenges.base import ChallengeFamily
from challenges.registry import register
from challenges.visual import SELF_TEST_MODES


class TraceFamily(ChallengeFamily):
    min_difficulty, max_difficulty, default_difficulty = 1, 5, 1
    modes = SELF_TEST_MODES


# --------------------------------------------------------------------------
# multiple-object tracking
# --------------------------------------------------------------------------

MOT_LEVELS = {
    #    objects, targets, speed px/s, tracking seconds
    1: (8, 3, 70, 5.0),
    2: (9, 3, 90, 6.0),
    3: (10, 4, 110, 6.0),
    4: (12, 4, 130, 7.0),
    5: (14, 5, 150, 8.0),
}
MOT_SIZE = 360
MOT_RADIUS = 14
MOT_FPS = 20
MOT_CUE_MS = 2000


def _mot_deadline(level):
    n, k, speed, track = MOT_LEVELS[level]
    return MOT_CUE_MS / 1000 + track + 3.0 + 1.2 * k


@register
class MultipleObjectTrackingFamily(TraceFamily):
    name = "mot"
    accessibility = {'keyboard': True, 'screen_reader': False, 'color_independent': True, 'motion_free': False, 'note': 'Cannot be made accessible with reduced motion or without sight: tracking moving dots is the task. Cued dots also get a ring in the colour-safe palette.'}
    title = "Track the targets"
    description = "Some dots flash; follow them as all dots move, then tap them."
    interaction = "mot"
    deadlines = tuple(_mot_deadline(level) for level in range(1, 6))

    def build(self, rng, difficulty):
        n, k, speed, track = MOT_LEVELS[difficulty]
        r = MOT_RADIUS
        while True:
            frames = self._simulate(rng, n, speed, track, r)
            final = frames[-1]
            # every final position clearly separate: taps map to one object
            if all(math.dist(final[i], final[j]) >= 2.6 * r for i in range(n) for j in range(i + 1, n)):
                break
        targets = sorted(rng.sample(range(n), k))
        return (
            {
                "prompt_key": "mot",
                "prompt_params": {"n": k},
                "canvas": {"w": MOT_SIZE, "h": MOT_SIZE},
                "radius": r,
                "fps": MOT_FPS,
                "cue_ms": MOT_CUE_MS,
                "track_ms": int(track * 1000),
                "select": k,
                "frames": [[[round(x, 1), round(y, 1)] for x, y in f] for f in frames],
                # Shown highlighted during the cue phase.
                "cued": targets,
            },
            {"targets": targets, "tap_radius": 1.8 * r},
        )

    @staticmethod
    def _simulate(rng, n, speed, track, r):
        pos = []
        while len(pos) < n:
            p = (rng.uniform(r, MOT_SIZE - r), rng.uniform(r, MOT_SIZE - r))
            if all(math.dist(p, q) >= 3 * r for q in pos):
                pos.append(p)
        vel = []
        for _ in range(n):
            a = rng.uniform(0, 2 * math.pi)
            vel.append([speed * math.cos(a), speed * math.sin(a)])
        pos = [list(p) for p in pos]
        dt = 1 / MOT_FPS
        frames = [[tuple(p) for p in pos]]
        for step in range(1, int(track * MOT_FPS) + 1):
            if step % MOT_FPS == 0:  # small random heading change every second
                for v in vel:
                    a = math.atan2(v[1], v[0]) + rng.uniform(-0.5, 0.5)
                    v[0], v[1] = speed * math.cos(a), speed * math.sin(a)
            for p, v in zip(pos, vel):
                p[0] += v[0] * dt
                p[1] += v[1] * dt
                for axis in (0, 1):
                    if p[axis] < r:
                        p[axis], v[axis] = 2 * r - p[axis], abs(v[axis])
                    elif p[axis] > MOT_SIZE - r:
                        p[axis], v[axis] = 2 * (MOT_SIZE - r) - p[axis], -abs(v[axis])
            for i in range(n):  # equal-mass elastic bounce keeps dots apart
                for j in range(i + 1, n):
                    if math.dist(pos[i], pos[j]) < 2 * r:
                        vel[i], vel[j] = vel[j], vel[i]
            frames.append([tuple(p) for p in pos])
        return frames

    def verify(self, challenge, answer, *, latency=None):
        final = [tuple(p) for p in challenge["frames"][-1]]
        chosen = []
        for tap in traces.taps(answer):
            idx = traces.nearest((tap["x"], tap["y"]), final, challenge["tap_radius"])
            if idx is not None and idx not in chosen:
                chosen.append(idx)
            if len(chosen) == challenge["select"]:
                break
        return sorted(chosen) == sorted(challenge["targets"])

    def reference_answer(self, challenge):
        final = challenge["frames"][-1]
        t0 = challenge["cue_ms"] + challenge["track_ms"]
        return {"taps": [{"t": t0 + 600 * (i + 1), "x": final[j][0], "y": final[j][1]}
                         for i, j in enumerate(challenge["targets"])]}


# --------------------------------------------------------------------------
# sequence memory (Simon)
# --------------------------------------------------------------------------

SEQ_LEVELS = {
    #    length, flash ms, gap ms
    1: (3, 600, 250),
    2: (4, 500, 200),
    3: (5, 450, 200),
    4: (6, 400, 150),
    5: (7, 350, 150),
}
SEQ_GRID = 3
SEQ_SIZE = 300


def _seq_deadline(level):
    k, flash, gap = SEQ_LEVELS[level]
    return round(k * (flash + gap) / 1000 + 1.2 * k + 3.0, 2)


@register
class SequenceMemoryFamily(TraceFamily):
    name = "sequence_memory"
    accessibility = {'keyboard': True, 'screen_reader': False, 'color_independent': True, 'motion_free': True, 'note': 'Cells flash (brightness, not colour); grid cells are keyboard buttons. Not possible without sight.'}
    title = "Repeat the sequence"
    description = "Squares light up in order; tap them back in the same order."
    interaction = "sequence"
    deadlines = tuple(_seq_deadline(level) for level in range(1, 6))

    def build(self, rng, difficulty):
        k, flash, gap = SEQ_LEVELS[difficulty]
        seq = [rng.randrange(SEQ_GRID * SEQ_GRID)]
        while len(seq) < k:  # no immediate repeats: every flash is a visible change
            nxt = rng.randrange(SEQ_GRID * SEQ_GRID)
            if nxt != seq[-1]:
                seq.append(nxt)
        return (
            {
                "prompt_key": "sequence_memory",
                "prompt_params": {"n": k},
                "canvas": {"w": SEQ_SIZE, "h": SEQ_SIZE},
                "grid": SEQ_GRID,
                "flash_ms": flash,
                "gap_ms": gap,
                "sequence": seq,
            },
            {"expected": list(seq)},
        )

    @staticmethod
    def cell_of(x, y):
        size = SEQ_SIZE / SEQ_GRID
        if not (0 <= x < SEQ_SIZE and 0 <= y < SEQ_SIZE):
            return None
        return int(y // size) * SEQ_GRID + int(x // size)

    def verify(self, challenge, answer, *, latency=None):
        expected = challenge["expected"]
        cells = [self.cell_of(t["x"], t["y"]) for t in traces.taps(answer)]
        return cells[: len(expected)] == expected

    def reference_answer(self, challenge):
        size = SEQ_SIZE / SEQ_GRID
        start = len(challenge["expected"]) * (challenge["flash_ms"] + challenge["gap_ms"])
        return {"taps": [{"t": start + 500 * (i + 1), "x": (c % SEQ_GRID + 0.5) * size,
                          "y": (c // SEQ_GRID + 0.5) * size} for i, c in enumerate(challenge["expected"])]}


# --------------------------------------------------------------------------
# reaction to a randomized cue (go / no-go)
# --------------------------------------------------------------------------

REACTION_LEVELS = {
    #    response window ms, P(no-go), cue radius, random position
    1: (1200, 0.0, 60, False),
    2: (1000, 0.2, 50, True),
    3: (900, 0.25, 42, True),
    4: (800, 0.3, 36, True),
    5: (700, 0.35, 30, True),
}
REACTION_SIZE = 360
MIN_RT_MS = 100  # faster than this after the cue is anticipation


@register
class ReactionFamily(TraceFamily):
    name = "reaction"
    accessibility = {'keyboard': True, 'screen_reader': False, 'color_independent': True, 'motion_free': True, 'note': 'Space or Enter responds. Go/no-go cues differ by shape as well as colour in the colour-safe palette. Not possible without sight.'}
    title = "Reaction"
    description = "Wait for the green circle and tap it as fast as you can; never tap a red one."
    interaction = "reaction"
    deadlines = (6.2, 6.0, 5.9, 5.8, 5.7)  # max foreperiod 3.5 s + window + slack
    ai_benchmarkable = False  # needs a real-time loop; an API call cannot react in ms

    def build(self, rng, difficulty):
        window, p_nogo, radius, moving = REACTION_LEVELS[difficulty]
        foreperiod = rng.randint(1000, 3500)
        go = rng.random() >= p_nogo
        if moving:
            x = rng.uniform(radius + 10, REACTION_SIZE - radius - 10)
            y = rng.uniform(radius + 10, REACTION_SIZE - radius - 10)
        else:
            x = y = REACTION_SIZE / 2
        delta = round((foreperiod + window) / 1000 + 1.5, 3)
        return (
            {
                "prompt_key": "reaction",
                "prompt_params": {},
                "canvas": {"w": REACTION_SIZE, "h": REACTION_SIZE},
                "foreperiod_ms": foreperiod,
                "window_ms": window,
                "cue": {"x": x, "y": y, "r": radius, "kind": "go" if go else "nogo"},
                "delta_resp": delta,
            },
            {"go": go},
        )

    def verify(self, challenge, answer, *, latency=None):
        tapped = traces.taps(answer)
        if not challenge["go"]:
            return not tapped  # no-go: withholding is the correct response
        if not tapped:
            return False
        first = tapped[0]
        rt = first["t"] - challenge["foreperiod_ms"]
        if not (MIN_RT_MS <= rt <= challenge["window_ms"]):
            return False
        cue = challenge["cue"]
        if math.dist((first["x"], first["y"]), (cue["x"], cue["y"])) > cue["r"] * 1.5:
            return False
        # Server-side check: the answer cannot arrive before the cue appeared.
        if latency is not None and latency < challenge["foreperiod_ms"] / 1000:
            return False
        return True

    def reference_answer(self, challenge):
        if not challenge["go"]:
            return {"taps": []}
        cue = challenge["cue"]
        return {"taps": [{"t": challenge["foreperiod_ms"] + 280, "x": cue["x"], "y": cue["y"]}]}

    def reference_latency(self, challenge):
        return (challenge["foreperiod_ms"] + 280) / 1000 + 0.05
