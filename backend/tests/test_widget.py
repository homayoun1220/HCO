"""Embed widget backend (/v1/widget): public site keys, origin allow-list,
end-user IP and widget session as participation channels, attestation."""

import json
import sqlite3

import pytest

import api_keys
import challenges
import crypto
from challenges import storage

ORIGIN = "https://shop.example"
SESSION = "widget-session-0001"


@pytest.fixture
def proxied(db_path):
    """A client whose requests arrive from the local reverse proxy, so
    X-Real-IP is trusted as the end user's IP."""
    import main
    from tests.conftest import BindingClient
    with BindingClient(main.app, client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def site(client, admin_headers):
    r = client.post("/api/admin/api-clients", json={"name": "Shop", "allowed_origins": [ORIGIN + "/"]},
                    headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()


def _issue(client, site, identity="0xabc", origin=ORIGIN, session=SESSION, headers=None, **extra):
    return client.post("/v1/widget/challenges", json={
        "site_key": site["site_key"], "origin": origin, "identity": identity, "session": session, **extra,
    }, headers=headers or {})


def _right(db_path, ch):
    conn = sqlite3.connect(db_path)
    family, seed, difficulty, marker = conn.execute(
        "SELECT family, seed, difficulty, marker FROM v1_challenges WHERE tag = ?", (ch["challenge_id"],)).fetchone()
    conn.close()
    return challenges.get(family).reference_answer(storage.rebuild(family, seed, difficulty, json.loads(marker)))


def _answer(client, site, ch, response, origin=ORIGIN, headers=None):
    return client.post(f"/v1/widget/challenges/{ch['challenge_id']}/answer", json={
        "site_key": site["site_key"], "origin": origin, "response": response, "binding": ch["binding"],
    }, headers=headers or {})


def test_site_key_is_public_and_origins_normalized(site, client, admin_headers):
    assert api_keys.SITE_KEY_RE.match(site["site_key"])
    assert site["allowed_origins"] == [ORIGIN]
    listed = client.get("/api/admin/api-clients", headers=admin_headers).json()["clients"][0]
    assert listed["site_key"] == site["site_key"] and listed["allowed_origins"] == [ORIGIN]
    # The site key is not an API key.
    assert client.get("/v1/families", headers={"X-API-Key": site["site_key"]}).status_code == 401


@pytest.mark.parametrize("origin,expected", [
    ("https://Shop.Example", "https://shop.example"),
    ("https://shop.example:443/", "https://shop.example"),
    ("http://localhost:9000", "http://localhost:9000"),
    ("http://localhost:80", "http://localhost"),
])
def test_normalize_origin(origin, expected):
    assert api_keys.normalize_origin(origin) == expected


@pytest.mark.parametrize("origin", ["javascript:alert(1)", "https://shop.example/path", "shop.example",
                                    "https://user:pw@shop.example", "https://shop.example?x=1"])
def test_bad_origins_are_refused(client, admin_headers, origin):
    r = client.post("/api/admin/api-clients", json={"name": "x", "allowed_origins": [origin]}, headers=admin_headers)
    assert r.status_code == 422


def test_config_checks_site_and_origin(client, site):
    ok = client.get("/v1/widget/config", params={"site_key": site["site_key"], "origin": ORIGIN})
    assert ok.status_code == 200 and ok.json()["site"] == "Shop" and ok.json()["families"]
    assert "biometric" not in ok.json()["families"]
    assert client.get("/v1/widget/config", params={"site_key": site["site_key"], "origin": "https://evil.example"}).status_code == 403
    assert client.get("/v1/widget/config", params={"site_key": "site_" + "0" * 24, "origin": ORIGIN}).status_code == 401


def test_origin_allow_list_is_enforced(client, site, admin_headers):
    assert _issue(client, site, origin="https://evil.example").status_code == 403
    r = client.put(f"/api/admin/api-clients/{site['client_id']}/origins",
                   json={"allowed_origins": ["https://evil.example"]}, headers=admin_headers)
    assert r.status_code == 200
    assert _issue(client, site, origin="https://evil.example").status_code == 201
    assert _issue(client, site).status_code == 403


def test_revoked_client_disables_widget(client, site, admin_headers):
    client.post(f"/api/admin/api-clients/{site['client_id']}/revoke", headers=admin_headers)
    assert _issue(client, site).status_code == 401


def test_full_flow_returns_attestation(client, site, db_path):
    r = _issue(client, site)
    assert r.status_code == 201
    ch = r.json()
    assert ch["interaction"] == challenges.get(ch["family"]).interaction
    assert ch["family"] in client.get("/v1/widget/config", params={"site_key": site["site_key"], "origin": ORIGIN}).json()["families"]
    body = _answer(client, site, ch, _right(db_path, ch)).json()
    assert body["accepted"] is True and body["window_status"]["active"] is True
    token = body["attestation"]["token"]
    claims = crypto.verify_jwt(token)
    assert claims["sub"] == "0xabc" and claims["aud"] == site["client_id"]
    v = client.post("/v1/attestations/verify", json={"token": token, "audience": site["client_id"]}).json()
    assert v["valid"] is True
    # The answer response carries no verdict internals beyond what the widget needs.
    assert set(body) == {"accepted", "reason", "window_status", "attestation"}


def test_wrong_answer_gives_no_attestation(client, site):
    ch = _issue(client, site, family="reasoning").json()
    body = _answer(client, site, ch, {"answer": "-1"}).json()
    assert body["accepted"] is False and "attestation" not in body


def test_answer_needs_allowed_origin_too(client, site, db_path):
    ch = _issue(client, site).json()
    assert _answer(client, site, ch, _right(db_path, ch), origin="https://evil.example").status_code == 403


def test_spoofed_ip_header_from_untrusted_peer_is_ignored(client, site, db_path, monkeypatch):
    """A direct client cannot dodge the IP cap by inventing X-Real-IP."""
    monkeypatch.setenv("HCO_CHANNEL_CAP", "1")
    a = _issue(client, site, identity="0xa", session="session-a0000000", headers={"X-Real-IP": "192.0.2.1"}).json()
    assert _answer(client, site, a, _right(db_path, a)).json()["accepted"]
    r = _issue(client, site, identity="0xb", session="session-b0000000", headers={"X-Real-IP": "192.0.2.2"})
    assert r.status_code == 409 and "ip" in r.json()["detail"]


def test_end_user_ip_is_a_channel(proxied, site, db_path, monkeypatch):
    """Behind the proxy, X-Real-IP is the end user's IP: one IP activates at
    most HCO_CHANNEL_CAP identities per window, whatever sessions it uses."""
    monkeypatch.setenv("HCO_CHANNEL_CAP", "2")
    ip = {"X-Real-IP": "203.0.113.50"}
    for i in range(2):
        ch = _issue(proxied, site, identity=f"0x{i}", session=f"session-{i:08d}", headers=ip).json()
        assert _answer(proxied, site, ch, _right(db_path, ch), headers=ip).json()["accepted"] is True
    r = _issue(proxied, site, identity="0x9", session="session-99999999", headers=ip)
    assert r.status_code == 409 and "ip" in r.json()["detail"]
    other = {"X-Real-IP": "203.0.113.51"}
    assert _issue(proxied, site, identity="0x9", session="session-99999999", headers=other).status_code == 201


def test_widget_session_is_a_channel(proxied, site, db_path, monkeypatch):
    monkeypatch.setenv("HCO_CHANNEL_CAP", "1")
    a = _issue(proxied, site, identity="0xa", headers={"X-Real-IP": "198.51.100.1"}).json()
    assert _answer(proxied, site, a, _right(db_path, a), headers={"X-Real-IP": "198.51.100.1"}).json()["accepted"]
    r = _issue(proxied, site, identity="0xb", headers={"X-Real-IP": "198.51.100.2"})
    assert r.status_code == 409 and "session" in r.json()["detail"]


def test_widget_family_restriction(client, site, monkeypatch):
    monkeypatch.setenv("HCO_WIDGET_FAMILIES", "reasoning")
    assert _issue(client, site).json()["family"] == "reasoning"
    assert _issue(client, site, identity="0xd", family="odd_one_out").status_code == 422


def test_widget_rate_limit(client, site, monkeypatch):
    from ratelimit import Rule, limiter
    monkeypatch.setitem(limiter.rules, "widget_ip", Rule(2, 60))
    params = {"site_key": site["site_key"], "origin": ORIGIN}
    assert client.get("/v1/widget/config", params=params).status_code == 200
    assert client.get("/v1/widget/config", params=params).status_code == 200
    r = client.get("/v1/widget/config", params=params)
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_public_reads_are_cors_open_but_keyed_endpoints_are_not(client, site):
    h = {"Origin": "https://anywhere.example"}
    assert client.get("/v1/keys", headers=h).headers.get("access-control-allow-origin") == "*"
    r = client.get("/v1/widget/config", params={"site_key": site["site_key"], "origin": ORIGIN}, headers=h)
    assert r.headers.get("access-control-allow-origin") is None


def test_nginx_frames_only_the_embed_page():
    from pathlib import Path
    conf = (Path(__file__).resolve().parents[2] / "frontend" / "nginx.conf").read_text()
    embed = conf[conf.index("location = /embed"):]
    embed = embed[:embed.index("}")]
    assert "frame-ancestors" not in embed and "X-Frame-Options" not in embed
    for loc in ("location = /index.html", "location / {"):
        block = conf[conf.index(loc):]
        block = block[:block.index("}")]
        assert "frame-ancestors 'none'" in block and 'X-Frame-Options "DENY"' in block
