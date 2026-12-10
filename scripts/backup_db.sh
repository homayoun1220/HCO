#!/usr/bin/env bash
# Backup SQLite database from Docker volume
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKUP_DIR="${ROOT}/backups"
STAMP="$(date +%Y%m%d_%H%M%S)"
OUT="${BACKUP_DIR}/hco_study_${STAMP}.db"

mkdir -p "${BACKUP_DIR}"

cd "${ROOT}"
# Use SQLite's online backup API inside the container so the copy is consistent
# even while the study is writing; then stream it out and remove the temp file.
docker compose exec -T hco-backend python -c "
import sqlite3
src = sqlite3.connect('file:/data/hco_study.db?mode=ro', uri=True)
dst = sqlite3.connect('/tmp/hco_backup.db')
src.backup(dst)
dst.close()
src.close()
"
docker compose exec -T hco-backend cat /tmp/hco_backup.db > "${OUT}"
docker compose exec -T hco-backend rm -f /tmp/hco_backup.db

echo "Backup saved: ${OUT}"
ls -lh "${OUT}"
