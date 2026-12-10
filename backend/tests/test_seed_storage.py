"""Seed-only storage: rebuilt challenges are identical to the issued ones."""

import json
import os
import sqlite3
import subprocess
import sys

import pytest

import challenges
from challenges import storage
from tests.conftest import private_challenge

SEED_ONLY_FAMILIES = sorted(set(challenges.for_mode("self_test")) | set(challenges.for_mode("lab")))
SEEDS = [0, 1, 2, 12345, 2**63 + 17, 2**64 - 1]


def _rows(db_path, query, args=()):
    con = sqlite3.connect(db_path)
    try:
        return con.execute(query, args).fetchall()
    finally:
        con.close()


@pytest.mark.parametrize("family", SEED_ONLY_FAMILIES)
def test_rebuild_is_identical_for_every_difficulty(family):
    fam = challenges.get(family)
    for d in range(fam.min_difficulty, fam.max_difficulty + 1):
        for seed in SEEDS:
            original = fam.generate(seed, d).stored
            mark = storage.marker(family, original)
            rebuilt = storage.rebuild(family, str(seed), d, mark)
            assert rebuilt == original
            assert json.dumps(rebuilt, sort_keys=True) == json.dumps(original, sort_keys=True)


FINGERPRINT_SCRIPT = """
import json, sys
sys.path.insert(0, %r)
import challenges
from challenges import storage
out = {}
for name in %r:
    fam = challenges.get(name)
    for d in range(fam.min_difficulty, fam.max_difficulty + 1):
        for seed in %r:
            out[f"{name}/{d}/{seed}"] = storage.fingerprint(fam.generate(seed, d).stored)
print(json.dumps(out))
"""


def test_rebuild_is_identical_across_processes_and_hash_seeds():
    """Generation must not depend on per-process state such as set ordering
    (PYTHONHASHSEED): a server restart between issue and analysis must
    rebuild the same challenge."""
    seeds = SEEDS[:3]
    script = FINGERPRINT_SCRIPT % (os.getcwd(), SEED_ONLY_FAMILIES, seeds)
    results = []
    for hash_seed in ("0", "1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        proc = subprocess.run([sys.executable, "-c", script], env=env, capture_output=True, text=True, check=True)
        results.append(json.loads(proc.stdout))
    here = {f"{n}/{d}/{s}": storage.fingerprint(challenges.get(n).generate(s, d).stored)
            for n in SEED_ONLY_FAMILIES
            for d in range(challenges.get(n).min_difficulty, challenges.get(n).max_difficulty + 1)
            for s in seeds}
    assert results[0] == results[1] == results[2] == here


@pytest.mark.parametrize("mode", ["self_test", "lab"])
def test_api_stores_only_seed_marker_and_rebuilds_issued_challenge(client, db_path, mode):
    s = client.post("/api/session/start", json={"mode": mode}).json()
    family = s["block_order"][0]
    body = client.post("/api/challenge/issue",
                       json={"session_id": s["session_id"], "family": family, "trial_index": 0}).json()
    ((raw, seed, difficulty),) = _rows(db_path, "SELECT challenge_data, seed, difficulty FROM trials WHERE challenge_id=?",
                                       (body["challenge_id"],))
    stored_marker = json.loads(raw)
    assert set(stored_marker) == {"storage", "family_version", "sha256"}
    assert len(raw) < 200  # no images, frames or answers in the row
    assert seed is not None and difficulty == body["difficulty"]

    rebuilt = private_challenge(db_path, body["challenge_id"])
    public = {k: v for k, v in rebuilt.items() if k in body["challenge_data"]}
    assert public == body["challenge_data"]  # exactly what the player was shown
    assert storage.fingerprint(rebuilt) == stored_marker["sha256"]


def test_submit_verifies_against_rebuilt_challenge_and_keeps_answer_trace(client, db_path):
    s = client.post("/api/session/start", json={"mode": "lab"}).json()
    body = client.post("/api/challenge/issue", json={"session_id": s["session_id"], "family": "visual_search",
                                                     "trial_index": 0}).json()
    answer = challenges.get("visual_search").reference_answer(private_challenge(db_path, body["challenge_id"]))
    r = client.post("/api/challenge/submit",
                    json={"session_id": s["session_id"], "challenge_id": body["challenge_id"], "response": answer})
    assert r.json()["correct"] is True
    ((trace,),) = _rows(db_path, "SELECT response_raw FROM trials WHERE challenge_id=?", (body["challenge_id"],))
    assert json.loads(trace) == answer


def test_study_sessions_still_store_full_payload(client, db_path):
    sid = client.post("/api/session/start", json={}).json()["session_id"]
    body = client.post("/api/challenge/issue", json={"session_id": sid, "family": "reasoning", "trial_index": 0}).json()
    ((raw,),) = _rows(db_path, "SELECT challenge_data FROM trials WHERE challenge_id=?", (body["challenge_id"],))
    data = json.loads(raw)
    assert "storage" not in data
    assert data["sequence"] == body["challenge_data"]["sequence"] and "correct_answer" in data


def test_tampered_fingerprint_is_detected(client, db_path):
    s = client.post("/api/session/start", json={"mode": "lab"}).json()
    body = client.post("/api/challenge/issue", json={"session_id": s["session_id"], "family": "stroop",
                                                     "trial_index": 0}).json()
    con = sqlite3.connect(db_path)
    raw = json.loads(con.execute("SELECT challenge_data FROM trials WHERE challenge_id=?",
                                 (body["challenge_id"],)).fetchone()[0])
    raw["sha256"] = "0" * 64
    con.execute("UPDATE trials SET challenge_data=? WHERE challenge_id=?", (json.dumps(raw), body["challenge_id"]))
    con.commit()
    con.close()
    r = client.post("/api/challenge/submit",
                    json={"session_id": s["session_id"], "challenge_id": body["challenge_id"], "response": {"choice": 0}})
    assert r.status_code == 409


def test_generator_version_change_is_detected(monkeypatch):
    fam = challenges.get("odd_one_out")
    stored = fam.generate(9, 3).stored
    mark = storage.marker("odd_one_out", stored)
    monkeypatch.setattr(type(fam), "version", fam.version + 1)
    with pytest.raises(storage.RebuildMismatch, match="version"):
        storage.rebuild("odd_one_out", 9, 3, mark)


def test_changed_generator_output_is_detected():
    stored = challenges.get("shape_count").generate(5, 2).stored
    mark = storage.marker("shape_count", stored)
    with pytest.raises(storage.RebuildMismatch, match="differs"):
        storage.rebuild("shape_count", 6, 2, mark)  # wrong seed stands in for a changed generator


@pytest.mark.parametrize("name", challenges.names())
def test_generated_data_is_json_native(name):
    """Public and stored challenge data must survive a JSON round trip
    unchanged (no tuples, sets or numpy scalars): the API returns JSON and
    the seed-only rebuild is compared with what was shown."""
    family = challenges.get(name)
    for difficulty in range(family.min_difficulty, family.max_difficulty + 1):
        for seed in range(40):
            ch = family.generate(seed, difficulty)
            assert json.loads(json.dumps(ch.public)) == ch.public, (name, difficulty, seed)
            assert json.loads(json.dumps(ch.stored)) == ch.stored, (name, difficulty, seed)
