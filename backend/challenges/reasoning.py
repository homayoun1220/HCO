"""Reasoning challenge generator — numeric sequence completion."""

import random
from typing import Any, Dict, Optional, Tuple

from challenges.base import ChallengeFamily
from challenges.registry import register

SEQUENCE_TYPES = ["arithmetic", "geometric", "fibonacci", "square"]


def generate_challenge(seed: Optional[int] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Generate a numeric sequence challenge (deterministic for a given seed)."""
    return _build(random.Random(seed))


def _build(rng: random.Random) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    seq_type = rng.choice(SEQUENCE_TYPES)

    if seq_type == "arithmetic":
        a = rng.randint(1, 20)
        d = rng.randint(2, 8)
        sequence = [a, a + d, a + 2 * d, a + 3 * d]
        correct_answer = a + 4 * d
    elif seq_type == "geometric":
        a = rng.randint(2, 5)
        r = rng.randint(2, 4)
        sequence = [a, a * r, a * r**2, a * r**3]
        correct_answer = a * r**4
    elif seq_type == "fibonacci":
        a = rng.randint(1, 8)
        b = rng.randint(1, 8)
        # Each term is the sum of the previous two:
        # a, b, a+b, a+2b -> next = (a+b) + (a+2b) = 2a+3b
        sequence = [a, b, a + b, a + 2 * b]
        correct_answer = 2 * a + 3 * b
    else:  # square
        start = rng.randint(1, 5)
        sequence = [
            start**2,
            (start + 1) ** 2,
            (start + 2) ** 2,
            (start + 3) ** 2,
        ]
        correct_answer = (start + 4) ** 2

    public = {
        "sequence": sequence,
        "sequence_type": seq_type,
        "delta_resp": 12.0,
    }
    private = {"correct_answer": correct_answer}
    return public, private


def verify_response(challenge: Dict[str, Any], response: Dict[str, Any]) -> bool:
    try:
        return int(response.get("answer", "")) == challenge.get("correct_answer")
    except (ValueError, TypeError):
        return False


@register
class ReasoningFamily(ChallengeFamily):
    name = "reasoning"
    accessibility = {'keyboard': True, 'screen_reader': True, 'color_independent': True, 'motion_free': True, 'note': 'Text task: numbers can be read aloud by a screen reader and typed.'}
    title = "Number sequences"
    description = "Type the next number in a short sequence."
    interaction = "text"
    modes = frozenset({"standard", "speed_trial", "self_test"})
    deadlines = (12.0,)

    def build(self, rng, difficulty):
        return _build(rng)

    def verify(self, challenge, answer, *, latency=None):
        return verify_response(challenge, answer)

    def reference_answer(self, challenge):
        return {"answer": str(challenge["correct_answer"])}
