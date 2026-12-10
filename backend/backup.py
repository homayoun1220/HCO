"""Consistent SQLite backups for the production compose (service hco-backup).

    python backup.py once        one backup now
    python backup.py loop        every HCO_BACKUP_INTERVAL_HOURS (default 24)

Each backup is a copy made with SQLite's online backup API from a read-only
connection (safe while the API writes). The copy must pass
`PRAGMA integrity_check`, then it is gzipped to
HCO_BACKUP_DIR/hco_study_<UTC stamp>.db.gz (mode 0600). Backups older than
HCO_BACKUP_KEEP_DAYS (default 14) are deleted, but the newest
HCO_BACKUP_KEEP_MIN (default 3) are always kept. The live database is never
modified.

The backups hold the collected data and the identity-binding keys do not:
the keys sit beside the database (HCO_KEY_DIR) or in the environment and
need their own backup (docs/DEPLOYMENT.md).
"""

import gzip
import json
import logging
import os
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from typing import List, Optional

log = logging.getLogger("hco.backup")
PREFIX, SUFFIX = "hco_study_", ".db.gz"


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


def backup_once(db_path: str, out_dir: str, now: Optional[float] = None) -> Path:
    now = time.time() if now is None else now
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    if not Path(db_path).is_file():
        raise FileNotFoundError(db_path)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(now))
    target = out / f"{PREFIX}{stamp}{SUFFIX}"
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        copy = Path(tmp) / "copy.db"
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        dst = sqlite3.connect(copy)
        try:
            src.backup(dst)
            result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if result != "ok":
            raise RuntimeError(f"integrity_check failed on the copy: {result}")
        partial = Path(tmp) / "copy.db.gz"
        with open(copy, "rb") as fin, gzip.open(partial, "wb", compresslevel=6) as fout:
            shutil.copyfileobj(fin, fout)
        os.chmod(partial, 0o600)
        os.replace(partial, target)  # atomic: no half-written backups
    return target


def prune(out_dir: str, keep_days: float, keep_min: int, now: Optional[float] = None) -> List[Path]:
    now = time.time() if now is None else now
    files = sorted(Path(out_dir).glob(f"{PREFIX}*{SUFFIX}"))  # stamp order = time order
    removable = files[:-keep_min] if keep_min > 0 else files
    removed = []
    for f in removable:
        if now - f.stat().st_mtime > keep_days * 86400:
            f.unlink()
            removed.append(f)
    return removed


def run_once() -> Path:
    db_path = _env("HCO_DB_PATH", "/data/hco_study.db")
    out_dir = _env("HCO_BACKUP_DIR", "/backups")
    started = time.time()
    target = backup_once(db_path, out_dir)
    removed = prune(out_dir, float(_env("HCO_BACKUP_KEEP_DAYS", "14")), int(_env("HCO_BACKUP_KEEP_MIN", "3")))
    log.info("backup done", extra={"file": target.name, "bytes": target.stat().st_size,
                                   "seconds": round(time.time() - started, 2), "pruned": len(removed)})
    # Healthcheck marker (docker-compose.prod.yml): age of the last success.
    (Path(out_dir) / ".last_success").write_text(json.dumps({"file": target.name, "at": int(time.time())}))
    return target


def main(argv: List[str]) -> int:
    from logjson import JsonFormatter

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    mode = argv[1] if len(argv) > 1 else "once"
    if mode == "once":
        run_once()
        return 0
    if mode != "loop":
        print(__doc__)
        return 2
    interval = float(_env("HCO_BACKUP_INTERVAL_HOURS", "24")) * 3600
    while True:
        try:
            run_once()
        except Exception:  # keep the job alive; the healthcheck flags staleness
            log.exception("backup failed")
        time.sleep(interval)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
