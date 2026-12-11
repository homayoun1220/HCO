# Prolific Setup Guide

## 1. Deploy the study (required before going live)

Participants need a public HTTPS URL. Options:

| Option | Command / link |
|--------|----------------|
| **VPS + Docker** | `docker compose up -d --build` on your server |
| **Render** | Use `render.yaml` in repo root |
| **Local pilot only** | `http://localhost:8080` (not for real participants) |

Set environment variables on the server:

```env
HCO_COMPLETION_CODE=YOUR-PROLIFIC-CODE-HERE
FRONTEND_URL=https://your-study-domain.com
```

## 2. Create Prolific study

1. Go to [Prolific](https://www.prolific.com) → Create study
2. **Study link:**

```
https://YOUR-DOMAIN/?PROLIFIC_PID={{%PROLIFIC_PID%}}&STUDY_ID={{%STUDY_ID%}}&SESSION_ID={{%SESSION_ID%}}
```

   `/` is the public home page, but a visit with Prolific parameters is sent to the
   study entry (`/study-entry`) with the query string unchanged, so existing study
   links keep working. `https://YOUR-DOMAIN/study-entry?PROLIFIC_PID=…` works too.

   The three parameters are carried from the language page to the welcome page
   and kept for the browser tab (sessionStorage), so they survive a reload. They
   are stored on the session as `prolific_pid`, `study_id` and
   `prolific_session_id`, and shown in the admin session list.

   > Builds from 2026-06-27 (`a97e46e`) until this fix dropped the parameters
   > on the language page, so sessions from that period have an empty
   > `prolific_pid` and `study_id`. The completion code is the same for every
   > participant, so those sessions cannot be linked to Prolific participants
   > from the database alone.

3. **Completion option:** Code  
   Use the same value as `HCO_COMPLETION_CODE`

4. **Estimated completion time:** 15–20 minutes

5. **Peripheral requirements:**
   - Microphone required (biometric challenge)
   - Desktop/laptop recommended (canvas tasks)
   - Quiet environment

## 3. Pilot run (5–10 participants)

Before main collection:

- [ ] Complete one full session yourself
- [ ] Check CSV export has 20 rows per participant
- [ ] Verify completion code appears on debrief
- [ ] Confirm median completion time matches estimate

Export needs an admin token (log in at `/admin` and use the export buttons, or):

```bash
TOKEN=$(curl -s -X POST https://YOUR-API-DOMAIN/api/admin/login \
  -H 'Content-Type: application/json' \
  -d "{\"password\": \"$HCO_ADMIN_PASSWORD\"}" | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
curl -H "Authorization: Bearer $TOKEN" https://YOUR-API-DOMAIN/api/admin/export -o pilot_trials.csv
```

## 4. Main collection

- Target N from power analysis
- Monitor the `/admin` dashboard, or the authenticated `/api/admin/export` endpoint, periodically
- Backup database daily:

```bash
./scripts/backup_db.sh
```

## 5. After collection

```bash
cd analysis
python stats.py path/to/hco_study.db
python figures.py path/to/hco_study.db   # solver data comes from analysis/solver_results.csv (--solver-csv to change)
python automated_solver_test.py --output new_results.csv   # needs OPENAI_API_KEY, GOOGLE_API_KEY (or GEMINI_API_KEY), ANTHROPIC_API_KEY; solvers without a key are skipped
```
