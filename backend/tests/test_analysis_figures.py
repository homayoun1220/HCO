"""analysis/figures.py reads solver data from solver_results.csv, not the DB."""

import json
import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import pytest  # noqa: E402

ANALYSIS = Path(__file__).resolve().parents[2] / "analysis"
sys.path.insert(0, str(ANALYSIS))

import figures  # noqa: E402

SCHEMA = """
CREATE TABLE trials (
    id INTEGER PRIMARY KEY AUTOINCREMENT, participant_id TEXT, session_id TEXT,
    family TEXT, trial_index INTEGER, challenge_id TEXT, t_issue REAL, t_recv REAL,
    latency REAL, correct BOOLEAN, passed BOOLEAN, latency_fail BOOLEAN,
    correctness_fail BOOLEAN, delta_resp REAL, response_raw TEXT, status TEXT,
    challenge_data TEXT, nonce TEXT, created_at TEXT
);
"""

SOLVER_CSV = """solver,family,trial,latency,correct,passed,latency_fail,correctness_fail,response_raw,error
alpha,perceptual,1,2.0,True,True,False,False,0,
alpha,perceptual,2,9.0,True,False,True,False,1,
alpha,reasoning,1,1.0,False,False,False,True,30,
beta,perceptual,1,3.0,True,True,False,False,2,
beta,perceptual,2,3.0,True,True,False,False,2,
beta,reasoning,1,1.0,True,True,False,False,31,
"""


@pytest.fixture
def human_db(tmp_path):
    path = tmp_path / "study.db"
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    for i, family in enumerate(["perceptual", "reasoning", "attention", "biometric"] * 3):
        conn.execute(
            "INSERT INTO trials (participant_id, family, latency, correct, passed, latency_fail,"
            " correctness_fail, status, response_raw) VALUES (?, ?, ?, 1, ?, 0, ?, 'submitted', ?)",
            (f"human{i % 3}", family, 2.0 + i, i % 2, 1 - i % 2, json.dumps({})),
        )
    conn.commit()
    conn.close()
    return path


@pytest.fixture
def solver_csv(tmp_path):
    path = tmp_path / "solver_results.csv"
    path.write_text(SOLVER_CSV)
    return path


def test_load_solver_data(solver_csv):
    df = figures.load_solver_data(str(solver_csv))
    assert set(df["participant_id"]) == {"solver_alpha", "solver_beta"}
    assert df["passed"].tolist() == [1, 0, 0, 1, 1, 1]
    assert figures.solver_names(df) == ["alpha", "beta"]


def test_best_solver_per_family(solver_csv):
    best = figures.best_solver_stats(figures.load_solver_data(str(solver_csv)))
    assert best["perceptual"]["success_rate"] == 1.0  # beta beats alpha (0.5)
    assert best["reasoning"]["success_rate"] == 1.0
    assert best["attention"]["n"] == 0


def test_generate_all_figures(human_db, solver_csv, tmp_path, monkeypatch):
    out = tmp_path / "figs"
    monkeypatch.setattr(figures, "OUTPUT_DIR", str(out))
    before = solver_csv.read_bytes()
    paths = figures.generate_all_figures(str(human_db), str(solver_csv))
    assert set(paths) == {"success_rates", "latency_distribution", "failure_breakdown"}
    for p in paths.values():
        assert Path(p).read_bytes().startswith(b"%PDF")
    assert solver_csv.read_bytes() == before


def test_real_solver_csv_loads():
    df = figures.load_solver_data(str(figures.DEFAULT_SOLVER_CSV))
    assert len(df) == 600
    assert len(figures.solver_names(df)) == 3
