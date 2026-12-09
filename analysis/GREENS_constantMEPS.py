"""
Greens/EFA defection analysis for MEPs present in BOTH legislative terms.

Method follows analysis/legislativeperiods_defections.py:
- Legislative periods: 2019-2024 and 2024-2029, using the same boundaries.
- Valid individual positions: FOR, AGAINST, ABSTENTION.
- Excludes NI (Non-Inscrits).
- Party defection: individual vote differs from the European political group's
  majority for that vote; tied/undefined majorities are excluded.
- Country defection: individual vote differs from the Greens/EFA delegation's
  majority for that vote; tied/undefined majorities are excluded.
- National-party defection: individual vote differs from the Greens/EFA
  national-party majority for that vote; tied/undefined majorities are excluded.
- MEP-level rates are calculated separately within each term.

The cohort is the intersection of member_id values observed as Greens/EFA
(non-NI) in BOTH terms. The analysis then includes valid votes by those MEPs.

Run from the repository root:
    python analysis/greens_common_meps_legislativeperiods.py
"""

from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib.patches import Patch


# ============================================================
# 1. SETTINGS
# ============================================================

INPUT_FILE = Path("data/clean/all_votes_CLEANED.parquet")
OUTPUT_DIR = Path("output/greens_constantMEPs")
GRAPHICS_DIR = OUTPUT_DIR / "graphics"

GROUP_NAME = "Greens/EFA"
VALID_POSITIONS = ["FOR", "AGAINST", "ABSTENTION"]
LEGISLATIVE_TERMS = ["2019-2024", "2024-2029"]

TERM_COL = "legislative_term"
GROUP_COL = "member_group_short_label"
COUNTRY_COL = "member_country_code"
NATIONAL_PARTY_COL = "member_national_party_label"
MEMBER_COL = "member_id"
VOTE_COL = "id"
POSITION_COL = "position"

GROUP_COUNT_COLS = {
    "FOR": "group_FOR",
    "AGAINST": "group_AGAINST",
    "ABSTENTION": "group_ABSTENTION",
}
COUNTRY_COUNT_COLS = {
    "FOR": "country_FOR",
    "AGAINST": "country_AGAINST",
    "ABSTENTION": "country_ABSTENTION",
}


# ============================================================
# 2. HELPERS
# ============================================================

def assign_legislative_term(data: pd.DataFrame) -> pd.DataFrame:
    """Assign terms using the boundaries in the original analysis script."""
    data = data.copy()
    # format='ISO8601' is not available in all pandas versions used with Python 3.9.
    data["timestamp"] = pd.to_datetime(
        data["timestamp"], errors="coerce", utc=True
    )

    first_start = pd.Timestamp("2019-07-02", tz="UTC")
    second_start = pd.Timestamp("2024-07-16", tz="UTC")

    data[TERM_COL] = pd.NA
    data.loc[
        data["timestamp"].ge(first_start)
        & data["timestamp"].lt(second_start),
        TERM_COL,
    ] = LEGISLATIVE_TERMS[0]
    data.loc[
        data["timestamp"].ge(second_start),
        TERM_COL,
    ] = LEGISLATIVE_TERMS[1]

    return data[data[TERM_COL].isin(LEGISLATIVE_TERMS)].copy()


def majority_from_count_columns(
    data: pd.DataFrame, count_columns: dict[str, str]
) -> pd.Series:
    """Return unique majority position; ties and empty counts become NA."""
    columns = [count_columns[position] for position in VALID_POSITIONS]
    counts = data[columns].fillna(0)
    row_max = counts.max(axis=1)
    ties = counts.eq(row_max, axis=0).sum(axis=1).gt(1)
    empty = counts.sum(axis=1).eq(0)

    mapping = {column: position for position, column in count_columns.items()}
    majority = counts.idxmax(axis=1).map(mapping).astype("object")
    majority.loc[ties | empty] = pd.NA
    return majority


def majority_from_vote_groups(
    data: pd.DataFrame, group_columns: list[str]
) -> pd.DataFrame:
    """Calculate a vote majority within the specified grouping keys."""
    counts = (
        data.groupby(
            group_columns + [POSITION_COL],
            dropna=False,
            observed=True,
        )
        .size()
        .unstack(POSITION_COL, fill_value=0)
        .reindex(columns=VALID_POSITIONS, fill_value=0)
    )

    row_max = counts.max(axis=1)
    ties = counts.eq(row_max, axis=0).sum(axis=1).gt(1)
    empty = counts.sum(axis=1).eq(0)

    majority = counts.idxmax(axis=1).astype("object")
    majority.loc[ties | empty] = pd.NA

    result = majority.rename("majority_position").reset_index()
    return result


def nullable_disagreement(
    position: pd.Series, majority: pd.Series
) -> pd.Series:
    """Compare only classifiable rows; missing majority remains pd.NA."""
    classifiable = position.notna() & majority.notna()
    result = pd.Series(pd.NA, index=position.index, dtype="boolean")

    if classifiable.any():
        result.loc[classifiable] = (
            position.loc[classifiable].astype("string")
            .ne(majority.loc[classifiable].astype("string"))
            .to_numpy()
        )
    return result


def summarise_indicator(
    data: pd.DataFrame, indicator: str, label: str
) -> pd.DataFrame:
    """Term-level counts and rates for one nullable defection indicator."""
    summary = (
        data.groupby(TERM_COL)[indicator]
        .agg(
            classifiable_votes="count",
            defections="sum",
            defection_rate="mean",
        )
        .reindex(LEGISLATIVE_TERMS)
        .rename_axis(TERM_COL)
        .reset_index()
    )
    summary["defection_rate_pct"] = summary["defection_rate"] * 100
    summary.insert(1, "measure", label)
    return summary


def make_individual_rates(
    data: pd.DataFrame, indicator: str, output_name: str
) -> pd.DataFrame:
    """One observation per MEP and term for the selected defection measure."""
    rate_name = f"{output_name}_pct"
    keys = [MEMBER_COL, TERM_COL]
    if indicator == "country_defected":
        keys.insert(1, COUNTRY_COL)
    elif indicator == "national_party_defected":
        keys[1:1] = [COUNTRY_COL, NATIONAL_PARTY_COL]

    result = (
        data.groupby(keys, dropna=False)[indicator]
        .mean()
        .mul(100)
        .rename(rate_name)
        .reset_index()
        .dropna(subset=[rate_name])
    )
    return result


# ============================================================
# 3. LOAD, ASSIGN TERMS, AND IDENTIFY THE COMMON GREENS/EFA COHORT
# ============================================================

def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    GRAPHICS_DIR.mkdir(parents=True, exist_ok=True)

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"Could not find {INPUT_FILE.resolve()}. "
            "Run this script from the repository root."
        )

    data = pd.read_parquet(INPUT_FILE)

    required_columns = {
        "timestamp", VOTE_COL, MEMBER_COL, COUNTRY_COL, GROUP_COL,
        NATIONAL_PARTY_COL, "member_group_code", POSITION_COL,
        *GROUP_COUNT_COLS.values(),
        *COUNTRY_COUNT_COLS.values(),
    }
    missing = sorted(required_columns.difference(data.columns))
    if missing:
        raise ValueError(f"Input parquet is missing required columns: {missing}")

    data = assign_legislative_term(data)

    # Determine presence in a term from any Greens/EFA, non-NI record, not
    # only from valid FOR/AGAINST/ABSTENTION votes.
    greens_presence = data[
        data[GROUP_COL].eq(GROUP_NAME)
        & data["member_group_code"].ne("NI")
        & data[MEMBER_COL].notna()
    ].copy()

    members_by_term = {
        term: set(
            greens_presence.loc[
                greens_presence[TERM_COL].eq(term), MEMBER_COL
            ].dropna().unique()
        )
        for term in LEGISLATIVE_TERMS
    }

    common_members = members_by_term[LEGISLATIVE_TERMS[0]].intersection(
        members_by_term[LEGISLATIVE_TERMS[1]]
    )

    if not common_members:
        raise ValueError(
            "No member_id values were found in Greens/EFA in both terms. "
            "Check GROUP_NAME, member_id, and the term boundaries."
        )

    # Keep a full-parliament valid-vote frame for national-party majorities.
    # The attached legislative-period script calculates national-party
    # majorities before restricting comparisons to any one political group.
    all_valid_votes = data[
        data[POSITION_COL].isin(VALID_POSITIONS)
        & data["member_group_code"].ne("NI")
    ].copy()

    # Keep only Greens/EFA votes by MEPs observed in both terms.
    analysis_df = greens_presence[
        greens_presence[MEMBER_COL].isin(common_members)
        & greens_presence[POSITION_COL].isin(VALID_POSITIONS)
    ].copy()

    # Confirm the cohort is represented in both terms after valid-vote filtering.
    valid_members_by_term = {
        term: set(
            analysis_df.loc[analysis_df[TERM_COL].eq(term), MEMBER_COL]
            .dropna().unique()
        )
        for term in LEGISLATIVE_TERMS
    }
    common_with_valid_votes = (
        valid_members_by_term[LEGISLATIVE_TERMS[0]]
        & valid_members_by_term[LEGISLATIVE_TERMS[1]]
    )

    # Retain only MEPs with at least one valid vote in each term, so every
    # included MEP contributes an observation to both sides of the boxplot.
    analysis_df = analysis_df[
        analysis_df[MEMBER_COL].isin(common_with_valid_votes)
    ].copy()

    if analysis_df.empty:
        raise ValueError(
            "The common Greens/EFA cohort has no valid votes in both terms."
        )

    cohort = pd.DataFrame({MEMBER_COL: sorted(common_with_valid_votes)})
    cohort.to_csv(OUTPUT_DIR / "common_greens_meps.csv", index=False)

    cohort_counts = pd.DataFrame({
        "legislative_term": LEGISLATIVE_TERMS,
        "greens_meps_with_any_record": [
            len(members_by_term[t]) for t in LEGISLATIVE_TERMS
        ],
        "common_cohort_meps_with_valid_votes": [
            len(valid_members_by_term[t].intersection(common_with_valid_votes))
            for t in LEGISLATIVE_TERMS
        ],
    })
    cohort_counts.to_csv(OUTPUT_DIR / "cohort_counts.csv", index=False)

    # ========================================================
    # 4. MAJORITY POSITIONS AND DEFECTION INDICATORS
    # ========================================================

    analysis_df["party.pos"] = majority_from_count_columns(
        analysis_df, GROUP_COUNT_COLS
    )
    analysis_df["country.pos"] = majority_from_count_columns(
        analysis_df, COUNTRY_COUNT_COLS
    )

    # National-party majority is calculated among Greens/EFA MEPs in the
    # same country and national party for the same vote and term.
    national_party_keys = [
        TERM_COL, VOTE_COL, COUNTRY_COL, NATIONAL_PARTY_COL
    ]
    national_party_majorities = majority_from_vote_groups(
        all_valid_votes, national_party_keys
    ).rename(columns={"majority_position": "national_party.pos"})

    analysis_df = analysis_df.merge(
        national_party_majorities,
        on=national_party_keys,
        how="left",
        validate="many_to_one",
    )

    analysis_df["party_defected"] = nullable_disagreement(
        analysis_df[POSITION_COL], analysis_df["party.pos"]
    )
    analysis_df["country_defected"] = nullable_disagreement(
        analysis_df[POSITION_COL], analysis_df["country.pos"]
    )
    analysis_df["national_party_defected"] = nullable_disagreement(
        analysis_df[POSITION_COL], analysis_df["national_party.pos"]
    )

    # ========================================================
    # 5. MEP-LEVEL DEFECTION RATES, SEPARATELY BY TERM
    # ========================================================

    analysis_df["mep_party_defection_rate"] = (
        analysis_df.groupby([MEMBER_COL, TERM_COL])["party_defected"]
        .transform("mean") * 100
    )
    analysis_df["mep_country_defection_rate"] = (
        analysis_df.groupby([MEMBER_COL, COUNTRY_COL, TERM_COL])[
            "country_defected"
        ].transform("mean") * 100
    )
    analysis_df["mep_national_party_defection_rate"] = (
        analysis_df.groupby(
            [MEMBER_COL, COUNTRY_COL, NATIONAL_PARTY_COL, TERM_COL],
            dropna=False,
        )["national_party_defected"].transform("mean") * 100
    )

    # One row per MEP per term for the European-group defection boxplot.
    mep_party_rates = (
        analysis_df[
            [MEMBER_COL, TERM_COL, "mep_party_defection_rate"]
        ]
        .dropna(subset=["mep_party_defection_rate"])
        .drop_duplicates([MEMBER_COL, TERM_COL])
        .rename(columns={
            "mep_party_defection_rate": "individual_defection_rate_pct"
        })
    )

    # Paired table makes it possible to inspect each same MEP's change.
    paired_rates = mep_party_rates.pivot(
        index=MEMBER_COL,
        columns=TERM_COL,
        values="individual_defection_rate_pct",
    ).reindex(columns=LEGISLATIVE_TERMS)
    paired_rates.columns = [
        "defection_rate_2019_2024_pct",
        "defection_rate_2024_2029_pct",
    ]
    paired_rates["change_pp"] = (
        paired_rates["defection_rate_2024_2029_pct"]
        - paired_rates["defection_rate_2019_2024_pct"]
    )
    paired_rates = paired_rates.reset_index()

    # ========================================================
    # 6. TERM-LEVEL SUMMARY: SAME THREE REFERENCE BASES AS SOURCE
    # ========================================================

    overall_comparison = pd.concat([
        summarise_indicator(analysis_df, "party_defected", "Political group"),
        summarise_indicator(analysis_df, "country_defected", "Country"),
        summarise_indicator(
            analysis_df, "national_party_defected", "National party"
        ),
    ], ignore_index=True)

    # By-country and by-national-party tables, using the same reference
    # majority definitions as the attached legislative-period script.
    country_comparison = (
        analysis_df.groupby([COUNTRY_COL, TERM_COL])["country_defected"]
        .agg(
            total_votes="count",
            defections="sum",
            defection_rate="mean",
        )
        .reset_index()
    )
    country_comparison["defection_rate_pct"] = (
        country_comparison["defection_rate"] * 100
    )

    national_party_comparison = (
        analysis_df.groupby(
            [COUNTRY_COL, NATIONAL_PARTY_COL, TERM_COL],
            dropna=False,
        )["national_party_defected"]
        .agg(
            total_votes="count",
            defections="sum",
            defection_rate="mean",
        )
        .reset_index()
    )
    national_party_comparison["defection_rate_pct"] = (
        national_party_comparison["defection_rate"] * 100
    )

    # Individual MEP summary across the common cohort.
    individual_term_summary = (
        mep_party_rates.groupby(TERM_COL)["individual_defection_rate_pct"]
        .agg(
            meps="count",
            mean="mean",
            median="median",
            standard_deviation="std",
            minimum="min",
            maximum="max",
        )
        .reindex(LEGISLATIVE_TERMS)
        .reset_index()
    )

    # ========================================================
    # 7. SAVE OUTPUT TABLES
    # ========================================================

    analysis_df.to_csv(
        OUTPUT_DIR / "greens_common_meps_vote_level.csv", index=False
    )
    mep_party_rates.to_csv(
        OUTPUT_DIR / "greens_common_meps_individual_rates.csv", index=False
    )
    paired_rates.to_csv(
        OUTPUT_DIR / "greens_common_meps_paired_rates.csv", index=False
    )
    overall_comparison.to_csv(
        OUTPUT_DIR / "greens_common_meps_overall_comparison.csv", index=False
    )
    individual_term_summary.to_csv(
        OUTPUT_DIR / "greens_common_meps_individual_term_summary.csv",
        index=False,
    )
    country_comparison.to_csv(
        OUTPUT_DIR / "greens_common_meps_country_comparison.csv", index=False
    )
    national_party_comparison.to_csv(
        OUTPUT_DIR / "greens_common_meps_national_party_comparison.csv",
        index=False,
    )

    # ========================================================
    # 8. BOXPLOT: INDIVIDUAL GREEN MEP PARTY-DEFECTION RATES
    # ========================================================

    values_by_term = [
        mep_party_rates.loc[
            mep_party_rates[TERM_COL].eq(term),
            "individual_defection_rate_pct",
        ].dropna().to_numpy()
        for term in LEGISLATIVE_TERMS
    ]

    if all(len(values) > 0 for values in values_by_term):
        fig, ax = plt.subplots(figsize=(9, 6))
        box = ax.boxplot(
            values_by_term,
            labels=LEGISLATIVE_TERMS,
            patch_artist=True,
            showmeans=True,
            showfliers=True,
            medianprops={"color": "black", "linewidth": 1.5},
        )
        for patch, color in zip(box["boxes"], ["C0", "C1"]):
            patch.set_facecolor(color)
            patch.set_alpha(0.7)

        # Light jittered points show the MEP-level observations behind each box.
        rng = np.random.default_rng(42)
        for x_position, values in enumerate(values_by_term, start=1):
            jitter = rng.uniform(-0.08, 0.08, size=len(values))
            ax.scatter(
                x_position + jitter,
                values,
                alpha=0.45,
                s=22,
                color="black",
                zorder=3,
            )

        ax.set_title(
            "Greens/EFA MEPs present in both terms:\n"
            "individual defection rates against the European group majority"
        )
        ax.set_xlabel("Legislative term")
        ax.set_ylabel("Individual MEP defection rate (%)")
        ax.set_ylim(0, 10)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        ax.legend(
            handles=[
                Patch(facecolor="C0", alpha=0.7, label="2019-2024"),
                Patch(facecolor="C1", alpha=0.7, label="2024-2029"),
            ],
            title="Legislative term",
        )
        fig.tight_layout()
        fig.savefig(
            GRAPHICS_DIR / "greens_common_meps_party_defection_boxplot.png",
            dpi=300,
            bbox_inches="tight",
        )
        plt.close(fig)
    else:
        print(
            "WARNING: Could not create boxplot because one term has no "
            "classifiable individual MEP defection rates."
        )

    # Optional paired slope plot: each line is the same MEP in both terms.
    paired_for_plot = paired_rates.dropna(
        subset=[
            "defection_rate_2019_2024_pct",
            "defection_rate_2024_2029_pct",
        ]
    )
    if not paired_for_plot.empty:
        fig, ax = plt.subplots(figsize=(8, 6))
        for _, row in paired_for_plot.iterrows():
            ax.plot(
                [1, 2],
                [
                    row["defection_rate_2019_2024_pct"],
                    row["defection_rate_2024_2029_pct"],
                ],
                color="grey",
                alpha=0.25,
                linewidth=0.8,
            )
        ax.set_xticks([1, 2], LEGISLATIVE_TERMS)
        ax.set_ylabel("Individual MEP defection rate (%)")
        ax.set_title("Within-MEP change in Greens/EFA defection rates")
        ax.set_ylim(0, 100)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
        fig.tight_layout()
        fig.savefig(
            GRAPHICS_DIR / "greens_common_meps_paired_change.png",
            dpi=300,
            bbox_inches="tight",
        )
        plt.close(fig)

    # ========================================================
    # 9. DISPLAY KEY RESULTS
    # ========================================================

    print("\nGREENS/EFA COMMON-MEP COHORT")
    print(f"MEPs in both terms with valid votes in both terms: {len(common_with_valid_votes)}")
    print(cohort_counts.to_string(index=False))

    print("\nOVERALL DEFECTION RATES BY REFERENCE MAJORITY")
    print(overall_comparison.to_string(index=False))

    print("\nINDIVIDUAL MEP PARTY-DEFECTION RATE DISTRIBUTION")
    print(individual_term_summary.to_string(index=False))

    print("\nPAIRED MEP-LEVEL CHANGE")
    print(
        paired_rates["change_pp"].describe().to_string()
        if paired_rates["change_pp"].notna().any()
        else "No paired classifiable rates in both terms."
    )

    print(f"\nSaved tables and graphics to: {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    main()
