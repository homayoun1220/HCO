"""The read-only detector in analysis/fibonacci_affected.py finds exactly the
rows scored with the old a+3b key, on both the current and the pre-Speed-Trial
schema (no sessions.mode column)."""

import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

import db as appdb

SCRIPT = Path(__file__).resolve().parents[2] / "analysis" / "fibonacci_affected.py"


def _load_detector():
    spec = importlib.util.spec_from_file_location("fibonacci_affected", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# (sequence_type, a, b, stored key, answer, latency, delta_resp)
ROWS = [
    ("fibonacci", 2, 3, 2 + 3 * 3, "13", 3.0, 12.0),  # true answer, wrongly failed
    ("fibonacci", 2, 3, 2 + 3 * 3, "11", 3.0, 12.0),  # old key, wrongly passed
    ("fibonacci", 1, 1, 1 + 3 * 1, "5", 20.0, 12.0),  # true answer but late
    ("fibonacci", 1, 1, 2 + 3 * 1, "5", 3.0, 12.0),   # issued after the fix
    ("arithmetic", 1, 2, 9, "9", 3.0, 12.0),
]


def _build_db(path, with_mode):
    conn = sqlite3.connect(path)
    conn.executescript(appdb.SCHEMA)
    if with_mode:
        conn.execute("ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'standard'")
    conn.execute(
        "INSERT INTO sessions (id, participant_id, prolific_pid, study_id, block_order, started_at)"
        " VALUES ('s1', 'p1', '', '', '[]', 'now')"
    )
    for i, (kind, a, b, key, answer, latency, delta) in enumerate(ROWS):
        seq = [a, b, a + b, a + 2 * b] if kind == "fibonacci" else [1, 3, 5, 7]
        correct = int(answer) == key
        late = latency > delta
        conn.execute(
            """INSERT INTO trials (participant_id, session_id, family, trial_index,
                   challenge_id, t_issue, t_recv, latency, correct, passed,
                   latency_fail, correctness_fail, delta_resp, response_raw, status,
                   challenge_data, nonce, created_at)
               VALUES ('p1', 's1', 'reasoning', ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?,
                       'submitted', ?, 'n', 'now')""",
            (
                i, f"c{i}", latency, latency, correct, correct and not late, late,
                (not correct) and not late, delta, json.dumps({"answer": answer}),
                json.dumps({"sequence": seq, "sequence_type": kind, "correct_answer": key}),
            ),
        )
    conn.commit()
    conn.close()


@pytest.mark.parametrize("with_mode", [True, False])
def test_detects_only_old_key_rows(tmp_path, with_mode):
    path = tmp_path / "study.db"
    _build_db(path, with_mode)
    before = path.read_bytes()

    summary, rows = _load_detector().summarize(str(path))

    assert [r["id"] for r in rows] == [1, 2, 3]
    assert [r["passed_corrected"] for r in rows] == [1, 0, 0]
    assert summary == [
        {
            "mode": "standard",
            "affected_trials": 3,
            "submitted": 3,
            "sessions": 1,
            "passed_recorded": 1,
            "passed_corrected": 1,
            "wrongly_failed": 1,
            "wrongly_passed": 1,
        }
    ]
    assert path.read_bytes() == before  # opened read-only
