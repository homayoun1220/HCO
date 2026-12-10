# AI benchmark harness

`analysis/ai_benchmark.py` measures how well and how fast AI models solve
the self-test families, for comparison with human throughput (tau_h).

## Dry run (default; no keys, no network)

```bash
python analysis/ai_benchmark.py                       # oracle + random, families x levels 1,3,5 x 5
python analysis/ai_benchmark.py --families stroop,mot --difficulties 1,5 -n 3 --output /tmp/x.csv
```

- `oracle` answers correctly through the same view-and-parse path a model
  uses. It checks that every view and parser works.
- `random` gives chance level.

Dry-run files are named `analysis/ai_benchmark_dryrun_<UTC>.csv`. The app
ignores them, and also ignores any row with `dry_run=1`.

## Live run (calls paid APIs)

You need all of the following:

```bash
export HCO_AI_BENCHMARK_LIVE=1
export HCO_AI_MODELS="openai:<model>,anthropic:<model>,google:<model>"   # any subset
export OPENAI_API_KEY=... ANTHROPIC_API_KEY=... GOOGLE_API_KEY=...       # matching keys
python analysis/ai_benchmark.py --live -n 10 --max-calls 300
```

Safety:
- Without `--live` **and** `HCO_AI_BENCHMARK_LIVE=1`, nothing is called.
- The run stops before starting if planned calls exceed `--max-calls`
  (default 300).
- Each call has a timeout (`--timeout`, default 60 s).
- API errors and timeouts are recorded as failed rows.

Output: `analysis/ai_benchmark_results_<UTC>.csv`. Existing files are
never overwritten, and `analysis/solver_results.csv` is refused.

Columns: run_id, timestamp, provider, model, family, difficulty, seed,
correct, passed, latency_s, delta_resp, dry_run, error, reply.
- `passed` = correct and latency_s <= delta_resp.
- Latency is the wall-clock time of the API call.
- Challenges come from `--seed`, so a run is reproducible.

## What models see (`analysis/ai_views.py`)

Models get pixels and a short English prompt, never the raw payload a
client renders from:
- Stroop words, MOT motion and Simon flashes are rendered to images here.
- MOT is shown as a cue frame (targets green), frames every 0.5 s, and a
  numbered final frame. The model names the target numbers.
- Visual search asks for pixel coordinates of the T.
- Brief-exposure images cannot be hidden after 300-800 ms from an API
  model: it sees the image as long as it likes, so this favours AI.
- `reaction` is not benchmarkable: an API round trip cannot react within
  a 700-1200 ms window after a cue that it cannot observe in real time.

## Using the results in the app

The self-test results page reads live rows from
`HCO_AI_BENCHMARK_GLOB` (default `analysis/ai_benchmark_results*.csv`
relative to the repo). The Docker backend image contains only `backend/`,
so in Docker either mount the CSV and set
`HCO_AI_BENCHMARK_GLOB=/data/ai_benchmark_results*.csv`, or copy it
there. Per family, the app shows the model with the highest tau_h
(ties broken by accuracy).
