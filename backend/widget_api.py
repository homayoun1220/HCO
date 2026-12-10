"""Backend of the embeddable widget (mounted under /v1/widget).

The widget page (/embed, served by the HCO frontend inside an iframe) calls
these endpoints with the embedding site's public *site key* and the parent
page's origin. The origin must be on the client's allow-list; the widget
then delivers the attestation to the parent with
postMessage(targetOrigin=origin), so a page on another origin never gets it.

The end user's IP (as seen by HCO) and the widget's session id are the
participation channels: each may activate at most HCO_CHANNEL_CAP identities
per window (docs/PARTICIPATION.md).
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import api_keys
import challenges
import participation
import public_api
import windows
from ratelimit import limiter

router = APIRouter(prefix="/widget", tags=["widget"])

DEFAULT_WIDGET_FAMILIES = "odd_one_out,shape_count,visual_search,reasoning"


def widget_families() -> List[str]:
    configured = os.environ.get("HCO_WIDGET_FAMILIES", DEFAULT_WIDGET_FAMILIES)
    allowed = set(public_api.public_families())
    return [f for f in (x.strip() for x in configured.split(",")) if f in allowed]


class WidgetContext(BaseModel):
    site_key: str = Field(..., max_length=64)
    origin: str = Field(..., max_length=300, description="Origin of the page embedding the widget.")


class WidgetChallengeRequest(WidgetContext):
    identity: str = Field(..., pattern=public_api.IDENTITY_PATTERN)
    session: str = Field(..., min_length=8, max_length=128, description="Random id of this widget instance.")
    family: Optional[str] = None


class WidgetAnswerRequest(WidgetContext):
    response: Dict[str, Any]
    binding: Dict[str, Any]


async def _site(request: Request, site_key: str, origin: str) -> Dict[str, Any]:
    limiter.check(request, "widget_ip")
    client = await api_keys.by_site_key(site_key)
    if client is None:
        raise HTTPException(status_code=401, detail="Unknown site key")
    try:
        normalized = api_keys.normalize_origin(origin)
    except ValueError:
        raise HTTPException(status_code=403, detail="Origin not allowed") from None
    if normalized not in client["allowed_origins"]:
        raise HTTPException(status_code=403, detail="Origin not allowed")
    return {**client, "origin": normalized}


@router.get("/config", summary="Check a site key and origin; widget settings")
async def widget_config(site_key: str, origin: str, request: Request):
    site = await _site(request, site_key, origin)
    w = windows.current_window()
    return {"site": site["name"], "origin": site["origin"], "families": widget_families(),
            "window": w, **participation.config.as_dict()}


@router.post("/challenges", status_code=201, summary="Issue a challenge from the widget")
async def widget_challenge(body: WidgetChallengeRequest, request: Request):
    site = await _site(request, body.site_key, body.origin)
    families = widget_families()
    if not families:
        raise HTTPException(status_code=503, detail="No widget families configured")
    if body.family and body.family not in families:
        raise HTTPException(status_code=422, detail="Family not available in the widget")
    limiter.check(request, None, "v1_identity", f"{site['client_id']}:{body.identity}")
    channel = {"ip": limiter.client_ip(request), "session": body.session}
    issued = await public_api.issue_for(site["client_id"], body.identity, body.family, None, channel, allowed=families)
    issued["interaction"] = challenges.get(issued["family"]).interaction
    return issued


@router.post("/challenges/{challenge_id}/answer", summary="Answer from the widget; attestation when active")
async def widget_answer(challenge_id: str, body: WidgetAnswerRequest, request: Request):
    site = await _site(request, body.site_key, body.origin)
    _late, result = await public_api.answer_for(site["client_id"], challenge_id, body.response, body.binding)
    out = {k: result[k] for k in ("accepted", "reason", "window_status")}
    if result["window_status"]["active"]:
        out["attestation"] = await public_api.attest(site["client_id"], result["verdict"]["payload"]["identity"],
                                                     result["window_status"]["window"])
    return out
