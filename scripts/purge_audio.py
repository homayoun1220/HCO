#!/usr/bin/env python3
"""Remove legacy raw audio from an HCO study database.

Before audio redaction was added, biometric trials stored the participant's
recording (base64 WebM) in trials.response_raw. This script replaces it with
the same metadata the backend now stores (audio_present, audio_b64_length,
audio_bytes, audio_redacted). The pass/fail columns are not touched.

DEFAULT IS A READ-ONLY DRY RUN. Nothing is written unless --apply is given.
Read docs/AUDIO_DATA.md first, take a backup, and stop the backend while
applying. Backups made earlier still contain the audio.

    python scripts/purge_audio.py path/to/hco_study.db            # count only
    python scripts/purge_audio.py path/to/hco_study.db --apply    # redact + VACUUM
"""

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from privacy import redact_response_json  # noqa: E402

SELECT = "SELECT id, response_raw FROM trials WHERE response_raw LIKE '%\"audio_b64\"%'"


def find_rows(conn):
    return conn.execute(SELECT).fetchall()


def main() -> int:
    parser = argparse.ArgumentParser(description="Redact legacy raw audio from trials.response_raw")
    parser.add_argument("db")
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry run)")
    args = parser.parse_args()

    path = Path(args.db).resolve()
    if not path.exists():
        print(f"No such database: {path}", file=sys.stderr)
        return 2

    if not args.apply:
        conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        rows = find_rows(conn)
        conn.close()
        total = sum(len(raw or "") for _, raw in rows)
        print(f"Dry run: {len(rows)} trial(s) contain raw audio ({total / 1e6:.1f} MB of JSON). Nothing changed.")
        return 0

    conn = sqlite3.connect(path)
    try:
        rows = find_rows(conn)
        with conn:
            for trial_id, raw in rows:
                conn.execute(
                    "UPDATE trials SET response_raw = ? WHERE id = ?",
                    (redact_response_json(raw), trial_id),
                )
        conn.execute("VACUUM")  # rewrite the file so freed audio pages are not left behind
        remaining = len(find_rows(conn))
    finally:
        conn.close()
    print(f"Redacted {len(rows)} trial(s); {remaining} still contain audio.")
    return 0 if remaining == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
