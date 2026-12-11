"""Public self-test mode: separate storage, schedule, time limit, results."""

import json
import random
import sqlite3
import time

import pytest

import db
import main
import selftest
from tests.conftest import private_challenge

CONTROLLED = ["reasoning", "stroop", "odd_one_out", "mental_rotation", "shape_count"]


def _start(client, **extra):
    r = client.post("/api/session/start", json={"mode": "self_test", **extra})
    assert r.status_code == 200
    return r.json()


def _issue(client, sid, schedule, i):
    return client.post("/api/challenge/issue",
                       json={"session_id": sid, "family": schedule[i], "trial_index": i})


def _private(db_path, challenge_id):
    return private_challenge(db_path, challenge_id)


def _play(client, db_path, session, n, right=lambda i: True):
    sid, schedule = session["session_id"], session["block_order"]
    import challenges

    for i in range(n):
        body = _issue(client, sid, schedule, i).json()
        fam = challenges.get(schedule[i])
        private = _private(db_path, body["challenge_id"])
        answer = fam.reference_answer(private) if right(i) else {"choice": -5, "answer": "x", "taps": []}
        client.post("/api/challenge/submit",
                    json={"session_id": sid, "challenge_id": body["challenge_id"], "response": answer})


@pytest.fixture
def fixed_schedule(monkeypatch):
    """A schedule of families answerable instantly (no reaction foreperiod)."""
    monkeypatch.setattr(selftest, "make_schedule", lambda rng, exclude=(): (CONTROLLED * 30)[: selftest.SCHEDULE_LENGTH])


def test_schedule_mixes_families_and_includes_anchor():
    for seed in range(20):
        sched = selftest.make_schedule(random.Random(seed))
        assert len(sched) == selftest.SCHEDULE_LENGTH
        assert len(set(sched)) == selftest.FAMILIES_PER_SESSION
        assert selftest.ANCHOR_FAMILY in sched
        assert all(a != b for a, b in zip(sched, sched[1:]))
        # every block of 5 contains each chosen family once
        assert all(len(set(sched[k:k + 5])) == 5 for k in range(0, 100, 5))


def test_session_is_flagged_public_and_drops_prolific_ids(client, db_path):
    s = _start(client, prolific_pid="SHOULD-NOT-BE-STORED", study_id="X", prolific_session_id="Y")
    assert s["time_limit_s"] == selftest.DURATION_S
    con = sqlite3.connect(db_path)
    row = con.execute("SELECT dataset, prolific_pid, study_id, prolific_session_id, mode FROM sessions WHERE id=?",
                      (s["session_id"],)).fetchone()
    con.close()
    assert row == ("public", "", "", "", "self_test")


def test_selftest_never_in_study_exports_or_stats(client, db_path, admin_headers, fixed_schedule):
    s = _start(client)
    _play(client, db_path, s, 3)
    client.post("/api/session/complete", json={"session_id": s["session_id"]})
    assert s["session_id"] not in client.get("/api/admin/export", headers=admin_headers).text
    assert s["session_id"] not in client.get("/api/admin/export?clean_only=true", headers=admin_headers).text
    stats = client.get("/api/admin/stats", headers=admin_headers).json()
    assert stats["trials_submitted"] == 0
    sessions = client.get("/api/admin/sessions", headers=admin_headers).json()
    assert all(x["session_id"] != s["session_id"] for x in sessions.get("sessions", sessions))


def test_no_completion_code_for_public_sessions(client):
    s = _start(client)
    body = client.post("/api/session/complete", json={"session_id": s["session_id"]}).json()
    assert "completion_code" not in body
    study = client.post("/api/session/start", json={"prolific_pid": "P1", "study_id": "S1"}).json()
    assert "completion_code" in client.post("/api/session/complete", json={"session_id": study["session_id"]}).json()


def test_schedule_is_enforced(client):
    s = _start(client)
    sid, sched = s["session_id"], s["block_order"]
    wrong = next(f for f in sched if f != sched[0])
    r = client.post("/api/challenge/issue", json={"session_id": sid, "family": wrong, "trial_index": 0})
    assert r.status_code == 409
    assert _issue(client, sid, sched, 1).status_code == 409  # skipping ahead
    first = _issue(client, sid, sched, 0)
    assert first.status_code == 200
    again = _issue(client, sid, sched, 0)  # asking again: same challenge, no re-roll
    assert again.status_code == 200 and again.json()["reissued"] is True
    assert again.json()["challenge_id"] == first.json()["challenge_id"]
    assert again.json()["challenge_data"] == first.json()["challenge_data"]
    cid = first.json()["challenge_id"]
    client.post("/api/challenge/submit", json={"session_id": sid, "challenge_id": cid, "response": {}})
    assert _issue(client, sid, sched, 0).status_code == 409  # answered: no second issue


def test_no_new_trials_after_time_limit(client, monkeypatch):
    s = _start(client)
    later = time.time() + selftest.DURATION_S + selftest.GRACE_S + 1
    monkeypatch.setattr(main.time, "time", lambda: later)
    r = _issue(client, s["session_id"], s["block_order"], 0)
    assert r.status_code == 409 and r.json()["detail"] == "Time is up"


def test_results(client, db_path, fixed_schedule):
    s = _start(client)
    _play(client, db_path, s, 10, right=lambda i: i != 1)  # trial 1 (stroop) wrong
    assert client.get(f"/api/selftest/results/{s['session_id']}").status_code == 409  # still running
    client.post("/api/session/complete", json={"session_id": s["session_id"]})
    res = client.get(f"/api/selftest/results/{s['session_id']}").json()
    fams = {f["family"]: f for f in res["families"]}
    assert list(fams) == CONTROLLED
    assert fams["stroop"]["trials"] == 2 and fams["stroop"]["passed"] == 1 and fams["stroop"]["accuracy"] == 0.5
    assert fams["reasoning"]["accuracy"] == 1.0 and fams["reasoning"]["tau_h"] >= 1
    assert res["overall"]["trials"] == 10 and res["overall"]["passed"] == 9
    assert res["overall"]["score"] >= 9
    assert res["overall"]["percentile"] is None  # no peers yet
    # reasoning has the published solver baseline (strongest tau_h 11)
    assert fams["reasoning"]["ai"]["source"] == "solver_benchmark"
    assert fams["reasoning"]["ai"]["tau_h"] == 11
    assert fams["stroop"]["ai"] is None and fams["stroop"]["human_ahead"] is None
    text = json.dumps(res)
    assert "participant" not in text and "prolific" not in text


def test_results_only_for_public_sessions(client):
    study = client.post("/api/session/start", json={}).json()
    assert client.get(f"/api/selftest/results/{study['session_id']}").status_code == 404
    assert client.get("/api/selftest/results/nope").status_code == 404


def test_percentile_ignores_implausible_peers(client, db_path, fixed_schedule, monkeypatch):
    monkeypatch.setattr(selftest, "MIN_PEERS", 2)
    peers = []
    for _ in range(3):
        s = _start(client)
        _play(client, db_path, s, 3)
        client.post("/api/session/complete", json={"session_id": s["session_id"]})
        peers.append(s["session_id"])
    con = sqlite3.connect(db_path)
    con.execute("UPDATE trials SET latency = 1.0 WHERE session_id IN (?, ?)", peers[:2])
    con.commit()
    con.close()
    # the third peer answered in microseconds (scripted) and is screened out
    me = peers[0]
    res = client.get(f"/api/selftest/results/{me}").json()
    assert res["overall"]["peers"] == 1  # peers[1] only; peers[2] screened out, me excluded


def test_percentile():
    assert selftest.percentile(5, [1] * 5) is None
    others = list(range(20))
    assert selftest.percentile(10, others) == pytest.approx(52.5)
    assert selftest.percentile(100, others) == 100.0
    assert selftest.percentile(-1, others) == 0.0


def test_summarize_tau_h():
    trials = [
        {"family": "stroop", "latency": 1.0, "passed": True, "delta_resp": 3.0, "difficulty": 2},
        {"family": "stroop", "latency": 2.0, "passed": True, "delta_resp": 3.0, "difficulty": 1},
        {"family": "stroop", "latency": 9.0, "passed": False, "delta_resp": 3.0, "difficulty": 3},
    ]
    s = selftest.summarize(trials, ["stroop", "mot"])
    stroop, mot = s["families"]
    assert stroop["tau_h"] == 2 and stroop["accuracy"] == pytest.approx(0.667, abs=1e-3)
    assert stroop["max_difficulty"] == 2
    assert mot["trials"] == 0 and mot["tau_h"] is None
    assert s["overall"]["score"] == 3 and s["overall"]["tau_h"] == 2


def test_ai_baseline_reads_live_benchmark_rows_and_ignores_dry_runs(tmp_path, monkeypatch):
    path = tmp_path / "ai_benchmark_results_x.csv"
    cols = "run_id,timestamp,provider,model,family,difficulty,seed,correct,passed,latency_s,delta_resp,dry_run,error"
    rows = [
        "r,t,openai,m1,stroop,1,1,1,1,1.5,3.5,0,",
        "r,t,openai,m1,stroop,1,2,0,0,1.0,3.5,0,",
        "r,t,oracle,oracle,mot,1,1,1,1,0.01,13.6,1,",
    ]
    path.write_text(cols + "\n" + "\n".join(rows) + "\n")
    monkeypatch.setattr(selftest, "AI_RESULTS_GLOB", str(tmp_path / "ai_benchmark_results*.csv"))
    ai = selftest.ai_baseline()
    assert ai["stroop"] == {"model": "m1", "accuracy": 0.5, "mean_pass_latency": 1.5, "tau_h": 2,
                            "source": "ai_benchmark"}
    assert "mot" not in ai
    assert "reasoning" in ai


def test_migration_flags_existing_sessions(tmp_path, monkeypatch):
    import asyncio

    path = str(tmp_path / "old.db")
    con = sqlite3.connect(path)
    con.executescript(db.SCHEMA)  # base schema: no dataset column yet
    con.execute("ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'standard'")
    for sid, mode in (("a", "standard"), ("b", "speed_trial"), ("c", "lab")):
        con.execute("INSERT INTO sessions (id, participant_id, block_order, started_at, mode) VALUES (?,?,?,?,?)",
                    (sid, "p", "[]", "2026-01-01T00:00:00+00:00", mode))
    con.commit()
    con.close()
    monkeypatch.setattr(db, "DB_PATH", path)
    asyncio.run(db.init_db())
    con = sqlite3.connect(path)
    rows = dict(con.execute("SELECT id, dataset FROM sessions").fetchall())
    con.close()
    assert rows == {"a": "study", "b": "study", "c": "lab"}
