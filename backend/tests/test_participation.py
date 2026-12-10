"""Participation windows (BPC): quota, attempt limit, per-channel identity cap,
per-window status and identity-window metrics for /v1 identities."""

import asyncio
import json
import sqlite3

import pytest

import challenges
import participation
import public_api
import windows
from challenges import storage


@pytest.fixture
def auth(client, admin_headers):
    key = client.post("/api/admin/api-clients", json={"name": "dApp"}, headers=admin_headers).json()
    return {"X-API-Key": key["api_key"], "client_id": key["client_id"]}


@pytest.fixture
def clock(monkeypatch):
    now = [windows.WINDOW_SECONDS * 1000 + 10.0]
    monkeypatch.setattr(public_api.time, "time", lambda: now[0])
    return now


def _issue(client, auth, identity, channel=None, expect=201):
    body = {"identity": identity, "family": "reasoning"}
    if channel:
        body["channel"] = channel
    r = client.post("/v1/challenges", json=body, headers=auth)
    assert r.status_code == expect, r.text
    return r.json()


def _right(db_path, ch):
    conn = sqlite3.connect(db_path)
    family, seed, difficulty, marker = conn.execute(
        "SELECT family, seed, difficulty, marker FROM v1_challenges WHERE tag = ?", (ch["challenge_id"],)
    ).fetchone()
    conn.close()
    return challenges.get(family).reference_answer(storage.rebuild(family, seed, difficulty, json.loads(marker)))


def _answer(client, auth, ch, response):
    return client.post(f"/v1/challenges/{ch['challenge_id']}/answer",
                       json={"response": response, "binding": ch["binding"]}, headers=auth)


def _solve(client, auth, db_path, identity, channel=None):
    ch = _issue(client, auth, identity, channel)
    return _answer(client, auth, ch, _right(db_path, ch)).json()


def _status(client, auth, identity, window=None):
    url = f"/v1/identities/{identity}/status" + (f"?window={window}" if window is not None else "")
    r = client.get(url, headers=auth)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- quota / status

def test_window_endpoint_reports_rules(client, clock, monkeypatch):
    monkeypatch.setenv("HCO_WINDOW_QUOTA", "2")
    monkeypatch.setenv("HCO_CHANNEL_CAP", "4")
    w = client.get("/v1/windows/current").json()
    assert w["window"] == 1000 and w["quota"] == 2 and w["channel_cap"] == 4
    assert w["window_end"] - w["window_start"] == windows.WINDOW_SECONDS
    assert w["seconds_left"] == pytest.approx(windows.WINDOW_SECONDS - 10.0)


def test_identity_becomes_active_after_quota(client, auth, db_path, clock, monkeypatch):
    monkeypatch.setenv("HCO_WINDOW_QUOTA", "2")
    assert _status(client, auth, "alice") == {
        "identity": "alice", "window": 1000, "window_start": 1000 * windows.WINDOW_SECONDS,
        "window_end": 1001 * windows.WINDOW_SECONDS, "quota": 2, "passed": 0, "attempts": 0,
        "remaining_attempts": 10, "active": False,
    }
    first = _solve(client, auth, db_path, "alice")
    assert first["accepted"] and first["window_status"]["active"] is False
    assert client.post("/v1/attestations", json={"identity": "alice"}, headers=auth).status_code == 409
    second = _solve(client, auth, db_path, "alice")
    assert second["window_status"]["active"] is True and second["window_status"]["passed"] == 2
    token = client.post("/v1/attestations", json={"identity": "alice"}, headers=auth).json()
    assert token["claims"]["hco_quota"] == 2 and token["claims"]["hco_passed"] == 2


def test_failed_answers_do_not_count(client, auth, clock):
    ch = _issue(client, auth, "bob")
    _answer(client, auth, ch, {"answer": "-1"})
    s = _status(client, auth, "bob")
    assert s["attempts"] == 1 and s["passed"] == 0 and s["active"] is False


def test_activity_does_not_carry_over_to_the_next_window(client, auth, db_path, clock):
    _solve(client, auth, db_path, "carol")
    assert _status(client, auth, "carol")["active"] is True
    clock[0] += windows.WINDOW_SECONDS
    assert _status(client, auth, "carol")["active"] is False
    assert _status(client, auth, "carol", window=1000)["active"] is True
    assert client.post("/v1/attestations", json={"identity": "carol"}, headers=auth).status_code == 409


def test_attempt_limit_per_window(client, auth, clock, monkeypatch):
    monkeypatch.setenv("HCO_WINDOW_MAX_ATTEMPTS", "3")
    for _ in range(3):
        _issue(client, auth, "dave")
    r = client.post("/v1/challenges", json={"identity": "dave", "family": "reasoning"}, headers=auth)
    assert r.status_code == 409 and "Attempt limit" in r.json()["detail"]
    assert _status(client, auth, "dave")["remaining_attempts"] == 0
    clock[0] += windows.WINDOW_SECONDS
    _issue(client, auth, "dave")  # new window, new budget


# ---------------------------------------------------------------- channel cap

@pytest.mark.parametrize("kind", ["ip", "session", "solver"])
def test_channel_cap_limits_identities_per_channel(client, auth, db_path, clock, monkeypatch, kind):
    monkeypatch.setenv("HCO_CHANNEL_CAP", "2")
    ch = {kind: "shared-value"}
    assert _solve(client, auth, db_path, "id-1", ch)["accepted"] is True
    assert _solve(client, auth, db_path, "id-2", ch)["accepted"] is True
    # A third identity on the same channel: refused when issuing ...
    r = client.post("/v1/challenges", json={"identity": "id-3", "family": "reasoning", "channel": ch}, headers=auth)
    assert r.status_code == 409 and "Channel cap" in r.json()["detail"]
    # ... while identities already credited by the channel can keep going.
    assert _solve(client, auth, db_path, "id-1", ch)["accepted"] is True
    # Another channel value is unaffected.
    assert _solve(client, auth, db_path, "id-3", {kind: "other-value"})["accepted"] is True
    # Next window: the channel's budget is fresh.
    clock[0] += windows.WINDOW_SECONDS
    assert _solve(client, auth, db_path, "id-3", ch)["accepted"] is True


def test_cap_is_enforced_when_crediting(client, auth, db_path, clock, monkeypatch):
    """Challenges issued before the channel filled up are refused at answer time."""
    monkeypatch.setenv("HCO_CHANNEL_CAP", "1")
    ch = {"ip": "203.0.113.7"}
    a = _issue(client, auth, "a", ch)
    b = _issue(client, auth, "b", ch)
    assert _answer(client, auth, a, _right(db_path, a)).json()["accepted"] is True
    body = _answer(client, auth, b, _right(db_path, b)).json()
    assert body["accepted"] is False and body["reason"] == "channel_cap"
    assert body["verdict"]["payload"]["reason"] == "channel_cap" and body["verdict"]["payload"]["correct"] is True
    assert _status(client, auth, "b")["active"] is False


def test_concurrent_credits_respect_the_cap(client, auth, db_path, clock, monkeypatch):
    """Many identities racing on one channel: exactly `cap` are credited."""
    monkeypatch.setenv("HCO_CHANNEL_CAP", "3")
    ch = {"session": "s-1"}
    issued = [_issue(client, auth, f"r{i}", ch) for i in range(8)]
    import httpx
    import main

    async def go():
        transport = httpx.ASGITransport(app=main.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as ac:
            return await asyncio.gather(*(
                ac.post(f"/v1/challenges/{c['challenge_id']}/answer",
                        json={"response": _right(db_path, c), "binding": c["binding"]},
                        headers={"X-API-Key": auth["X-API-Key"]})
                for c in issued))

    results = [r.json() for r in asyncio.run(go())]
    assert sum(r["accepted"] for r in results) == 3
    assert sum(r["reason"] == "channel_cap" for r in results) == 5


def test_channels_are_stored_hashed(client, auth, db_path, clock):
    _solve(client, auth, db_path, "eve", {"ip": "198.51.100.23", "solver": "device-xyz", "session": "sess-9"})
    conn = sqlite3.connect(db_path)
    dump = json.dumps(conn.execute("SELECT * FROM v1_challenges").fetchall()) + json.dumps(
        conn.execute("SELECT * FROM v1_channel_credits").fetchall())
    conn.close()
    for raw in ("198.51.100.23", "device-xyz", "sess-9"):
        assert raw not in dump
    assert participation.channel_hash("ip", "198.51.100.23") in dump


def test_without_channel_no_cap_applies(client, auth, db_path, clock, monkeypatch):
    monkeypatch.setenv("HCO_CHANNEL_CAP", "1")
    assert all(_solve(client, auth, db_path, f"n{i}")["accepted"] for i in range(3))


# ---------------------------------------------------------------- metrics

def test_admin_metrics_identity_windows_held(client, auth, admin_headers, db_path, clock, monkeypatch):
    monkeypatch.setenv("HCO_CHANNEL_CAP", "2")
    ch = {"ip": "192.0.2.1"}
    _solve(client, auth, db_path, "m1", ch)
    _solve(client, auth, db_path, "m2", ch)
    b = _issue(client, auth, "m3")  # no channel
    _answer(client, auth, b, {"answer": "-1"})
    clock[0] += windows.WINDOW_SECONDS
    _solve(client, auth, db_path, "m1", ch)

    assert client.get("/api/admin/participation").status_code == 401
    m = client.get("/api/admin/participation?windows=3", headers=admin_headers).json()
    assert m["current_window"] == 1001 and [w["window"] for w in m["windows"]] == [1001, 1000, 999]
    now, prev, empty = m["windows"]
    assert (prev["active_identities"], prev["identities"], prev["attempts"], prev["passed"]) == (2, 3, 3, 2)
    assert prev["channel_load"]["ip"] == {"channels": 1, "max_identities": 2, "mean_identities": 2.0, "saturated": 1}
    assert now["active_identities"] == 1 and empty["active_identities"] == 0 and empty["attempts"] == 0
    assert m["identity_windows_held"] == 3 and m["mean_active_per_window"] == 1.0
    assert m["config"]["channel_cap"] == 2

    only = client.get(f"/api/admin/participation?windows=3&client_id={auth['client_id']}", headers=admin_headers).json()
    assert only["identity_windows_held"] == 3
    other = client.get("/api/admin/participation?windows=3&client_id=nobody", headers=admin_headers).json()
    assert other["identity_windows_held"] == 0


def test_study_sessions_are_not_capped(client, monkeypatch):
    """The study protocol is unchanged: many sessions from one IP still work."""
    monkeypatch.setenv("HCO_CHANNEL_CAP", "1")
    for _ in range(3):
        s = client.post("/api/session/start", json={}).json()
        r = client.post("/api/challenge/issue",
                        json={"session_id": s["session_id"], "family": s["block_order"][0], "trial_index": 0})
        assert r.status_code == 200
