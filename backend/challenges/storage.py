"""Seed-only storage for plugin challenges.

Self-test and lab trials do not store the challenge payload (images, MOT
frames, ...). They store the seed and difficulty (trials.seed,
trials.difficulty) and this small marker in trials.challenge_data:

    {"storage": "seed", "family_version": 1, "sha256": "<fingerprint>"}

The challenge is rebuilt with family.generate(seed, difficulty) when it is
needed (verification at submit time, analysis). The fingerprint covers the
complete challenge (public and private data); a rebuild whose fingerprint or
family version differs raises RebuildMismatch instead of silently verifying
against a different challenge (e.g. after a generator or Pillow change).

Study sessions keep storing the full payload.
"""

import hashlib
import json
from typing import Any, Dict, Optional

import challenges

SEED_ONLY_DATASETS = frozenset({"public", "lab"})


class RebuildMismatch(RuntimeError):
    pass


def fingerprint(stored: Dict[str, Any]) -> str:
    canonical = json.dumps(stored, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


def marker(family: str, stored: Dict[str, Any]) -> Dict[str, Any]:
    return {"storage": "seed", "family_version": challenges.get(family).version, "sha256": fingerprint(stored)}


def is_seed_only(challenge_data: Optional[Dict[str, Any]]) -> bool:
    return isinstance(challenge_data, dict) and challenge_data.get("storage") == "seed"


def rebuild(family: str, seed: Any, difficulty: Any, mark: Dict[str, Any]) -> Dict[str, Any]:
    """The stored challenge, regenerated from its seed and checked against the marker."""
    fam = challenges.get(family)
    if mark.get("family_version") != fam.version:
        raise RebuildMismatch(f"{family}: stored version {mark.get('family_version')}, code version {fam.version}")
    stored = fam.generate(int(seed), int(difficulty)).stored
    if fingerprint(stored) != mark.get("sha256"):
        raise RebuildMismatch(f"{family}: rebuilt challenge differs from the one issued (seed {seed})")
    return stored


def stored_challenge(trial: Dict[str, Any]) -> Dict[str, Any]:
    """Challenge data of a trial row (dict with family, seed, difficulty,
    challenge_data), whether stored in full or seed-only."""
    data = trial["challenge_data"]
    if is_seed_only(data):
        return rebuild(trial["family"], trial["seed"], trial["difficulty"], data)
    return data
