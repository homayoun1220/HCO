"""Versioned public API for third parties (mounted at /v1).

A client (an API key) asks for a challenge for one of *its* identities, shows
it to that person, submits the answer, and can then obtain a short-lived
signed attestation: "identity X was active in window W".

Identities are namespaced per client: the same string used by two clients is
two different identities. Binding (docs/CRYPTO_BINDING.md):
    tag = HMAC(server_secret, "v1:<client_id>:<identity>", window, index)
"""

from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import time
from typing import Any, Dict, List, Optional

import aiosqlite
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import api_keys
import challenges
import crypto
import db
import participation
import windows
from challenges import storage
from ratelimit import limiter

API_VERSION = "1.0.0"
ISSUER = os.environ.get("HCO_ISSUER", "hco")
ATTESTATION_TTL = int(os.environ.get("HCO_ATTESTATION_TTL", "300"))
ATTESTATION_TYP = "hco-attestation+jwt"
# Families offered to third parties. Biometric is excluded: it records the
# user's voice and its verifier only checks that audio exists.
EXCLUDED_FAMILIES = frozenset(
    f.strip() for f in os.environ.get("HCO_V1_EXCLUDED_FAMILIES", "biometric").split(",") if f.strip()
)
IDENTITY_PATTERN = r"^[A-Za-z0-9._:@\-]{1,128}$"

DESCRIPTION = """
Human Challenge Oracle: identity-bound human challenges for third parties.

**Flow**

1. `POST /v1/challenges` with your user's `identity` (an opaque id you choose).
2. Show `challenge` to the user; within `delta_resp` seconds,
   `POST /v1/challenges/{challenge_id}/answer` with their `response` and the
   `binding` you received.
3. `POST /v1/attestations` to get a short-lived EdDSA JWT stating that the
   identity was active in the window. Verify it offline with `GET /v1/keys`
   (JWKS), or with `POST /v1/attestations/verify`.

**Auth**: `Authorization: Bearer <api key>` or `X-API-Key: <api key>`.
Keys are created by the operator (admin dashboard API) and stored hashed.

**Errors**: 401 bad key, 403 binding rejected, 404 unknown challenge,
409 replay or not active, 410 deadline passed, 422 invalid input,
429 rate limited (see `Retry-After`).
"""

v1 = FastAPI(
    title="HCO Public API",
    version=API_VERSION,
    description=DESCRIPTION,
    docs_url="/docs",
    redoc_url=None,
    openapi_url="/openapi.json",
)


# Public, credential-free reads are readable from any origin, so a page can
# fetch the keys and verify an attestation offline in the browser.
OPEN_CORS_PATHS = frozenset({"/health", "/keys", "/windows/current"})


@v1.middleware("http")
async def open_cors_for_public_reads(request: Request, call_next):
    response = await call_next(request)
    path = request.scope.get("path", "")
    mounted = path[len(request.scope.get("root_path", "")):] if path.startswith(request.scope.get("root_path", "")) else path
    if request.method == "GET" and mounted in OPEN_CORS_PATHS:
        response.headers["Access-Control-Allow-Origin"] = "*"
    return response


# ------------------------------------------------------------------ helpers

def public_families() -> List[str]:
    return [n for n in challenges.names() if n not in EXCLUDED_FAMILIES]


def bound_identity(client_id: str, identity: str) -> str:
    return f"v1:{client_id}:{identity}"


async def require_client(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    limiter.check(request, "v1_ip")
    key = x_api_key
    if not key and authorization and authorization.lower().startswith("bearer "):
        key = authorization[7:].strip()
    client = await api_keys.authenticate(key)
    if client is None:
        raise HTTPException(status_code=401, detail="Invalid or missing API key",
                            headers={"WWW-Authenticate": "Bearer"})
    limiter.check(request, None, "v1_client", client["client_id"])
    return client


async def _row(tag: str) -> Optional[Dict[str, Any]]:
    async with aiosqlite.connect(db.DB_PATH) as conn:
        conn.row_factory = aiosqlite.Row
        async with conn.execute("SELECT * FROM v1_challenges WHERE tag = ?", (tag,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


# ------------------------------------------------------------------ models

class Channel(BaseModel):
    """Who is solving, as far as you know. Each given value is a channel that
    may credit at most `channel_cap` identities per window. Stored only as a
    keyed hash."""
    solver: Optional[str] = Field(None, max_length=256, description="A device or solver id.")
    session: Optional[str] = Field(None, max_length=256, description="The end user's session id on your site.")
    ip: Optional[str] = Field(None, max_length=64, description="The end user's IP address.")


class ChallengeRequest(BaseModel):
    identity: str = Field(..., pattern=IDENTITY_PATTERN, description="Your opaque id for the person (1-128 chars).")
    family: Optional[str] = Field(None, description="A family from GET /v1/families; random if omitted.")
    difficulty: Optional[int] = Field(None, ge=1, le=10)
    channel: Optional[Channel] = None


class AnswerRequest(BaseModel):
    response: Dict[str, Any] = Field(..., description="The person's answer, as the family expects it.")
    binding: Dict[str, Any] = Field(..., description="The signed `binding` returned with the challenge, unchanged.")


class AttestationRequest(BaseModel):
    identity: str = Field(..., pattern=IDENTITY_PATTERN)
    window: Optional[int] = Field(None, description="Window index; default the current window.")


class VerifyRequest(BaseModel):
    token: str
    audience: Optional[str] = Field(None, description="Expected `aud` (your client id); checked if given.")


# ------------------------------------------------------------------ public

@v1.get("/health", tags=["meta"])
async def health():
    return {"status": "ok", "version": API_VERSION}


@v1.get("/keys", tags=["meta"], summary="Signing keys (JWKS)")
async def keys(request: Request):
    limiter.check(request, "v1_ip")
    return {**crypto.jwks(), "window_seconds": windows.WINDOW_SECONDS, "issuer": ISSUER}


@v1.get("/families", tags=["challenges"])
async def families(client: Dict[str, Any] = Depends(require_client)):
    return {"families": [challenges.get(n).metadata() for n in public_families()]}


# ------------------------------------------------------------------ challenges

@v1.post("/challenges", status_code=201, tags=["challenges"], summary="Issue a challenge for an identity")
async def create_challenge(body: ChallengeRequest, request: Request, client: Dict[str, Any] = Depends(require_client)):
    limiter.check(request, None, "v1_identity", f"{client['client_id']}:{body.identity}")
    return await issue_for(client["client_id"], body.identity, body.family, body.difficulty,
                           body.channel.model_dump() if body.channel else None)


async def issue_for(cid: str, external_identity: str, family_name: Optional[str], difficulty_req: Optional[int],
                    channel: Optional[Dict[str, Optional[str]]], allowed: Optional[List[str]] = None) -> Dict[str, Any]:
    """Issue a bound, signed challenge for one of client `cid`'s identities."""
    allowed = allowed or public_families()
    name = family_name or secrets.choice(allowed)
    if name not in allowed:
        raise HTTPException(status_code=422, detail=f"Unknown or unavailable family: {name}")
    family = challenges.get(name)
    difficulty = family.clamp_difficulty(difficulty_req)
    identity = bound_identity(cid, external_identity)
    channels = participation.hash_channels(channel)

    for _attempt in range(8):
        window = windows.current_window()
        async with aiosqlite.connect(db.DB_PATH) as conn:
            if await participation.attempts(conn, cid, external_identity, window) >= participation.config.max_attempts:
                raise HTTPException(status_code=409, detail="Attempt limit for this identity in this window")
            blocked = await participation.channel_capacity(conn, window, channels, cid, external_identity)
            if blocked:
                raise HTTPException(status_code=409, detail=f"Channel cap reached for this window ({blocked})")
            async with conn.execute(
                "SELECT COALESCE(MAX(binding_index) + 1, 0) FROM v1_challenges WHERE client_id = ? AND identity = ? AND window_index = ?",
                (cid, external_identity, window),
            ) as cur:
                index = (await cur.fetchone())[0]
        tag = crypto.binding_tag(identity, window, index)
        seed = crypto.seed_from_binding_tag(tag)
        challenge = family.generate(seed, difficulty)
        t_issue = time.time()
        envelope = crypto.sign(crypto.TYP_CHALLENGE, {
            "tag": tag,
            "identity": external_identity,
            "client": cid,
            "window": window,
            "index": index,
            "family": name,
            "difficulty": challenge.difficulty,
            "delta_resp": challenge.delta_resp,
            "issued_at": t_issue,
            "expires_at": t_issue + challenge.delta_resp,
            "content_sha256": crypto.content_hash(challenge.public),
        })
        async with aiosqlite.connect(db.DB_PATH) as conn:
            cur = await conn.execute(
                """INSERT OR IGNORE INTO v1_challenges (tag, client_id, identity, window_index, binding_index, family,
                       difficulty, seed, marker, t_issue, delta_resp, challenge_sig, channels)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (tag, cid, external_identity, window, index, name, challenge.difficulty, str(seed),
                 json.dumps(storage.marker(name, challenge.stored)), t_issue, challenge.delta_resp,
                 json.dumps(envelope), json.dumps(channels)),
            )
            await conn.commit()
        if cur.rowcount == 1:
            break
    else:
        raise HTTPException(status_code=503, detail="Could not issue a challenge; try again")

    return {
        "challenge_id": tag,
        "family": name,
        "interaction": family.interaction,
        "challenge": challenge.public,
        "delta_resp": challenge.delta_resp,
        "expires_at": t_issue + challenge.delta_resp,
        "window": window,
        "binding": envelope,
    }


def _check_binding(row: Dict[str, Any], envelope: Any) -> None:
    payload = crypto.verify_envelope(envelope, crypto.TYP_CHALLENGE)
    if payload.get("tag") != row["tag"]:
        raise crypto.BindingError("binding belongs to another challenge")
    if payload.get("client") != row["client_id"]:
        raise crypto.BindingError("wrong client")
    if payload.get("identity") != row["identity"]:
        raise crypto.BindingError("wrong identity")
    if payload.get("window") != row["window_index"]:
        raise crypto.BindingError("wrong window")
    if payload.get("index") != row["binding_index"]:
        raise crypto.BindingError("wrong index")
    expected = crypto.binding_tag(bound_identity(row["client_id"], row["identity"]), row["window_index"], row["binding_index"])
    if not hmac.compare_digest(expected, row["tag"]):
        raise crypto.BindingError("binding tag mismatch")


@v1.post("/challenges/{challenge_id}/answer", tags=["challenges"], summary="Submit an answer; returns a signed verdict",
         responses={403: {"description": "Binding rejected"}, 409: {"description": "Already answered"},
                    410: {"description": "Deadline passed (body holds the signed verdict)"}})
async def answer_challenge(challenge_id: str, body: AnswerRequest, client: Dict[str, Any] = Depends(require_client)):
    late, result = await answer_for(client["client_id"], challenge_id, body.response, body.binding)
    if late:
        return JSONResponse(status_code=410, content={"detail": "Deadline passed", **result})
    return result


async def answer_for(client_id: str, challenge_id: str, response: Dict[str, Any], binding: Any):
    """Verify an answer (binding, replay, deadline, channel cap) and record it.
    Returns (late, result)."""
    row = await _row(challenge_id)
    if row is None or row["client_id"] != client_id:
        raise HTTPException(status_code=404, detail="Challenge not found")
    if row["status"] != "issued":
        raise HTTPException(status_code=409, detail="Challenge already answered")
    try:
        _check_binding(row, binding)
    except crypto.BindingError as exc:
        raise HTTPException(status_code=403, detail=f"Binding rejected: {exc}") from exc

    t_recv = time.time()
    latency = t_recv - row["t_issue"]
    late = latency > row["delta_resp"]
    try:
        stored = storage.rebuild(row["family"], row["seed"], row["difficulty"], json.loads(row["marker"]))
    except storage.RebuildMismatch as exc:
        raise HTTPException(status_code=409, detail="Challenge can no longer be verified; request a new one") from exc
    correct = False if late else bool(challenges.get(row["family"]).verify(stored, response, latency=latency))
    channels = json.loads(row.get("channels") or "{}")

    async with aiosqlite.connect(db.DB_PATH, isolation_level=None) as conn:
        # One writer at a time: the channel-cap check and the credit are atomic.
        await conn.execute("BEGIN IMMEDIATE")
        try:
            accepted = correct and not late
            reason = "late" if late else ("ok" if correct else "incorrect")
            if accepted:
                blocked = await participation.channel_capacity(
                    conn, row["window_index"], channels, row["client_id"], row["identity"])
                if blocked:
                    accepted, reason = False, "channel_cap"
                else:
                    await participation.credit(conn, row["window_index"], channels, row["client_id"], row["identity"], t_recv)
            verdict = crypto.sign(crypto.TYP_VERDICT, {
                "tag": row["tag"],
                "identity": row["identity"],
                "client": row["client_id"],
                "window": row["window_index"],
                "index": row["binding_index"],
                "family": row["family"],
                "correct": correct,
                "accepted": accepted,
                "reason": reason,
                "latency": round(latency, 4),
                "verified_at": t_recv,
            })
            cur = await conn.execute(
                """UPDATE v1_challenges SET status = 'answered', correct = ?, accepted = ?, reason = ?, t_recv = ?,
                       latency = ?, verdict_sig = ? WHERE tag = ? AND status = 'issued'""",
                (correct, accepted, reason, t_recv, latency, json.dumps(verdict), row["tag"]),
            )
            if cur.rowcount != 1:
                await conn.execute("ROLLBACK")
                raise HTTPException(status_code=409, detail="Challenge already answered")
            await conn.execute("COMMIT")
        except HTTPException:
            raise
        except BaseException:
            await conn.execute("ROLLBACK")
            raise

    state = await participation.status(row["client_id"], row["identity"], row["window_index"])
    result = {"accepted": accepted, "reason": reason, "latency": latency, "verdict": verdict,
              "window_status": state}
    return late, result


# ------------------------------------------------------------------ attestations

@v1.post("/attestations", tags=["attestations"], summary="Signed token: identity X was active in window W",
         responses={409: {"description": "Identity not active in that window"}})
async def create_attestation(body: AttestationRequest, client: Dict[str, Any] = Depends(require_client)):
    return await attest(client["client_id"], body.identity, body.window)


async def attest(client_id: str, identity: str, window: Optional[int] = None) -> Dict[str, Any]:
    """Short-lived EdDSA JWT: `identity` of `client_id` was active in `window`."""
    window = windows.current_window() if window is None else window
    if window > windows.current_window():
        raise HTTPException(status_code=422, detail="Window is in the future")
    state = await participation.status(client_id, identity, window)
    if not state["active"]:
        raise HTTPException(status_code=409, detail="Identity not active in this window")
    now = int(time.time())
    start, end = windows.window_bounds(window)
    claims = {
        "iss": ISSUER,
        "sub": identity,
        "aud": client_id,
        "iat": now,
        "nbf": now,
        "exp": now + ATTESTATION_TTL,
        "jti": secrets.token_urlsafe(12),
        "hco_window": window,
        "hco_window_start": int(start),
        "hco_window_end": int(end),
        "hco_passed": state["passed"],
        "hco_quota": state["quota"],
    }
    return {"token": crypto.sign_jwt(claims, typ=ATTESTATION_TYP), "claims": claims, "expires_at": claims["exp"]}


@v1.post("/attestations/verify", tags=["attestations"], summary="Check an attestation token")
async def verify_attestation(body: VerifyRequest, request: Request):
    limiter.check(request, "v1_ip")
    try:
        claims = crypto.verify_jwt(body.token)
    except crypto.BindingError as exc:
        return {"valid": False, "error": str(exc)}
    now = time.time()
    if claims.get("iss") != ISSUER:
        return {"valid": False, "error": "wrong issuer"}
    if not isinstance(claims.get("exp"), (int, float)) or now >= claims["exp"]:
        return {"valid": False, "error": "expired", "claims": claims}
    if isinstance(claims.get("nbf"), (int, float)) and now < claims["nbf"]:
        return {"valid": False, "error": "not yet valid", "claims": claims}
    if body.audience is not None and claims.get("aud") != body.audience:
        return {"valid": False, "error": "wrong audience", "claims": claims}
    return {"valid": True, "claims": claims}


# ------------------------------------------------------------------ participation windows

@v1.get("/windows/current", tags=["participation"], summary="Current window and participation rules")
async def current_window(request: Request):
    limiter.check(request, "v1_ip")
    w = windows.current_window()
    start, end = windows.window_bounds(w)
    return {"window": w, "window_start": int(start), "window_end": int(end),
            "seconds_left": max(0.0, end - time.time()), **participation.config.as_dict()}


@v1.get("/identities/{identity}/status", tags=["participation"], summary="Is this identity active in a window?")
async def identity_status(identity: str, window: Optional[int] = None, client: Dict[str, Any] = Depends(require_client)):
    if not re.match(IDENTITY_PATTERN, identity):
        raise HTTPException(status_code=422, detail="Invalid identity")
    return await participation.status(client["client_id"], identity, window)


# The embeddable widget's endpoints (/v1/widget/...).
import widget_api  # noqa: E402

v1.include_router(widget_api.router)
