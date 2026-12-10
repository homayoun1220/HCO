"""Admin authentication, dashboards and CSV export."""

import csv
import io

import pytest

import admin_auth
from tests.conftest import ADMIN_PASSWORD, correct_response, private_challenge
from tests.test_api import _run_full_session, issue, start, submit

PROTECTED = [
    "/api/admin/stats",
    "/api/admin/sessions",
    "/api/admin/export",
    "/api/admin/export?clean=true",
    "/api/admin/analytics",
    "/api/admin/speed-trials",
    "/api/admin/health",
]


def test_admin_not_configured_returns_503(client, monkeypatch):
    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", "")
    monkeypatch.setattr(admin_auth, "ADMIN_TOKEN_SECRET", "")
    assert client.post("/api/admin/login", json={"password": "x"}).status_code == 503
    assert client.get("/api/admin/stats").status_code == 503


def test_login(client, admin_configured):
    assert client.post("/api/admin/login", json={"password": "wrong"}).status_code == 401
    r = client.post("/api/admin/login", json={"password": f"  {ADMIN_PASSWORD} "})
    assert r.status_code == 200
    assert r.json()["token"] == admin_auth.ADMIN_TOKEN_SECRET


def test_token_comes_from_environment(monkeypatch):
    import hashlib
    import importlib

    try:
        monkeypatch.setenv("HCO_ADMIN_PASSWORD", " pw ")
        monkeypatch.delenv("HCO_ADMIN_TOKEN", raising=False)
        importlib.reload(admin_auth)
        assert admin_auth.admin_configured()
        assert admin_auth.verify_password("pw")
        assert admin_auth.issue_token() == hashlib.sha256(b"hco-admin:pw").hexdigest()

        monkeypatch.setenv("HCO_ADMIN_TOKEN", "explicit-token")
        importlib.reload(admin_auth)
        assert admin_auth.issue_token() == "explicit-token"
    finally:
        monkeypatch.undo()
        importlib.reload(admin_auth)


@pytest.mark.parametrize("path", PROTECTED)
def test_protected_endpoints_require_token(client, admin_configured, path):
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("path", PROTECTED)
def test_protected_endpoints_accept_token(client, admin_headers, path):
    assert client.get(path, headers=admin_headers).status_code == 200


def _rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_export_empty_has_header(client, admin_headers):
    r = client.get("/api/admin/export", headers=admin_headers)
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    assert r.text.startswith("id,participant_id,session_id,family,")
    assert _rows(r.text) == []


def test_export_all_vs_clean(client, db_path, admin_headers):
    full = start(client)
    _run_full_session(client, db_path, full["session_id"], full["block_order"])
    client.post("/api/session/complete", json={"session_id": full["session_id"]})

    partial = start(client)["session_id"]  # 1 trial, then completed: not clean
    cid = issue(client, partial, "attention").json()["challenge_id"]
    submit(client, partial, cid, correct_response("attention", private_challenge(db_path, cid)))
    client.post("/api/session/complete", json={"session_id": partial})

    speed = start(client, mode="speed_trial", family="perceptual")["session_id"]
    cid = issue(client, speed, "perceptual").json()["challenge_id"]
    submit(client, speed, cid, correct_response("perceptual", private_challenge(db_path, cid)))

    all_rows = _rows(client.get("/api/admin/export", headers=admin_headers).text)
    clean_rows = _rows(client.get("/api/admin/export?clean=true", headers=admin_headers).text)

    assert len(all_rows) == 22
    assert len(clean_rows) == 20
    assert {r["session_id"] for r in clean_rows} == {full["session_id"]}
    assert {r["mode"] for r in all_rows} == {"standard", "speed_trial"}
    # response_raw is JSON with commas/quotes and must survive CSV quoting
    attention = next(r for r in all_rows if r["session_id"] == partial)
    assert attention["response_raw"].startswith('{"click"')


def test_stats_sessions_analytics(client, db_path, admin_headers):
    full = start(client)
    _run_full_session(client, db_path, full["session_id"], full["block_order"])
    client.post("/api/session/complete", json={"session_id": full["session_id"]})

    stats = client.get("/api/admin/stats", headers=admin_headers).json()
    assert stats["participants_clean"] == 1
    assert stats["trials_submitted"] == 20
    assert stats["overall_pass_rate"] == 1.0

    sessions = client.get("/api/admin/sessions", headers=admin_headers).json()["sessions"]
    assert [s["status"] for s in sessions] == ["clean"]

    analytics = client.get("/api/admin/analytics", headers=admin_headers).json()
    assert analytics["overview"]["participants_clean"] == 1
    assert {f["family"]: f["n"] for f in analytics["families"]} == {
        "perceptual": 5, "reasoning": 5, "attention": 5, "biometric": 5,
    }
