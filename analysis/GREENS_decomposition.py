"""
Decompose the Greens/EFA defection-rate change by national delegation.

Uses the same definition as analysis/legislativeperiods_defections.py:
an MEP-vote is a defection when the individual position differs from the
European political group's majority position for that vote.

Outputs:
  delegation_summary.csv
  delegation_contributions.csv
  greens_term_summary.csv
  greens_delegation_rates.png
  greens_delegation_contributions.png
  01_rates_by_term_with_ci.png
  02_delegation_change_ranking.png
  03_contribution_to_overall_increase.png
  04_delegation_size_vs_contribution.png

Run from the repository root:
  python analysis/greens_delegation_decomposition.py
"""

from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

INPUT_FILE = Path("data/clean/all_votes_CLEANED.parquet")
OUTPUT_DIR = Path("output/greens_delegation_decomposition")
GROUP_NAME = "Greens/EFA"
TERMS = ["2019-2024", "2024-2029"]
VALID_POSITIONS = ["FOR", "AGAINST", "ABSTENTION"]

COUNTRY_COL = "member_country_code"
GROUP_COL = "member_group_short_label"
TERM_COL = "legislative_term"
VOTE_COL = "id"
POSITION_COL = "position"


def assign_term(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply the same legislative-term boundaries as the existing script."""
    frame = frame.copy()
    # Use pandas' format inference for compatibility with older pandas releases.
    frame["timestamp"] = pd.to_datetime(
        frame["timestamp"], errors="coerce", utc=True
    )
    frame[TERM_COL] = pd.NA

    first_start = pd.Timestamp("2019-07-02", tz="UTC")
    second_start = pd.Timestamp("2024-07-16", tz="UTC")

    frame.loc[
        frame["timestamp"].ge(first_start)
        & frame["timestamp"].lt(second_start),
        TERM_COL,
    ] = TERMS[0]
    frame.loc[frame["timestamp"].ge(second_start), TERM_COL] = TERMS[1]

    return frame[frame[TERM_COL].isin(TERMS)].copy()


def majority_from_counts(counts: pd.DataFrame) -> pd.Series:
    """Return the unique row-wise majority; ties/empty rows become NA."""
    counts = counts.reindex(columns=VALID_POSITIONS, fill_value=0)
    row_max = counts.max(axis=1)
    is_tie = counts.eq(row_max, axis=0).sum(axis=1).gt(1)
    is_empty = counts.sum(axis=1).eq(0)
    majority = counts.idxmax(axis=1).astype("object")
    majority.loc[is_tie | is_empty] = pd.NA
    return majority


def nullable_disagreement(
    position: pd.Series, majority: pd.Series
) -> pd.Series:
    """Compare positions safely; rows with missing values remain pd.NA."""
    classifiable = position.notna() & majority.notna()
    result = pd.Series(pd.NA, index=position.index, dtype="boolean")
    if classifiable.any():
        result.loc[classifiable] = (
            position.loc[classifiable].astype("string")
            .ne(majority.loc[classifiable].astype("string"))
            .to_numpy()
        )
    return result


def make_counts(data: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
    return (
        data.groupby(keys + [POSITION_COL], observed=True)
        .size()
        .unstack(POSITION_COL, fill_value=0)
        .reindex(columns=VALID_POSITIONS, fill_value=0)
    )


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    df = pd.read_parquet(INPUT_FILE)
    required = {
        "timestamp", VOTE_COL, "member_id", COUNTRY_COL, GROUP_COL,
        "member_group_code", POSITION_COL
    }
    missing = sorted(required.difference(df.columns))
    if missing:
        raise ValueError(f"Input is missing required columns: {missing}")

    df = assign_term(df)
    df = df[
        df[GROUP_COL].eq(GROUP_NAME)
        & df["member_group_code"].ne("NI")
        & df[POSITION_COL].isin(VALID_POSITIONS)
    ].copy()

    if df.empty:
        available = sorted(
            pd.read_parquet(INPUT_FILE, columns=[GROUP_COL])[GROUP_COL]
            .dropna().unique().tolist()
        )
        raise ValueError(
            f"No rows found for group {GROUP_NAME!r}. "
            f"Group labels in the data include: {available}"
        )

    # European Greens/EFA majority for each vote, using the group's existing
    # majority-count columns exactly as in legislativeperiods_defections.py.
    group_count_cols = ["group_FOR", "group_AGAINST", "group_ABSTENTION"]
    missing_group_counts = [c for c in group_count_cols if c not in df.columns]
    if missing_group_counts:
        raise ValueError(f"Missing group-majority columns: {missing_group_counts}")

    group_counts = df[group_count_cols].fillna(0)
    group_max = group_counts.max(axis=1)
    group_tie = group_counts.eq(group_max, axis=0).sum(axis=1).gt(1)
    group_empty = group_counts.sum(axis=1).eq(0)

    df["party_majority_position"] = (
        group_counts.idxmax(axis=1)
        .map(dict(zip(group_count_cols, VALID_POSITIONS)))
        .astype("object")
    )
    df.loc[group_tie | group_empty, "party_majority_position"] = pd.NA

    df["party_defected"] = nullable_disagreement(
        df[POSITION_COL], df["party_majority_position"]
    )

    # Delegation-by-term pooled rate against the European group majority.
    delegation_term = (
        df.groupby([COUNTRY_COL, TERM_COL], dropna=False)
        .agg(
            classifiable_votes=("party_defected", "count"),
            defections=("party_defected", "sum"),
        )
        .reset_index()
    )
    delegation_term["defection_rate_pct"] = (
        100 * delegation_term["defections"]
        / delegation_term["classifiable_votes"].replace(0, np.nan)
    )

    # Wide comparison; only calculate a change where both terms are observed.
    rate_wide = delegation_term.pivot(
        index=COUNTRY_COL, columns=TERM_COL, values="defection_rate_pct"
    ).reindex(columns=TERMS)
    n_wide = delegation_term.pivot(
        index=COUNTRY_COL, columns=TERM_COL, values="classifiable_votes"
    ).reindex(columns=TERMS)
    d_wide = delegation_term.pivot(
        index=COUNTRY_COL, columns=TERM_COL, values="defections"
    ).reindex(columns=TERMS)

    comparison = pd.DataFrame(index=rate_wide.index)
    comparison["rate_2019_2024_pct"] = rate_wide[TERMS[0]]
    comparison["rate_2024_2029_pct"] = rate_wide[TERMS[1]]
    comparison["change_pp"] = (
        comparison["rate_2024_2029_pct"] - comparison["rate_2019_2024_pct"]
    )
    comparison["classifiable_votes_2019_2024"] = n_wide[TERMS[0]]
    comparison["classifiable_votes_2024_2029"] = n_wide[TERMS[1]]
    comparison["defections_2019_2024"] = d_wide[TERMS[0]]
    comparison["defections_2024_2029"] = d_wide[TERMS[1]]

    # Overall pooled rates per term.
    term_summary = (
        df.groupby(TERM_COL)
        .agg(
            classifiable_votes=("party_defected", "count"),
            defections=("party_defected", "sum"),
        )
        .reindex(TERMS)
        .reset_index()
    )
    term_summary["defection_rate_pct"] = (
        100 * term_summary["defections"]
        / term_summary["classifiable_votes"].replace(0, np.nan)
    )

    # Exact additive decomposition of the pooled-rate change:
    # contribution_c = (D_c,new - R_old * N_c,new) / N_new
    # The sum across countries equals the overall pooled-rate change (as a
    # proportion), provided we include all countries, including entrants /
    # exits. This is a composition-aware contribution, not merely change_pp.
    summary_by_term = term_summary.set_index(TERM_COL)
    old_rate = (
        summary_by_term.loc[TERMS[0], "defections"]
        / summary_by_term.loc[TERMS[0], "classifiable_votes"]
    )
    new_n = summary_by_term.loc[TERMS[1], "classifiable_votes"]

    contributions = comparison.copy()
    contributions["observed_defections_2024_2029"] = (
        contributions["defections_2024_2029"].fillna(0)
    )
    contributions["expected_defections_at_old_rate_2024_2029"] = (
        old_rate * contributions["classifiable_votes_2024_2029"].fillna(0)
    )
    contributions["excess_defections_vs_old_rate"] = (
        contributions["observed_defections_2024_2029"]
        - contributions["expected_defections_at_old_rate_2024_2029"]
    )
    contributions["contribution_to_overall_change_pp"] = (
        100 * contributions["excess_defections_vs_old_rate"] / new_n
    )
    overall_change_pp = (
        term_summary.set_index(TERM_COL)
        .loc[TERMS[1], "defection_rate_pct"]
        - term_summary.set_index(TERM_COL)
        .loc[TERMS[0], "defection_rate_pct"]
    )
    contributions["share_of_net_increase_pct"] = (
        100 * contributions["contribution_to_overall_change_pp"]
        / overall_change_pp
        if pd.notna(overall_change_pp) and abs(overall_change_pp) > 1e-12
        else np.nan
    )

    # Compare with country × Greens/EFA majority. This measures within-country
    # group cohesion and is conceptually different from party defection.
    country_vote_counts = make_counts(
        df, [TERM_COL, VOTE_COL, COUNTRY_COL]
    )
    country_vote_counts["national_delegation_majority"] = majority_from_counts(
        country_vote_counts
    )
    country_vote_counts = country_vote_counts[
        ["national_delegation_majority"]
    ].reset_index()

    df = df.merge(
        country_vote_counts,
        on=[TERM_COL, VOTE_COL, COUNTRY_COL],
        how="left",
        validate="many_to_one",
    )
    df["delegation_defected"] = nullable_disagreement(
        df[POSITION_COL], df["national_delegation_majority"]
    )

    cohesion = (
        df.groupby([COUNTRY_COL, TERM_COL])
        .agg(
            delegation_classifiable_votes=("delegation_defected", "count"),
            delegation_defections=("delegation_defected", "sum"),
            within_delegation_defection_rate_pct=(
                "delegation_defected", "mean"
            ),
        )
        .reset_index()
    )
    cohesion["within_delegation_defection_rate_pct"] *= 100
    cohesion_wide = cohesion.pivot(
        index=COUNTRY_COL,
        columns=TERM_COL,
        values="within_delegation_defection_rate_pct",
    ).reindex(columns=TERMS)
    cohesion_wide.columns = [
        "within_delegation_rate_2019_2024_pct",
        "within_delegation_rate_2024_2029_pct",
    ]

    comparison = comparison.join(cohesion_wide)
    contributions = contributions.join(cohesion_wide)

    # Save detailed and compact outputs.
    comparison = comparison.sort_values("change_pp", ascending=False)
    contributions = contributions.sort_values(
        "contribution_to_overall_change_pp", ascending=False
    )
    comparison.to_csv(OUTPUT_DIR / "delegation_summary.csv")
    contributions.to_csv(OUTPUT_DIR / "delegation_contributions.csv")
    term_summary.to_csv(OUTPUT_DIR / "greens_term_summary.csv", index=False)
    df.to_csv(OUTPUT_DIR / "greens_vote_level.csv", index=False)

    # Chart 1: change in rates, one bar per delegation.
    plot_rates = comparison.dropna(subset=["change_pp"]).sort_values("change_pp")
    if not plot_rates.empty:
        fig, ax = plt.subplots(figsize=(10, max(5, 0.32 * len(plot_rates))))
        ax.barh(plot_rates.index.astype(str), plot_rates["change_pp"])
        ax.axvline(0, color="black", linewidth=0.8)
        ax.set_xlabel("Change in defection rate (percentage points)")
        ax.set_ylabel("National delegation")
        ax.set_title("Greens/EFA: change in defection rate by national delegation")
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/greens_delegation_rates.png", dpi=300)
        plt.close(fig)

    # Chart 2: additive contribution to pooled-rate change.
    plot_contrib = contributions.dropna(
        subset=["contribution_to_overall_change_pp"]
    ).sort_values("contribution_to_overall_change_pp")
    if not plot_contrib.empty:
        fig, ax = plt.subplots(figsize=(10, max(5, 0.32 * len(plot_contrib))))
        ax.barh(
            plot_contrib.index.astype(str),
            plot_contrib["contribution_to_overall_change_pp"],
        )
        ax.axvline(0, color="black", linewidth=0.8)
        ax.set_xlabel("Contribution to overall Greens/EFA rate change (pp)")
        ax.set_ylabel("National delegation")
        ax.set_title("Which delegations account for the Greens/EFA increase?")
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/greens_delegation_contributions.png", dpi=300)
        plt.close(fig)


    # Additional charts. All inputs below are created in main() above:
    # delegation_term, comparison, contributions, and OUTPUT_DIR.
    def wilson_interval(successes, trials, z=1.96):
        """Approximate 95% Wilson confidence interval, returned as percentages."""
        if pd.isna(trials) or trials <= 0:
            return np.nan, np.nan
        p = successes / trials
        denom = 1 + z**2 / trials
        centre = (p + z**2 / (2 * trials)) / denom
        margin = (
            z * np.sqrt(p * (1 - p) / trials + z**2 / (4 * trials**2))
            / denom
        )
        return 100 * (centre - margin), 100 * (centre + margin)

    # Chart 3: delegation rates in each term with Wilson intervals.
    chart_rates = delegation_term[
        delegation_term["classifiable_votes"].gt(0)
    ].copy()
    if not chart_rates.empty:
        intervals = chart_rates.apply(
            lambda row: wilson_interval(
                row["defections"], row["classifiable_votes"]
            ),
            axis=1,
        )
        chart_rates["ci_low"] = [bounds[0] for bounds in intervals]
        chart_rates["ci_high"] = [bounds[1] for bounds in intervals]
        countries = sorted(chart_rates[COUNTRY_COL].dropna().astype(str).unique())
        fig, ax = plt.subplots(figsize=(12, max(6, 0.42 * len(countries))))
        y = np.arange(len(countries))
        offset = 0.13
        for term, shift in [(TERMS[0], -offset), (TERMS[1], offset)]:
            subset = (
                chart_rates[
                    chart_rates[TERM_COL].eq(term)
                ].assign(**{COUNTRY_COL: lambda x: x[COUNTRY_COL].astype(str)})
                .set_index(COUNTRY_COL)
                .reindex(countries)
            )
            values = subset["defection_rate_pct"].to_numpy(dtype=float)
            lower = values - subset["ci_low"].to_numpy(dtype=float)
            upper = subset["ci_high"].to_numpy(dtype=float) - values
            valid = np.isfinite(values) & np.isfinite(lower) & np.isfinite(upper)
            if valid.any():
                ax.errorbar(
                    values[valid], y[valid] + shift,
                    xerr=np.vstack([lower[valid], upper[valid]]),
                    fmt="o", capsize=2, label=term,
                )
        ax.set_yticks(y)
        ax.set_yticklabels(countries)
        ax.set_xlabel("Defection rate (%)")
        ax.set_ylabel("National delegation")
        ax.set_title("Greens/EFA defection rates by delegation and parliamentary term")
        ax.legend(title="Parliamentary term")
        ax.grid(axis="x", alpha=0.25)
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/01_rates_by_term_with_ci.png", dpi=300)
        plt.close(fig)

    # Chart 4: rank delegations by percentage-point change.
    ranked = comparison.dropna(subset=["change_pp"]).sort_values("change_pp")
    if not ranked.empty:
        fig, ax = plt.subplots(figsize=(10, max(5, 0.38 * len(ranked))))
        ax.barh(ranked.index.astype(str), ranked["change_pp"])
        ax.axvline(0, color="black", linewidth=0.9)
        ax.set_xlabel("Change in defection rate (percentage points)")
        ax.set_ylabel("National delegation")
        ax.set_title("Which Greens/EFA delegations changed most?")
        ax.grid(axis="x", alpha=0.25)
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/02_delegation_change_ranking.png", dpi=300)
        plt.close(fig)

    # Chart 5: additive contributions to the pooled Greens/EFA rate change.
    contrib_plot = contributions.dropna(
        subset=["contribution_to_overall_change_pp"]
    ).sort_values("contribution_to_overall_change_pp")
    if not contrib_plot.empty:
        fig, ax = plt.subplots(figsize=(10, max(5, 0.38 * len(contrib_plot))))
        ax.barh(
            contrib_plot.index.astype(str),
            contrib_plot["contribution_to_overall_change_pp"],
        )
        ax.axvline(0, color="black", linewidth=0.9)
        ax.set_xlabel("Contribution to overall rate change (percentage points)")
        ax.set_ylabel("National delegation")
        ax.set_title("Delegations' contributions to the Greens/EFA rate change")
        ax.grid(axis="x", alpha=0.25)
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/03_contribution_to_overall_increase.png", dpi=300)
        plt.close(fig)

    # Chart 6: delegation size versus contribution to the overall change.
    scatter = contributions.dropna(
        subset=[
            "classifiable_votes_2024_2029",
            "contribution_to_overall_change_pp",
        ]
    ).copy()
    if not scatter.empty:
        x = scatter["classifiable_votes_2024_2029"].astype(float)
        y = scatter["contribution_to_overall_change_pp"].astype(float)
        fig, ax = plt.subplots(figsize=(10, 7))
        ax.scatter(x, y, s=45 + 4 * np.sqrt(x.clip(lower=0)), alpha=0.75)
        for country, row in scatter.iterrows():
            ax.annotate(
                str(country),
                (
                    row["classifiable_votes_2024_2029"],
                    row["contribution_to_overall_change_pp"],
                ),
                xytext=(4, 4), textcoords="offset points", fontsize=8,
            )
        ax.axhline(0, color="black", linewidth=0.9)
        ax.set_xlabel("Classifiable Green MEP-votes in 2024–2029")
        ax.set_ylabel("Contribution to overall change (percentage points)")
        ax.set_title("Delegation size versus contribution to Greens/EFA rate change")
        ax.grid(alpha=0.25)
        fig.tight_layout()
        fig.savefig(OUTPUT_DIR / "graphics/04_delegation_size_vs_contribution.png", dpi=300)
        plt.close(fig)

    # Export the exact data used in the contribution chart.
    contributions.reset_index().to_csv(
        OUTPUT_DIR / "delegation_contributions_chart_data.csv",
        index=False,
    )

    print("\nOVERALL GREENS/EFA DEFLECTION RATE")
    print(term_summary.to_string(index=False, formatters={
        "defection_rate_pct": "{:.2f}".format
    }))

    print("\nDELEGATIONS: CHANGE IN EUROPEAN-GROUP DEFECTION RATE")
    print(comparison.to_string(float_format=lambda x: f"{x:.2f}"))

    print("\nDELEGATIONS: CONTRIBUTION TO POOLED RATE CHANGE")
    print(contributions.to_string(float_format=lambda x: f"{x:.2f}"))

    print(f"\nSaved outputs to: {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
