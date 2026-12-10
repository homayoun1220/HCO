"""Identity binding (hco.tex "Cryptographic Construction"):
tag = HMAC(server_secret, identity, window, index), Ed25519-signed challenge
and verdict, binding verified on every answer."""

import asyncio
import copy
import json
import sqlite3

import pytest

import crypto
import db
import main
import windows
from tests.conftest import correct_response, private_challenge


def _start(client):
    r = client.post("/api/session/start", json={})
    assert r.status_code == 200
    return r.json()


def _issue(client, sid, family, index=0):
    r = client.post("/api/challenge/issue", json={"session_id": sid, "family": family, "trial_index": index})
    assert r.status_code == 200, r.text
    return r.json()


def _submit(client, sid, cid, binding, response=None):
    return client.post(
        "/api/challenge/submit",
        json={"session_id": sid, "challenge_id": cid, "response": response or {"answer": "0"}, "binding": binding},
    )


@pytest.fixture
def issued(client, db_path):
    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    return s, family, ch


def _resign(payload):
    """A binding with a *valid server signature* but altered fields, as if
    the signer had been tricked: proves the field checks, not just the
    signature, reject it."""
    return crypto.sign(crypto.TYP_CHALLENGE, {k: v for k, v in payload.items() if k != "typ"})


# ---------------------------------------------------------------- construction

def test_tag_is_hmac_of_identity_window_index_under_server_secret(issued, db_path):
    s, _, ch = issued
    p = ch["binding"]["payload"]
    assert p["identity"] == s["participant_id"]
    assert p["window"] == ch["window"] == windows.current_window()
    assert ch["challenge_id"] == p["tag"] == crypto.binding_tag(p["identity"], p["window"], p["index"])
    # Not derivable without the secret: a plain hash of the same fields differs.
    import hashlib
    plain = hashlib.sha256(f"{p['identity']}|{p['window']}|{p['index']}".encode()).hexdigest()
    assert plain != ch["challenge_id"]


def test_different_secret_gives_unrelated_tags(monkeypatch, tmp_path):
    before = crypto.binding_tag("alice", 1, 0)
    monkeypatch.setenv("HCO_SERVER_SECRET", "11" * 32)
    monkeypatch.setenv("HCO_SIGNING_KEY", "22" * 32)
    crypto.reset_keys()
    try:
        assert crypto.binding_tag("alice", 1, 0) != before
    finally:
        monkeypatch.delenv("HCO_SERVER_SECRET")
        monkeypatch.delenv("HCO_SIGNING_KEY")
        crypto.reset_keys()
    assert crypto.binding_tag("alice", 1, 0) == before  # file keys persist across restarts


def test_length_prefixing_prevents_field_confusion():
    assert crypto.binding_tag("a1", 2, 3) != crypto.binding_tag("a", 12, 3)
    assert crypto.binding_tag("a", 1, 23) != crypto.binding_tag("a", 12, 3)


def test_indices_are_unique_per_identity_and_window(client, db_path):
    s = _start(client)
    tags, indices = set(), []
    for family in s["block_order"]:
        for i in range(3):
            ch = _issue(client, s["session_id"], family, i)
            tags.add(ch["challenge_id"])
            indices.append(ch["binding"]["payload"]["index"])
    assert len(tags) == len(indices)
    assert indices == list(range(len(indices)))


def test_reissue_returns_the_same_challenge_and_clock(client, db_path):
    s = _start(client)
    family = s["block_order"][0]
    a = _issue(client, s["session_id"], family)
    b = _issue(client, s["session_id"], family)
    assert b["reissued"] is True
    for key in ("challenge_id", "challenge_data", "t_issue", "binding"):
        assert a[key] == b[key]


def test_challenge_signature_covers_the_content_shown(issued):
    _, _, ch = issued
    p = ch["binding"]["payload"]
    assert p["typ"] == crypto.TYP_CHALLENGE
    assert p["content_sha256"] == crypto.content_hash(ch["challenge_data"])
    assert p["expires_at"] == pytest.approx(p["issued_at"] + ch["delta_resp"])


# ---------------------------------------------------------------- public keys

def test_public_key_endpoint_verifies_challenge_and_verdict_offline(client, db_path):
    keys = client.get("/api/keys").json()
    (current,) = [k for k in keys["keys"] if k["status"] == "current"]
    assert current["alg"] == "Ed25519" and len(crypto.b64u_decode(current["public_key"])) == 32

    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    assert ch["binding"]["kid"] == current["kid"]
    assert crypto.verify_with_public_key(ch["binding"], current["public_key"])

    data = private_challenge(db_path, ch["challenge_id"])
    verdict = _submit(client, s["session_id"], ch["challenge_id"], ch["binding"], correct_response(family, data)).json()["verdict"]
    assert crypto.verify_with_public_key(verdict, current["public_key"])
    vp = verdict["payload"]
    assert vp["typ"] == crypto.TYP_VERDICT and vp["accepted"] is True and vp["reason"] == "ok"
    assert vp["tag"] == ch["challenge_id"] and vp["identity"] == s["participant_id"]

    tampered = copy.deepcopy(verdict)
    tampered["payload"]["accepted"] = False
    assert not crypto.verify_with_public_key(tampered, current["public_key"])


def test_previous_keys_are_published_and_accepted(monkeypatch):
    old = crypto.keyring()
    old_pub = crypto.b64u(old.public_raw)
    signed_with_old = crypto.sign(crypto.TYP_CHALLENGE, {"x": 1})
    monkeypatch.setenv("HCO_SIGNING_KEY", "33" * 32)
    monkeypatch.setenv("HCO_SIGNING_KEYS_PREVIOUS", old_pub)
    crypto.reset_keys()
    try:
        statuses = {k["kid"]: k["status"] for k in crypto.public_keys()}
        assert statuses[old.kid] == "previous" and crypto.keyring().kid != old.kid
        assert crypto.verify_envelope(signed_with_old, crypto.TYP_CHALLENGE)["x"] == 1
    finally:
        monkeypatch.delenv("HCO_SIGNING_KEY")
        monkeypatch.delenv("HCO_SIGNING_KEYS_PREVIOUS")
        crypto.reset_keys()


def test_key_files_are_private(tmp_path):
    import os
    import stat
    key_dir = os.environ["HCO_KEY_DIR"]
    for name in ("server_secret.key", "signing_ed25519.key"):
        mode = stat.S_IMODE(os.stat(os.path.join(key_dir, name)).st_mode)
        assert mode == 0o600


# ---------------------------------------------------------------- rejections

def _expect_rejected(r, fragment):
    assert r.status_code == 403, r.text
    assert fragment in r.json()["detail"]


def test_accepts_the_untouched_binding(issued, client):
    s, _, ch = issued
    assert _submit(client, s["session_id"], ch["challenge_id"], ch["binding"]).status_code == 200


def test_rejects_missing_binding(issued, client):
    s, _, ch = issued
    r = _submit(client, s["session_id"], ch["challenge_id"], None)
    assert r.status_code == 422  # required field
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], {}), "missing or malformed")


def test_rejects_tampered_identity_signature_breaks(issued, client):
    s, _, ch = issued
    b = copy.deepcopy(ch["binding"])
    b["payload"]["identity"] = "someone-else"
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], b), "invalid signature")


def test_rejects_wrong_identity(issued, client):
    s, _, ch = issued
    p = {**ch["binding"]["payload"], "identity": "someone-else"}
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], _resign(p)), "wrong identity")


def test_rejects_wrong_window(issued, client):
    s, _, ch = issued
    p = {**ch["binding"]["payload"], "window": ch["window"] + 1}
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], _resign(p)), "wrong window")
    b = copy.deepcopy(ch["binding"])
    b["payload"]["window"] -= 1
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], b), "invalid signature")


def test_rejects_wrong_index(issued, client):
    s, _, ch = issued
    p = {**ch["binding"]["payload"], "index": ch["binding"]["payload"]["index"] + 1}
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], _resign(p)), "wrong index")


def test_rejects_binding_of_another_challenge(client, db_path):
    s = _start(client)
    f = s["block_order"][0]
    a = _issue(client, s["session_id"], f, 0)
    b = _issue(client, s["session_id"], f, 1)
    _expect_rejected(_submit(client, s["session_id"], a["challenge_id"], b["binding"]), "another challenge")


def test_rejects_binding_of_another_identity(client, db_path):
    s1, s2 = _start(client), _start(client)
    a = _issue(client, s1["session_id"], s1["block_order"][0])
    b = _issue(client, s2["session_id"], s2["block_order"][0])
    # Victim's challenge id, attacker's own (validly signed) binding.
    _expect_rejected(_submit(client, s1["session_id"], a["challenge_id"], b["binding"]), "another challenge")
    # Attacker answering a victim's challenge from their own session.
    r = _submit(client, s2["session_id"], a["challenge_id"], a["binding"])
    assert r.status_code == 403 and r.json()["detail"] == "Session mismatch"


def test_rejects_tag_not_matching_hmac(issued, client, db_path):
    """A stored trial whose tag was not derived from its fields (e.g. an
    inserted row) is refused even with a correctly signed binding."""
    s, _, ch = issued
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE trials SET participant_id = 'x', window_index = window_index WHERE challenge_id = ?", (ch["challenge_id"],))
    conn.commit()
    conn.close()
    p = {**ch["binding"]["payload"], "identity": "x"}
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], _resign(p)), "binding tag mismatch")


def test_rejects_forged_signature_and_unknown_key(issued, client):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    s, _, ch = issued
    payload = ch["binding"]["payload"]
    rogue = Ed25519PrivateKey.generate()
    forged = {"payload": payload, "kid": ch["binding"]["kid"], "sig": crypto.b64u(rogue.sign(crypto.canonical(payload)))}
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], forged), "invalid signature")
    _expect_rejected(
        _submit(client, s["session_id"], ch["challenge_id"], {**ch["binding"], "kid": "0" * 16}), "unknown signing key"
    )
    _expect_rejected(
        _submit(client, s["session_id"], ch["challenge_id"], {**ch["binding"], "sig": "!!"}), "invalid signature"
    )


def test_rejects_a_verdict_used_as_a_binding(client, db_path):
    s = _start(client)
    f = s["block_order"][0]
    a = _issue(client, s["session_id"], f, 0)
    verdict = _submit(client, s["session_id"], a["challenge_id"], a["binding"]).json()["verdict"]
    b = _issue(client, s["session_id"], f, 1)
    _expect_rejected(_submit(client, s["session_id"], b["challenge_id"], verdict), "wrong envelope type")


def test_rejects_replay(issued, client):
    s, _, ch = issued
    assert _submit(client, s["session_id"], ch["challenge_id"], ch["binding"]).status_code == 200
    r = _submit(client, s["session_id"], ch["challenge_id"], ch["binding"])
    assert r.status_code == 409 and "already submitted" in r.json()["detail"]


def test_rejects_concurrent_replay(issued, db_path):
    """Two submissions racing past the status check: only one is recorded."""
    _, _, ch = issued

    async def race():
        kwargs = dict(t_recv=1.0, latency=0.5, correct=True, passed=True, latency_fail=False,
                      correctness_fail=False, response_raw={})
        return await asyncio.gather(*(db.submit_trial(challenge_id=ch["challenge_id"], **kwargs) for _ in range(5)))

    assert sorted(asyncio.run(race())) == [False, False, False, False, True]


def test_late_answer_is_rejected_with_signed_verdict(client, db_path, monkeypatch):
    now = [1_000_000.0]
    monkeypatch.setattr(main.time, "time", lambda: now[0])
    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    data = private_challenge(db_path, ch["challenge_id"])
    now[0] += ch["delta_resp"] + 0.01
    r = _submit(client, s["session_id"], ch["challenge_id"], ch["binding"], correct_response(family, data))
    body = r.json()
    assert r.status_code == 200  # recorded for the study as a latency failure
    assert body["accepted"] is False and body["passed"] is False and body["reason"] == "late"
    assert body["verdict"]["payload"]["accepted"] is False and body["verdict"]["payload"]["reason"] == "late"
    # and the late answer cannot be retried
    assert _submit(client, s["session_id"], ch["challenge_id"], ch["binding"]).status_code == 409


def test_answer_after_window_change_keeps_its_issue_window(client, db_path, monkeypatch):
    now = [windows.WINDOW_SECONDS * 500 - 1.0]  # one second before a window boundary
    monkeypatch.setattr(main.time, "time", lambda: now[0])
    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    now[0] += 2.0
    assert windows.current_window(now[0]) == ch["window"] + 1
    data = private_challenge(db_path, ch["challenge_id"])
    body = _submit(client, s["session_id"], ch["challenge_id"], ch["binding"], correct_response(family, data)).json()
    assert body["accepted"] is True and body["verdict"]["payload"]["window"] == ch["window"]


def test_legacy_trials_without_binding_are_refused(client, db_path):
    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE trials SET window_index = NULL, binding_index = NULL, challenge_sig = NULL")
    conn.commit()
    conn.close()
    _expect_rejected(_submit(client, s["session_id"], ch["challenge_id"], ch["binding"]), "wrong window")
    r = client.post("/api/challenge/issue", json={"session_id": s["session_id"], "family": family, "trial_index": 0})
    assert r.status_code == 409


def test_signatures_are_stored_with_the_trial(issued, client, db_path):
    s, _, ch = issued
    verdict = _submit(client, s["session_id"], ch["challenge_id"], ch["binding"]).json()["verdict"]
    conn = sqlite3.connect(db_path)
    csig, vsig = conn.execute("SELECT challenge_sig, verdict_sig FROM trials WHERE challenge_id = ?", (ch["challenge_id"],)).fetchone()
    conn.close()
    assert json.loads(csig) == ch["binding"] and json.loads(vsig) == verdict


def _as_javascript(obj):
    """What JSON.parse + JSON.stringify in a browser does to numbers."""
    return json.loads(json.dumps(obj), parse_float=lambda s: int(float(s)) if float(s).is_integer() else float(s))


def test_binding_survives_a_browser_round_trip(client, db_path):
    s = _start(client)
    family = s["block_order"][0]
    ch = _issue(client, s["session_id"], family)
    assert isinstance(ch["binding"]["payload"]["delta_resp"], float)
    browser = _as_javascript(ch["binding"])
    assert isinstance(browser["payload"]["delta_resp"], int)  # 12.0 became 12, as in a browser
    r = _submit(client, s["session_id"], ch["challenge_id"], browser)
    assert r.status_code == 200, r.text
    # and the verdict verifies after the same round trip
    jwk = client.get("/api/keys").json()["keys"][0]["public_key"]
    assert crypto.verify_with_public_key(_as_javascript(r.json()["verdict"]), jwk)


def test_canonical_form_matches_javascript():
    assert crypto.canonical({"b": 12.0, "a": [1.5, 2.0, {"c": -3.0}]}) == b'{"a":[1.5,2,{"c":-3}],"b":12}'
