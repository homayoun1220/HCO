"""SQLite database layer using aiosqlite."""

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import aiosqlite

import privacy

# Every session carries a storage flag, `dataset`, set once at creation:
#   study  - the Prolific study (standard, speed_trial)
#   public - the public "Test yourself" mode (self_test)
#   lab    - the developer playground
# Study exports, statistics and the admin session list read dataset='study'
# only, so self-test and lab data never mix with study data.
DATASET_BY_MODE = {"standard": "study", "speed_trial": "study", "self_test": "public", "lab": "lab"}
STUDY_MODES = tuple(m for m, d in DATASET_BY_MODE.items() if d == "study")

DB_PATH = os.environ.get("HCO_DB_PATH", os.path.join(os.path.dirname(__file__), "hco_study.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    participant_id TEXT NOT NULL,
    prolific_pid TEXT,
    study_id TEXT,
    block_order TEXT NOT NULL,
    started_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS trials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    participant_id TEXT NOT NULL,
    session_id TEXT NOT NULL,
    family TEXT NOT NULL,
    trial_index INTEGER NOT NULL,
    challenge_id TEXT NOT NULL UNIQUE,
    t_issue REAL,
    t_recv REAL,
    latency REAL,
    correct BOOLEAN,
    passed BOOLEAN,
    latency_fail BOOLEAN,
    correctness_fail BOOLEAN,
    delta_resp REAL,
    response_raw TEXT,
    status TEXT DEFAULT 'issued',
    challenge_data TEXT,
    nonce TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (session_id) REFERENCES sessions(id)
);

CREATE INDEX IF NOT EXISTS idx_trials_session ON trials(session_id);
CREATE INDEX IF NOT EXISTS idx_trials_participant ON trials(participant_id);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


V1_SCHEMA = """
CREATE TABLE IF NOT EXISTS api_clients (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL UNIQUE,
    key_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT,
    site_key TEXT UNIQUE,
    allowed_origins TEXT
);

CREATE TABLE IF NOT EXISTS v1_challenges (
    tag TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    identity TEXT NOT NULL,
    window_index INTEGER NOT NULL,
    binding_index INTEGER NOT NULL,
    family TEXT NOT NULL,
    difficulty INTEGER NOT NULL,
    seed TEXT NOT NULL,
    marker TEXT NOT NULL,
    t_issue REAL NOT NULL,
    delta_resp REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'issued',
    correct INTEGER,
    accepted INTEGER,
    reason TEXT,
    t_recv REAL,
    latency REAL,
    challenge_sig TEXT NOT NULL,
    verdict_sig TEXT,
    channels TEXT,
    UNIQUE (client_id, identity, window_index, binding_index)
);

-- One row per (window, channel, identity) a channel has credited (participation.py).
CREATE TABLE IF NOT EXISTS v1_channel_credits (
    window_index INTEGER NOT NULL,
    kind TEXT NOT NULL,
    channel TEXT NOT NULL,
    client_id TEXT NOT NULL,
    identity TEXT NOT NULL,
    credited_at REAL NOT NULL,
    PRIMARY KEY (window_index, kind, channel, client_id, identity)
);
CREATE INDEX IF NOT EXISTS idx_v1_credits_channel ON v1_channel_credits (window_index, kind, channel);

CREATE INDEX IF NOT EXISTS idx_v1_identity_window
    ON v1_challenges (client_id, identity, window_index);
"""


async def _migrate(db: aiosqlite.Connection) -> None:
    """Additive, idempotent schema migrations for columns added after initial release."""
    async with db.execute("PRAGMA table_info(sessions)") as cursor:
        columns = {row[1] async for row in cursor}
    if "mode" not in columns:
        await db.execute("ALTER TABLE sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'standard'")
    if "dataset" not in columns:
        # Existing rows predate the self-test and lab: they are study data,
        # except lab sessions created on the development branches.
        await db.execute("ALTER TABLE sessions ADD COLUMN dataset TEXT NOT NULL DEFAULT 'study'")
        await db.execute("UPDATE sessions SET dataset = 'lab' WHERE mode = 'lab'")
    if "nickname" not in columns:
        # Optional, opt-in leaderboard name for public self-test sessions only.
        await db.execute("ALTER TABLE sessions ADD COLUMN nickname TEXT")
    if "prolific_session_id" not in columns:
        # Prolific's SESSION_ID URL parameter (one per participant attempt).
        await db.execute("ALTER TABLE sessions ADD COLUMN prolific_session_id TEXT")
    async with db.execute("PRAGMA table_info(trials)") as cursor:
        trial_columns = {row[1] async for row in cursor}
    # Plugin families: the seed and difficulty regenerate the exact challenge.
    if "difficulty" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN difficulty INTEGER")
    if "seed" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN seed TEXT")
    if "difficulty_source" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN difficulty_source TEXT")
    # Identity binding (crypto.py): time window of the challenge and the
    # server's Ed25519 signatures over the issued challenge and the verdict.
    if "window_index" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN window_index INTEGER")
    if "challenge_sig" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN challenge_sig TEXT")
    async with db.execute("PRAGMA table_info(v1_challenges)") as cursor:
        v1_columns = {row[1] for row in await cursor.fetchall()}
    async with db.execute("PRAGMA table_info(api_clients)") as cursor:
        client_columns = {row[1] for row in await cursor.fetchall()}
    if client_columns and "site_key" not in client_columns:
        await db.execute("ALTER TABLE api_clients ADD COLUMN site_key TEXT")
        await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_api_clients_site_key ON api_clients (site_key)")
    if client_columns and "allowed_origins" not in client_columns:
        await db.execute("ALTER TABLE api_clients ADD COLUMN allowed_origins TEXT")
    if v1_columns and "channels" not in v1_columns:
        await db.execute("ALTER TABLE v1_challenges ADD COLUMN channels TEXT")
    if "binding_index" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN binding_index INTEGER")
    if "verdict_sig" not in trial_columns:
        await db.execute("ALTER TABLE trials ADD COLUMN verdict_sig TEXT")
    await db.commit()


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript(SCHEMA)
        await db.executescript(V1_SCHEMA)
        await db.commit()
        await _migrate(db)


async def create_session(
    session_id: str,
    participant_id: str,
    prolific_pid: str,
    study_id: str,
    block_order: List[str],
    mode: str = "standard",
    prolific_session_id: str = "",
) -> None:
    dataset = DATASET_BY_MODE[mode]
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            """
            INSERT INTO sessions (id, participant_id, prolific_pid, study_id, prolific_session_id,
                                  block_order, started_at, mode, dataset)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session_id,
                participant_id,
                prolific_pid,
                study_id,
                prolific_session_id,
                json.dumps(block_order),
                utc_now(),
                mode,
                dataset,
            ),
        )
        await db.commit()


async def get_session(session_id: str) -> Optional[Dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            result = dict(row)
            result["block_order"] = json.loads(result["block_order"])
            return result


async def complete_session(session_id: str) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "UPDATE sessions SET completed_at = ? WHERE id = ?",
            (utc_now(), session_id),
        )
        await db.commit()


async def issue_challenge(
    participant_id: str,
    session_id: str,
    family: str,
    trial_index: int,
    challenge_id: str,
    t_issue: float,
    delta_resp: float,
    challenge_data: Dict[str, Any],
    nonce: str,
    difficulty: Optional[int] = None,
    seed: Optional[str] = None,
    difficulty_source: Optional[str] = None,
    window_index: Optional[int] = None,
    challenge_sig: Optional[str] = None,
    binding_index: Optional[int] = None,
) -> bool:
    """Insert an issued trial. False if a trial with this binding tag exists."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            INSERT OR IGNORE INTO trials (
                participant_id, session_id, family, trial_index, challenge_id,
                t_issue, delta_resp, challenge_data, nonce, status, created_at,
                difficulty, seed, difficulty_source, window_index, challenge_sig,
                binding_index
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                participant_id,
                session_id,
                family,
                trial_index,
                challenge_id,
                t_issue,
                delta_resp,
                json.dumps(challenge_data),
                nonce,
                utc_now(),
                difficulty,
                seed,
                difficulty_source,
                window_index,
                challenge_sig,
                binding_index,
            ),
        )
        await db.commit()
        return cursor.rowcount == 1


async def family_history(session_id: str, family: str) -> List[Tuple[Optional[int], Optional[bool]]]:
    """(difficulty, passed) of a session's trials of one family, oldest first."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            "SELECT difficulty, passed FROM trials WHERE session_id = ? AND family = ? ORDER BY id",
            (session_id, family),
        )
        rows = await cursor.fetchall()
    return [(r[0], None if r[1] is None else bool(r[1])) for r in rows]


async def get_trial_by_challenge_id(challenge_id: str) -> Optional[Dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM trials WHERE challenge_id = ?", (challenge_id,)
        ) as cursor:
            row = await cursor.fetchone()
            if row is None:
                return None
            result = dict(row)
            if result.get("challenge_data"):
                result["challenge_data"] = json.loads(result["challenge_data"])
            if result.get("response_raw"):
                result["response_raw"] = json.loads(result["response_raw"])
            return result


async def submit_trial(
    challenge_id: str,
    t_recv: float,
    latency: float,
    correct: bool,
    passed: bool,
    latency_fail: bool,
    correctness_fail: bool,
    response_raw: Dict[str, Any],
    verdict_sig: Optional[str] = None,
) -> bool:
    """Record an answer once. False if the trial was already answered (replay),
    including a concurrent submission that won the race."""
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute(
            """
            UPDATE trials SET
                t_recv = ?, latency = ?, correct = ?, passed = ?,
                latency_fail = ?, correctness_fail = ?,
                response_raw = ?, status = 'submitted', verdict_sig = ?
            WHERE challenge_id = ? AND status = 'issued'
            """,
            (
                t_recv,
                latency,
                correct,
                passed,
                latency_fail,
                correctness_fail,
                json.dumps(response_raw),
                verdict_sig,
                challenge_id,
            ),
        )
        await db.commit()
        return cursor.rowcount == 1


async def count_submitted_trials(session_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM trials WHERE session_id = ? AND status = 'submitted'",
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] or 0


async def get_session_score(session_id: str) -> Dict[str, int]:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            """
            SELECT COUNT(*) as total,
                   SUM(CASE WHEN passed = 1 THEN 1 ELSE 0 END) as passed
            FROM trials WHERE session_id = ? AND status = 'submitted'
            """,
            (session_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return {"total": row[0] or 0, "passed": row[1] or 0}


async def export_trials_csv(clean_only: bool = False) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        query = """
            SELECT t.id, t.participant_id, t.session_id, t.family, t.trial_index,
                   t.challenge_id, t.t_issue, t.t_recv, t.latency, t.correct, t.passed,
                   t.latency_fail, t.correctness_fail, t.delta_resp, t.response_raw,
                   t.status, t.created_at, s.mode, t.difficulty, t.seed, t.difficulty_source
            FROM trials t
            JOIN sessions s ON s.id = t.session_id
            WHERE s.dataset = 'study'
        """
        if clean_only:
            query += """
            AND t.status = 'submitted'
              AND t.session_id IN (
                SELECT s.id FROM sessions s
                WHERE s.completed_at IS NOT NULL
                  AND s.mode = 'standard'
                  AND (SELECT COUNT(*) FROM trials tt
                       WHERE tt.session_id = s.id AND tt.status = 'submitted') = 20
              )
            ORDER BY t.id
            """
        else:
            query += " ORDER BY t.id"

        async with db.execute(query) as cursor:
            rows = await cursor.fetchall()

    if not rows:
        return "id,participant_id,session_id,family,trial_index,challenge_id,t_issue,t_recv,latency,correct,passed,latency_fail,correctness_fail,delta_resp,response_raw,status,created_at,mode,difficulty,seed,difficulty_source\n"

    headers = rows[0].keys()
    lines = [",".join(headers)]
    for row in rows:
        values = []
        for h in headers:
            val = row[h]
            if h == "response_raw":
                # Rows stored before audio redaction may still contain audio.
                val = privacy.redact_response_json(val)
            if val is None:
                values.append("")
            elif isinstance(val, str) and ("," in val or '"' in val):
                values.append(f'"{val.replace(chr(34), chr(34)+chr(34))}"')
            else:
                values.append(str(val))
        lines.append(",".join(values))
    return "\n".join(lines) + "\n"


async def get_admin_stats(active_window_seconds: int = 900) -> Dict[str, Any]:
    import time

    now = time.time()
    active_since = now - active_window_seconds

    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute("SELECT COUNT(*) FROM sessions WHERE mode = 'standard'") as cursor:
            sessions_total = (await cursor.fetchone())[0]

        async with db.execute(
            "SELECT COUNT(*) FROM sessions WHERE completed_at IS NOT NULL AND mode = 'standard'"
        ) as cursor:
            participants_completed = (await cursor.fetchone())[0]

        async with db.execute(
            """
            SELECT COUNT(*) FROM sessions s
            WHERE s.completed_at IS NOT NULL
              AND s.mode = 'standard'
              AND (SELECT COUNT(*) FROM trials t
                   WHERE t.session_id = s.id AND t.status = 'submitted') = 20
            """
        ) as cursor:
            participants_clean = (await cursor.fetchone())[0]

        async with db.execute(
            """
            SELECT COUNT(DISTINCT t.participant_id) FROM trials t
            JOIN sessions s ON s.id = t.session_id
            WHERE t.status = 'submitted' AND s.mode = 'standard'
            """
        ) as cursor:
            participants_with_trials = (await cursor.fetchone())[0]

        async with db.execute(
            """
            SELECT COUNT(DISTINCT t.session_id) FROM trials t
            JOIN sessions s ON s.id = t.session_id
            WHERE t.status = 'submitted'
              AND t.t_recv >= ?
              AND s.completed_at IS NULL
              AND s.mode = 'standard'
            """,
            (active_since,),
        ) as cursor:
            participants_active_now = (await cursor.fetchone())[0]

        async with db.execute(
            """
            SELECT COUNT(*) FROM sessions s
            WHERE completed_at IS NULL
              AND s.mode = 'standard'
              AND id IN (SELECT DISTINCT session_id FROM trials WHERE status = 'submitted')
            """
        ) as cursor:
            sessions_in_progress = (await cursor.fetchone())[0]

        async with db.execute(
            """
            SELECT COUNT(*), SUM(t.passed) FROM trials t
            JOIN sessions s ON s.id = t.session_id
            WHERE t.status = 'submitted' AND s.mode = 'standard'
            """
        ) as cursor:
            row = await cursor.fetchone()
            trials_submitted = row[0] or 0
            trials_passed = row[1] or 0

        by_family = []
        async with db.execute(
            """
            SELECT t.family,
                   COUNT(*) AS n,
                   SUM(t.passed) AS passed,
                   AVG(t.latency) AS mean_latency,
                   AVG(t.latency_fail) AS latency_fail_rate,
                   AVG(t.correctness_fail) AS correctness_fail_rate
            FROM trials t
            JOIN sessions s ON s.id = t.session_id
            WHERE t.status = 'submitted' AND s.mode = 'standard'
            GROUP BY t.family ORDER BY t.family
            """
        ) as cursor:
            for row in await cursor.fetchall():
                n = row["n"] or 0
                passed = row["passed"] or 0
                by_family.append(
                    {
                        "family": row["family"],
                        "n": n,
                        "pass_rate": round(passed / n, 3) if n else 0.0,
                        "mean_latency": round(row["mean_latency"] or 0.0, 2),
                        "latency_fail_rate": round(row["latency_fail_rate"] or 0.0, 3),
                        "correctness_fail_rate": round(row["correctness_fail_rate"] or 0.0, 3),
                    }
                )

    return {
        "generated_at": now,
        "participants_with_trials": participants_with_trials,
        "participants_completed": participants_completed,
        "participants_clean": participants_clean,
        "participants_active_now": participants_active_now,
        "sessions_total": sessions_total,
        "sessions_in_progress": sessions_in_progress,
        "trials_submitted": trials_submitted,
        "trials_passed": trials_passed,
        "overall_pass_rate": round(trials_passed / trials_submitted, 3) if trials_submitted else 0.0,
        "active_window_minutes": active_window_seconds // 60,
        "by_family": by_family,
    }


async def get_admin_sessions(total_trials: int = 20) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT s.id, s.participant_id, s.prolific_pid, s.study_id, s.prolific_session_id, s.started_at, s.completed_at, s.mode,
                   (SELECT COUNT(*) FROM trials t
                    WHERE t.session_id = s.id AND t.status = 'submitted') AS trial_count,
                   (SELECT SUM(passed) FROM trials t
                    WHERE t.session_id = s.id AND t.status = 'submitted') AS passed_count,
                   (SELECT MAX(t_recv) FROM trials t
                    WHERE t.session_id = s.id AND t.status = 'submitted') AS last_activity
            FROM sessions s
            WHERE s.dataset = 'study'
            ORDER BY s.started_at DESC
            """
        ) as cursor:
            rows = await cursor.fetchall()

    sessions = []
    for row in rows:
        trial_count = row["trial_count"] or 0
        completed = row["completed_at"] is not None
        mode = row["mode"] or "standard"

        if mode == "speed_trial":
            status = "speed_complete" if completed else ("in_progress" if trial_count > 0 else "started")
        elif completed and trial_count == total_trials:
            status = "clean"
        elif completed:
            status = "completed_incomplete"
        elif trial_count > 0:
            status = "in_progress"
        else:
            status = "started"

        sessions.append(
            {
                "session_id": row["id"],
                "participant_id": row["participant_id"],
                "prolific_pid": row["prolific_pid"] or "",
                "study_id": row["study_id"] or "",
                "prolific_session_id": row["prolific_session_id"] or "",
                "started_at": row["started_at"],
                "completed_at": row["completed_at"],
                "mode": mode,
                "trial_count": trial_count,
                "passed_count": row["passed_count"] or 0,
                "last_activity": row["last_activity"],
                "status": status,
            }
        )
    return sessions


def _clean_sessions_subquery(total_trials: int) -> str:
    return f"""
        SELECT s.id FROM sessions s
        WHERE s.completed_at IS NOT NULL
          AND s.mode = 'standard'
          AND (SELECT COUNT(*) FROM trials t
               WHERE t.session_id = s.id AND t.status = 'submitted') = {int(total_trials)}
    """


async def count_clean_sessions(total_trials: int = 20) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            f"SELECT COUNT(*) FROM ({_clean_sessions_subquery(total_trials)})"
        ) as cursor:
            row = await cursor.fetchone()
            return row[0] or 0


async def fetch_clean_trials(total_trials: int = 20) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            f"""
            SELECT family, latency, passed, correct, latency_fail, correctness_fail
            FROM trials t
            WHERE t.status = 'submitted'
              AND t.session_id IN ({_clean_sessions_subquery(total_trials)})
            ORDER BY t.id
            """
        ) as cursor:
            rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def fetch_clean_completion_timeline(total_trials: int = 20) -> List[Dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            f"""
            SELECT substr(s.completed_at, 1, 10) AS day, COUNT(*) AS completions
            FROM sessions s
            WHERE s.id IN ({_clean_sessions_subquery(total_trials)})
            GROUP BY day
            ORDER BY day
            """
        ) as cursor:
            rows = await cursor.fetchall()
    return [{"date": row["day"], "completions": row["completions"]} for row in rows if row["day"]]


async def get_speed_trial_stats() -> List[Dict[str, Any]]:
    """Per-family aggregates over completed Speed Trial rounds (mode='speed_trial')."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row

        async with db.execute(
            "SELECT id, block_order FROM sessions WHERE mode = 'speed_trial' AND completed_at IS NOT NULL"
        ) as cursor:
            session_rows = await cursor.fetchall()

        sessions_by_family: Dict[str, List[str]] = {}
        for row in session_rows:
            family_order = json.loads(row["block_order"])
            family = family_order[0] if family_order else None
            if family:
                sessions_by_family.setdefault(family, []).append(row["id"])

        results: List[Dict[str, Any]] = []
        for family, session_ids in sessions_by_family.items():
            placeholders = ",".join("?" for _ in session_ids)
            async with db.execute(
                f"""
                SELECT session_id, delta_resp,
                       COUNT(*) AS attempted,
                       SUM(passed) AS passed,
                       AVG(CASE WHEN passed THEN latency END) AS mean_pass_latency
                FROM trials
                WHERE status = 'submitted' AND session_id IN ({placeholders})
                GROUP BY session_id
                """,
                session_ids,
            ) as cursor:
                per_session = await cursor.fetchall()

            if not per_session:
                continue

            solves = [r["passed"] or 0 for r in per_session]
            accuracies = [(r["passed"] or 0) / r["attempted"] for r in per_session if r["attempted"]]
            pass_latencies = [r["mean_pass_latency"] for r in per_session if r["mean_pass_latency"] is not None]
            delta_resp = per_session[0]["delta_resp"] or 0.0
            mean_latency = sum(pass_latencies) / len(pass_latencies) if pass_latencies else 0.0

            results.append(
                {
                    "family": family,
                    "rounds": len(session_ids),
                    "mean_solves_per_round": round(sum(solves) / len(solves), 2) if solves else 0.0,
                    "mean_accuracy": round(sum(accuracies) / len(accuracies), 3) if accuracies else 0.0,
                    "mean_latency": round(mean_latency, 2),
                    "delta_resp": delta_resp,
                    "measured_tau_h": int(delta_resp // mean_latency) if mean_latency > 0 else 0,
                }
            )

        return results


# --------------------------------------------------------------------------
# Public self-test (dataset = 'public')
# --------------------------------------------------------------------------

async def find_issued_trial(session_id: str, family: str, trial_index: int) -> Optional[Dict[str, Any]]:
    """The trial already issued for this slot of the session, if any."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT * FROM trials WHERE session_id = ? AND family = ? AND trial_index = ? ORDER BY id DESC LIMIT 1",
            (session_id, family, trial_index),
        ) as cursor:
            row = await cursor.fetchone()
            return dict(row) if row else None


async def next_binding_index(participant_id: str, window_index: int) -> int:
    """Next challenge index j for this identity in this window."""
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT COALESCE(MAX(binding_index) + 1, 0) FROM trials WHERE participant_id = ? AND window_index = ?",
            (participant_id, window_index),
        ) as cursor:
            return (await cursor.fetchone())[0]


async def count_issued_trials(session_id: str) -> int:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT COUNT(*) FROM trials WHERE session_id = ?", (session_id,)) as cursor:
            return (await cursor.fetchone())[0]


async def get_session_trials(session_id: str) -> List[Dict[str, Any]]:
    """Submitted trials of one session (no challenge payloads or responses)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT family, trial_index, latency, correct, passed, latency_fail, delta_resp, difficulty
            FROM trials WHERE session_id = ? AND status = 'submitted' ORDER BY trial_index
            """,
            (session_id,),
        ) as cursor:
            return [dict(r) for r in await cursor.fetchall()]


async def public_session_trials() -> Dict[str, List[Dict[str, Any]]]:
    """Submitted trials of every completed public session, by session id."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT s.id AS sid, t.family, t.latency, t.passed, t.delta_resp, t.difficulty
            FROM sessions s LEFT JOIN trials t ON t.session_id = s.id AND t.status = 'submitted'
            WHERE s.dataset = 'public' AND s.completed_at IS NOT NULL
            """
        ) as cursor:
            rows = await cursor.fetchall()
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        trials = out.setdefault(r["sid"], [])
        if r["family"] is not None:
            trials.append({k: r[k] for k in ("family", "latency", "passed", "delta_resp", "difficulty")})
    return out


async def set_nickname(session_id: str, nickname: Optional[str]) -> None:
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE sessions SET nickname = ? WHERE id = ? AND dataset = 'public'", (nickname, session_id))
        await db.commit()


async def leaderboard_sessions(day: str) -> List[Dict[str, Any]]:
    """Completed public sessions with a nickname that started on `day` (UTC)."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT id, nickname, block_order FROM sessions
            WHERE dataset = 'public' AND completed_at IS NOT NULL AND nickname IS NOT NULL
              AND substr(started_at, 1, 10) = ?
            """,
            (day,),
        ) as cursor:
            sessions = [dict(r) for r in await cursor.fetchall()]
    out = []
    for s in sessions:
        out.append({"session_id": s["id"], "nickname": s["nickname"], "schedule": json.loads(s["block_order"]),
                    "trials": await get_session_trials(s["id"])})
    return out


async def public_trials() -> List[Dict[str, Any]]:
    """Submitted trials of all completed public self-test sessions."""
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT t.session_id, t.family, t.latency, t.passed, t.delta_resp, t.difficulty
            FROM trials t JOIN sessions s ON s.id = t.session_id
            WHERE s.dataset = 'public' AND s.completed_at IS NOT NULL AND t.status = 'submitted'
            """
        ) as cursor:
            return [dict(r) for r in await cursor.fetchall()]
