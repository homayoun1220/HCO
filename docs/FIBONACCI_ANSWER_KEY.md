# Reasoning "fibonacci" answer key bug

## The bug

`backend/challenges/reasoning.py` showed the sequence `[a, b, a+b, a+2b]` for the
`fibonacci` type but stored `correct_answer = a + 3b`. The next term is
`(a+b) + (a+2b) = 2a + 3b`. Because `a >= 1`, the stored key was **always wrong**:

- A participant or solver who answered correctly was scored `correct = 0`,
  `correctness_fail = 1`, `passed = 0`.
- Anyone who happened to answer `a + 3b` was scored as passing.

About 1 in 4 reasoning challenges is of the `fibonacci` type. The key is now
`2a + 3b`, and `backend/tests/test_reasoning.py` checks every sequence type
against an answer computed independently from the visible sequence.

## Affected data

| Data | Affected? | How to detect |
|---|---|---|
| SQLite `trials` rows, family `reasoning`, standard mode (human study) | Yes | Exactly detectable, see below |
| SQLite `trials` rows, Speed Trial mode (`sessions.mode = 'speed_trial'`, family `reasoning`) | Yes. `measured_tau_h` uses the latency of *passed* trials only, so it is also biased | Exactly detectable, see below |
| Session scores shown on the debrief page, admin stats and analytics, CSV exports | Yes. They are derived from `passed` and `correct` | Recompute from corrected rows |
| `analysis/solver_results.csv` (600 rows) and `analysis/solver_results_smoke_3trial.csv` | Yes, about 25% of the reasoning rows | **Not detectable row by row.** The CSV stores the model's answer but not the sequence, so the old key cannot be recomputed. Re-run the benchmark with the fixed generator (do not overwrite the existing CSV; write a new file with `--output`) |
| `analysis/fig3_hco_empirical.pdf` and the caption in `analysis/generate_fig3.py` ("Reasoning: correctness-bound … accuracy 75–78%") | Yes | Regenerate after re-running the benchmark |
| Any text in `hco.tex` that quotes reasoning pass rates from this app or benchmark | Probably | Manual review |

The observed solver numbers are consistent with the bug: 69 of 300 reasoning
rows (23%) in `solver_results.csv` are `correctness_fail`, against about 25% of
reasoning challenges being `fibonacci`. This is consistent, but it does not prove
that every failure comes from the bug.

## Detecting affected rows (read-only)

Each trial stores the shown sequence and the expected answer in `challenge_data`.
A row is affected exactly when:

```sql
t.family = 'reasoning'
AND json_extract(t.challenge_data, '$.sequence_type') = 'fibonacci'
AND json_extract(t.challenge_data, '$.correct_answer')
    = json_extract(t.challenge_data, '$.sequence[0]')
      + 3 * json_extract(t.challenge_data, '$.sequence[1]')
```

Rows issued after this fix store `2a + 3b` and are not matched. The corrected
pass flag for an affected row is:

```sql
t.status = 'submitted'
AND t.latency <= t.delta_resp
AND CAST(json_extract(t.response_raw, '$.answer') AS INTEGER)
    = 2 * json_extract(t.challenge_data, '$.sequence[0]')
      + 3 * json_extract(t.challenge_data, '$.sequence[1]')
```

`analysis/fibonacci_affected.py` runs both queries. It opens the database with
SQLite's read-only URI mode (`?mode=ro`), so it writes nothing, and it works on
databases created before the `sessions.mode` column existed:

```bash
python analysis/fibonacci_affected.py path/to/hco_study.db          # summary per mode
python analysis/fibonacci_affected.py path/to/hco_study.db --rows   # every affected row
```

To be safe with a live database, run it on a copy (for example, one made by
`scripts/backup_db.sh`) rather than on the production file.

**Recommendation:** do not rewrite the stored rows. Correct the scores at
analysis time by replacing `passed`/`correct` with the recomputed values for the
matched rows, and report how many rows were corrected.
