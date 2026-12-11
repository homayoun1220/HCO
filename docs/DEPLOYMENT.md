# Production deployment (documentation only)

This describes how to run HCO in production with `docker-compose.prod.yml`.
Nothing in this repository deploys anything; every step below is for an
operator to run by hand on their own server.

```
Internet ──443/80──▶ caddy (HTTPS, HSTS, JSON logs)          network: edge 172.31.250.0/24
                       │ X-Forwarded-For = client IP
                       ▼
                     hco-frontend (nginx: app, /embed, /widget, proxy)   edge + internal
                       │ X-Real-IP = client IP (realip from Caddy only)
                       ▼
                     hco-backend (FastAPI, SQLite in volume hco-db-data)  internal 172.31.251.0/24, no internet
                     hco-backup  (online SQLite backup → ./backups)        no network, data mounted read-only
```

## 1. Prerequisites

- A Linux host with Docker Engine and the Compose plugin, and ports 80 and 443 open.
- A DNS A/AAAA record for the host name (e.g. `hco.example.org`). Caddy obtains
  and renews the Let's Encrypt certificate itself; port 80 must reach it for the
  HTTP challenge.

## 2. Secrets (environment)

```sh
cp .env.production.example .env.production
chmod 600 .env.production
python3 -c "import secrets;print(secrets.token_urlsafe(24))"   # HCO_ADMIN_PASSWORD
python3 -c "import os;print(os.urandom(32).hex())"             # HCO_SERVER_SECRET
python3 -c "import os;print(os.urandom(32).hex())"             # HCO_SIGNING_KEY
```

Compose refuses to start while `HCO_DOMAIN`, `ACME_EMAIL`,
`HCO_ADMIN_PASSWORD`, `HCO_SERVER_SECRET`, `HCO_SIGNING_KEY` or
`HCO_COMPLETION_CODE` is empty. In production the keys are not generated
into the volume.

- **Store the binding secret and signing key in a password manager.** The
  database backups do not contain them. Without them, the signatures stored
  with old trials cannot be checked again.
- **Rotating the signing key:** move the old *public* key (from `/v1/keys`) to
  `HCO_SIGNING_KEYS_PREVIOUS` and set a new `HCO_SIGNING_KEY`. Attestations
  signed with the old key keep verifying until they expire.
- **Rotating `HCO_SERVER_SECRET`** invalidates every challenge that is still
  open. Rotate it between participation windows.
- `.env.production` is git-ignored. Do not bake secrets into images: the
  compose file passes them at run time only.

## 3. Start, check, stop

```sh
docker compose -f docker-compose.prod.yml --env-file .env.production config --quiet   # validate
docker compose -f docker-compose.prod.yml --env-file .env.production up -d --build
docker compose -f docker-compose.prod.yml ps        # all four services "healthy"
curl -fsS https://$HCO_DOMAIN/api/health/ready
docker compose -f docker-compose.prod.yml down      # keeps volumes (data, certificates)
```

Before switching an existing installation from `docker-compose.yml`, run
`scripts/backup_db.sh` with the old stack, then stop it. Both files use
the same volume `hco-db-data`, so the data carries over. Never run
`down -v` (it deletes the volumes).

## 4. Healthchecks

| Service | Check | Meaning |
|---|---|---|
| caddy | admin API on `127.0.0.1:2019` | Caddy is running. |
| hco-frontend | `GET /api/health` through nginx | nginx is up and reaches the backend. |
| hco-backend | `GET /api/health/ready` | SQLite answers a query and the signing keys are loaded (503 otherwise). |
| hco-backup | age of `/backups/.last_success` | Unhealthy when the last good backup is older than `HCO_BACKUP_MAX_AGE_HOURS` (26 h). |

Services start in dependency order: the backend must be healthy before nginx
starts, and nginx before Caddy. `restart: unless-stopped` restarts crashed
services.

## 5. Structured logs

Every service logs JSON lines to stdout. Docker keeps them with rotation
(json-file, 5 × 20 MB per service):

- **Caddy:** access and TLS events (`format json`).
- **nginx:** `{"ts","logger":"nginx","client","method","path","status","bytes","duration","upstream","ua"}`. The path is logged without the query string.
- **Backend** (`HCO_LOG_FORMAT=json`, `backend/log_config.json`): `{"ts","level","logger","msg",...}`, with access lines as `msg: "request"` plus client, method, path and status.
- **Backup:** one `backup done` line per run, with file, bytes, seconds and pruned.

```sh
docker compose -f docker-compose.prod.yml logs -f hco-backend | jq -c 'select(.level != "info")'
```

The logs contain client IP addresses and URL paths, which include result
links (`/test/results/<id>`). This matches the privacy text ("the hosting
server may keep standard access logs, including IP addresses"). Keep the
rotation limits, or ship the logs to a store with a retention policy; do not
keep them indefinitely.

## 6. Backups

`hco-backup` runs `backend/backup.py loop`:

- **Schedule:** every `HCO_BACKUP_INTERVAL_HOURS`.
- **Copy:** SQLite's online backup API, from a read-only connection on a read-only mount.
- **Check:** `PRAGMA integrity_check` on the copy.
- **Store:** gzip, mode 0600, an atomic rename into `HCO_BACKUP_HOST_DIR`.
- **Prune:** removes backups older than `HCO_BACKUP_KEEP_DAYS`, always keeping the newest `HCO_BACKUP_KEEP_MIN`.

A backup on demand:

```sh
docker compose -f docker-compose.prod.yml run --rm hco-backup python backup.py once
```

**Copy the backups off the host** (e.g. a nightly `rsync` or `restic` of
`./backups`, encrypted at rest). Backups on the same disk do not survive the
loss of the host. They contain the study data (Prolific IDs, responses,
and, if enabled, audio features), so handle them as personal data under the
study's data-management plan.

**Restore** (with the stack stopped):

```sh
gunzip -c backups/hco_study_<stamp>.db.gz > restored.db
sqlite3 restored.db "PRAGMA integrity_check"
docker run --rm -v hco-db-data:/data -v "$PWD":/in alpine cp /in/restored.db /data/hco_study.db
```

Test a restore into a scratch volume before relying on the backups.

## 7. Network trust and client IPs

Rate limits and the per-IP participation cap depend on the real client IP.
Each hop trusts forwarded headers from the hop before it only:

- **Caddy** is the edge. It ignores any `X-Forwarded-For` sent by clients and sets its own.
- **nginx** (`deploy/nginx/nginx.conf`) accepts `X-Forwarded-For` only from `172.31.250.0/24`, the edge network with Caddy alone.
- **The backend** accepts `X-Real-IP` only from `172.31.251.0/24` (`HCO_TRUSTED_PROXIES`). That network is `internal: true`: no internet access and no published ports.

If you change a subnet, change it in both places. `backend/tests/test_ops.py`
checks that they match. If another proxy or CDN sits in front of Caddy,
configure `trusted_proxies` in the Caddyfile for that CDN's ranges only.

## 8. Hardening checklist

- [ ] `HCO_ADMIN_PASSWORD` is long and random. Consider restricting `/admin` and `/api/admin/` by IP in the Caddyfile.
- [ ] The secrets are stored outside the server; `.env.production` is mode 600.
- [ ] Backups are copied off the host, and a restore has been tested.
- [ ] The `/demo/*` path stays blocked (the Caddyfile returns 404; the airdrop page is for local trials).
- [ ] `HCO_WIDGET_FAMILIES` and per-client origins are set for the sites embedding the widget (docs/EMBED_WIDGET.md).
- [ ] Host firewall: only 22, 80 and 443 are open. Docker's published ports bypass `ufw`, which is why only Caddy publishes any.
- [ ] Unattended OS security updates are on, and images are rebuilt monthly (`up -d --build --pull always`).
- [ ] Log retention matches the privacy text.

## Not included

- No deployment automation, no CI deploy job, no cloud-specific files. `render.yaml` is the older single-service setup and is unchanged.
- No secrets manager integration (Docker secrets, Vault). Values come from the environment.
- No metrics stack. `/api/admin/participation` serves the participation metrics.
