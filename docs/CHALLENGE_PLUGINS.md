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

## Families (self-test and lab)

| family | interaction | answer | server check |
|---|---|---|---|
| shape_count, mental_rotation, odd_one_out, brief_exposure, stroop | choice | `{"choice": i}` | index equals the stored correct index |
| visual_search | tap | `{"taps": [{t,x,y}]}` | first tap within 24 px of the T |
| mot | mot | taps | taps mapped to the nearest final dot position (1.8 r); first k distinct picks must equal the targets |
| sequence_memory | sequence | taps | taps mapped to grid cells; first n cells equal the sequence |
| reaction | reaction | taps (or none) | go: first tap 100 ms..window after the cue, on the cue, and the server latency is not earlier than the foreperiod; no-go: no tap |

Tap coordinates are in the task's `canvas` units, `t` in ms from when the
task was shown. The v1 study families (reasoning, perceptual, attention,
biometric) are unchanged and remain the only ones in standard sessions.

**Limitation.** Client-animated tasks (mot, sequence_memory, reaction, and
the v1 attention task) send what the client must render, so a script that
reads the payload can answer them. They measure human throughput under time
pressure; the HCO bound there rests on latency, not on secrecy. The image
families only send pixels. The AI benchmark (analysis/ai_benchmark.py) gives
models rendered frames, not the raw payload.

## Adaptive difficulty

`challenges/staircase.py`: in `self_test` and `lab` sessions the server
picks each trial's difficulty with a 2-up/1-down staircase per (session,
family): two passes in a row raise the level, a failure or an unanswered
trial lowers it (converges near 70.7% pass rate, Levitt 1971). The state is
replayed from the session's trials, so there is no separate table. Every
trial stores `difficulty`, `seed` and `difficulty_source` (`fixed` in the
study, `staircase`, or `chosen` for an explicit lab level); all three are in
the CSV export. Standard and speed-trial sessions stay at fixed difficulty.
