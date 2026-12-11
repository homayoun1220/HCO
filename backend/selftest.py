"""Public "Test yourself" mode: schedule, scoring and the human-vs-AI comparison.

A self-test is a 3-minute session mixing families. The schedule is fixed
at session start (stored as the session's block_order) and the server
enforces it, so a client cannot pick its favourite family. Difficulty
adapts per family (challenges.staircase).
"""

import csv
import math
import os
import random
from glob import glob
from typing import Any, Dict, Iterable, List, Optional

import challenges
import solver_baseline

# Overridable for local development and screenshots only.
DURATION_S = int(os.environ.get("HCO_SELFTEST_SECONDS", "180"))
GRACE_S = 2.0  # network slack for the last issue request
FAMILIES_PER_SESSION = 5
SCHEDULE_LENGTH = 120  # more than anyone can finish in 3 minutes
ANCHOR_FAMILY = "reasoning"  # always included: it has the published solver baseline
MIN_PEERS = 10  # fewer completed sessions than this: no percentile

# Plausibility screen for public rankings. Below ~250 ms nobody can see a
# stimulus, decide and respond through a browser round trip; a session with
# many passes that fast is almost certainly scripted (the client-rendered
# families expose their answers to code that reads the payload). Such
# sessions still get their own results page, but are kept out of the
# leaderboard, other people's percentiles and the admin human-vs-AI gap.
MIN_HUMAN_LATENCY_S = 0.25
MAX_FAST_SHARE = 0.2

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AI_RESULTS_GLOB = os.environ.get(
    "HCO_AI_BENCHMARK_GLOB", os.path.join(ROOT, "analysis", "ai_benchmark_results*.csv")
)


# Accessibility options of a self-test session -> requirement a family must meet.
ACCESSIBILITY_REQUIREMENTS = {
    "reduced_motion": "motion_free",
    "color_safe": "color_independent",
    "screen_reader": "screen_reader",
    "keyboard": "keyboard",
}


def excluded_families(options: Optional[Dict[str, Any]]) -> List[str]:
    """Self-test families that do not meet the person's accessibility needs."""
    needs = [req for opt, req in ACCESSIBILITY_REQUIREMENTS.items() if (options or {}).get(opt)]
    return sorted(
        f for f in challenges.for_mode("self_test")
        if not all(challenges.get(f).accessibility.get(req, False) for req in needs)
    )


def make_schedule(rng: random.Random, exclude: Iterable[str] = ()) -> List[str]:
    excluded = set(exclude)
    pool = [f for f in challenges.for_mode("self_test") if f != ANCHOR_FAMILY and f not in excluded]
    chosen = [ANCHOR_FAMILY] + rng.sample(pool, min(len(pool), FAMILIES_PER_SESSION - 1))
    schedule: List[str] = []
    while len(schedule) < SCHEDULE_LENGTH:
        block = list(chosen)
        rng.shuffle(block)
        if len(block) > 1 and schedule and block[0] == schedule[-1]:  # no family twice in a row
            block[0], block[-1] = block[-1], block[0]
        schedule.extend(block)
    return schedule[:SCHEDULE_LENGTH]


def tau_h(delta_resp: float, latency: float) -> int:
    """Valid responses per deadline window: floor(delta_resp / latency)."""
    return int(math.floor(delta_resp / latency)) if latency > 0 else 0


def summarize(trials: List[Dict[str, Any]], schedule: List[str]) -> Dict[str, Any]:
    """Per-family and overall results of one session's submitted trials."""
    families: Dict[str, Dict[str, Any]] = {}
    order = list(dict.fromkeys(schedule))
    for name in order:
        rows = [t for t in trials if t["family"] == name]
        passed = [t for t in rows if t["passed"]]
        fam: Dict[str, Any] = {
            "family": name,
            "trials": len(rows),
            "passed": len(passed),
            "accuracy": round(len(passed) / len(rows), 3) if rows else None,
            "max_difficulty": max((t["difficulty"] or 1 for t in passed), default=None),
            "mean_pass_latency": None,
            "tau_h": None,
        }
        if passed:
            lat = sum(t["latency"] for t in passed) / len(passed)
            delta = sum(t["delta_resp"] for t in passed) / len(passed)
            fam["mean_pass_latency"] = round(lat, 3)
            fam["mean_delta_resp"] = round(delta, 3)
            fam["tau_h"] = tau_h(delta, lat)
        families[name] = fam

    passed = [t for t in trials if t["passed"]]
    overall: Dict[str, Any] = {
        "trials": len(trials),
        "passed": len(passed),
        "accuracy": round(len(passed) / len(trials), 3) if trials else None,
        "score": int(sum(t["difficulty"] or 1 for t in passed)),
        "passed_per_minute": round(len(passed) / (DURATION_S / 60), 2),
        "tau_h": None,
    }
    if passed:
        # pooled: total deadline time of passed trials / total time spent on them
        overall["tau_h"] = tau_h(sum(t["delta_resp"] for t in passed), sum(t["latency"] for t in passed))
    return {"families": [families[n] for n in order], "overall": overall}


def is_plausible(trials: List[Dict[str, Any]]) -> bool:
    passed = [t for t in trials if t["passed"]]
    if not passed:
        return True
    fast = sum(t["latency"] < MIN_HUMAN_LATENCY_S for t in passed)
    return fast / len(passed) <= MAX_FAST_SHARE


def percentile(score: float, others: List[float]) -> Optional[float]:
    """Share of other sessions scoring below (ties count half), in percent."""
    if len(others) < MIN_PEERS:
        return None
    below = sum(o < score for o in others)
    ties = sum(o == score for o in others)
    return round(100 * (below + 0.5 * ties) / len(others), 1)


def _ai_benchmark_rows() -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for path in sorted(glob(AI_RESULTS_GLOB)):
        with open(path, newline="") as fh:
            rows.extend(r for r in csv.DictReader(fh) if r.get("dry_run", "").lower() not in ("1", "true"))
    return rows


def ai_baseline() -> Dict[str, Dict[str, Any]]:
    """Strongest AI per family: the published solver benchmark for v1
    families, plus live runs of analysis/ai_benchmark.py when present.
    Dry-run rows are ignored. Families without data are absent."""
    out: Dict[str, Dict[str, Any]] = {}
    base = solver_baseline.load_baseline()
    for name, fam in (base.get("families") or {}).items():
        s = fam.get("strongest")
        if s:
            out[name] = {
                "model": s["solver"],
                "accuracy": s["success_rate"],
                "mean_pass_latency": s["mean_pass_latency"],
                "tau_h": s["auto_tau_h"],
                "source": "solver_benchmark",
            }

    groups: Dict[tuple, List[Dict[str, str]]] = {}
    for r in _ai_benchmark_rows():
        groups.setdefault((r["family"], r["model"]), []).append(r)
    for (family, model), rows in groups.items():
        ok = [r for r in rows if r.get("passed") in ("1", "True", "true")]
        if not ok:
            continue
        lat = sum(float(r["latency_s"]) for r in ok) / len(ok)
        delta = sum(float(r["delta_resp"]) for r in ok) / len(ok)
        entry = {
            "model": model,
            "accuracy": round(len(ok) / len(rows), 3),
            "mean_pass_latency": round(lat, 3),
            "tau_h": tau_h(delta, lat),
            "source": "ai_benchmark",
        }
        best = out.get(family)
        if best is None or (entry["tau_h"], entry["accuracy"]) > (best["tau_h"], best["accuracy"]):
            out[family] = entry
    return out


def compare(summary: Dict[str, Any], ai: Dict[str, Dict[str, Any]]) -> None:
    """Annotate each family with the AI baseline and who wins on tau_h."""
    for fam in summary["families"]:
        a = ai.get(fam["family"])
        fam["ai"] = a
        if a is None or fam["tau_h"] is None:
            fam["human_ahead"] = None
        else:
            fam["human_ahead"] = fam["tau_h"] > a["tau_h"]
