#!/usr/bin/env python3
"""Find reasoning trials scored with the wrong 'fibonacci' answer key (READ-ONLY).

Before the fix, backend/challenges/reasoning.py showed [a, b, a+b, a+2b] and
expected a+3b; the true next term is 2a+3b. Each trial row stores the shown
sequence and the expected answer in `challenge_data`, so affected rows are
exactly those with sequence_type 'fibonacci' AND correct_answer == a + 3b.
Rows issued after the fix store 2a+3b and are not matched.

The database is opened with SQLite's read-only URI mode; nothing is written.

Usage:
    python fibonacci_affected.py path/to/hco_study.db [--rows]
"""

import argparse
import sqlite3
import sys
from pathlib import Path

AFFECTED_WHERE = """
    t.family = 'reasoning'
    AND json_extract(t.challenge_data, '$.sequence_type') = 'fibonacci'
    AND json_extract(t.challenge_data, '$.correct_answer')
        = json_extract(t.challenge_data, '$.sequence[0]')
          + 3 * json_extract(t.challenge_data, '$.sequence[1]')
"""

TRUE_ANSWER = (
    "(2 * json_extract(t.challenge_data, '$.sequence[0]')"
    " + 3 * json_extract(t.challenge_data, '$.sequence[1]'))"
)
ANSWER = "CAST(json_extract(t.response_raw, '$.answer') AS INTEGER)"

ROWS_QUERY = """
SELECT t.id, t.session_id, {mode} AS mode, t.status, t.latency, t.delta_resp,
       json_extract(t.challenge_data, '$.sequence') AS sequence,
       json_extract(t.response_raw, '$.answer') AS answer,
       t.passed AS passed_recorded,
       CASE WHEN t.status = 'submitted'
             AND t.latency <= t.delta_resp
             AND {ANSWER} = {TRUE_ANSWER}
            THEN 1 ELSE 0 END AS passed_corrected
FROM trials t JOIN sessions s ON s.id = t.session_id
WHERE {AFFECTED_WHERE}
ORDER BY t.id
"""

SUMMARY_QUERY = """
SELECT {mode} AS mode,
       COUNT(*) AS affected_trials,
       SUM(t.status = 'submitted') AS submitted,
       COUNT(DISTINCT t.session_id) AS sessions,
       SUM(t.passed = 1) AS passed_recorded,
       SUM(CASE WHEN t.status = 'submitted' AND t.latency <= t.delta_resp
                 AND {ANSWER} = {TRUE_ANSWER} THEN 1 ELSE 0 END) AS passed_corrected,
       SUM(CASE WHEN t.passed = 0 AND t.status = 'submitted'
                 AND t.latency <= t.delta_resp
                 AND {ANSWER} = {TRUE_ANSWER} THEN 1 ELSE 0 END) AS wrongly_failed,
       SUM(CASE WHEN t.passed = 1 THEN 1 ELSE 0 END) AS wrongly_passed
FROM trials t JOIN sessions s ON s.id = t.session_id
WHERE {AFFECTED_WHERE}
GROUP BY 1
"""


def connect_read_only(db_path: str) -> sqlite3.Connection:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def summarize(db_path: str):
    conn = connect_read_only(db_path)
    conn.row_factory = sqlite3.Row
    try:
        # Databases created before Speed Trial mode have no sessions.mode column.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(sessions)")}
        params = {
            "mode": "s.mode" if "mode" in columns else "'standard'",
            "ANSWER": ANSWER,
            "TRUE_ANSWER": TRUE_ANSWER,
            "AFFECTED_WHERE": AFFECTED_WHERE,
        }
        summary = [dict(r) for r in conn.execute(SUMMARY_QUERY.format(**params))]
        rows = [dict(r) for r in conn.execute(ROWS_QUERY.format(**params))]
    finally:
        conn.close()
    return summary, rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("db")
    parser.add_argument("--rows", action="store_true", help="print every affected row")
    args = parser.parse_args()

    summary, rows = summarize(args.db)
    if not summary:
        print("No affected reasoning trials found.")
        return 0
    for s in summary:
        print(
            f"mode={s['mode']}: affected={s['affected_trials']} "
            f"(submitted={s['submitted']}) in {s['sessions']} session(s); "
            f"passed recorded={s['passed_recorded']} corrected={s['passed_corrected']} "
            f"(wrongly failed={s['wrongly_failed']}, wrongly passed={s['wrongly_passed']})"
        )
    if args.rows:
        for r in rows:
            print(r)
    return 0


if __name__ == "__main__":
    sys.exit(main())
