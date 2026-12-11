# Public self-test ("Human vs AI")

Route: `/test` (linked from the home page, the top navigation and the study's language page). No Prolific parameters.

## Flow

1. `POST /api/session/start {"mode": "self_test"}` creates a session with
   `dataset = 'public'`. Any Prolific fields sent are discarded. The response
   has the fixed schedule (`block_order`: number sequences plus 4 random
   self-test families, round-robin, no family twice in a row) and
   `time_limit_s` (180).
2. The client issues trials in schedule order. The server rejects
   out-of-order or replayed indices (409) and new trials after 180 s + 2 s
   grace ("Time is up"). A trial already running may still be submitted.
   Difficulty adapts per family (staircase, see CHALLENGE_PLUGINS.md).
3. `POST /api/session/complete` returns the score but **never the Prolific
   completion code** for non-study sessions.
4. `GET /api/selftest/results/{session_id}` (public sessions only):
   - per family: trials, passed, accuracy, max level passed, mean latency of
     passed trials, `tau_h = floor(mean delta_resp / mean pass latency)`;
   - overall: score (sum of difficulty over passed trials), accuracy,
     passed per minute, pooled `tau_h = floor(sum delta / sum latency)` over
     passed trials;
   - percentile of the score among other completed public sessions (only
     with >= 10 of them; ties count half);
   - the strongest AI per family: `analysis/solver_results.csv` through the
     solver baseline (number sequences), and live (non-dry-run) rows of
     `analysis/ai_benchmark_results*.csv` from the AI benchmark harness.
     Families with no AI data show "not measured".

## Storage separation

`sessions.dataset` is set once, from the mode: `study` (standard,
speed_trial), `public` (self_test) or `lab`. The migration marks all
existing sessions `study`, except earlier lab sessions. The CSV export
(both variants), the admin session list and the admin statistics read only
study data; tests check that self-test sessions never appear in them.

## Share card

Drawn on the client (canvas, 1080x1080 PNG), shared with the Web Share API
or downloaded. It contains scores, per-family tau_h and the site address.
It has no session id, nickname, date or other identifier
(`frontend/src/selftest/results.test.js`).

## Open questions for the researchers

- Whether public self-test data may be used in publications needs ethics
  approval and consent text. The current notice says it is used only for
  the percentiles and comparisons shown in the app.
- Percentiles mix sessions with different family mixes. The score rewards
  difficulty, so it is comparable only roughly.
- `HCO_SELFTEST_SECONDS` changes the duration; it exists for local
  development and screenshots only.

## Leaderboard and nicknames

- After finishing, a player may add a nickname on the results page
  (`POST /api/selftest/nickname`, null removes it). Nothing is sent unless
  the player submits it.
- Validation: 2-20 characters, letters/digits/space/_ . -, NFKC-normalised.
  No links or e-mail addresses, no reserved names, and an optional
  substring blocklist in `HCO_NICKNAME_BLOCKLIST` (comma-separated).
- `GET /api/leaderboard?day=YYYY-MM-DD` (UTC, default today) lists each
  nickname's best completed session, ranked by score (difficulty-weighted
  solved tasks in 3 minutes), then tau_h, then accuracy. Top 50. It
  returns no session ids. Page: `/leaderboard`.
- Moderation (admin): `GET /api/admin/leaderboard?day=` lists session ids
  with nicknames; `DELETE /api/admin/nickname/{session_id}` removes a
  nickname and keeps the results.
- Nicknames are never in the study export.

## Plausibility screen

Client-rendered families send what the client draws, so a script can
answer them almost instantly. A session in which more than 20% of passed
trials took under 0.25 s (`selftest.MIN_HUMAN_LATENCY_S`,
`MAX_FAST_SHARE`) still gets its results page, with a "not ranked" note.
It is left out of the leaderboard, other players' percentiles and the
admin human-vs-AI gap; the gap view reports how many were excluded.

## Admin: Human vs AI

`GET /api/admin/human-ai-gap` (admin tab "Human vs AI"), per self-test
family:
- sessions, trials, accuracy and mean pass latency of plausible completed
  public sessions;
- human tau_h: median over sessions, and pooled;
- accuracy by difficulty level;
- the best AI result and gap = human median tau_h - AI tau_h (positive
  means humans ahead).

## Seed-only storage

Self-test and lab trials do not store the challenge payload. The row
holds `seed`, `difficulty`, the answer trace (`response_raw`) and a marker
in `challenge_data`: `{"storage": "seed", "family_version": N, "sha256": ...}`.
That is under 200 bytes, instead of the 2-70 KB of images, frames and
answers per trial.

`challenges/storage.py` rebuilds the challenge with
`family.generate(seed, difficulty)` at submit time, or for analysis. It
checks the family version and the SHA-256 fingerprint of the complete
challenge, and raises `RebuildMismatch` rather than verifying against a
different challenge. A submit that hits a mismatch gets a 409.

**When changing a generator, or upgrading Pillow or numpy:** bump the
family's `version`. Older trials can then still be read through their
seed, but they no longer verify silently.
`tests/test_seed_storage.py` checks that rebuilds are identical for every
family, difficulty and seed, including across processes with different
PYTHONHASHSEED values.

Study sessions are unchanged: they store the full payload.
