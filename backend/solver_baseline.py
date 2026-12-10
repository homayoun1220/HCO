"""Automated-solver baseline, computed from analysis/solver_results.csv.

Replaces the hard-coded numbers that were copied from hco.tex Table 2.

The backend image only contains backend/, so the computed result is bundled
as solver_baseline.json. Regenerate it whenever the CSV changes:

    python solver_baseline.py ../analysis/solver_results.csv --write

backend/tests check that the bundled JSON matches the CSV. Set
HCO_SOLVER_RESULTS_CSV to compute from a CSV at runtime instead.

auto_tau_h uses the same formula as the human Speed Trial measure
(db.get_speed_trial_stats): floor(delta_resp / mean latency of passed trials).
"""

import argparse
import csv
import json
import math
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

BUNDLED_JSON = Path(__file__).resolve().parent / "solver_baseline.json"
DEFAULT_CSV = Path(__file__).resolve().parent.parent / "analysis" / "solver_results.csv"

# Deadlines the benchmark ran under; they equal the challenge generators'
# delta_resp (checked in tests).
DELTA_RESP = {"perceptual": 8.0, "reasoning": 12.0}


def _is_true(value: str) -> bool:
    return str(value).strip().lower() == "true"


def _mean(values: List[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def compute_baseline(csv_path) -> Dict[str, Any]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    groups: Dict[str, Dict[str, List[Dict[str, str]]]] = {}
    for row in rows:
        groups.setdefault(row["family"], {}).setdefault(row["solver"], []).append(row)

    families: Dict[str, Any] = {}
    for family in sorted(groups):
        delta = DELTA_RESP.get(family)
        solvers = []
        for solver in sorted(groups[family]):
            trials = groups[family][solver]
            latencies = [float(r["latency"]) for r in trials]
            passed = [float(r["latency"]) for r in trials if _is_true(r["passed"])]
            mean_pass = _mean(passed)
            solvers.append(
                {
                    "solver": solver,
                    "n": len(trials),
                    "success_rate": round(len(passed) / len(trials), 3),
                    "mean_latency": round(_mean(latencies), 3),
                    "mean_pass_latency": round(mean_pass, 3),
                    "auto_tau_h": math.floor(delta / mean_pass) if delta and mean_pass > 0 else 0,
                }
            )
        strongest = max(solvers, key=lambda s: (s["auto_tau_h"], s["success_rate"]))
        families[family] = {"delta_resp": delta, "solvers": solvers, "strongest": strongest}

    return {
        "source": "analysis/solver_results.csv",
        "trials": len(rows),
        "tau_h_formula": "floor(delta_resp / mean latency of passed trials)",
        "families": families,
    }


@lru_cache(maxsize=1)
def load_baseline() -> Dict[str, Any]:
    csv_override = os.environ.get("HCO_SOLVER_RESULTS_CSV", "").strip()
    if csv_override:
        return compute_baseline(csv_override)
    with open(BUNDLED_JSON, encoding="utf-8") as f:
        return json.load(f)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compute the solver baseline from solver_results.csv")
    parser.add_argument("csv", nargs="?", default=str(DEFAULT_CSV))
    parser.add_argument("--write", action="store_true", help=f"write {BUNDLED_JSON.name}")
    args = parser.parse_args()
    text = json.dumps(compute_baseline(args.csv), indent=2) + "\n"
    if args.write:
        BUNDLED_JSON.write_text(text, encoding="utf-8")
        print(f"Wrote {BUNDLED_JSON}")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
