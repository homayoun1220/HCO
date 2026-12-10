"""Shared fixtures. Every test uses a fresh SQLite file under tmp_path; the
real study database is never opened."""

import os
import sqlite3
import tempfile

import pytest

# Point the default path at a throwaway file before `db` is imported anywhere,
# so nothing can ever touch backend/hco_study.db or /data.
os.environ["HCO_DB_PATH"] = os.path.join(tempfile.mkdtemp(prefix="hco-test-"), "unused.db")

import admin_auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ADMIN_PASSWORD = "test-password"
ADMIN_TOKEN = "test-token"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = str(tmp_path / "hco_study_test.db")
    monkeypatch.setattr(db, "DB_PATH", path)
    return path


@pytest.fixture
def admin_configured(monkeypatch):
    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setattr(admin_auth, "ADMIN_TOKEN_SECRET", ADMIN_TOKEN)


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    """Rate-limit state is per process: start every test with empty buckets."""
    from ratelimit import limiter

    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def client(db_path):
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def admin_headers(admin_configured):
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}


def private_challenge(db_path, challenge_id):
    """The challenge data the verifier sees (rebuilt from the seed for
    seed-only trials)."""
    import json

    from challenges import storage

    conn = sqlite3.connect(db_path)
    try:
        family, seed, difficulty, data = conn.execute(
            "SELECT family, seed, difficulty, challenge_data FROM trials WHERE challenge_id = ?", (challenge_id,)
        ).fetchone()
    finally:
        conn.close()
    return storage.stored_challenge(
        {"family": family, "seed": seed, "difficulty": difficulty, "challenge_data": json.loads(data)}
    )


def correct_response(family, data):
    if family == "perceptual":
        return {"selected_index": data["correct_index"]}
    if family == "reasoning":
        return {"answer": str(data["correct_answer"])}
    if family == "attention":
        return {"click": dict(data["stop_position"])}
    if family == "biometric":
        return {"audio_b64": "A" * 2000}
    raise ValueError(family)


def wrong_response(family, data):
    if family == "perceptual":
        return {"selected_index": (data["correct_index"] + 1) % 4}
    if family == "reasoning":
        return {"answer": str(data["correct_answer"] + 1)}
    if family == "attention":
        stop = data["stop_position"]
        return {"click": {"x": stop["x"] + 100, "y": stop["y"] + 100}}
    if family == "biometric":
        return {"audio_b64": ""}
    raise ValueError(family)
