"""Raw biometric audio is verified but never stored or exported."""

import base64
import csv
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("HCO_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="hco-test-"), "unused.db"))

import pytest  # noqa: E402
from tests.conftest import BindingClient as TestClient  # noqa: E402

import admin_auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
import privacy  # noqa: E402

AUDIO = base64.b64encode(b"\x1a\x45\xdf\xa3" + bytes(range(256)) * 8).decode()
PURGE = Path(__file__).resolve().parents[2] / "scripts" / "purge_audio.py"


def test_redact_response():
    out = privacy.redact_response({"audio_b64": AUDIO, "other": 1})
    assert "audio_b64" not in out
    assert out == {
        "other": 1,
        "audio_present": True,
        "audio_b64_length": len(AUDIO),
        "audio_bytes": 4 + 256 * 8,
        "audio_redacted": True,
    }
    assert privacy.redact_response({"audio_b64": ""})["audio_present"] is False
    assert privacy.redact_response({"answer": "5"}) == {"answer": "5"}
    assert privacy.redact_response_json('{"answer": "5"}') == '{"answer": "5"}'
    assert privacy.redact_response_json(None) is None


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = str(tmp_path / "t.db")
    monkeypatch.setattr(db, "DB_PATH", path)
    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", "pw")
    monkeypatch.setattr(admin_auth, "ADMIN_TOKEN_SECRET", "tok")
    with TestClient(main.app) as c:
        c.db_path = path
        yield c


def _biometric_trial(client, audio):
    sid = client.post("/api/session/start", json={}).json()["session_id"]
    cid = client.post(
        "/api/challenge/issue", json={"session_id": sid, "family": "biometric", "trial_index": 0}
    ).json()["challenge_id"]
    r = client.post(
        "/api/challenge/submit", json={"session_id": sid, "challenge_id": cid, "response": {"audio_b64": audio}}
    )
    return sid, cid, r.json()


def _stored_response(db_path):
    conn = sqlite3.connect(db_path)
    rows = [r[0] for r in conn.execute("SELECT response_raw FROM trials WHERE family = 'biometric'")]
    conn.close()
    return rows


def test_submit_verifies_full_audio_but_stores_metadata(client):
    _, _, result = _biometric_trial(client, AUDIO)
    assert result["correct"] is True and result["passed"] is True  # verifier saw the audio

    (stored,) = _stored_response(client.db_path)
    assert AUDIO[:100] not in stored
    assert json.loads(stored) == privacy.redact_response({"audio_b64": AUDIO})


def test_short_audio_still_fails(client):
    _, _, result = _biometric_trial(client, "AAAA")
    assert result["correct"] is False


def _insert_legacy_audio_row(db_path, session_id):
    conn = sqlite3.connect(db_path)
    conn.execute(
        """INSERT INTO trials (participant_id, session_id, family, trial_index, challenge_id,
               status, response_raw, correct, passed, created_at)
           VALUES ('p', ?, 'biometric', 1, 'legacy', 'submitted', ?, 1, 1, 'then')""",
        (session_id, json.dumps({"audio_b64": AUDIO})),
    )
    conn.commit()
    conn.close()


def test_export_strips_legacy_audio(client):
    sid, _, _ = _biometric_trial(client, AUDIO)
    _insert_legacy_audio_row(client.db_path, sid)

    text = client.get("/api/admin/export", headers={"Authorization": "Bearer tok"}).text
    assert AUDIO[:100] not in text
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == 2
    for row in rows:
        assert json.loads(row["response_raw"])["audio_redacted"] is True
    # legacy row is still intact in the database (not deleted)
    assert any(AUDIO in r for r in _stored_response(client.db_path))


def _run_purge(*args):
    return subprocess.run([sys.executable, str(PURGE), *args], capture_output=True, text=True)


def test_purge_script_dry_run_then_apply(client):
    sid, _, _ = _biometric_trial(client, AUDIO)
    _insert_legacy_audio_row(client.db_path, sid)
    before = Path(client.db_path).read_bytes()

    dry = _run_purge(client.db_path)
    assert dry.returncode == 0, dry.stderr
    assert "1 trial(s) contain raw audio" in dry.stdout
    assert Path(client.db_path).read_bytes() == before

    applied = _run_purge(client.db_path, "--apply")
    assert applied.returncode == 0, applied.stderr
    stored = _stored_response(client.db_path)
    assert all(AUDIO[:100] not in r for r in stored)
    assert AUDIO[:100].encode() not in Path(client.db_path).read_bytes()  # VACUUM removed old pages
    conn = sqlite3.connect(client.db_path)
    assert conn.execute("SELECT passed FROM trials WHERE challenge_id = 'legacy'").fetchone() == (1,)
    conn.close()


def test_documented_sql_purge(tmp_path):
    path = tmp_path / "x.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE trials (id INTEGER PRIMARY KEY, response_raw TEXT)")
    conn.execute("INSERT INTO trials (response_raw) VALUES (?)", (json.dumps({"audio_b64": AUDIO}),))
    conn.execute("INSERT INTO trials (response_raw) VALUES (?)", (json.dumps({"answer": "7"}),))
    doc = (Path(__file__).resolve().parents[2] / "docs" / "AUDIO_DATA.md").read_text()
    sql = doc.split("```sql", 1)[1].split("```", 1)[0]
    conn.executescript(sql)
    rows = [json.loads(r[0]) for r in conn.execute("SELECT response_raw FROM trials ORDER BY id")]
    conn.close()
    assert rows[0] == {"audio_present": True, "audio_b64_length": len(AUDIO), "audio_redacted": True}
    assert rows[1] == {"answer": "7"}
