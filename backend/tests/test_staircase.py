"""Adaptive difficulty: 2-up/1-down staircase replayed from trial history."""

import json
import math
import random
import sqlite3

import pytest

import challenges
from challenges.staircase import DEFAULT, Staircase

FAM = challenges.get("odd_one_out")  # levels 1-5


def test_starts_at_default():
    assert DEFAULT.next_level(FAM, []) == FAM.default_difficulty


def test_two_passes_step_up_one_failure_steps_down():
    assert DEFAULT.next_level(FAM, [(1, True)]) == 1
    assert DEFAULT.next_level(FAM, [(1, True), (1, True)]) == 2
    assert DEFAULT.next_level(FAM, [(1, True), (1, True), (2, True), (2, False)]) == 1
    # the pass streak resets after a failure
    assert DEFAULT.next_level(FAM, [(3, True), (3, False), (2, True)]) == 2


def test_unanswered_counts_as_failure():
    assert DEFAULT.next_level(FAM, [(3, None)]) == 2


def test_bounds():
    assert DEFAULT.next_level(FAM, [(1, False)] * 5) == 1
    assert DEFAULT.next_level(FAM, [(5, True)] * 6) == 5
    assert Staircase(start=9).next_level(FAM, []) == 5


def test_recorded_difficulty_is_authoritative():
    # a trial chosen at level 4 (e.g. lab) moves the staircase from 4, not from start
    assert DEFAULT.next_level(FAM, [(4, True), (4, True)]) == 5


def test_custom_rule():
    three_up = Staircase(up_after=3)
    assert three_up.next_level(FAM, [(1, True)] * 2) == 1
    assert three_up.next_level(FAM, [(1, True)] * 3) == 2


@pytest.mark.parametrize("threshold", [1.5, 2.5, 3.5])
def test_converges_near_70_percent_point(threshold):
    """Simulated observer whose pass rate falls with difficulty: the staircase
    should hover around the level where p(pass) ~ 0.707."""
    rng = random.Random(1)

    def p_pass(level):  # logistic; p = 0.707 at `threshold`
        return 1 / (1 + math.exp(2.0 * (level - threshold) - 0.881))

    history, levels = [], []
    for _ in range(600):
        level = DEFAULT.next_level(FAM, history)
        levels.append(level)
        history.append((level, rng.random() < p_pass(level)))
    mean = sum(levels[100:]) / len(levels[100:])
    assert abs(mean - threshold) < 0.6


def _issue(client, sid, family, i, **extra):
    return client.post("/api/challenge/issue",
                       json={"session_id": sid, "family": family, "trial_index": i, **extra}).json()


def test_lab_auto_difficulty_climbs_and_falls(client, db_path):
    sid = client.post("/api/session/start", json={"mode": "lab"}).json()["session_id"]

    def play(i, right):
        body = _issue(client, sid, "stroop", i)
        con = sqlite3.connect(db_path)
        stored = con.execute("SELECT challenge_data FROM trials WHERE challenge_id=?", (body["challenge_id"],)).fetchone()
        con.close()
        idx = json.loads(stored[0])["correct_index"]
        choice = idx if right else (idx + 1) % len(body["challenge_data"]["options"])
        client.post("/api/challenge/submit",
                    json={"session_id": sid, "challenge_id": body["challenge_id"], "response": {"choice": choice}})
        return body

    seen = [play(i, True) for i in range(4)]
    assert [b["difficulty"] for b in seen] == [1, 1, 2, 2]
    assert all(b["difficulty_source"] == "staircase" for b in seen)
    assert _issue(client, sid, "stroop", 4)["difficulty"] == 3
    # unanswered trial at level 3 counts as a failure -> back to 2
    assert _issue(client, sid, "stroop", 5)["difficulty"] == 2
    # families have independent staircases
    assert _issue(client, sid, "odd_one_out", 6)["difficulty"] == 1
    # an explicit lab choice is recorded as such
    assert _issue(client, sid, "odd_one_out", 7, difficulty=4)["difficulty_source"] == "chosen"


def test_study_difficulty_stays_fixed(client):
    sid = client.post("/api/session/start", json={}).json()["session_id"]
    body = _issue(client, sid, "reasoning", 0)
    assert (body["difficulty"], body["difficulty_source"]) == (1, "fixed")
