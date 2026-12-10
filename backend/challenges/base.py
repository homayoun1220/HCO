"""Plugin interface for challenge families.

A family turns (seed, difficulty) into a challenge and checks answers:

    family.generate(seed, difficulty) -> Challenge(public, private, ...)
    family.verify(stored_challenge, answer, latency=...) -> bool
    family.metadata() -> dict

`generate` must be a pure function of (seed, difficulty): the same inputs give
the same challenge. The server derives the seed from the HCO binding tag
H(pk_v || window || index || nonce) (crypto.seed_from_binding_tag), so every
challenge is reproducible from stored values and bound to one identity, window
and index, while the secret per-window nonce keeps it unpredictable before
issuance.

`public` is sent to the client; `private` (the answer key) never is. The
server stores {**public, **private, "seed": ...} and passes it to `verify`.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

PublicPrivate = Tuple[Dict[str, Any], Dict[str, Any]]


@dataclass(frozen=True)
class Challenge:
    family: str
    seed: int
    difficulty: int
    delta_resp: float
    public: Dict[str, Any]
    private: Dict[str, Any] = field(default_factory=dict)

    @property
    def stored(self) -> Dict[str, Any]:
        """What the server persists and later hands to verify()."""
        return {**self.public, **self.private, "seed": str(self.seed)}


class ChallengeFamily:
    """Base class. Subclasses set the class attributes and implement build()."""

    name: str = ""
    title: str = ""
    description: str = ""
    # How the client answers: choice | text | click | audio | tap | sequence | mot | reaction
    interaction: str = "choice"
    min_difficulty: int = 1
    max_difficulty: int = 1
    default_difficulty: int = 1
    # Session modes this family may appear in: standard, speed_trial, self_test
    modes: frozenset = frozenset()
    # Deadline per difficulty level (index 0 = min_difficulty); one value = fixed.
    deadlines: Tuple[float, ...] = (10.0,)
    # Whether an API-only model can attempt it (see analysis/ai_benchmark.py)
    ai_benchmarkable: bool = True
    version: int = 1
    # What the family needs from the person (docs/ACCESSIBILITY.md):
    #   keyboard          can be answered without a pointer
    #   screen_reader     can be answered without sight (the task is not visual)
    #   color_independent no colour vision needed (with the colour-safe palette)
    #   motion_free       nothing moves (OK with reduced motion)
    #   note              why a requirement cannot be lifted
    # The defaults describe a static visual task.
    accessibility: Dict[str, Any] = {
        "keyboard": True,
        "screen_reader": False,
        "color_independent": True,
        "motion_free": True,
        "note": "Visual task: the answer depends on seeing the image.",
    }

    # --- to implement -----------------------------------------------------
    def build(self, rng: random.Random, difficulty: int) -> PublicPrivate:
        raise NotImplementedError

    def verify(self, challenge: Dict[str, Any], answer: Dict[str, Any], *, latency: Optional[float] = None) -> bool:
        raise NotImplementedError

    def reference_answer(self, challenge: Dict[str, Any]) -> Dict[str, Any]:
        """A correct answer for a stored challenge (tests and the dry-run benchmark oracle)."""
        raise NotImplementedError

    def reference_latency(self, challenge: Dict[str, Any]) -> float:
        """A plausible on-time server latency for the reference answer (tests, oracle)."""
        return float(challenge["delta_resp"]) / 2

    # --- provided ---------------------------------------------------------
    def clamp_difficulty(self, difficulty: Optional[int]) -> int:
        if difficulty is None:
            difficulty = self.default_difficulty
        return max(self.min_difficulty, min(self.max_difficulty, int(difficulty)))

    def delta_resp(self, difficulty: int) -> float:
        idx = self.clamp_difficulty(difficulty) - self.min_difficulty
        return float(self.deadlines[min(idx, len(self.deadlines) - 1)])

    def generate(self, seed: int, difficulty: Optional[int] = None) -> Challenge:
        level = self.clamp_difficulty(difficulty)
        public, private = self.build(random.Random(seed), level)
        delta = float(public.get("delta_resp", self.delta_resp(level)))
        public = {**public, "family": self.name, "difficulty": level, "delta_resp": delta}
        return Challenge(self.name, int(seed), level, delta, public, private)

    def metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "interaction": self.interaction,
            "min_difficulty": self.min_difficulty,
            "max_difficulty": self.max_difficulty,
            "default_difficulty": self.default_difficulty,
            "deadlines": list(self.deadlines),
            "modes": sorted(self.modes),
            "ai_benchmarkable": self.ai_benchmarkable,
            "version": self.version,
            "accessibility": dict(self.accessibility),
        }
