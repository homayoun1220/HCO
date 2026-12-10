"""Harder perceptual families: answers are unambiguous and difficulty scales."""

import base64
import io
import math

import pytest
from PIL import Image

import challenges
from challenges import visual

NEW = ["shape_count", "mental_rotation", "odd_one_out", "brief_exposure"]
SEEDS = range(40)


def _img(b64):
    im = Image.open(io.BytesIO(base64.b64decode(b64)))
    im.load()
    return im


@pytest.mark.parametrize("name", NEW)
def test_registered_for_self_test_only(name):
    fam = challenges.get(name)
    assert "self_test" in fam.modes and "standard" not in fam.modes
    assert (fam.min_difficulty, fam.max_difficulty) == (1, 5)
    assert list(fam.deadlines) == sorted(fam.deadlines, reverse=True)  # harder = less time


@pytest.mark.parametrize("name", NEW)
def test_options_are_distinct_and_answer_in_range(name):
    fam = challenges.get(name)
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            opts = ch.public["options"]
            assert 0 <= ch.private["correct_index"] < len(opts)
            labels = [o.get("label") or o.get("label_key") for o in opts if "image" not in o]
            assert len(labels) == len(set(labels))
            for b64 in ch.public["images"] + [o["image"] for o in opts if "image" in o]:
                assert _img(b64).format == "PNG"


@pytest.mark.parametrize("name", NEW)
def test_choice_verification(name):
    fam = challenges.get(name)
    ch = fam.generate(3, 3)
    right = ch.private["correct_index"]
    wrong = (right + 1) % len(ch.public["options"])
    assert fam.verify(ch.stored, {"choice": right})
    assert not fam.verify(ch.stored, {"choice": wrong})
    assert not fam.verify(ch.stored, {"choice": str(right)})
    assert not fam.verify(ch.stored, {"choice": True})
    assert not fam.verify(ch.stored, {})


def test_shape_count_every_shape_mostly_visible_and_count_matches():
    fam = challenges.get("shape_count")
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            layout = ch.private["layout"]
            total = visual.COUNT_LEVELS[d][0]
            assert len(layout) == total
            assert all(s["visible"] >= visual.MIN_VISIBLE for s in layout)
            target = ch.public["prompt_params"]["shape"]
            n = sum(s["type"] == target for s in layout)
            assert n == ch.private["count"] >= 1
            assert ch.public["options"][ch.private["correct_index"]]["label"] == str(n)
            if d == 1:  # level 1: no overlap at all
                for a in layout:
                    for b in layout:
                        if a is not b:
                            assert math.dist((a["cx"], a["cy"]), (b["cx"], b["cy"])) >= a["r"] + b["r"]


def test_shape_count_difficulty_adds_noise():
    def noise(d):
        im = _img(challenges.get("shape_count").generate(5, d).public["images"][0]).convert("L")
        corner = [im.getpixel((x, y)) for x in range(0, 15) for y in range(0, 15)]
        mean = sum(corner) / len(corner)
        return sum((v - mean) ** 2 for v in corner) / len(corner)

    assert noise(1) < noise(5)


def test_chirality():
    l_tetromino = {(0, 0), (0, 1), (0, 2), (1, 2)}
    t_tetromino = {(0, 0), (1, 0), (2, 0), (1, 1)}
    assert visual.is_chiral(l_tetromino)
    assert not visual.is_chiral(t_tetromino)  # mirror == rotation: never used


def test_mental_rotation_shapes_are_chiral_and_rotated():
    fam = challenges.get("mental_rotation")
    answers = set()
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            cells = {tuple(c) for c in ch.private["cells"]}
            assert len(cells) == visual.ROTATION_LEVELS[d][0]
            assert visual.is_chiral(cells)
            assert ch.private["rotation_deg"] % 360 != 0
            if d == 1:
                assert ch.private["rotation_deg"] % 90 == 0
            answers.add(ch.private["correct_index"])
    assert answers == {0, 1}


def test_odd_one_out_is_clearly_different():
    fam = challenges.get("odd_one_out")
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            assert len(ch.public["options"]) == visual.ODD_LEVELS[d][0]
            assert ch.private["radius_change"] == visual.ODD_LEVELS[d][1]


def test_cyclic_distance():
    assert visual.cyclic_distance([1, 2, 3], [3, 1, 2]) == 0
    assert visual.cyclic_distance([1, 2, 3], [1, 2, 4]) == 1


def test_brief_exposure_no_overlap_and_exposure_scales():
    fam = challenges.get("brief_exposure")
    for seed in SEEDS:
        for d in range(1, 6):
            ch = fam.generate(seed, d)
            k, ms = visual.EXPOSURE_LEVELS[d]
            assert ch.public["exposure_ms"] == ms
            assert 300 <= ms <= 800
            assert ch.delta_resp == pytest.approx(ms / 1000 + 5.0)
            layout = ch.private["layout"]
            assert len(layout) == k
            for i, a in enumerate(layout):
                for b in layout[i + 1:]:
                    assert math.dist((a["cx"], a["cy"]), (b["cx"], b["cy"])) >= a["r"] + b["r"] + 10
            target = ch.public["prompt_params"]["shape"]
            assert ch.private["types"].count(target) == ch.private["count"]


def _lab_session(client):
    r = client.post("/api/session/start", json={"mode": "lab"})
    assert r.status_code == 200
    return r.json()


def test_lab_session_offers_new_families_with_chosen_difficulty(client):
    session = _lab_session(client)
    assert set(NEW) <= set(session["block_order"])
    assert "biometric" not in session["block_order"]
    body = client.post(
        "/api/challenge/issue",
        json={"session_id": session["session_id"], "family": "odd_one_out", "trial_index": 0, "difficulty": 4},
    ).json()
    assert body["difficulty"] == 4
    assert len(body["challenge_data"]["options"]) == visual.ODD_LEVELS[4][0]
    assert "correct_index" not in body["challenge_data"]


def test_difficulty_ignored_outside_lab(client):
    sid = client.post("/api/session/start", json={}).json()["session_id"]
    body = client.post(
        "/api/challenge/issue",
        json={"session_id": sid, "family": "reasoning", "trial_index": 0, "difficulty": 5},
    ).json()
    assert body["difficulty"] == 1


def test_lab_trials_never_exported(client, admin_headers):
    session = _lab_session(client)
    cid = client.post(
        "/api/challenge/issue",
        json={"session_id": session["session_id"], "family": "shape_count", "trial_index": 0},
    ).json()["challenge_id"]
    client.post("/api/challenge/submit", json={"session_id": session["session_id"], "challenge_id": cid,
                                               "response": {"choice": 0}})
    text = client.get("/api/admin/export", headers=admin_headers).text
    assert session["session_id"] not in text
    stats = client.get("/api/admin/stats", headers=admin_headers).json()
    assert stats["trials_submitted"] == 0
