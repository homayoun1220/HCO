# HCO Study

Web application for human-subject experiments on real-time challenge-response tasks (HCO research, Prolific recruitment).

Participants complete 20 timed challenges (5 each of perceptual, reasoning, attention and biometric, in random block order).
The server records each response's correctness and latency against a per-family deadline (`delta_resp`). An optional
60-second **Speed Trial** measures a participant's throughput (τh) on perceptual or reasoning challenges.

## Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.12, FastAPI, SQLite (aiosqlite) |
| Frontend | React 18, Vite 6, Tailwind CSS 3, Framer Motion, Recharts |
| Serving | nginx (static files; proxies `/api` to the backend) |
| Analysis | Python (`analysis/`) |

## Prerequisites

- **Docker** (recommended): Docker Engine 24+ and Docker Compose v2
- **Local development**: Python 3.12+ and Node.js 22+ (the Docker build uses Node 24)

## Run with Docker

From the repository root:

```bash
cp .env.example .env      # then set HCO_ADMIN_PASSWORD and HCO_COMPLETION_CODE
docker compose up --build
```

| Service | URL |
|---------|-----|
| Public website (home, self-test, leaderboard, widget demo, developers) | http://localhost:8080 |
| Research study entry | http://localhost:8080/study-entry |
| API (backend) | http://localhost:8000 (bound to 127.0.0.1: reachable from this machine only) |
| Health check | http://localhost:8000/api/health |
| Admin dashboard | http://localhost:8080/admin (password: `HCO_ADMIN_PASSWORD`) |

Prolific test URL: `http://localhost:8080/?PROLIFIC_PID=TEST123&STUDY_ID=STUDY456&SESSION_ID=SESS789`. A visit to `/` with Prolific parameters goes straight to the study entry (`/study-entry`) with the query string unchanged; `/` without them is the public home page.

Stop with `docker compose down`. **`docker compose down -v` deletes the database volume (`hco-db-data`), including any
collected data.** Back it up first with `./scripts/backup_db.sh`.

| Container | Role |
|-----------|------|
| `hco-db` | Holds the persistent SQLite volume (`/data/hco_study.db`) |
| `hco-backend` | FastAPI API |
| `hco-frontend` | React app on nginx; proxies `/api` to the backend |

## Run locally (without Docker)

Backend (terminal 1):

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
export HCO_ADMIN_PASSWORD=change-me          # optional; enables /admin
export HCO_DB_PATH=/tmp/hco_dev.db           # optional; default is backend/hco_study.db
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Frontend (terminal 2):

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to the backend on port 8000. `npm run build` first downloads the flag
icons (`scripts/download-flags.sh`), so it needs network access.

Use a separate `HCO_DB_PATH` for development, so that test sessions never mix with study data.

## Public API

A versioned REST API for third parties at `/v1`: issue a challenge for one of your users, submit the answer, and get a short-lived signed attestation that the identity was active in a window. API keys are per client and stored hashed. OpenAPI docs at `/v1/docs`. See [docs/PUBLIC_API.md](docs/PUBLIC_API.md). Participation windows (quota per identity, attempt limit, at most τ identities per solver/session/IP per window, identity-window metrics in the admin **Participation** tab): [docs/PARTICIPATION.md](docs/PARTICIPATION.md). Embeddable widget (one script tag, iframe, attestation via postMessage) and a demo airdrop claim page: [docs/EMBED_WIDGET.md](docs/EMBED_WIDGET.md). The study, the self-test and the widget are available in English (default) and Spanish: [docs/I18N.md](docs/I18N.md). Keyboard, screen-reader, colour-blind-safe and reduced-motion support for the self-test and the widget, and which families cannot be made accessible: [docs/ACCESSIBILITY.md](docs/ACCESSIBILITY.md). Production setup (Caddy HTTPS, env secrets, healthchecks, JSON logs, backup job; documentation only): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Identity binding

Every challenge is derived from `HMAC(server_secret, identity, window, index)` and signed by the server with Ed25519; every verdict is signed as well. `POST /api/challenge/submit` must include the signed `binding` returned by `/api/challenge/issue`; wrong identity, window or index, forged signatures, replays and late answers are rejected. Public keys: `GET /api/keys`. Details, key variables (`HCO_SERVER_SECRET`, `HCO_SIGNING_KEY`, `HCO_SIGNING_KEYS_PREVIOUS`, `HCO_WINDOW_SECONDS`) and rotation: [docs/CRYPTO_BINDING.md](docs/CRYPTO_BINDING.md).

## Run the tests

Backend tests and lint, from the repository root:

```bash
pip install -r backend/requirements.txt -r backend/requirements-dev.txt
ruff check .
cd backend && pytest
```

Each test uses its own temporary SQLite file; the study database is never opened. The suite covers challenge
generation and verification for every family, the deadline/expiry logic, the participant API, admin authentication,
CSV export (including audio redaction), the solver baseline and the analysis figures.

Frontend tests and build:

```bash
cd frontend
npm ci
npm test          # vitest
npm run build
```

End-to-end smoke test against a running **local or staging** stack (it creates a real `SMOKE_TEST` session, so never
run it against production):

```bash
HCO_ADMIN_PASSWORD=... python3 scripts/smoke_test.py http://localhost:8080
```

CI (`.github/workflows/ci.yml`) runs ruff, pytest, vitest and the Vite build on every push and pull request.

## Environment variables

| Variable | Description | Default |
|----------|-------------|---------|
| `HCO_DB_PATH` | SQLite database path | `backend/hco_study.db` (Docker: `/data/hco_study.db`) |
| `HCO_COMPLETION_CODE` | Prolific completion code | `HCO-STUDY-COMPLETE` |
| `HCO_ADMIN_PASSWORD` | Admin dashboard login (`/admin`) | — (admin disabled if unset) |
| `HCO_ADMIN_TOKEN` | Optional fixed admin bearer token | derived from the password |
| `HCO_SOLVER_RESULTS_CSV` | Compute the solver baseline from this CSV at runtime | bundled `backend/solver_baseline.json` |
| `FRONTEND_URL` | Production frontend URL (CORS) | — |
| `VITE_API_URL` | Backend URL baked into the frontend build | `` (same origin) |
| `HCO_RATE_LIMIT_ENABLED` | `0` disables rate limiting | `1` |
| `HCO_RATE_LIMIT_<RULE>` | Override one limit as `count/seconds` (rules in `backend/ratelimit.py`) | see below |
| `HCO_TRUSTED_PROXIES` | Peers whose client-IP header is trusted (CIDRs) | loopback + private ranges |
| `HCO_CLIENT_IP_HEADER` | Header with the client IP from the trusted proxy | `x-real-ip` |

**Rate limits** (HTTP 429 with `Retry-After`). They are token buckets, so short bursts are fine. Each rule is a count per window, keyed by client IP or by session:

| Rule | Key | Default |
|---|---|---|
| `SESSION_START_IP` | IP | 30 / 10 min |
| `CHALLENGE_IP` | IP | 600 / min |
| `CHALLENGE_SESSION` | session | 120 / min |
| `SESSION_COMPLETE_SESSION` | session | 10 / min |
| `RESULTS_IP` | IP | 120 / min |
| `NICKNAME_IP` | IP | 30 / h |
| `NICKNAME_SESSION` | session | 10 / h |
| `LEADERBOARD_IP` | IP | 60 / min |
| `READ_IP` | IP | 120 / min |
| `ADMIN_LOGIN_IP` | IP | 10 / 15 min |

- `CHALLENGE_*` covers issue and submit. `READ_IP` covers the families and solver-baseline endpoints.
- `/api/health` is not limited.
- Limits are held in memory, per backend process.
- The client IP comes from the proxy header only when the direct peer is a trusted proxy. `docker-compose.yml` binds the backend's port 8000 to `127.0.0.1`, so clients cannot bypass nginx and spoof the header. After a 429 the frontend shows "Too many requests. Please try again in N seconds", using `Retry-After` (exposed through CORS).

The admin token never expires. Change `HCO_ADMIN_PASSWORD` (or `HCO_ADMIN_TOKEN`) to revoke it.

## Study flow

1. **Language** (`/study-entry`) — English or Spanish
2. **Welcome** — reads the Prolific URL parameters (`PROLIFIC_PID`, `STUDY_ID`, `SESSION_ID`), carried from the entry URL and kept for the tab
3. **Consent** — informed consent
4. **Guide** — challenge overview, optional demo, and a choice of Practice, Study or Speed Trial
5. **Practice** — unscored trials
6. **Study** — 20 timed trials
7. **Debrief** — score and completion code

**Speed Trial** (`/speed-trial`): 60 seconds of back-to-back perceptual or reasoning challenges. Results are stored with
`mode = 'speed_trial'` and kept out of the "clean" study data.

## Admin dashboard

Open **`/admin`** after setting `HCO_ADMIN_PASSWORD` on the backend.

| Feature | Description |
|---------|-------------|
| Live stats | Active participants (last 15 min), completed and clean runs |
| Analytics | Clean runs only: pass rate, latency and failures by challenge family |
| Speed Trials | Measured human τh compared with the strongest automated solver |
| Sessions | All sessions with status (`clean`, `in_progress`, …) |
| Export | CSV of all trials or clean runs only (raw audio is never included) |

"Clean" means a completed standard session with exactly 20 submitted trials. Stats refresh every 15 seconds.

## API

| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/api/health` | — | Health check |
| POST | `/api/session/start` | — | Create a session (`mode`: `standard` or `speed_trial`) |
| POST | `/api/challenge/issue` | — | Issue a challenge |
| POST | `/api/challenge/submit` | — | Submit a response with the signed `binding`; returns a signed verdict |
| GET | `/api/keys` | — | Ed25519 public keys for verifying challenges and verdicts |
| POST | `/api/session/complete` | — | Complete a session; returns the completion code |
| GET | `/api/solver-baseline` | — | Automated-solver baseline from `analysis/solver_results.csv` |
| POST | `/api/admin/login` | password | Returns the admin bearer token |
| GET | `/api/admin/stats` | token | Dashboard stats |
| GET | `/api/admin/analytics` | token | Clean-only charts and insights |
| GET | `/api/admin/speed-trials` | token | Speed Trial report |
| GET | `/api/admin/sessions` | token | Session list |
| GET | `/api/admin/export` | token | Trials CSV (`?clean=true` for clean runs only) |
| GET | `/api/admin/health` | token | Admin health |

Export from the command line:

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/admin/login -H 'Content-Type: application/json' \
  -d "{\"password\": \"$HCO_ADMIN_PASSWORD\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/admin/export?clean=true" -o trials_clean.csv
```

## Data notes

- **Reasoning answer key:** before the fix, every `fibonacci`-type reasoning challenge was scored with the wrong answer.
  See [docs/FIBONACCI_ANSWER_KEY.md](docs/FIBONACCI_ANSWER_KEY.md) for the affected data and a read-only detector.
- **Biometric audio:** recordings are verified and then discarded; only metadata is stored. Older rows may still contain
  audio. See [docs/AUDIO_DATA.md](docs/AUDIO_DATA.md) for how to purge it.
- **Backups:** `./scripts/backup_db.sh` writes a consistent snapshot to `backups/` (gitignored).

## Deploy

Production runs `docker compose up --build -d` on a VPS, tracking `main` (see [BRANCHING.md](BRANCHING.md)). Set
`HCO_COMPLETION_CODE`, `HCO_ADMIN_PASSWORD` and `FRONTEND_URL` in `.env`. Serve the app over HTTPS, because browsers
only allow microphone access on secure origins.

Alternatives (not known to be in use): `render.yaml` is a Render blueprint for the backend (mount a disk at `/data`);
the frontend can be built on any static host with `VITE_API_URL` pointing at the backend.

See [docs/PROLIFIC_SETUP.md](docs/PROLIFIC_SETUP.md) and [docs/PILOT_CHECKLIST.md](docs/PILOT_CHECKLIST.md).

## Git workflow

| Branch / tag | Status |
|--------------|--------|
| `main` | Production; what the VPS runs |
| `feature/*` | Feature branches, merged into `main` |
| `develop` | Planned in [BRANCHING.md](BRANCHING.md) but **not created yet** |
| tag `v1.0.0-study` | Study platform freeze (the only tag; there is no `v1.0.1`) |

## Analysis

```bash
pip install -r analysis/requirements.txt
cd analysis
python stats.py path/to/hco_study.db                  # LaTeX table of human results
python figures.py path/to/hco_study.db                # human data from the DB, solver data from solver_results.csv
python fibonacci_affected.py path/to/hco_study.db     # read-only: trials scored with the old reasoning key
python automated_solver_test.py --output new.csv      # solver benchmark; needs provider API keys
```

Do not run the solver benchmark without `--output`: by default it appends to `solver_results.csv`, which is collected
data.

## License

Academic research use. See the HCO paper for citation details.
