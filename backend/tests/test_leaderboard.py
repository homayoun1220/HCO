"""Nicknames, daily leaderboard and the admin human-vs-AI gap."""

import json
import sqlite3

import pytest

import leaderboard
import selftest

CONTROLLED = ["reasoning", "stroop", "odd_one_out", "mental_rotation", "shape_count"]


@pytest.fixture(autouse=True)
def fixed_schedule(monkeypatch):
    monkeypatch.setattr(selftest, "make_schedule", lambda rng: (CONTROLLED * 30)[: selftest.SCHEDULE_LENGTH])
    # Test clients answer in microseconds; the plausibility screen has its own tests below.
    monkeypatch.setattr(selftest, "MIN_HUMAN_LATENCY_S", 0.0)


def _play(client, db_path, n_right, n_total=5, complete=True):
    import challenges

    s = client.post("/api/session/start", json={"mode": "self_test"}).json()
    sid = s["session_id"]
    for i in range(n_total):
        fam = s["block_order"][i]
        body = client.post("/api/challenge/issue", json={"session_id": sid, "family": fam, "trial_index": i}).json()
        con = sqlite3.connect(db_path)
        stored = json.loads(con.execute("SELECT challenge_data FROM trials WHERE challenge_id=?",
                                        (body["challenge_id"],)).fetchone()[0])
        con.close()
        answer = challenges.get(fam).reference_answer(stored) if i < n_right else {"choice": -1, "answer": "x"}
        client.post("/api/challenge/submit", json={"session_id": sid, "challenge_id": body["challenge_id"],
                                                   "response": answer})
    if complete:
        client.post("/api/session/complete", json={"session_id": sid})
    return sid


@pytest.mark.parametrize("raw,expected", [
    ("  Ada  ", "Ada"), ("neo_42", "neo_42"), ("Zoë K.", "Zoë K."), ("a   b", "a b"), ("ｗｉｄｅ", "wide"),
])
def test_valid_nicknames(raw, expected):
    assert leaderboard.clean_nickname(raw) == expected


@pytest.mark.parametrize("raw", [
    "x", "a" * 21, "<script>", "me@mail.com", "www.spam", "visit http", "spam.com", "admin", "AI", 42, None, "-lead",
])
def test_invalid_nicknames(raw):
    with pytest.raises(leaderboard.NicknameError):
        leaderboard.clean_nickname(raw)


def test_blocklist_from_env(monkeypatch):
    monkeypatch.setenv("HCO_NICKNAME_BLOCKLIST", "badword, other")
    with pytest.raises(leaderboard.NicknameError):
        leaderboard.clean_nickname("xBadWordx")
    assert leaderboard.clean_nickname("fine") == "fine"


def test_nickname_only_after_completion_and_only_public(client, db_path):
    sid = _play(client, db_path, 5, complete=False)
    r = client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Ada"})
    assert r.status_code == 409
    study = client.post("/api/session/start", json={}).json()["session_id"]
    assert client.post("/api/selftest/nickname", json={"session_id": study, "nickname": "Ada"}).status_code == 404
    client.post("/api/session/complete", json={"session_id": sid})
    assert client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "me@x.com"}).status_code == 400
    assert client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": " Ada "}).json() == {
        "nickname": "Ada"}
    assert client.get(f"/api/selftest/results/{sid}").json()["nickname"] == "Ada"


def test_leaderboard_ranks_best_session_per_nickname(client, db_path):
    a1 = _play(client, db_path, 2)
    a2 = _play(client, db_path, 5)
    b = _play(client, db_path, 3)
    anon = _play(client, db_path, 5)  # no nickname: never listed
    for sid, nick in ((a1, "Ada"), (a2, "ada"), (b, "Bob")):
        client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": nick})
    body = client.get("/api/leaderboard").json()
    entries = body["entries"]
    assert [e["nickname"] for e in entries] == ["ada", "Bob"]  # Ada's better run counts once
    assert [e["rank"] for e in entries] == [1, 2]
    assert entries[0]["score"] == 5 and entries[1]["score"] == 3
    text = json.dumps(body)
    for sid in (a1, a2, b, anon):
        assert sid not in text  # no session ids in public output
    # opting out removes the entry
    client.post("/api/selftest/nickname", json={"session_id": b, "nickname": None})
    assert [e["nickname"] for e in client.get("/api/leaderboard").json()["entries"]] == ["ada"]


def test_leaderboard_day_filter(client, db_path):
    sid = _play(client, db_path, 1)
    client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Ada"})
    assert client.get("/api/leaderboard?day=2001-01-01").json()["entries"] == []
    assert client.get("/api/leaderboard?day=yesterday").status_code == 400


def test_nickname_not_in_study_export(client, db_path, admin_headers):
    sid = _play(client, db_path, 1)
    client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Ada"})
    assert "Ada" not in client.get("/api/admin/export", headers=admin_headers).text


def test_admin_moderation(client, db_path, admin_headers):
    sid = _play(client, db_path, 1)
    client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Ada"})
    assert client.get("/api/admin/leaderboard").status_code in (401, 403)
    mod = client.get("/api/admin/leaderboard", headers=admin_headers).json()
    assert mod["sessions"] == [{"session_id": sid, "nickname": "Ada"}]
    assert client.delete(f"/api/admin/nickname/{sid}", headers=admin_headers).json() == {"removed": True}
    assert client.get("/api/leaderboard").json()["entries"] == []


def test_human_ai_gap(client, db_path, admin_headers):
    _play(client, db_path, 5)
    _play(client, db_path, 4)
    assert client.get("/api/admin/human-ai-gap").status_code in (401, 403)
    fams = {f["family"]: f for f in client.get("/api/admin/human-ai-gap", headers=admin_headers).json()["families"]}
    r = fams["reasoning"]
    assert r["sessions"] == 2 and r["trials"] == 2 and r["accuracy"] == 1.0
    assert r["ai"]["tau_h"] == 11 and r["gap"] == r["human_tau_h_median"] - 11
    assert fams["shape_count"]["accuracy"] == 0.5 and fams["shape_count"]["ai"] is None
    assert fams["shape_count"]["gap"] is None
    assert set(r["by_difficulty"]) == {"1"}
    assert "perceptual" not in fams  # v1 study family, not part of the self-test


def _slow_down(db_path, sid, latency):
    con = sqlite3.connect(db_path)
    con.execute("UPDATE trials SET latency = ? WHERE session_id = ?", (latency, sid))
    con.commit()
    con.close()


def test_plausibility_unit(monkeypatch):
    monkeypatch.setattr(selftest, "MIN_HUMAN_LATENCY_S", 0.25)
    t = lambda lat, ok=True: {"latency": lat, "passed": ok}  # noqa: E731
    assert selftest.is_plausible([])
    assert selftest.is_plausible([t(0.9)] * 9 + [t(0.1)])  # 10% fast: fine
    assert not selftest.is_plausible([t(0.9)] * 3 + [t(0.1)] * 2)
    assert selftest.is_plausible([t(0.9)] + [t(0.05, ok=False)] * 5)  # fast failures do not count


def test_scripted_sessions_are_kept_out_of_rankings(client, db_path, admin_headers, monkeypatch):
    human = _play(client, db_path, 3)
    bot = _play(client, db_path, 5)
    _slow_down(db_path, human, 1.2)
    _slow_down(db_path, bot, 0.02)
    for sid, nick in ((human, "Ada"), (bot, "Speedy")):
        client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": nick})
    monkeypatch.setattr(selftest, "MIN_HUMAN_LATENCY_S", 0.25)
    assert [e["nickname"] for e in client.get("/api/leaderboard").json()["entries"]] == ["Ada"]
    gap = client.get("/api/admin/human-ai-gap", headers=admin_headers).json()
    assert gap["excluded_sessions"] == 1
    assert {f["family"]: f for f in gap["families"]}["reasoning"]["sessions"] == 1
    assert client.get(f"/api/selftest/results/{bot}").json()["plausible"] is False
    assert client.get(f"/api/selftest/results/{human}").json()["plausible"] is True


def test_gap_math():
    trials = [
        {"session_id": "a", "family": "f", "latency": 1.0, "passed": True, "delta_resp": 4.0, "difficulty": 1},
        {"session_id": "b", "family": "f", "latency": 2.0, "passed": True, "delta_resp": 4.0, "difficulty": 2},
        {"session_id": "c", "family": "f", "latency": 4.0, "passed": True, "delta_resp": 4.0, "difficulty": 2},
        {"session_id": "c", "family": "f", "latency": 9.0, "passed": False, "delta_resp": 4.0, "difficulty": 3},
    ]
    (g,) = leaderboard.human_ai_gap(trials, {"f": {"tau_h": 1, "model": "m", "accuracy": 1}})
    assert g["human_tau_h_median"] == 2 and g["gap"] == 1 and g["ratio"] == 2.0
    assert g["by_difficulty"]["3"] == {"trials": 1, "accuracy": 0.0, "mean_pass_latency": None}
