#!/usr/bin/env python3
"""
Create publication-ready charts from the six CSV outputs of
national_delegation_influence.R.

Expected input directory:
    output/national_delegation_influence/

Charts are written to:
    output/national_delegation_influence/graphics/

Usage:
    python analysis/plot_national_delegation_influence.py

Optional:
    python analysis/plot_national_delegation_influence.py \
        --input-dir output/national_delegation_influence \
        --output-dir output/national_delegation_influence/graphics
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Iterable

import matplotlib
matplotlib.use("Agg")  # Safe for servers and non-interactive environments.
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


EXPECTED_FILES = {
    "vote_level": "vote_level_analysis.csv",
    "contribution": "delegation_contribution.csv",
    "influence": "delegation_majority_influence.csv",
    "adjusted": "delegation_adjusted_effects.csv",
    "rankings": "delegation_rankings.csv",
    "diagnostics": "analysis_diagnostics.csv",
}

GROUP_COL = "member_group_short_label"
COUNTRY_COL = "member_country_code"


def safe_filename(value: object) -> str:
    """Convert a group label to a filesystem-safe filename component."""
    value = str(value).strip()
    value = re.sub(r"[^\w.-]+", "_", value, flags=re.UNICODE)
    return value.strip("._") or "unnamed_group"


def find_column(frame: pd.DataFrame, candidates: Iterable[str], description: str) -> str:
    for candidate in candidates:
        if candidate in frame.columns:
            return candidate
    raise ValueError(
        f"Could not find {description}. Expected one of: {', '.join(candidates)}. "
        f"Available columns: {', '.join(frame.columns)}"
    )


def numeric(frame: pd.DataFrame, columns: Iterable[str]) -> pd.DataFrame:
    frame = frame.copy()
    for col in columns:
        if col in frame.columns:
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame


def load_inputs(input_dir: Path) -> dict[str, pd.DataFrame]:
    missing = [
        filename for filename in EXPECTED_FILES.values()
        if not (input_dir / filename).is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "The following CSV inputs are missing from "
            f"{input_dir.resolve()}:\n  - " + "\n  - ".join(missing)
        )

    return {
        key: pd.read_csv(input_dir / filename, low_memory=False)
        for key, filename in EXPECTED_FILES.items()
    }


def save_figure(fig: plt.Figure, output_dir: Path, filename: str) -> None:
    fig.savefig(output_dir / filename, dpi=300, bbox_inches="tight")
    plt.close(fig)


def style_axes(ax: plt.Axes) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", alpha=0.22, linewidth=0.7)
    ax.set_axisbelow(True)


def plot_regression_forest(adjusted: pd.DataFrame, group_col: str,
                           output_dir: Path) -> int:
    """One odds-ratio forest plot per group, with 95% confidence intervals."""
    required = [
        "adjusted_odds_ratio", "ci_lower_odds_ratio",
        "ci_upper_odds_ratio", "model_status"
    ]
    missing = [c for c in required if c not in adjusted.columns]
    if missing:
        print(f"Skipping regression plots; adjusted CSV lacks: {missing}")
        return 0

    country_col = find_column(adjusted, ["country", COUNTRY_COL], "country column")
    data = numeric(adjusted, required[:3])
    count = 0

    for group, subset in data.groupby(group_col, dropna=True):
        subset = subset[
            subset["adjusted_odds_ratio"].gt(0)
            & subset["ci_lower_odds_ratio"].gt(0)
            & subset["ci_upper_odds_ratio"].gt(0)
            & subset["model_status"].astype(str).str.startswith("Fitted")
        ].copy()
        if subset.empty:
            print(f"No fitted country coefficients to plot for {group}; skipping.")
            continue

        subset = subset.sort_values("adjusted_odds_ratio")
        y = np.arange(len(subset))
        odds = subset["adjusted_odds_ratio"].to_numpy()
        lower = subset["ci_lower_odds_ratio"].to_numpy()
        upper = subset["ci_upper_odds_ratio"].to_numpy()

        fig_height = max(4.2, 0.34 * len(subset) + 1.6)
        fig, ax = plt.subplots(figsize=(9.2, fig_height))
        ax.errorbar(
            odds, y,
            xerr=np.vstack([odds - lower, upper - odds]),
            fmt="o", markersize=5, capsize=3, linewidth=1.2
        )
        ax.axvline(1, linestyle="--", linewidth=1.1, color="black", alpha=0.7)
        ax.set_xscale("log")
        ax.set_yticks(y)
        ax.set_yticklabels(subset[country_col].astype(str))
        ax.set_xlabel("Adjusted odds ratio (log scale; reference country = 1)")
        ax.set_ylabel("National delegation")
        ax.set_title(f"Country defection coefficients — {group}")
        ax.text(
            0.99, 0.02,
            "Vote fixed effects; standard errors clustered by vote\n"
            "Intervals: 95% confidence intervals",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=8,
            color="dimgray"
        )
        style_axes(ax)
        save_figure(fig, output_dir, f"regression_forest_{safe_filename(group)}.png")
        count += 1

    return count


def plot_group_bar(data: pd.DataFrame, group_col: str, value_col: str,
                   title: str, xlabel: str, output_dir: Path,
                   filename: str, top_n: int | None = None,
                   country_candidates: Iterable[str] = (COUNTRY_COL, "country")) -> bool:
    country_col = find_column(data, country_candidates, "country column")
    if value_col not in data.columns:
        print(f"Skipping {filename}; missing column {value_col}.")
        return False

    plot_data = numeric(data, [value_col]).dropna(subset=[value_col])
    if plot_data.empty:
        print(f"Skipping {filename}; no usable values.")
        return False

    groups = list(plot_data[group_col].dropna().unique())
    for group in groups:
        subset = plot_data[plot_data[group_col] == group].copy()
        subset = subset.sort_values(value_col, ascending=True)
        if top_n is not None:
            subset = subset.tail(top_n)
        if subset.empty:
            continue

        fig_height = max(4.0, 0.32 * len(subset) + 1.5)
        fig, ax = plt.subplots(figsize=(9.2, fig_height))
        ax.barh(subset[country_col].astype(str), subset[value_col])
        ax.set_title(f"{title} — {group}")
        ax.set_xlabel(xlabel)
        ax.set_ylabel("National delegation")
        style_axes(ax)
        save_figure(
            fig, output_dir,
            f"{filename}_{safe_filename(group)}.png"
        )
    return True


def plot_excess_defections(contribution: pd.DataFrame, group_col: str,
                           output_dir: Path, top_n: int = 15) -> int:
    """Diverging bars for excess defections relative to each group's raw rate."""
    value_col = "excess_defections_vs_group_rate"
    country_col = find_column(
        contribution, [COUNTRY_COL, "country"], "country column"
    )
    if value_col not in contribution.columns:
        print(f"Skipping excess-defection plots; missing {value_col}.")
        return 0

    data = numeric(contribution, [value_col])
    count = 0
    for group, subset in data.groupby(group_col, dropna=True):
        subset = subset.dropna(subset=[value_col]).sort_values(value_col)
        if subset.empty:
            continue
        subset = pd.concat([subset.head(top_n // 2), subset.tail(top_n - top_n // 2)])
        subset = subset.drop_duplicates(subset=[country_col])
        y = np.arange(len(subset))
        values = subset[value_col].to_numpy()

        fig, ax = plt.subplots(figsize=(9.2, max(4.0, 0.34 * len(subset) + 1.5)))
        ax.barh(y, values)
        ax.axvline(0, color="black", linewidth=1)
        ax.set_yticks(y)
        ax.set_yticklabels(subset[country_col].astype(str))
        ax.set_xlabel("Observed minus expected defections")
        ax.set_ylabel("National delegation")
        ax.set_title(f"Excess defections relative to group rate — {group}")
        style_axes(ax)
        save_figure(fig, output_dir, f"excess_defections_{safe_filename(group)}.png")
        count += 1
    return count


def plot_group_comparison(contribution: pd.DataFrame, group_col: str,
                          output_dir: Path) -> bool:
    """Compare pooled defection rates across political groups."""
    needed = {"defections", "classifiable_votes"}
    if not needed.issubset(contribution.columns):
        print("Skipping group comparison; contribution CSV lacks "
              "'defections' and/or 'classifiable_votes'.")
        return False

    data = numeric(contribution, ["defections", "classifiable_votes"])
    summary = data.groupby(group_col, dropna=True).agg(
        defections=("defections", "sum"),
        classifiable_votes=("classifiable_votes", "sum")
    )
    summary = summary[summary["classifiable_votes"] > 0]
    if summary.empty:
        print("Skipping group comparison; no classifiable votes.")
        return False

    summary["defection_rate_pct"] = (
        100 * summary["defections"] / summary["classifiable_votes"]
    )
    summary = summary.sort_values("defection_rate_pct")

    fig, ax = plt.subplots(figsize=(9.2, max(4.0, 0.42 * len(summary) + 1.5)))
    ax.barh(summary.index.astype(str), summary["defection_rate_pct"])
    ax.set_xlabel("Defections as a percentage of classifiable member-votes")
    ax.set_ylabel("Political group")
    ax.set_title("Overall defection rates by political group")
    style_axes(ax)
    save_figure(fig, output_dir, "political_group_defection_rates.png")
    return True


def plot_majority_impact(influence: pd.DataFrame, group_col: str,
                         output_dir: Path, top_n: int = 15) -> int:
    value_col = "majority_impact_rate_pct"
    country_col = find_column(influence, [COUNTRY_COL, "country"], "country column")
    if value_col not in influence.columns:
        print(f"Skipping majority-impact plots; missing {value_col}.")
        return 0

    data = numeric(influence, [value_col])
    count = 0
    for group, subset in data.groupby(group_col, dropna=True):
        subset = subset.dropna(subset=[value_col]).nlargest(top_n, value_col)
        if subset.empty:
            continue
        subset = subset.sort_values(value_col)
        fig, ax = plt.subplots(figsize=(9.2, max(4.0, 0.34 * len(subset) + 1.5)))
        ax.barh(subset[country_col].astype(str), subset[value_col])
        ax.set_xlabel("Majority impact rate (%)")
        ax.set_ylabel("National delegation")
        ax.set_title(f"Leave-one-delegation-out majority impact — {group}")
        style_axes(ax)
        save_figure(fig, output_dir, f"majority_impact_{safe_filename(group)}.png")
        count += 1
    return count


def plot_defection_rates(contribution: pd.DataFrame, group_col: str,
                         output_dir: Path, top_n: int = 15) -> int:
    value_col = "defection_rate_pct"
    country_col = find_column(
        contribution, [COUNTRY_COL, "country"], "country column"
    )
    if value_col not in contribution.columns:
        print(f"Skipping raw defection-rate plots; missing {value_col}.")
        return 0

    data = numeric(contribution, [value_col])
    count = 0
    for group, subset in data.groupby(group_col, dropna=True):
        subset = subset.dropna(subset=[value_col]).nlargest(top_n, value_col)
        if subset.empty:
            continue
        subset = subset.sort_values(value_col)
        fig, ax = plt.subplots(figsize=(9.2, max(4.0, 0.34 * len(subset) + 1.5)))
        ax.barh(subset[country_col].astype(str), subset[value_col])
        ax.set_xlabel("Defections as a percentage of classifiable member-votes")
        ax.set_ylabel("National delegation")
        ax.set_title(f"Highest observed defection rates — {group}")
        style_axes(ax)
        save_figure(fig, output_dir, f"raw_defection_rates_{safe_filename(group)}.png")
        count += 1
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir", type=Path,
        default=Path("output/2024-2029_national_delegation_influence"),
        help="Directory containing the six CSV output files."
    )
    parser.add_argument(
        "--output-dir", type=Path,
        default=Path("output/2024-2029_national_delegation_influence/graphics"),
        help="Directory in which PNG charts will be saved."
    )
    parser.add_argument(
        "--top-n", type=int, default=15,
        help="Number of countries shown in ranking charts (default: 15)."
    )
    args = parser.parse_args()

    if args.top_n < 1:
        parser.error("--top-n must be at least 1")

    try:
        tables = load_inputs(args.input_dir)
    except (FileNotFoundError, pd.errors.EmptyDataError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    args.output_dir.mkdir(parents=True, exist_ok=True)

    contribution = tables["contribution"]
    adjusted = tables["adjusted"]
    influence = tables["influence"]

    # The R outputs use member_group_short_label in all group-level CSVs.
    group_col = find_column(
        contribution, [GROUP_COL, "group"], "political-group column"
    )

    created = 0
    created += plot_regression_forest(adjusted, group_col, args.output_dir)
    created += plot_defection_rates(
        contribution, group_col, args.output_dir, args.top_n
    )
    created += plot_excess_defections(
        contribution, group_col, args.output_dir, args.top_n
    )
    created += plot_majority_impact(
        influence, group_col, args.output_dir, args.top_n
    )
    created += int(plot_group_comparison(contribution, group_col, args.output_dir))

    print(f"\nCreated {created} chart(s) in: {args.output_dir.resolve()}")
    if created == 0:
        print("No charts were created. Check that the CSVs contain the expected columns.")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
