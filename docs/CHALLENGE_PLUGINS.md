# Challenge families (plugins)

Every challenge family is a subclass of `challenges.base.ChallengeFamily`,
registered with `@register` (`backend/challenges/registry.py`) and imported in
`backend/challenges/__init__.py`.

```python
@register
class MyFamily(ChallengeFamily):
    name = "my_family"                 # stored in trials.family
    title = "..."; description = "..."
    interaction = "choice"             # how the client answers
    min_difficulty, max_difficulty, default_difficulty = 1, 5, 1
    deadlines = (8.0, 7.0, 6.0, 5.0, 4.0)   # delta_resp per difficulty level
    modes = frozenset({"self_test"})   # standard | speed_trial | self_test

    def build(self, rng, difficulty):  # rng = random.Random(seed): use only this
        return public, private         # private = answer key, never sent

    def verify(self, challenge, answer, *, latency=None):
        ...                            # challenge = {**public, **private, "seed"}

    def reference_answer(self, challenge):
        ...                            # a correct answer (tests, dry-run oracle)
```

Rules:

- `build` must depend only on `rng` and `difficulty`. Do not use the global
  `random` or `numpy.random` state. `generate(seed, difficulty)` is then
  reproducible.
- Keys in `private` must not appear in `public`.
- `public` must be JSON-serialisable. `generate` adds `family`, `difficulty`
  and `delta_resp` to it.

## Seeds

The server issues each challenge with the HCO binding tag
`H(pk_v || window_id || index || nonce)` (SHA3-256, `crypto.compute_binding_tag`)
and uses its first 64 bits as the seed (`crypto.seed_from_binding_tag`). The
seed is therefore:

- **identity-bound:** a different participant, window or index gives an
  unrelated challenge;
- **reproducible:** `trials.seed` and `trials.difficulty` regenerate the exact
  challenge (tested in `backend/tests/test_plugins.py`);
- **unpredictable before issuance:** the nonce is secret until then.

`backend/tests/test_plugins.py` runs the same conformance checks on every
registered family: determinism, private keys not in the public data, the
reference answer verifying at every difficulty, and difficulty clamping.
