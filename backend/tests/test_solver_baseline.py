"""Solver baseline is computed from analysis/solver_results.csv, not hard-coded."""

import json
import math
import os
import tempfile

os.environ.setdefault("HCO_DB_PATH", os.path.join(tempfile.mkdtemp(prefix="hco-test-"), "unused.db"))

import pytest  # noqa: E402
from tests.conftest import BindingClient as TestClient  # noqa: E402

import admin_analytics  # noqa: E402
import admin_auth  # noqa: E402
import db  # noqa: E402
import main  # noqa: E402
import solver_baseline  # noqa: E402
from challenges import perceptual, reasoning  # noqa: E402

CSV = """solver,family,trial,latency,correct,passed,latency_fail,correctness_fail,response_raw,error
fast,reasoning,1,1.0,True,True,False,False,9,
fast,reasoning,2,3.0,True,True,False,False,9,
fast,reasoning,3,0.5,False,False,False,True,8,
slow,reasoning,1,5.0,True,True,False,False,9,
slow,perceptual,1,9.0,True,False,True,False,1,
"""


@pytest.fixture(autouse=True)
def _clear_cache():
    solver_baseline.load_baseline.cache_clear()
    yield
    solver_baseline.load_baseline.cache_clear()


def test_compute_from_csv(tmp_path):
    path = tmp_path / "results.csv"
    path.write_text(CSV)
    result = solver_baseline.compute_baseline(path)
    assert result["trials"] == 5
    fast = result["families"]["reasoning"]["solvers"][0]
    assert fast == {
        "solver": "fast",
        "n": 3,
        "success_rate": 0.667,
        "mean_latency": 1.5,
        "mean_pass_latency": 2.0,
        "auto_tau_h": math.floor(12.0 / 2.0),
    }
    assert result["families"]["reasoning"]["strongest"]["solver"] == "fast"
    # no passed trial -> no throughput
    assert result["families"]["perceptual"]["strongest"]["auto_tau_h"] == 0


def test_bundled_json_matches_the_csv():
    """Fails if solver_results.csv changes without regenerating the JSON:
    run `python solver_baseline.py ../analysis/solver_results.csv --write`."""
    with open(solver_baseline.BUNDLED_JSON) as f:
        bundled = json.load(f)
    assert bundled == solver_baseline.compute_baseline(solver_baseline.DEFAULT_CSV)


def test_deadlines_match_generators():
    assert solver_baseline.DELTA_RESP["perceptual"] == perceptual.generate_challenge()[0]["delta_resp"]
    assert solver_baseline.DELTA_RESP["reasoning"] == reasoning.generate_challenge()[0]["delta_resp"]


def test_no_hard_coded_table2_numbers():
    assert not hasattr(admin_analytics, "PAPER_BASELINE")
    for value in ("18.4", "22.1"):
        assert value not in open(admin_analytics.__file__).read()


def test_env_override(tmp_path, monkeypatch):
    path = tmp_path / "results.csv"
    path.write_text(CSV)
    monkeypatch.setenv("HCO_SOLVER_RESULTS_CSV", str(path))
    assert solver_baseline.load_baseline()["trials"] == 5


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setattr(admin_auth, "ADMIN_PASSWORD", "pw")
    monkeypatch.setattr(admin_auth, "ADMIN_TOKEN_SECRET", "tok")
    with TestClient(main.app) as c:
        yield c


def test_public_endpoint(client):
    r = client.get("/api/solver-baseline")
    assert r.status_code == 200
    assert r.json() == solver_baseline.compute_baseline(solver_baseline.DEFAULT_CSV)


def test_admin_speed_trial_report_uses_csv_baseline(client):
    sid = client.post("/api/session/start", json={"mode": "speed_trial", "family": "reasoning"}).json()[
        "session_id"
    ]
    cid = client.post(
        "/api/challenge/issue", json={"session_id": sid, "family": "reasoning", "trial_index": 0}
    ).json()["challenge_id"]
    client.post("/api/challenge/submit", json={"session_id": sid, "challenge_id": cid, "response": {"answer": "0"}})
    client.post("/api/session/complete", json={"session_id": sid})

    report = client.get("/api/admin/speed-trials", headers={"Authorization": "Bearer tok"}).json()
    expected = solver_baseline.compute_baseline(solver_baseline.DEFAULT_CSV)["families"]["reasoning"]
    (row,) = report["families"]
    assert "paper_baseline" not in row
    assert row["solver_baseline"] == {**expected["strongest"], "delta_resp": expected["delta_resp"]}
    assert report["solver_baseline_trials"] == 600
