"""Rate limiting of public endpoints, per IP and per session."""

import pytest
from fastapi.testclient import TestClient

import main
import ratelimit
from ratelimit import RateLimiter, Rule, limiter
from tests.conftest import ADMIN_PASSWORD, correct_response, private_challenge


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Req:
    """Minimal stand-in for a Starlette request."""

    def __init__(self, peer, headers=None):
        self.client = type("C", (), {"host": peer})()
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}


@pytest.fixture
def tight(monkeypatch):
    """Small limits for the API tests."""
    def set_rule(name, count, seconds=60):
        monkeypatch.setitem(limiter.rules, name, Rule(count, seconds))
    return set_rule


def _client_from(ip):
    return TestClient(main.app, client=(ip, 50000))


# -- token bucket -------------------------------------------------------------

def test_bucket_allows_burst_then_blocks_and_refills():
    clock = FakeClock()
    rl = RateLimiter({"r": Rule(3, 60)}, enabled=True, clock=clock)
    assert [rl.hit("r", "k") for _ in range(3)] == [None, None, None]
    wait = rl.hit("r", "k")
    assert wait == pytest.approx(20.0)  # one token per 20 s
    assert rl.hit("r", "other") is None  # keys are independent
    clock.now += 20
    assert rl.hit("r", "k") is None
    assert rl.hit("r", "k") is not None


def test_blocked_requests_do_not_extend_the_wait():
    clock = FakeClock()
    rl = RateLimiter({"r": Rule(1, 10)}, enabled=True, clock=clock)
    rl.hit("r", "k")
    for _ in range(50):
        rl.hit("r", "k")
    clock.now += 10
    assert rl.hit("r", "k") is None


def test_disabled_and_env_overrides(monkeypatch):
    monkeypatch.setenv("HCO_RATE_LIMIT_ENABLED", "0")
    rl = RateLimiter({"r": Rule(1, 60)})
    assert all(rl.hit("r", "k") is None for _ in range(10))
    monkeypatch.setenv("HCO_RATE_LIMIT_ENABLED", "1")
    monkeypatch.setenv("HCO_RATE_LIMIT_R", "5/10")
    assert RateLimiter({"r": Rule(1, 60)}).rules["r"] == Rule(5, 10)
    monkeypatch.setenv("HCO_RATE_LIMIT_R", "0/10")
    with pytest.raises(ValueError):
        RateLimiter({"r": Rule(1, 60)})


def test_prune_keeps_memory_bounded(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(ratelimit, "MAX_KEYS", 100)
    rl = RateLimiter({"r": Rule(5, 1)}, enabled=True, clock=clock)
    for i in range(100):
        rl.hit("r", str(i))
    clock.now += 5
    rl.hit("r", "new")
    assert len(rl._buckets) <= 2


# -- client IP -------------------------------------------------------------------

def test_client_ip_trusts_forwarded_headers_only_from_proxies(monkeypatch):
    rl = RateLimiter(enabled=True)
    assert rl.client_ip(Req("172.18.0.5", {"X-Real-IP": "203.0.113.7"})) == "203.0.113.7"  # nginx container
    assert rl.client_ip(Req("198.51.100.9", {"X-Real-IP": "203.0.113.7"})) == "198.51.100.9"  # spoof attempt
    assert rl.client_ip(Req("127.0.0.1", {"X-Real-IP": "not-an-ip"})) == "127.0.0.1"
    assert rl.client_ip(Req("127.0.0.1")) == "127.0.0.1"
    monkeypatch.setenv("HCO_CLIENT_IP_HEADER", "x-forwarded-for")
    rl = RateLimiter(enabled=True)
    # rightmost entry is the one the trusted proxy appended; the rest is client-controlled
    assert rl.client_ip(Req("10.0.0.2", {"X-Forwarded-For": "1.2.3.4, 203.0.113.7"})) == "203.0.113.7"
    monkeypatch.setenv("HCO_TRUSTED_PROXIES", "10.9.0.0/16")
    assert RateLimiter(enabled=True).client_ip(Req("10.0.0.2", {"X-Forwarded-For": "203.0.113.7"})) == "10.0.0.2"


# -- API ------------------------------------------------------------------------

def test_session_start_limited_per_ip(db_path, tight):
    tight("session_start_ip", 3, 600)
    with _client_from("127.0.0.1") as c:
        hdr_a = {"X-Real-IP": "203.0.113.1"}
        codes = [c.post("/api/session/start", json={"mode": "self_test"}, headers=hdr_a).status_code
                 for _ in range(4)]
        assert codes == [200, 200, 200, 429]
        r = c.post("/api/session/start", json={"mode": "self_test"}, headers=hdr_a)
        assert int(r.headers["Retry-After"]) >= 1 and r.json()["detail"].startswith("Too many")
        # another client behind the same proxy is unaffected
        assert c.post("/api/session/start", json={"mode": "self_test"},
                      headers={"X-Real-IP": "203.0.113.2"}).status_code == 200


def test_challenge_requests_limited_per_session(client, tight):
    tight("challenge_session", 2)
    a = client.post("/api/session/start", json={"mode": "lab"}).json()["session_id"]
    b = client.post("/api/session/start", json={"mode": "lab"}).json()["session_id"]

    def issue(sid, i):
        return client.post("/api/challenge/issue", json={"session_id": sid, "family": "stroop", "trial_index": i})

    assert [issue(a, i).status_code for i in range(3)] == [200, 200, 429]
    assert issue(b, 0).status_code == 200  # other session has its own budget


def test_challenge_requests_limited_per_ip_across_sessions(db_path, tight):
    tight("challenge_ip", 3)
    with _client_from("198.51.100.20") as c:
        sids = [c.post("/api/session/start", json={"mode": "lab"}).json()["session_id"] for _ in range(4)]
        codes = [c.post("/api/challenge/issue", json={"session_id": s, "family": "stroop", "trial_index": 0}).status_code
                 for s in sids]
        assert codes == [200, 200, 200, 429]


def test_read_endpoints_limited_health_is_not(client, tight):
    tight("read_ip", 2)
    tight("leaderboard_ip", 1)
    assert [client.get("/api/families").status_code for _ in range(3)] == [200, 200, 429]
    assert [client.get("/api/leaderboard").status_code for _ in range(2)] == [200, 429]
    assert all(client.get("/api/health").status_code == 200 for _ in range(50))


def test_admin_login_brute_force_limited(client, admin_configured, tight):
    tight("admin_login_ip", 3, 900)
    codes = [client.post("/api/admin/login", json={"password": "wrong"}).status_code for _ in range(3)]
    assert codes == [401, 401, 401]
    r = client.post("/api/admin/login", json={"password": ADMIN_PASSWORD})
    assert r.status_code == 429  # even the right password waits once the budget is spent


def test_nickname_limited_per_session(client, tight):
    tight("nickname_session", 1, 3600)
    sid = client.post("/api/session/start", json={"mode": "self_test"}).json()["session_id"]
    client.post("/api/session/complete", json={"session_id": sid})
    assert client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Ada"}).status_code == 200
    assert client.post("/api/selftest/nickname", json={"session_id": sid, "nickname": "Bob"}).status_code == 429


def test_defaults_do_not_affect_a_full_study_session(client, db_path):
    """A complete 20-trial Prolific session plus a fast self-test burst stay
    well inside the default limits."""
    s = client.post("/api/session/start", json={"prolific_pid": "P", "study_id": "S"}).json()
    sid = s["session_id"]
    i = 0
    for family in s["block_order"]:
        for _ in range(5):
            body = client.post("/api/challenge/issue",
                               json={"session_id": sid, "family": family, "trial_index": i}).json()
            resp = correct_response(family, private_challenge(db_path, body["challenge_id"]))
            r = client.post("/api/challenge/submit",
                            json={"session_id": sid, "challenge_id": body["challenge_id"], "response": resp})
            assert r.status_code == 200
            i += 1
    assert "completion_code" in client.post("/api/session/complete", json={"session_id": sid}).json()

    lab = client.post("/api/session/start", json={"mode": "lab"}).json()["session_id"]
    for k in range(50):  # 100 requests within a second: one session at full speed
        body = client.post("/api/challenge/issue",
                           json={"session_id": lab, "family": "stroop", "trial_index": k})
        assert body.status_code == 200
        client.post("/api/challenge/submit",
                    json={"session_id": lab, "challenge_id": body.json()["challenge_id"], "response": {"choice": 0}})


def test_compose_binds_backend_port_to_localhost_only():
    """Direct clients must not reach the backend: through Docker's proxy they
    could appear as a trusted gateway address and spoof X-Real-IP."""
    import re
    from pathlib import Path

    compose = (Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text()
    mappings = re.findall(r'^\s*-\s*"([^"]*:8000)"\s*$', compose, re.M)
    assert mappings == ["127.0.0.1:8000:8000"]


def test_429_exposes_retry_after_to_cross_origin_frontends(client, tight):
    tight("read_ip", 1)
    origin = {"Origin": "https://frontend.example"}
    client.get("/api/families", headers=origin)
    r = client.get("/api/families", headers=origin)
    assert r.status_code == 429
    assert "retry-after" in r.headers.get("access-control-expose-headers", "").lower()
    assert int(r.headers["retry-after"]) >= 1
