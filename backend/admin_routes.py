"""Admin dashboard API routes."""

import time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

import api_keys
import challenges
import db
import leaderboard
import participation
import selftest
from ratelimit import limiter
from admin_analytics import build_analytics_report, build_speed_trial_report
from admin_auth import admin_configured, issue_token, require_admin, verify_password

router = APIRouter(prefix="/api/admin", tags=["admin"])

TOTAL_TRIALS = 20
ACTIVE_WINDOW_SECONDS = 900  # 15 minutes


class AdminLoginRequest(BaseModel):
    password: str


@router.post("/login")
async def admin_login(body: AdminLoginRequest, request: Request):
    limiter.check(request, "admin_login_ip")
    if not admin_configured():
        raise HTTPException(status_code=503, detail="Admin access is not configured")
    if not verify_password(body.password):
        raise HTTPException(status_code=401, detail="Invalid password")
    return {"token": issue_token(), "expires_in": None}


@router.get("/stats")
async def admin_stats(_: None = Depends(require_admin)):
    return await db.get_admin_stats(active_window_seconds=ACTIVE_WINDOW_SECONDS)


@router.get("/sessions")
async def admin_sessions(_: None = Depends(require_admin)):
    return {"sessions": await db.get_admin_sessions(total_trials=TOTAL_TRIALS)}


@router.get("/export")
async def admin_export(
    clean: bool = Query(False, description="Only completed sessions with exactly 20 trials"),
    _: None = Depends(require_admin),
):
    csv_data = await db.export_trials_csv(clean_only=clean)
    filename = "trials_clean.csv" if clean else "trials_export.csv"
    return PlainTextResponse(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@router.get("/analytics")
async def admin_analytics(_: None = Depends(require_admin)):
    return await build_analytics_report()


@router.get("/speed-trials")
async def admin_speed_trials(_: None = Depends(require_admin)):
    return await build_speed_trial_report()


@router.get("/health")
async def admin_health(_: None = Depends(require_admin)):
    return {"status": "ok", "timestamp": time.time(), "service": "hco-backend"}


@router.get("/human-ai-gap")
async def admin_human_ai_gap(_: None = Depends(require_admin)):
    """Per family: human throughput in public self-tests vs the best AI result."""
    trials = await db.public_trials()
    by_session = {}
    for t in trials:
        by_session.setdefault(t["session_id"], []).append(t)
    excluded = sum(not selftest.is_plausible(ts) for ts in by_session.values())
    return {
        "families": leaderboard.human_ai_gap(trials, selftest.ai_baseline(), challenges.for_mode("self_test")),
        "excluded_sessions": excluded,
        "source": "public self-test sessions (completed); AI: solver benchmark + live ai_benchmark runs",
    }


@router.get("/leaderboard")
async def admin_leaderboard(day: Optional[str] = None, _: None = Depends(require_admin)):
    """Leaderboard sessions with their ids, for moderation."""
    try:
        day = leaderboard.parse_day(day)
    except leaderboard.NicknameError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    sessions = await db.leaderboard_sessions(day)
    return {"day": day, "sessions": [{"session_id": s["session_id"], "nickname": s["nickname"]} for s in sessions]}


@router.delete("/nickname/{session_id}")
async def admin_remove_nickname(session_id: str, _: None = Depends(require_admin)):
    """Moderation: remove a nickname (the session's results are kept)."""
    await db.set_nickname(session_id, None)
    return {"removed": True}


class ApiClientCreate(BaseModel):
    name: str
    allowed_origins: List[str] = []


class ApiClientOrigins(BaseModel):
    allowed_origins: List[str]


@router.post("/api-clients", status_code=201)
async def admin_create_api_client(body: ApiClientCreate, _: None = Depends(require_admin)):
    """Create a /v1 API client. The key is returned once and stored only hashed."""
    name = body.name.strip()
    if not 1 <= len(name) <= 100:
        raise HTTPException(status_code=422, detail="Name must be 1-100 characters")
    try:
        return await api_keys.create_client(name, body.allowed_origins)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.put("/api-clients/{client_id}/origins")
async def admin_set_api_client_origins(client_id: str, body: ApiClientOrigins, _: None = Depends(require_admin)):
    """Origins allowed to embed the widget with this client's site key."""
    try:
        origins = await api_keys.set_origins(client_id, body.allowed_origins)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if origins is None:
        raise HTTPException(status_code=404, detail="Unknown client")
    return {"client_id": client_id, "allowed_origins": origins}


@router.get("/api-clients")
async def admin_list_api_clients(_: None = Depends(require_admin)):
    return {"clients": await api_keys.list_clients()}


@router.post("/api-clients/{client_id}/revoke")
async def admin_revoke_api_client(client_id: str, _: None = Depends(require_admin)):
    if not await api_keys.revoke_client(client_id):
        raise HTTPException(status_code=404, detail="Unknown or already revoked client")
    return {"revoked": client_id}


@router.get("/participation")
async def admin_participation(
    windows: int = Query(24, ge=1, le=24 * 31),
    client_id: Optional[str] = None,
    _: None = Depends(require_admin),
):
    """/v1 participation per window: active identities (identity-windows
    held), attempts, passes, channel-cap refusals and channel load."""
    return await participation.metrics(windows, client_id)
