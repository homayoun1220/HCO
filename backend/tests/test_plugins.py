"""Plugin interface: every registered family is reproducible, keeps its answer
key private and accepts its own reference answer; seeds are identity-bound."""

import json
import sqlite3

import pytest

import challenges
import crypto
from challenges.base import Challenge, ChallengeFamily

FAMILIES = challenges.names()


def test_legacy_families_registered():
    assert {"perceptual", "reasoning", "attention", "biometric"} <= set(FAMILIES)
    assert challenges.for_mode("standard") == ["attention", "biometric", "perceptual", "reasoning"]
    assert challenges.for_mode("speed_trial") == ["perceptual", "reasoning"]


@pytest.mark.parametrize("name", FAMILIES)
def test_metadata(name):
    meta = challenges.get(name).metadata()
    assert meta["name"] == name
    assert meta["min_difficulty"] <= meta["default_difficulty"] <= meta["max_difficulty"]
    assert meta["deadlines"] and all(d > 0 for d in meta["deadlines"])
    json.dumps(meta)


@pytest.mark.parametrize("name", FAMILIES)
def test_generation_is_deterministic(name):
    fam = challenges.get(name)
    for difficulty in range(fam.min_difficulty, fam.max_difficulty + 1):
        a = fam.generate(12345, difficulty)
        b = fam.generate(12345, difficulty)
        assert isinstance(a, Challenge)
        assert a.stored == b.stored
        assert a.difficulty == difficulty
        assert a.public["family"] == name
        # a family may set a per-challenge deadline (reaction), never above its cap
        assert a.public["delta_resp"] == a.delta_resp <= fam.delta_resp(difficulty)


@pytest.mark.parametrize("name", FAMILIES)
def test_different_seeds_differ(name):
    fam = challenges.get(name)
    payloads = {json.dumps(fam.generate(seed).public, sort_keys=True) for seed in range(12)}
    assert len(payloads) > 1


@pytest.mark.parametrize("name", FAMILIES)
def test_private_key_not_public_and_reference_answer_verifies(name):
    fam = challenges.get(name)
    for seed in range(25):
        for difficulty in range(fam.min_difficulty, fam.max_difficulty + 1):
            ch = fam.generate(seed, difficulty)
            json.dumps(ch.public)
            assert not set(ch.private) & set(ch.public), set(ch.private) & set(ch.public)
            assert fam.verify(ch.stored, fam.reference_answer(ch.stored), latency=fam.reference_latency(ch.stored))


@pytest.mark.parametrize("name", FAMILIES)
def test_difficulty_is_clamped(name):
    fam = challenges.get(name)
    assert fam.generate(1, -5).difficulty == fam.min_difficulty
    assert fam.generate(1, 99).difficulty == fam.max_difficulty


def test_base_class_requires_build():
    class Broken(ChallengeFamily):
        name = "broken"

    with pytest.raises(NotImplementedError):
        Broken().generate(1)


def test_seed_is_identity_window_and_index_bound():
    base = crypto.derive_seed("alice", "w1", 0, "nonce")
    assert base == crypto.derive_seed("alice", "w1", 0, "nonce")
    others = {
        crypto.derive_seed("bob", "w1", 0, "nonce"),
        crypto.derive_seed("alice", "w2", 0, "nonce"),
        crypto.derive_seed("alice", "w1", 1, "nonce"),
        crypto.derive_seed("alice", "w1", 0, "other-nonce"),
    }
    assert base not in others and len(others) == 4
    tag = crypto.compute_binding_tag("alice", "w1", 0, "nonce")
    assert crypto.seed_from_binding_tag(tag) == base
    assert 0 <= base < 2**64


def test_api_challenge_is_reproducible_from_stored_values(client, db_path):
    session = client.post("/api/session/start", json={}).json()
    for family in session["block_order"]:
        body = client.post(
            "/api/challenge/issue",
            json={"session_id": session["session_id"], "family": family, "trial_index": 3},
        ).json()
        assert body["difficulty"] == challenges.get(family).default_difficulty

        conn = sqlite3.connect(db_path)
        row = conn.execute(
            "SELECT t.challenge_data, t.seed, t.difficulty, t.nonce, t.participant_id, t.trial_index"
            " FROM trials t WHERE challenge_id = ?",
            (body["challenge_id"],),
        ).fetchone()
        conn.close()
        stored, seed, difficulty, nonce, participant, index = row
        window = f"{session['session_id']}:{family}:{index}"
        assert int(seed) == crypto.derive_seed(participant, window, index, nonce)
        regenerated = challenges.get(family).generate(int(seed), difficulty)
        assert regenerated.stored == json.loads(stored)
        assert regenerated.public == body["challenge_data"]


def test_issue_rejects_family_outside_session(client):
    sid = client.post("/api/session/start", json={"mode": "speed_trial", "family": "reasoning"}).json()[
        "session_id"
    ]
    r = client.post("/api/challenge/issue", json={"session_id": sid, "family": "attention", "trial_index": 0})
    assert r.status_code == 400


def test_families_endpoint(client):
    data = client.get("/api/families").json()["families"]
    assert [f["name"] for f in data] == FAMILIES
