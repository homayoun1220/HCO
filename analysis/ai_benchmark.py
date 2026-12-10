#!/usr/bin/env python3
"""Benchmark AI models on the challenge families (human-vs-AI baseline).

Dry run by default: no API keys, no network. The built-in solvers are
  oracle - answers correctly through the same view/parse path (sanity check)
  random - picks a random valid-looking answer (chance level)

Live runs call paid APIs and need ALL of:
  --live
  HCO_AI_BENCHMARK_LIVE=1
  HCO_AI_MODELS="openai:<model>,anthropic:<model>,google:<model>"   (any subset)
  the matching keys: OPENAI_API_KEY, ANTHROPIC_API_KEY, GOOGLE_API_KEY (or GEMINI_API_KEY)

Results go to a NEW CSV (never overwritten; analysis/solver_results.csv is
refused). Live results: analysis/ai_benchmark_results_<UTC timestamp>.csv,
which the self-test results page reads; dry runs:
analysis/ai_benchmark_dryrun_<timestamp>.csv (ignored by the app).

Examples:
  python analysis/ai_benchmark.py                          # dry run, all families
  python analysis/ai_benchmark.py --families stroop,mot --difficulties 1,5 -n 5
  HCO_AI_BENCHMARK_LIVE=1 HCO_AI_MODELS=openai:gpt-4o python analysis/ai_benchmark.py --live -n 10
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import random
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Protocol

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import challenges  # noqa: E402
import ai_views  # noqa: E402

COLUMNS = ["run_id", "timestamp", "provider", "model", "family", "difficulty", "seed", "correct", "passed",
           "latency_s", "delta_resp", "dry_run", "error", "reply"]
PROTECTED = {(ROOT / "analysis" / "solver_results.csv").resolve()}
KEY_ENV = {"openai": ["OPENAI_API_KEY"], "anthropic": ["ANTHROPIC_API_KEY"], "google": ["GOOGLE_API_KEY", "GEMINI_API_KEY"]}
DEFAULT_MAX_CALLS = 300


class Solver(Protocol):
    provider: str
    model: str

    def answer(self, family: str, stored: dict, parts: List[ai_views.Part]) -> str: ...


# --------------------------------------------------------------------------
# dry-run solvers
# --------------------------------------------------------------------------

class OracleSolver:
    provider, model = "dry-run", "oracle"

    def answer(self, family, stored, parts):
        fam = challenges.get(family)
        return ai_views.reference_text(family, stored, fam.reference_answer(stored))


class RandomSolver:
    provider, model = "dry-run", "random"

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def answer(self, family, stored, parts):
        if family == "reasoning":
            return str(self.rng.randint(0, 100))
        if family == "visual_search":
            return f"{self.rng.uniform(0, stored['canvas']['w']):.0f},{self.rng.uniform(0, stored['canvas']['h']):.0f}"
        if family == "mot":
            picks = self.rng.sample(range(1, len(stored["frames"][-1]) + 1), stored["select"])
            return ", ".join(map(str, picks))
        if family == "sequence_memory":
            return ", ".join(str(self.rng.randint(1, 9)) for _ in stored["expected"])
        return str(self.rng.randrange(len(stored["options"])))


# --------------------------------------------------------------------------
# live solvers (imported lazily; never constructed in dry runs)
# --------------------------------------------------------------------------

@dataclass
class LiveSolver:
    provider: str
    model: str
    max_tokens: int = 64

    def __post_init__(self):
        key = next((os.environ[k] for k in KEY_ENV[self.provider] if os.environ.get(k)), None)
        if not key:
            raise SystemExit(f"Missing API key for {self.provider}: set one of {KEY_ENV[self.provider]}")
        if self.provider == "openai":
            from openai import OpenAI
            self._client = OpenAI(api_key=key)
        elif self.provider == "anthropic":
            from anthropic import Anthropic
            self._client = Anthropic(api_key=key)
        elif self.provider == "google":
            from google import genai
            self._client = genai.Client(api_key=key)
        else:
            raise SystemExit(f"Unknown provider: {self.provider}")

    def answer(self, family, stored, parts):
        if self.provider == "openai":
            content = [{"type": "text", "text": v} if k == "text" else
                       {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{v}"}} for k, v in parts]
            r = self._client.chat.completions.create(model=self.model, max_tokens=self.max_tokens,
                                                     messages=[{"role": "user", "content": content}])
            return r.choices[0].message.content or ""
        if self.provider == "anthropic":
            content = [{"type": "text", "text": v} if k == "text" else
                       {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": v}}
                       for k, v in parts]
            r = self._client.messages.create(model=self.model, max_tokens=self.max_tokens,
                                             messages=[{"role": "user", "content": content}])
            return "".join(b.text for b in r.content if getattr(b, "type", None) == "text")
        from google.genai import types
        contents = [v if k == "text" else types.Part.from_bytes(data=__import__("base64").b64decode(v),
                                                               mime_type="image/png") for k, v in parts]
        r = self._client.models.generate_content(model=self.model, contents=contents)
        return getattr(r, "text", "") or ""


def parse_models(spec: str) -> List[tuple]:
    out = []
    for item in filter(None, (s.strip() for s in spec.split(","))):
        provider, _, model = item.partition(":")
        if provider not in KEY_ENV or not model:
            raise SystemExit(f"Bad model spec {item!r}: use provider:model with provider in {sorted(KEY_ENV)}")
        out.append((provider, model))
    if not out:
        raise SystemExit("HCO_AI_MODELS is empty")
    return out


# --------------------------------------------------------------------------
# runner
# --------------------------------------------------------------------------

def benchmarkable() -> List[str]:
    return [f.name for f in challenges.families()
            if f.ai_benchmarkable and f.name in ai_views.VIEWS and "self_test" in f.modes]


def seed_for(run_seed: str, family: str, difficulty: int, i: int) -> int:
    h = hashlib.sha3_256(f"{run_seed}|{family}|{difficulty}|{i}".encode()).hexdigest()
    return int(h[:16], 16)


def _call(fn: Callable[[], str], timeout: float):
    pool = ThreadPoolExecutor(max_workers=1)
    start = time.perf_counter()
    fut = pool.submit(fn)
    try:
        return fut.result(timeout=timeout), time.perf_counter() - start, ""
    except FuturesTimeout:
        return "", time.perf_counter() - start, "timeout"
    except Exception as exc:  # API errors are results, not crashes
        return "", time.perf_counter() - start, f"{type(exc).__name__}: {exc}"[:200]
    finally:
        pool.shutdown(wait=False)


def run_one(solver: Solver, family: str, difficulty: int, seed: int, dry_run: bool, timeout: float) -> Dict:
    fam = challenges.get(family)
    ch = fam.generate(seed, difficulty)
    stored = ch.stored
    parts = ai_views.VIEWS[family](ch.public)
    reply, latency, error = _call(lambda: solver.answer(family, stored, parts), timeout)
    answer = ai_views.parse(family, reply, stored)
    correct = bool(fam.verify(stored, answer, latency=latency)) if not error else False
    return {
        "provider": solver.provider, "model": solver.model, "family": family, "difficulty": difficulty,
        "seed": str(seed), "correct": int(correct), "passed": int(correct and latency <= ch.delta_resp),
        "latency_s": round(latency, 4), "delta_resp": ch.delta_resp, "dry_run": int(dry_run),
        "error": error, "reply": (reply or "")[:80].replace("\n", " "),
    }


def output_path(arg: Optional[str], dry_run: bool) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = Path(arg) if arg else ROOT / "analysis" / f"ai_benchmark_{'dryrun' if dry_run else 'results'}_{stamp}.csv"
    if path.resolve() in PROTECTED:
        raise SystemExit(f"Refusing to write to {path}: collected data")
    if path.exists():
        raise SystemExit(f"Refusing to overwrite existing file {path}")
    return path


def build_solvers(args) -> List[Solver]:
    if not args.live:
        names = [s.strip() for s in args.solvers.split(",") if s.strip()]
        table = {"oracle": OracleSolver, "random": lambda: RandomSolver(args.seed_int)}
        unknown = set(names) - set(table)
        if unknown:
            raise SystemExit(f"Unknown dry-run solver(s): {sorted(unknown)}")
        return [table[n]() for n in names]
    if os.environ.get("HCO_AI_BENCHMARK_LIVE") != "1":
        raise SystemExit("--live needs HCO_AI_BENCHMARK_LIVE=1 (live runs call paid APIs)")
    return [LiveSolver(p, m) for p, m in parse_models(os.environ.get("HCO_AI_MODELS", ""))]


def main(argv: Optional[List[str]] = None, solvers: Optional[List[Solver]] = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--families", default=",".join(benchmarkable()))
    ap.add_argument("--difficulties", default="1,3,5")
    ap.add_argument("-n", "--trials", type=int, default=5, help="trials per family and difficulty")
    ap.add_argument("--solvers", default="oracle,random", help="dry-run solvers")
    ap.add_argument("--live", action="store_true", help="call real model APIs (see module docstring)")
    ap.add_argument("--max-calls", type=int, default=DEFAULT_MAX_CALLS, help="safety cap on live API calls")
    ap.add_argument("--timeout", type=float, default=60.0, help="seconds per model call")
    ap.add_argument("--seed", default="hco-ai-benchmark-v1", help="run seed (challenges are reproducible)")
    ap.add_argument("--output")
    args = ap.parse_args(argv)
    args.seed_int = int(hashlib.sha3_256(args.seed.encode()).hexdigest()[:8], 16)

    families = [f.strip() for f in args.families.split(",") if f.strip()]
    for f in families:
        if f not in benchmarkable():
            raise SystemExit(f"Not benchmarkable: {f} (choose from {benchmarkable()})")
    difficulties = [int(d) for d in args.difficulties.split(",")]
    solvers = solvers if solvers is not None else build_solvers(args)
    dry_run = not args.live
    planned = len(solvers) * len(families) * len(difficulties) * args.trials
    if args.live and planned > args.max_calls:
        raise SystemExit(f"{planned} calls planned, above --max-calls {args.max_calls}")
    path = output_path(args.output, dry_run)
    run_id = uuid.uuid4().hex[:12]
    print(f"{'LIVE' if args.live else 'dry run'}: {planned} trials -> {path}")

    with open(path, "x", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        for solver in solvers:
            for family in families:
                fam = challenges.get(family)
                for d in difficulties:
                    d = fam.clamp_difficulty(d)
                    for i in range(args.trials):
                        row = run_one(solver, family, d, seed_for(args.seed, family, d, i), dry_run, args.timeout)
                        row.update(run_id=run_id, timestamp=datetime.now(timezone.utc).isoformat())
                        writer.writerow(row)
            fh.flush()
    summarize(path)
    return path


def summarize(path: Path) -> None:
    rows = list(csv.DictReader(open(path)))
    groups: Dict[tuple, List[dict]] = {}
    for r in rows:
        groups.setdefault((r["model"], r["family"]), []).append(r)
    print(f"{'model':<28}{'family':<18}{'n':>4}{'pass%':>8}{'lat s':>8}")
    for (model, family), rs in sorted(groups.items()):
        passed = [r for r in rs if r["passed"] == "1"]
        lat = sum(float(r["latency_s"]) for r in passed) / len(passed) if passed else float("nan")
        print(f"{model:<28}{family:<18}{len(rs):>4}{100 * len(passed) / len(rs):>7.0f}%{lat:>8.2f}")


if __name__ == "__main__":
    main()
