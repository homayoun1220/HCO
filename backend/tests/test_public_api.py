"""Public /v1 API: API keys, identity-bound challenges, signed verdicts and
short-lived attestation tokens."""

import copy
import json
import sqlite3

import pytest

import api_keys
import crypto
import main
import public_api
import windows
from challenges import storage


@pytest.fixture
def api_key(client, admin_headers):
    r = client.post("/api/admin/api-clients", json={"name": "Example dApp"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def auth(api_key):
    return {"Authorization": f"Bearer {api_key['api_key']}"}


def _challenge(client, auth, identity="user-1", family="reasoning", **extra):
    r = client.post("/v1/challenges", json={"identity": identity, "family": family, **extra}, headers=auth)
    assert r.status_code == 201, r.text
    return r.json()


def _private(db_path, tag):
    conn = sqlite3.connect(db_path)
    family, seed, difficulty, marker = conn.execute(
        "SELECT family, seed, difficulty, marker FROM v1_challenges WHERE tag = ?", (tag,)
    ).fetchone()
    conn.close()
    return storage.rebuild(family, seed, difficulty, json.loads(marker))


def _correct(db_path, ch):
    import challenges
    return challenges.get(ch["family"]).reference_answer(_private(db_path, ch["challenge_id"]))


def _answer(client, auth, ch, response, binding=None):
    return client.post(
        f"/v1/challenges/{ch['challenge_id']}/answer",
        json={"response": response, "binding": ch["binding"] if binding is None else binding},
        headers=auth,
    )


def _pass(client, auth, db_path, identity="user-1", family="reasoning"):
    ch = _challenge(client, auth, identity, family)
    r = _answer(client, auth, ch, _correct(db_path, ch))
    assert r.status_code == 200 and r.json()["accepted"] is True, r.text
    return ch, r.json()


# ------------------------------------------------------------------ keys

def test_keys_are_stored_hashed_and_shown_once(client, admin_headers, api_key, db_path):
    key = api_key["api_key"]
    assert api_keys.KEY_RE.match(key)
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT * FROM api_clients").fetchall()
    dump = json.dumps(rows)
    conn.close()
    # The secret is base64url and may itself contain "_", so take it from the
    # regex group rather than splitting the key on "_".
    secret = api_keys.KEY_RE.match(key).group(2)
    assert key not in dump and secret not in dump
    assert api_keys.hash_key(key) in dump
    listed = client.get("/api/admin/api-clients", headers=admin_headers).json()["clients"]
    assert [c["name"] for c in listed] == ["Example dApp"]
    assert all("api_key" not in c and "key_hash" not in c for c in listed)


def test_key_management_requires_admin(client, api_key):
    assert client.post("/api/admin/api-clients", json={"name": "x"}).status_code == 401
    assert client.get("/api/admin/api-clients").status_code == 401


@pytest.mark.parametrize("headers", [
    {},
    {"Authorization": "Bearer nope"},
    {"X-API-Key": "hco_00000000_" + "A" * 43},
])
def test_rejects_missing_or_wrong_keys(client, headers, api_key):
    r = client.post("/v1/challenges", json={"identity": "u"}, headers=headers)
    assert r.status_code == 401


def test_x_api_key_header_works(client, api_key):
    r = client.post("/v1/challenges", json={"identity": "u", "family": "reasoning"}, headers={"X-API-Key": api_key["api_key"]})
    assert r.status_code == 201


def test_wrong_key_with_valid_prefix_is_rejected(client, api_key):
    prefix = api_key["key_prefix"]
    forged = f"hco_{prefix}_" + "B" * 43
    assert client.get("/v1/families", headers={"X-API-Key": forged}).status_code == 401


def test_revoked_key_stops_working(client, admin_headers, api_key, auth):
    assert client.get("/v1/families", headers=auth).status_code == 200
    r = client.post(f"/api/admin/api-clients/{api_key['client_id']}/revoke", headers=admin_headers)
    assert r.status_code == 200
    assert client.get("/v1/families", headers=auth).status_code == 401
    assert client.post(f"/api/admin/api-clients/{api_key['client_id']}/revoke", headers=admin_headers).status_code == 404


# ------------------------------------------------------------------ challenges

def test_families_exclude_biometric(client, auth):
    names = [f["name"] for f in client.get("/v1/families", headers=auth).json()["families"]]
    assert "biometric" not in names and "reasoning" in names
    r = client.post("/v1/challenges", json={"identity": "u", "family": "biometric"}, headers=auth)
    assert r.status_code == 422


@pytest.mark.parametrize("identity", ["", "a" * 129, "has space", "<script>"])
def test_identity_is_validated(client, auth, identity):
    assert client.post("/v1/challenges", json={"identity": identity}, headers=auth).status_code == 422


def test_challenge_is_bound_and_signed(client, auth, api_key):
    ch = _challenge(client, auth)
    p = ch["binding"]["payload"]
    assert p["identity"] == "user-1" and p["client"] == api_key["client_id"]
    assert p["window"] == ch["window"] == windows.current_window()
    assert ch["challenge_id"] == crypto.binding_tag(f"v1:{api_key['client_id']}:user-1", p["window"], p["index"])
    assert p["content_sha256"] == crypto.content_hash(ch["challenge"])
    assert "correct_answer" not in ch["challenge"]
    jwk = client.get("/v1/keys").json()["keys"][0]
    assert crypto.verify_with_public_key(ch["binding"], jwk["x"])


def test_identities_are_namespaced_per_client(client, admin_headers, auth):
    other = client.post("/api/admin/api-clients", json={"name": "Other"}, headers=admin_headers).json()
    a = _challenge(client, auth, "same-id")
    b = _challenge(client, {"X-API-Key": other["api_key"]}, "same-id")
    assert a["challenge_id"] != b["challenge_id"]
    # Another client cannot even see (or answer) my challenge.
    r = _answer(client, {"X-API-Key": other["api_key"]}, a, {"answer": "1"})
    assert r.status_code == 404


def test_correct_answer_gets_signed_accepting_verdict(client, auth, db_path):
    ch, body = _pass(client, auth, db_path)
    v = body["verdict"]["payload"]
    assert v["typ"] == crypto.TYP_VERDICT and v["accepted"] is True and v["reason"] == "ok"
    assert v["tag"] == ch["challenge_id"]
    assert crypto.verify_with_public_key(body["verdict"], client.get("/v1/keys").json()["keys"][0]["x"])


def test_wrong_answer_is_not_accepted(client, auth):
    ch = _challenge(client, auth)
    body = _answer(client, auth, ch, {"answer": "-999999"}).json()
    assert body["accepted"] is False and body["reason"] == "incorrect"


# ------------------------------------------------------------------ rejections

def _resign(ch, **changes):
    payload = {k: v for k, v in ch["binding"]["payload"].items() if k != "typ"}
    return crypto.sign(crypto.TYP_CHALLENGE, {**payload, **changes})


@pytest.mark.parametrize("field,value,message", [
    ("identity", "user-2", "wrong identity"),
    ("client", "other-client", "wrong client"),
    ("window", 1, "wrong window"),
    ("index", 99, "wrong index"),
    ("tag", "0" * 64, "another challenge"),
])
def test_rejects_altered_binding(client, auth, field, value, message):
    ch = _challenge(client, auth)
    r = _answer(client, auth, ch, {"answer": "1"}, binding=_resign(ch, **{field: value}))
    assert r.status_code == 403 and message in r.json()["detail"]
    tampered = copy.deepcopy(ch["binding"])
    tampered["payload"][field] = value
    r = _answer(client, auth, ch, {"answer": "1"}, binding=tampered)
    assert r.status_code == 403 and "invalid signature" in r.json()["detail"]


def test_rejects_binding_from_another_challenge(client, auth):
    a, b = _challenge(client, auth), _challenge(client, auth)
    r = _answer(client, auth, a, {"answer": "1"}, binding=b["binding"])
    assert r.status_code == 403


def test_rejects_replay(client, auth, db_path):
    ch, _ = _pass(client, auth, db_path)
    r = _answer(client, auth, ch, _correct(db_path, ch))
    assert r.status_code == 409


def test_rejects_late_answer(client, auth, db_path, monkeypatch):
    now = [2_000_000.0]
    monkeypatch.setattr(public_api.time, "time", lambda: now[0])
    ch = _challenge(client, auth)
    now[0] += ch["delta_resp"] + 0.5
    r = _answer(client, auth, ch, _correct(db_path, ch))
    assert r.status_code == 410
    body = r.json()
    assert body["accepted"] is False and body["reason"] == "late"
    assert body["verdict"]["payload"]["accepted"] is False
    assert _answer(client, auth, ch, _correct(db_path, ch)).status_code == 409


def test_unknown_challenge(client, auth):
    r = client.post(f"/v1/challenges/{'f' * 64}/answer", json={"response": {}, "binding": {}}, headers=auth)
    assert r.status_code == 404


# ------------------------------------------------------------------ attestations

def test_no_attestation_without_a_passed_challenge(client, auth, db_path):
    assert client.post("/v1/attestations", json={"identity": "user-1"}, headers=auth).status_code == 409
    ch = _challenge(client, auth)
    _answer(client, auth, ch, {"answer": "-999999"})
    assert client.post("/v1/attestations", json={"identity": "user-1"}, headers=auth).status_code == 409


def test_attestation_is_a_short_lived_eddsa_jwt(client, auth, api_key, db_path):
    _pass(client, auth, db_path)
    r = client.post("/v1/attestations", json={"identity": "user-1"}, headers=auth)
    assert r.status_code == 200
    token, claims = r.json()["token"], r.json()["claims"]
    header = json.loads(crypto.b64u_decode(token.split(".")[0]))
    assert header == {"alg": "EdDSA", "typ": "hco-attestation+jwt", "kid": crypto.keyring().kid}
    assert claims["sub"] == "user-1" and claims["aud"] == api_key["client_id"]
    assert claims["hco_window"] == windows.current_window() and claims["hco_passed"] == 1
    assert claims["exp"] - claims["iat"] == public_api.ATTESTATION_TTL <= 300

    v = client.post("/v1/attestations/verify", json={"token": token, "audience": api_key["client_id"]}).json()
    assert v["valid"] is True and v["claims"] == claims


def test_attestation_verifies_offline_with_jwks(client, auth, db_path):
    """What a third party does: no call to us, just the published key."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    _pass(client, auth, db_path)
    token = client.post("/v1/attestations", json={"identity": "user-1"}, headers=auth).json()["token"]
    jwk = client.get("/v1/keys").json()["keys"][0]
    assert jwk["kty"] == "OKP" and jwk["crv"] == "Ed25519"
    h, c, s = token.split(".")
    Ed25519PublicKey.from_public_bytes(crypto.b64u_decode(jwk["x"])).verify(crypto.b64u_decode(s), f"{h}.{c}".encode())


def test_attestation_is_per_identity_and_window(client, auth, db_path):
    _pass(client, auth, db_path, identity="user-1")
    assert client.post("/v1/attestations", json={"identity": "user-2"}, headers=auth).status_code == 409
    w = windows.current_window()
    assert client.post("/v1/attestations", json={"identity": "user-1", "window": w - 1}, headers=auth).status_code == 409
    assert client.post("/v1/attestations", json={"identity": "user-1", "window": w + 1}, headers=auth).status_code == 422


def test_attestation_verify_rejects_bad_tokens(client, auth, api_key, db_path, monkeypatch):
    _pass(client, auth, db_path)
    token = client.post("/v1/attestations", json={"identity": "user-1"}, headers=auth).json()["token"]
    h, c, s = token.split(".")
    claims = json.loads(crypto.b64u_decode(c))

    def check(tok, **kw):
        return client.post("/v1/attestations/verify", json={"token": tok, **kw}).json()

    forged = crypto.b64u(crypto.canonical({**claims, "sub": "attacker"}))
    assert check(f"{h}.{forged}.{s}") == {"valid": False, "error": "invalid signature"}
    assert check("not-a-token")["error"] == "malformed token"
    assert check(token, audience="someone-else")["error"] == "wrong audience"
    monkeypatch.setattr(public_api.time, "time", lambda: claims["exp"] + 1)
    assert check(token)["error"] == "expired"


def test_tokens_from_other_keys_are_rejected(client):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    rogue = Ed25519PrivateKey.generate()
    header = crypto.b64u(crypto.canonical({"alg": "EdDSA", "typ": "JWT", "kid": crypto.keyring().kid}))
    claims = crypto.b64u(crypto.canonical({"iss": "hco", "sub": "x", "exp": 9e12}))
    sig = crypto.b64u(rogue.sign(f"{header}.{claims}".encode()))
    assert client.post("/v1/attestations/verify", json={"token": f"{header}.{claims}.{sig}"}).json()["valid"] is False


# ------------------------------------------------------------------ docs, limits, isolation

def test_openapi_docs(client):
    spec = client.get("/v1/openapi.json").json()
    assert spec["info"]["title"] == "HCO Public API" and spec["info"]["version"] == public_api.API_VERSION
    assert {"/challenges", "/challenges/{challenge_id}/answer", "/attestations", "/keys"} <= set(spec["paths"])
    assert client.get("/v1/docs").status_code == 200


def test_per_identity_rate_limit(client, auth, monkeypatch):
    from ratelimit import Rule, limiter
    monkeypatch.setitem(limiter.rules, "v1_identity", Rule(2, 60))
    _challenge(client, auth, "busy")
    _challenge(client, auth, "busy")
    r = client.post("/v1/challenges", json={"identity": "busy", "family": "reasoning"}, headers=auth)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    _challenge(client, auth, "someone-else")


def test_v1_data_never_enters_study_tables(client, auth, db_path, admin_headers):
    _pass(client, auth, db_path)
    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    conn.close()
    export = client.get("/api/admin/export", headers=admin_headers).text
    assert len(export.strip().splitlines()) == 1  # header only
    assert main.app  # mounted
