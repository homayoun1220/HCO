"""Figure generation for HCO human study paper."""

import argparse
import os
from pathlib import Path
from typing import Dict, List, Optional

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns

from stats import compute_human_stats, compute_solver_stats, load_data

# Automated-solver results written by automated_solver_test.py (read-only here).
DEFAULT_SOLVER_CSV = Path(__file__).resolve().parent / "solver_results.csv"

plt.rcParams.update({
    "font.family": "serif",
    "font.size": 10,
    "axes.labelsize": 11,
    "axes.titlesize": 12,
    "figure.dpi": 150,
    "savefig.dpi": 300,
    "savefig.bbox": "tight",
})

FAMILIES = ["perceptual", "reasoning", "attention", "biometric"]
FAMILY_LABELS = ["Perceptual", "Reasoning", "Attention", "Biometric"]
OUTPUT_DIR = os.environ.get("HCO_FIGURES_DIR", "figures")


def plot_success_rates(
    human_stats: Dict[str, dict],
    solver_stats: Dict[str, dict],
    output_path: Optional[str] = None,
) -> str:
    """Grouped bar chart: human vs best solver success rate per family.

    Families with no solver trials are left without a solver bar.
    """
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = output_path or os.path.join(OUTPUT_DIR, "success_rates.pdf")

    x = np.arange(len(FAMILIES))
    width = 0.35

    human_rates = [human_stats[f]["success_rate"] for f in FAMILIES]
    solver_rates = [
        solver_stats[f]["success_rate"] if solver_stats[f]["n"] else np.nan for f in FAMILIES
    ]

    fig, ax = plt.subplots(figsize=(6, 4))
    ax.bar(x - width / 2, human_rates, width, label="Human", color="#00d4aa", edgecolor="black", linewidth=0.5)
    ax.bar(x + width / 2, solver_rates, width, label="Best Solver", color="#ff6b6b", edgecolor="black", linewidth=0.5)

    ax.set_ylabel("Success Rate")
    ax.set_xticks(x)
    ax.set_xticklabels(FAMILY_LABELS)
    ax.set_ylim(0, 1.05)
    ax.legend()
    ax.set_title("Success Rates: Human vs. Automated Solver")
    ax.yaxis.grid(True, alpha=0.3)

    fig.savefig(path, format="pdf")
    plt.close(fig)
    return path


def plot_latency_distribution(
    df: pd.DataFrame,
    output_path: Optional[str] = None,
) -> str:
    """Violin plot of response latencies, human vs solvers."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = output_path or os.path.join(OUTPUT_DIR, "latency_distribution.pdf")

    plot_df = df.copy()
    plot_df["group"] = plot_df["participant_id"].apply(
        lambda p: "Human" if not str(p).startswith("solver_") else "Solver"
    )

    fig, ax = plt.subplots(figsize=(7, 4))
    sns.violinplot(
        data=plot_df,
        x="family",
        y="latency",
        hue="group",
        split=True,
        palette={"Human": "#00d4aa", "Solver": "#ff6b6b"},
        ax=ax,
        order=FAMILIES,
    )
    ax.set_xlabel("Challenge Family")
    ax.set_ylabel("Response Latency (s)")
    ax.set_title("Latency Distribution by Family")
    ax.set_xticklabels(FAMILY_LABELS)

    fig.savefig(path, format="pdf")
    plt.close(fig)
    return path


def plot_failure_breakdown(
    df: pd.DataFrame,
    output_path: Optional[str] = None,
) -> str:
    """Stacked bar: latency fail vs correctness fail per solver/group."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    path = output_path or os.path.join(OUTPUT_DIR, "failure_breakdown.pdf")

    plot_df = df.copy()
    plot_df["group"] = plot_df["participant_id"].apply(
        lambda p: "Human" if not str(p).startswith("solver_") else str(p).replace("solver_", "Solver: ")
    )

    groups = plot_df["group"].unique()
    latency_rates = []
    correctness_rates = []

    for g in groups:
        gdf = plot_df[plot_df["group"] == g]
        n = len(gdf) or 1
        latency_rates.append(gdf["latency_fail"].astype(float).sum() / n)
        correctness_rates.append(gdf["correctness_fail"].astype(float).sum() / n)

    fig, ax = plt.subplots(figsize=(6, 4))
    x = np.arange(len(groups))
    ax.bar(x, latency_rates, label="Latency Fail", color="#ff4444", edgecolor="black", linewidth=0.5)
    ax.bar(x, correctness_rates, bottom=latency_rates, label="Correctness Fail", color="#ffaa00", edgecolor="black", linewidth=0.5)

    ax.set_ylabel("Failure Rate")
    ax.set_xticks(x)
    ax.set_xticklabels(groups, rotation=15, ha="right")
    ax.legend()
    ax.set_title("Failure Breakdown by Group")
    ax.yaxis.grid(True, alpha=0.3)

    fig.savefig(path, format="pdf")
    plt.close(fig)
    return path


def load_solver_data(csv_path: str) -> pd.DataFrame:
    """Load automated-solver trials from solver_results.csv.

    Rows are shaped like human trials from the database, with
    participant_id = "solver_<solver name>", so the plotting and stats helpers
    can treat both the same way.
    """
    raw = pd.read_csv(csv_path)
    bool_cols = ["correct", "passed", "latency_fail", "correctness_fail"]
    df = pd.DataFrame(
        {
            "participant_id": "solver_" + raw["solver"].astype(str),
            "family": raw["family"],
            "latency": pd.to_numeric(raw["latency"], errors="coerce"),
        }
    )
    for col in bool_cols:
        df[col] = raw[col].astype(str).str.strip().str.lower().eq("true").astype(int)
    return df


def solver_names(df: pd.DataFrame) -> List[str]:
    ids = df["participant_id"].dropna().astype(str)
    return sorted({p[len("solver_"):] for p in ids if p.startswith("solver_")})


def best_solver_stats(df: pd.DataFrame) -> Dict[str, dict]:
    """Per family, the stats of the solver with the highest success rate."""
    per_solver = [compute_solver_stats(df, name) for name in solver_names(df)]
    best: Dict[str, dict] = {}
    for family in FAMILIES:
        candidates = [s[family] for s in per_solver if s[family]["n"]]
        best[family] = (
            max(candidates, key=lambda s: s["success_rate"])
            if candidates
            else {"n": 0, "success_rate": 0.0}
        )
    return best


def generate_all_figures(db_path: str, solver_csv: str = str(DEFAULT_SOLVER_CSV)) -> Dict[str, str]:
    """Generate all paper figures: human data from the database, solver data from the CSV."""
    human_df = load_data(db_path)
    human_df = human_df[~human_df["participant_id"].astype(str).str.startswith("solver_")]
    solver_df = load_solver_data(solver_csv)
    df = pd.concat([human_df, solver_df], ignore_index=True, sort=False)

    human = compute_human_stats(df)
    solver = best_solver_stats(df)

    return {
        "success_rates": plot_success_rates(human, solver),
        "latency_distribution": plot_latency_distribution(df),
        "failure_breakdown": plot_failure_breakdown(df),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate HCO study figures.")
    parser.add_argument("db", nargs="?", default="../backend/hco_study.db", help="study SQLite database")
    parser.add_argument(
        "--solver-csv",
        default=str(DEFAULT_SOLVER_CSV),
        help="automated solver results (default: analysis/solver_results.csv)",
    )
    args = parser.parse_args()
    paths = generate_all_figures(args.db, args.solver_csv)
    for name, path in paths.items():
        print(f"{name}: {path}")
