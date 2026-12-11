"""FastAPI backend for HCO human study."""

import hmac
import json
import logging
import os
import random
import secrets
import time
import uuid
from datetime import datetime
from contextlib import asynccontextmanager
from typing import Any, Dict, Optional

import aiosqlite
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

import crypto
import db
import leaderboard
import public_api
import selftest
import windows
import solver_baseline
from admin_routes import router as admin_router
import challenges
from challenges import staircase, storage
from privacy import redact_response
from ratelimit import limiter

log = logging.getLogger("hco.api")

FAMILIES = ["perceptual", "reasoning", "attention", "biometric"]
TRIALS_PER_FAMILY = 5
TOTAL_TRIALS = len(FAMILIES) * TRIALS_PER_FAMILY
COMPLETION_CODE = os.environ.get("HCO_COMPLETION_CODE", "HCO-STUDY-COMPLETE")

# Families admissible for rapid back-to-back play (Speed Trial mode): attention
# and biometric challenges occupy the full delta_resp window per response
# (hco.tex Section 6.2), so only perceptual/reasoning support saturating a
# window with many independent challenges.
SPEED_TRIAL_FAMILIES = challenges.for_mode("speed_trial")

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
    os.environ.get("FRONTEND_URL", ""),
]
CORS_ORIGINS = [o for o in CORS_ORIGINS if o]


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.init_db()
    yield


app = FastAPI(title="HCO Study API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # Lets a frontend on another origin read how long to wait after a 429.
    expose_headers=["Retry-After"],
)

app.include_router(admin_router)

# Versioned third-party API, with its own OpenAPI docs at /v1/docs.
app.mount("/v1", public_api.v1)


class SessionStartRequest(BaseModel):
    prolific_pid: str = ""
    study_id: str = ""
    # Prolific's SESSION_ID URL parameter.
    prolific_session_id: str = Field(default="", max_length=128)
    mode: str = "standard"
    family: str = ""
    # Self-test only: {reduced_motion, color_safe, screen_reader, keyboard}.
    # Families that do not meet these needs are left out of the schedule.
    accessibility: Optional[Dict[str, bool]] = None


class ChallengeIssueRequest(BaseModel):
    session_id: str
    family: str
    trial_index: int
    # Honoured only in lab sessions (developer playground); otherwise the
    # server decides the difficulty.
    difficulty: Optional[int] = None


class ChallengeSubmitRequest(BaseModel):
    session_id: str
    challenge_id: str
    response: Dict[str, Any]
    # The signed challenge envelope exactly as returned by /api/challenge/issue.
    binding: Dict[str, Any]


class SessionCompleteRequest(BaseModel):
    session_id: str


class NicknameRequest(BaseModel):
    session_id: str
    nickname: Optional[str] = None  # null removes it from the leaderboard


@app.get("/api/health")
async def health():
    return {"status": "ok", "timestamp": time.time()}


@app.get("/api/health/ready")
async def ready():
    """Readiness for container healthchecks: the database answers a query and
    the signing keys are loaded. 503 otherwise (no details leak)."""
    try:
        async with aiosqlite.connect(db.DB_PATH) as conn:
            await (await conn.execute("SELECT 1")).fetchone()
        crypto.keyring()
    except Exception:
        log.exception("readiness check failed")
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready", "timestamp": time.time()}


@app.get("/api/families")
async def list_families(request: Request):
    """Metadata of every registered challenge family."""
    limiter.check(request, "read_ip")
    return {"families": [f.metadata() for f in challenges.families()]}


@app.get("/api/solver-baseline")
async def get_solver_baseline(request: Request):
    """Automated-solver baseline computed from analysis/solver_results.csv."""
    limiter.check(request, "read_ip")
    return solver_baseline.load_baseline()


@app.post("/api/session/start")
async def session_start(body: SessionStartRequest, request: Request):
    limiter.check(request, "session_start_ip")
    if body.mode not in db.DATASET_BY_MODE:
        raise HTTPException(status_code=400, detail=f"Unknown mode: {body.mode}")

    session_id = str(uuid.uuid4())
    participant_id = secrets.token_hex(16)

    if body.mode == "speed_trial":
        if body.family not in SPEED_TRIAL_FAMILIES:
            raise HTTPException(status_code=400, detail=f"Unsupported speed trial family: {body.family}")
        block_order = [body.family]
    elif body.mode == "self_test":
        # Public "Test yourself": no Prolific fields are kept.
        body.prolific_pid = body.study_id = body.prolific_session_id = ""
        excluded = selftest.excluded_families(body.accessibility)
        block_order = selftest.make_schedule(random.Random(secrets.randbits(64)), exclude=excluded)
    elif body.mode == "lab":
        # Playground for trying every self-test family at any difficulty.
        # Lab trials are excluded from study exports and statistics.
        block_order = challenges.for_mode("lab")
    else:
        block_order = FAMILIES.copy()
        random.shuffle(block_order)

    await db.create_session(
        session_id=session_id,
        participant_id=participant_id,
        prolific_pid=body.prolific_pid,
        study_id=body.study_id,
        prolific_session_id=body.prolific_session_id,
        block_order=block_order,
        mode=body.mode,
    )

    result = {
        "session_id": session_id,
        "block_order": block_order,
        "participant_id": participant_id,
    }
    if body.mode == "self_test":
        result["time_limit_s"] = selftest.DURATION_S
        result["excluded_families"] = excluded
    return result


@app.post("/api/challenge/issue")
async def challenge_issue(body: ChallengeIssueRequest, request: Request):
    limiter.check(request, "challenge_ip", "challenge_session", body.session_id)
    session = await db.get_session(body.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    if session.get("completed_at"):
        raise HTTPException(status_code=409, detail="Study already completed")

    if session.get("mode", "standard") == "standard":
        submitted_trials = await db.count_submitted_trials(body.session_id)
        if submitted_trials >= TOTAL_TRIALS:
            raise HTTPException(status_code=409, detail="Study already completed")

    if not challenges.exists(body.family):
        raise HTTPException(status_code=400, detail=f"Unknown family: {body.family}")
    if body.family not in session.get("block_order", []):
        raise HTTPException(status_code=400, detail=f"Family not part of this session: {body.family}")
    family = challenges.get(body.family)

    # Asking again for an issued slot returns that same challenge with its
    # original issue time: no re-rolling, and the deadline keeps running.
    existing = await db.find_issued_trial(body.session_id, body.family, body.trial_index)
    if existing is not None:
        return _reissue(existing, body)

    if session.get("mode") == "self_test":
        # The schedule is fixed at session start; trials must follow it in
        # order, and no new trial starts after the time limit.
        schedule = session["block_order"]
        issued = await db.count_issued_trials(body.session_id)
        if body.trial_index != issued or body.trial_index >= len(schedule) or schedule[issued] != body.family:
            raise HTTPException(status_code=409, detail="Out of schedule")
        if _elapsed(session) > selftest.DURATION_S + selftest.GRACE_S:
            raise HTTPException(status_code=409, detail="Time is up")

    identity = session["participant_id"]
    mode = session.get("mode")
    if mode == "lab" and body.difficulty is not None:
        difficulty, difficulty_source = family.clamp_difficulty(body.difficulty), "chosen"
    elif mode in staircase.ADAPTIVE_MODES:
        history = await db.family_history(body.session_id, body.family)
        difficulty, difficulty_source = staircase.DEFAULT.next_level(family, history), "staircase"
    else:
        difficulty, difficulty_source = family.default_difficulty, "fixed"

    # Challenge j of this identity in window d: tag = H(secret, identity, d, j),
    # and the challenge is generated from the tag. If a concurrent issue took
    # the same j, the insert fails and the next j is used.
    for _attempt in range(8):
        window = windows.current_window()
        index = await db.next_binding_index(identity, window)
        challenge_id = crypto.binding_tag(identity, window, index)
        seed = crypto.seed_from_binding_tag(challenge_id)
        challenge = family.generate(seed, difficulty)
        t_issue = time.time()
        delta_resp = challenge.delta_resp
        envelope = crypto.sign(crypto.TYP_CHALLENGE, {
            "tag": challenge_id,
            "identity": identity,
            "window": window,
            "index": index,
            "trial_index": body.trial_index,
            "family": body.family,
            "difficulty": challenge.difficulty,
            "delta_resp": delta_resp,
            "issued_at": t_issue,
            "expires_at": t_issue + delta_resp,
            "content_sha256": crypto.content_hash(challenge.public),
        })
        inserted = await db.issue_challenge(
            participant_id=identity,
            session_id=body.session_id,
            family=body.family,
            trial_index=body.trial_index,
            challenge_id=challenge_id,
            t_issue=t_issue,
            delta_resp=delta_resp,
            # Self-test and lab: seed + difficulty + fingerprint only; rebuilt on submit.
            challenge_data=(
                storage.marker(body.family, challenge.stored)
                if session.get("dataset") in storage.SEED_ONLY_DATASETS
                else challenge.stored
            ),
            nonce=None,
            difficulty=challenge.difficulty,
            seed=str(seed),
            difficulty_source=difficulty_source,
            window_index=window,
            challenge_sig=json.dumps(envelope),
            binding_index=index,
        )
        if inserted:
            break
    else:
        raise HTTPException(status_code=503, detail="Could not issue a challenge; try again")

    return {
        "challenge_id": challenge_id,
        "challenge_data": challenge.public,
        "delta_resp": delta_resp,
        "difficulty": challenge.difficulty,
        "difficulty_source": difficulty_source,
        "t_issue": t_issue,
        "window": window,
        "binding": envelope,
    }


def _reissue(trial: Dict[str, Any], body: ChallengeIssueRequest) -> Dict[str, Any]:
    """Serve an already-issued challenge again: same content, same signed
    binding and the original issue time, so the deadline keeps running."""
    if trial["session_id"] != body.session_id:
        raise HTTPException(status_code=403, detail="Session mismatch")
    if trial["status"] == "submitted":
        raise HTTPException(status_code=409, detail="Challenge already answered")
    if not trial.get("challenge_sig"):
        raise HTTPException(status_code=409, detail="Challenge was issued before binding signatures; continue")
    family = challenges.get(trial["family"])
    challenge = family.generate(int(trial["seed"]), int(trial["difficulty"]))
    envelope = json.loads(trial["challenge_sig"])
    return {
        "challenge_id": trial["challenge_id"],
        "challenge_data": challenge.public,
        "delta_resp": trial["delta_resp"],
        "difficulty": challenge.difficulty,
        "difficulty_source": trial.get("difficulty_source"),
        "t_issue": trial["t_issue"],
        "window": trial["window_index"],
        "binding": envelope,
        "reissued": True,
    }


@app.post("/api/challenge/submit")
async def challenge_submit(body: ChallengeSubmitRequest, request: Request):
    limiter.check(request, "challenge_ip", "challenge_session", body.session_id)
    trial = await db.get_trial_by_challenge_id(body.challenge_id)
    if trial is None:
        raise HTTPException(status_code=404, detail="Challenge not found")

    if trial["session_id"] != body.session_id:
        raise HTTPException(status_code=403, detail="Session mismatch")

    if trial["status"] == "submitted":
        raise HTTPException(status_code=409, detail="Challenge already submitted")

    try:
        check_binding(trial, body.binding)
    except crypto.BindingError as exc:
        raise HTTPException(status_code=403, detail=f"Binding rejected: {exc}") from exc

    t_recv = time.time()
    t_issue = trial["t_issue"]
    latency = t_recv - t_issue
    delta_resp = trial["delta_resp"]

    family = challenges.get(trial["family"])
    try:
        challenge_data = storage.stored_challenge(trial)
    except storage.RebuildMismatch as exc:
        # Only possible if the generator code changed between issue and submit.
        raise HTTPException(status_code=409, detail="Challenge can no longer be verified; please continue") from exc
    correct = bool(family.verify(challenge_data, body.response, latency=latency))

    latency_fail = latency > delta_resp
    correctness_fail = not correct and not latency_fail
    passed = correct and not latency_fail
    reason = "late" if latency_fail else ("ok" if correct else "incorrect")

    verdict = crypto.sign(crypto.TYP_VERDICT, {
        "tag": trial["challenge_id"],
        "identity": trial["participant_id"],
        "window": trial["window_index"],
        "index": trial["binding_index"],
        "trial_index": trial["trial_index"],
        "family": trial["family"],
        "correct": correct,
        "passed": passed,
        "accepted": passed,
        "reason": reason,
        "latency": round(latency, 4),
        "verified_at": t_recv,
    })

    recorded = await db.submit_trial(
        challenge_id=body.challenge_id,
        t_recv=t_recv,
        latency=latency,
        correct=correct,
        passed=passed,
        latency_fail=latency_fail,
        correctness_fail=correctness_fail,
        # Verified above with the full response; never persist raw audio.
        response_raw=redact_response(body.response),
        verdict_sig=json.dumps(verdict),
    )
    if not recorded:  # lost a race against another submission of the same challenge
        raise HTTPException(status_code=409, detail="Challenge already submitted")

    return {
        "correct": correct,
        "passed": passed,
        "latency": latency,
        "latency_fail": latency_fail,
        "correctness_fail": correctness_fail,
        "accepted": passed,
        "reason": reason,
        "verdict": verdict,
    }


def check_binding(trial: Dict[str, Any], envelope: Any) -> Dict[str, Any]:
    """Verify an answer's binding (H1): the server's own signature over the
    challenge, every bound field against the issued trial, and the HMAC tag
    recomputed from identity, window and index. Raises crypto.BindingError."""
    payload = crypto.verify_envelope(envelope, crypto.TYP_CHALLENGE)
    if payload.get("tag") != trial["challenge_id"]:
        raise crypto.BindingError("binding belongs to another challenge")
    if payload.get("identity") != trial["participant_id"]:
        raise crypto.BindingError("wrong identity")
    if trial.get("window_index") is None or payload.get("window") != trial["window_index"]:
        raise crypto.BindingError("wrong window")
    if trial.get("binding_index") is None or payload.get("index") != trial["binding_index"]:
        raise crypto.BindingError("wrong index")
    try:
        expected = crypto.binding_tag(payload["identity"], payload["window"], payload["index"])
    except (TypeError, ValueError) as exc:
        raise crypto.BindingError("malformed binding fields") from exc
    if not hmac.compare_digest(expected, trial["challenge_id"]):
        raise crypto.BindingError("binding tag mismatch")
    return payload


@app.get("/api/keys")
async def signing_keys(request: Request):
    """Ed25519 public keys for verifying signed challenges and verdicts offline."""
    limiter.check(request, "read_ip")
    return {
        "keys": crypto.public_keys(),
        "signature": "Ed25519 over the canonical JSON of `payload` (sorted keys, no spaces, ASCII)",
        "envelope": {"payload": "{..., typ}", "kid": "key id", "sig": "base64url signature"},
        "types": [crypto.TYP_CHALLENGE, crypto.TYP_VERDICT],
        "binding_tag": "HMAC-SHA256(server_secret, 'hco.binding.v1' | len-prefixed identity | window | index)",
        "window_seconds": windows.WINDOW_SECONDS,
    }


@app.post("/api/session/complete")
async def session_complete(body: SessionCompleteRequest, request: Request):
    limiter.check(request, "challenge_ip", "session_complete_session", body.session_id)
    session = await db.get_session(body.session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Session not found")

    await db.complete_session(body.session_id)
    score = await db.get_session_score(body.session_id)

    result = {"score": score}
    # The Prolific completion code is only for study participants.
    if session.get("dataset", "study") == "study":
        result["completion_code"] = COMPLETION_CODE
    return result


def _elapsed(session: Dict[str, Any]) -> float:
    started = datetime.fromisoformat(session["started_at"])
    return time.time() - started.timestamp()


@app.get("/api/selftest/results/{session_id}")
async def selftest_results(session_id: str, request: Request):
    """Results of a public self-test: per family and overall accuracy, speed,
    tau_h, percentile among other completed self-tests, and the AI baseline.
    Contains no identifiers beyond the (random) session id."""
    limiter.check(request, "results_ip")
    session = await db.get_session(session_id)
    if session is None or session.get("dataset") != "public":
        raise HTTPException(status_code=404, detail="Self-test not found")
    if not session.get("completed_at"):
        if _elapsed(session) < selftest.DURATION_S:
            raise HTTPException(status_code=409, detail="Self-test still running")
        await db.complete_session(session_id)

    trials = await db.get_session_trials(session_id)
    summary = selftest.summarize(trials, session["block_order"])
    selftest.compare(summary, selftest.ai_baseline())
    others = [
        float(sum(t["difficulty"] or 1 for t in ts if t["passed"]))
        for sid, ts in (await db.public_session_trials()).items()
        if sid != session_id and selftest.is_plausible(ts)
    ]
    summary["overall"]["percentile"] = selftest.percentile(summary["overall"]["score"], others)
    summary["overall"]["peers"] = len(others)
    summary["min_peers"] = selftest.MIN_PEERS
    summary["duration_s"] = selftest.DURATION_S
    summary["nickname"] = session.get("nickname")
    summary["plausible"] = selftest.is_plausible(trials)
    return summary


@app.post("/api/selftest/nickname")
async def selftest_nickname(body: NicknameRequest, request: Request):
    """Opt in to (or out of) the daily leaderboard after a self-test."""
    limiter.check(request, "nickname_ip", "nickname_session", body.session_id)
    session = await db.get_session(body.session_id)
    if session is None or session.get("dataset") != "public":
        raise HTTPException(status_code=404, detail="Self-test not found")
    if not session.get("completed_at"):
        raise HTTPException(status_code=409, detail="Finish the test first")
    nickname = None
    if body.nickname is not None:
        try:
            nickname = leaderboard.clean_nickname(body.nickname)
        except leaderboard.NicknameError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.set_nickname(body.session_id, nickname)
    return {"nickname": nickname}


@app.get("/api/leaderboard")
async def get_leaderboard(request: Request, day: Optional[str] = None):
    """Daily leaderboard (UTC day) of self-tests whose players chose a nickname."""
    limiter.check(request, "leaderboard_ip")
    try:
        day = leaderboard.parse_day(day)
    except leaderboard.NicknameError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sessions = [s for s in await db.leaderboard_sessions(day) if selftest.is_plausible(s["trials"])]
    entries = leaderboard.rank(sessions)
    return {"day": day, "entries": entries, "ranked_by": "score"}
