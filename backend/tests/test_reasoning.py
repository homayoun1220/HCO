"""Reasoning challenges: the answer key must match an independent computation.

The expected next term is derived from the visible sequence alone, using the
rule for each sequence type, so a wrong key in the generator cannot hide here.
"""

import math

import pytest

from challenges import reasoning

SEQUENCE_TYPES = ["arithmetic", "geometric", "fibonacci", "square"]


def _independent_next(seq_type, seq):
    if seq_type == "arithmetic":
        d = seq[1] - seq[0]
        assert all(seq[i + 1] - seq[i] == d for i in range(3))
        return seq[3] + d
    if seq_type == "geometric":
        assert all(seq[i + 1] % seq[i] == 0 for i in range(3))
        r = seq[1] // seq[0]
        assert all(seq[i + 1] == seq[i] * r for i in range(3))
        return seq[3] * r
    if seq_type == "fibonacci":
        assert seq[2] == seq[0] + seq[1]
        assert seq[3] == seq[1] + seq[2]
        return seq[2] + seq[3]
    if seq_type == "square":
        roots = [math.isqrt(v) for v in seq]
        assert all(r * r == v for r, v in zip(roots, seq))
        assert all(roots[i + 1] == roots[i] + 1 for i in range(3))
        return (roots[3] + 1) ** 2
    raise AssertionError(f"unknown sequence type {seq_type}")


def _seeds_for(seq_type, count=300):
    """Seeds whose challenge has the given sequence type (generation is seeded)."""
    found = []
    seed = 0
    while len(found) < count:
        if reasoning.generate_challenge(seed)[0]["sequence_type"] == seq_type:
            found.append(seed)
        seed += 1
    return found


def _generate(seq_type, monkeypatch=None):
    return reasoning.generate_challenge(_seeds_for(seq_type, 1)[0])


@pytest.mark.parametrize("seq_type", SEQUENCE_TYPES)
def test_answer_key_matches_independent_rule(seq_type, monkeypatch):
    for seed in _seeds_for(seq_type):
        public, private = reasoning.generate_challenge(seed)
        assert public["sequence_type"] == seq_type
        expected = _independent_next(seq_type, public["sequence"])
        assert private["correct_answer"] == expected, (public, private)


@pytest.mark.parametrize("seq_type", SEQUENCE_TYPES)
def test_verify_accepts_correct_and_rejects_wrong(seq_type, monkeypatch):
    public, private = _generate(seq_type, monkeypatch)
    challenge = {**public, **private}
    expected = _independent_next(seq_type, public["sequence"])
    assert reasoning.verify_response(challenge, {"answer": str(expected)})
    assert reasoning.verify_response(challenge, {"answer": expected})
    assert not reasoning.verify_response(challenge, {"answer": str(expected + 1)})
    assert not reasoning.verify_response(challenge, {"answer": ""})
    assert not reasoning.verify_response(challenge, {"answer": "abc"})
    assert not reasoning.verify_response(challenge, {})


def test_fibonacci_key_is_2a_plus_3b(monkeypatch):
    public, private = _generate("fibonacci", monkeypatch)
    a, b = public["sequence"][0], public["sequence"][1]
    assert private["correct_answer"] == 2 * a + 3 * b


def test_unpatched_generator_covers_all_types():
    seen = set()
    for _ in range(500):
        public, private = reasoning.generate_challenge()
        seen.add(public["sequence_type"])
        assert private["correct_answer"] == _independent_next(
            public["sequence_type"], public["sequence"]
        )
    assert seen == set(SEQUENCE_TYPES)
