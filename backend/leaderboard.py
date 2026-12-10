"""Optional anonymous nicknames, the daily self-test leaderboard, and the
per-family human-vs-AI gap for the admin view."""

import os
import re
import statistics
import unicodedata
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import selftest

NICK_MIN, NICK_MAX = 2, 20
_NICK_RE = re.compile(r"^[\w][\w .\-]*$")
_RESERVED = {"admin", "administrator", "moderator", "hco", "anthropic", "openai", "ai", "bot"}
TOP_N = 50


class NicknameError(ValueError):
    pass


def _blocklist() -> List[str]:
    return [w.strip().lower() for w in os.environ.get("HCO_NICKNAME_BLOCKLIST", "").split(",") if w.strip()]


def clean_nickname(raw: Any) -> str:
    """Validated nickname, or NicknameError. Letters, digits, space, _ . -;
    no links or e-mail addresses; optional blocklist from the environment."""
    if not isinstance(raw, str):
        raise NicknameError("Nickname must be text")
    nick = unicodedata.normalize("NFKC", raw).strip()
    nick = re.sub(r"\s+", " ", nick)
    if not NICK_MIN <= len(nick) <= NICK_MAX:
        raise NicknameError(f"Use {NICK_MIN}-{NICK_MAX} characters")
    if not _NICK_RE.match(nick):
        raise NicknameError("Use letters, numbers, spaces, _ . or -")
    low = nick.lower()
    if re.search(r"(https?|www\.|\.(com|net|org|io|xyz)\b)", low):
        raise NicknameError("No links")
    if low in _RESERVED or any(w in low for w in _blocklist()):
        raise NicknameError("Please choose another nickname")
    return nick


def parse_day(day: Optional[str]) -> str:
    if not day:
        return datetime.now(timezone.utc).date().isoformat()
    try:
        return datetime.strptime(day, "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise NicknameError("day must be YYYY-MM-DD") from exc


def rank(sessions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """sessions: {nickname, trials: [...], schedule: [...]}. Best session per
    nickname (case-insensitive), ranked by score, then tau_h, then accuracy."""
    best: Dict[str, Dict[str, Any]] = {}
    for s in sessions:
        o = selftest.summarize(s["trials"], s["schedule"])["overall"]
        entry = {
            "nickname": s["nickname"],
            "score": o["score"],
            "passed_per_minute": o["passed_per_minute"],
            "tau_h": o["tau_h"],
            "accuracy": o["accuracy"],
        }
        key = s["nickname"].casefold()
        if key not in best or _order(entry) > _order(best[key]):
            best[key] = entry
    ranked = sorted(best.values(), key=_order, reverse=True)[:TOP_N]
    for i, e in enumerate(ranked, 1):
        e["rank"] = i
    return ranked


def _order(e):
    return (e["score"], e["tau_h"] or 0, e["accuracy"] or 0)


def human_ai_gap(trials: List[Dict[str, Any]], ai: Dict[str, Dict[str, Any]],
                 families: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Per family: human throughput from public self-test trials vs the best AI.

    Human tau_h per session = floor(mean delta / mean pass latency) of that
    session's passed trials; the family figure is the median over sessions
    (and the pooled value over all passed trials, for reference). Sessions
    failing the plausibility screen (selftest.is_plausible) are left out.
    """
    by_session: Dict[str, List[Dict[str, Any]]] = {}
    for t in trials:
        by_session.setdefault(t["session_id"], []).append(t)
    excluded = {sid for sid, ts in by_session.items() if not selftest.is_plausible(ts)}
    trials = [t for t in trials if t["session_id"] not in excluded]
    if families is not None:
        ai = {k: v for k, v in ai.items() if k in families}
    by_family: Dict[str, List[Dict[str, Any]]] = {}
    for t in trials:
        by_family.setdefault(t["family"], []).append(t)
    out = []
    for family in sorted(set(by_family) | set(ai)):
        rows = by_family.get(family, [])
        passed = [t for t in rows if t["passed"]]
        sessions: Dict[str, List[Dict[str, Any]]] = {}
        for t in passed:
            sessions.setdefault(t["session_id"], []).append(t)
        per_session = [
            selftest.tau_h(sum(t["delta_resp"] for t in ts) / len(ts), sum(t["latency"] for t in ts) / len(ts))
            for ts in sessions.values()
        ]
        levels = {}
        for d in sorted({t["difficulty"] or 1 for t in rows}):
            lr = [t for t in rows if (t["difficulty"] or 1) == d]
            lp = [t for t in lr if t["passed"]]
            levels[str(d)] = {
                "trials": len(lr),
                "accuracy": round(len(lp) / len(lr), 3),
                "mean_pass_latency": round(sum(t["latency"] for t in lp) / len(lp), 3) if lp else None,
            }
        human_tau = statistics.median(per_session) if per_session else None
        a = ai.get(family)
        entry = {
            "family": family,
            "sessions": len({t["session_id"] for t in rows}),
            "trials": len(rows),
            "accuracy": round(len(passed) / len(rows), 3) if rows else None,
            "mean_pass_latency": round(sum(t["latency"] for t in passed) / len(passed), 3) if passed else None,
            "human_tau_h_median": human_tau,
            "human_tau_h_pooled": selftest.tau_h(sum(t["delta_resp"] for t in passed),
                                                 sum(t["latency"] for t in passed)) if passed else None,
            "by_difficulty": levels,
            "ai": a,
            "gap": None,
            "ratio": None,
        }
        if a is not None and human_tau is not None:
            entry["gap"] = round(human_tau - a["tau_h"], 2)
            entry["ratio"] = round(human_tau / a["tau_h"], 2) if a["tau_h"] else None
        out.append(entry)
    out.sort(key=lambda e: (e["gap"] is None, -(e["gap"] or 0)))
    return out
