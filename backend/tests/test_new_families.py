"""Stroop, visual search, MOT, sequence memory, reaction: trace verification."""

import json
import math

import pytest

import challenges
from challenges import dynamic, traces

NEW = ["stroop", "visual_search", "mot", "sequence_memory", "reaction"]
SEEDS = range(30)


@pytest.mark.parametrize("name", NEW)
def test_registered_for_self_test(name):
    fam = challenges.get(name)
    assert {"self_test", "lab"} <= fam.modes and "standard" not in fam.modes
    assert len(fam.deadlines) == 5


# v1 study families are frozen; legacy perceptual sends ~550 KB (Gaussian noise PNG)
@pytest.mark.parametrize("name", [n for n in challenges.names() if n not in ("perceptual", "attention", "biometric")])
def test_payloads_stay_mobile_friendly(name):
    fam = challenges.get(name)
    for d in range(fam.min_difficulty, fam.max_difficulty + 1):
        for seed in range(5):
            assert len(json.dumps(fam.generate(seed, d).public)) < 120_000


# -- trace parsing -----------------------------------------------------------

def test_taps_rejects_malformed():
    assert traces.taps(None) == []
    assert traces.taps({"taps": "x"}) == []
    assert traces.taps({"taps": [{"t": 1, "x": 2}]}) == []
    assert traces.taps({"taps": [{"t": 1, "x": float("nan"), "y": 0}]}) == []
    assert traces.taps({"taps": [{"t": "1", "x": 2, "y": 3}]}) == [{"t": 1.0, "x": 2.0, "y": 3.0}]
    assert len(traces.taps({"taps": [{"t": 0, "x": 0, "y": 0}] * 500})) == 64


# -- stroop ------------------------------------------------------------------

def test_stroop_answer_follows_rule():
    fam = challenges.get("stroop")
    seen_rules, incongruent = set(), 0
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            stim = ch.public["stimulus"]
            rule = ch.private["rule"]
            seen_rules.add(rule)
            incongruent += stim["word"] != stim["ink"]
            answer = stim["ink"] if rule == "ink" else stim["word"]
            assert ch.public["options"][ch.private["correct_index"]]["color_key"] == answer
            assert ch.public["prompt_key"] == f"stroop_{rule}"
            if d <= 2:
                assert rule == "ink"
    assert seen_rules == {"ink", "word"} and incongruent > 0


# -- visual search -----------------------------------------------------------

def test_visual_search_tap_radius():
    fam = challenges.get("visual_search")
    ch = fam.generate(4, 3)
    t = ch.private["target"]
    tap = lambda dx: {"taps": [{"t": 500, "x": t["x"] + dx, "y": t["y"]}]}  # noqa: E731
    assert fam.verify(ch.stored, tap(0))
    assert fam.verify(ch.stored, tap(dynamic.MOT_RADIUS))
    assert not fam.verify(ch.stored, tap(80))
    assert not fam.verify(ch.stored, {"taps": []})
    # only the first tap counts: no spraying
    assert not fam.verify(ch.stored, {"taps": [tap(80)["taps"][0], tap(0)["taps"][0]]})


def test_visual_search_items_scale():
    fam = challenges.get("visual_search")
    assert [fam.generate(1, d).private["items"] for d in range(1, 6)] == [8, 16, 24, 32, 40]


# -- MOT ---------------------------------------------------------------------

def test_mot_frames_and_separation():
    fam = challenges.get("mot")
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            n, k, _speed, track = dynamic.MOT_LEVELS[d]
            frames = ch.public["frames"]
            assert len(frames) == int(track * dynamic.MOT_FPS) + 1
            assert all(len(f) == n for f in frames)
            r = ch.public["radius"]
            for f in frames:
                assert all(r - 0.5 <= x <= dynamic.MOT_SIZE - r + 0.5 and r - 0.5 <= y <= dynamic.MOT_SIZE - r + 0.5
                           for x, y in f)
            final = frames[-1]
            assert min(math.dist(a, b) for i, a in enumerate(final) for b in final[i + 1:]) >= 2.6 * r - 0.2
            assert len(ch.private["targets"]) == k == ch.public["select"]


def test_mot_verification():
    fam = challenges.get("mot")
    ch = fam.generate(2, 3)
    final = ch.public["frames"][-1]
    targets = ch.private["targets"]
    others = [i for i in range(len(final)) if i not in targets]
    tap = lambda i, t=0: {"t": t, "x": final[i][0] + 3, "y": final[i][1] - 3}  # noqa: E731
    assert fam.verify(ch.stored, {"taps": [tap(i) for i in reversed(targets)]})  # any order
    assert fam.verify(ch.stored, {"taps": [tap(targets[0])] * 3 + [tap(i) for i in targets]})  # duplicates ignored
    assert not fam.verify(ch.stored, {"taps": [tap(i) for i in targets[:-1]] + [tap(others[0])]})
    assert not fam.verify(ch.stored, {"taps": [tap(i) for i in targets[:-1]]})
    # selection closes after k objects: a wrong pick cannot be corrected
    assert not fam.verify(ch.stored, {"taps": [tap(others[0])] + [tap(i) for i in targets]})


# -- sequence memory ---------------------------------------------------------

def test_sequence_no_immediate_repeats_and_length():
    fam = challenges.get("sequence_memory")
    for seed in SEEDS:
        for d in range(1, 6):
            seq = fam.generate(seed, d).private["expected"]
            assert len(seq) == dynamic.SEQ_LEVELS[d][0]
            assert all(a != b for a, b in zip(seq, seq[1:]))


def test_sequence_verification():
    fam = challenges.get("sequence_memory")
    ch = fam.generate(5, 4)
    good = fam.reference_answer(ch.stored)
    assert fam.verify(ch.stored, good)
    swapped = {"taps": list(good["taps"])}
    swapped["taps"][0], swapped["taps"][1] = swapped["taps"][1], swapped["taps"][0]
    assert not fam.verify(ch.stored, swapped)
    assert not fam.verify(ch.stored, {"taps": good["taps"][:-1]})
    assert fam.cell_of(-1, 5) is None and fam.cell_of(299, 299) == 8


# -- reaction ----------------------------------------------------------------

def _go_and_nogo():
    fam = challenges.get("reaction")
    go = nogo = None
    for seed in range(200):
        ch = fam.generate(seed, 4)
        if ch.private["go"] and go is None:
            go = ch
        if not ch.private["go"] and nogo is None:
            nogo = ch
    return fam, go, nogo


def test_reaction_go():
    fam, ch, _ = _go_and_nogo()
    fp, cue = ch.public["foreperiod_ms"], ch.public["cue"]
    tap = lambda rt, dx=0: {"taps": [{"t": fp + rt, "x": cue["x"] + dx, "y": cue["y"]}]}  # noqa: E731
    lat = (fp + 400) / 1000
    assert fam.verify(ch.stored, tap(300), latency=lat)
    assert not fam.verify(ch.stored, tap(50), latency=lat)  # anticipation
    assert not fam.verify(ch.stored, tap(-200), latency=lat)  # before the cue
    assert not fam.verify(ch.stored, tap(ch.public["window_ms"] + 50), latency=lat)  # too late
    assert not fam.verify(ch.stored, tap(300, dx=200), latency=lat)  # missed
    assert not fam.verify(ch.stored, {"taps": []}, latency=lat)
    # client claims a valid RT but the answer reached the server before the cue
    assert not fam.verify(ch.stored, tap(300), latency=fp / 1000 - 0.3)


def test_reaction_nogo_and_timing():
    fam, _, ch = _go_and_nogo()
    assert ch.public["cue"]["kind"] == "nogo"
    assert fam.verify(ch.stored, {"taps": []})
    cue = ch.public["cue"]
    assert not fam.verify(ch.stored, {"taps": [{"t": ch.public["foreperiod_ms"] + 300, "x": cue["x"], "y": cue["y"]}]})
    assert ch.delta_resp == pytest.approx((ch.public["foreperiod_ms"] + ch.public["window_ms"]) / 1000 + 1.5)
    assert not fam.ai_benchmarkable


def test_reaction_level1_is_all_go():
    fam = challenges.get("reaction")
    assert all(fam.generate(s, 1).private["go"] for s in SEEDS)


def test_lab_session_plays_new_family(client):
    sid = client.post("/api/session/start", json={"mode": "lab"}).json()["session_id"]
    body = client.post("/api/challenge/issue",
                       json={"session_id": sid, "family": "sequence_memory", "trial_index": 0, "difficulty": 2}).json()
    data = body["challenge_data"]
    assert "expected" not in data and len(data["sequence"]) == 4
    size = data["canvas"]["w"] / data["grid"]
    taps = [{"t": 3000 + i * 400, "x": (c % 3 + 0.5) * size, "y": (c // 3 + 0.5) * size}
            for i, c in enumerate(data["sequence"])]
    r = client.post("/api/challenge/submit",
                    json={"session_id": sid, "challenge_id": body["challenge_id"], "response": {"taps": taps}})
    assert r.json()["correct"] is True
