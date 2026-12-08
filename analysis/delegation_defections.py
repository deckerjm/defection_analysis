
# The country × political-group defection score is calculated independently for every country/group pairing (for example, Slovenian EPP members). For each vote, the subgroup's own majority position is calculated; each member's vote is compared with that position. The subgroup score is the percentage of classifiable member-votes that defect. Each MEP also receives an individual score based on their votes against the same country × group majority.

# Observations with a tied/undefined subgroup majority are NA and are excluded from both score denominators, as in the existing national-party analysis.

from pathlib import Path
import sys

import pandas as pd


# ---------------------------------------------------------------------------
# 1. SETTINGS
# ---------------------------------------------------------------------------

INPUT_FILE = Path("data/clean/all_votes_CLEANED.parquet")
OUTPUT_DIR = Path("output/delegation_defections")

VALID_POSITIONS = ["FOR", "AGAINST", "ABSTENTION"]

# The field names are those used by analysis/all_defections.py.
COUNTRY_KEY = "member_country_code"
PARTY_GROUP_KEY = "member_group_short_label"
VOTE_KEY = "id"
MEMBER_KEY = "member_id"


# ---------------------------------------------------------------------------
# 2. LOAD VOTES AND CHECK REQUIRED FIELDS
# ---------------------------------------------------------------------------

analysis_df = pd.read_parquet(INPUT_FILE)

# ---------------------------------------------------------------------------
# 3. APPLY EXCLUSIONS
# ---------------------------------------------------------------------------

# Keep only substantive voting positions; DID_NOT_VOTE and other categories
# are not part of the defection-rate denominator.
analysis_df = analysis_df[
    analysis_df["position"].isin(VALID_POSITIONS)
].copy()

# Exclude non-attached members (NI = Non-Inscrits), matching all_defections.py.
analysis_df = analysis_df[
    analysis_df["member_group_code"] != "NI"
].copy()

analysis_df = analysis_df.dropna(
    subset=[VOTE_KEY, COUNTRY_KEY, PARTY_GROUP_KEY, MEMBER_KEY]
).copy()


# ---------------------------------------------------------------------------
# 4. RETAIN THE EXISTING POLITICAL-GROUP AND COUNTRY POSITIONS
# ---------------------------------------------------------------------------


def majority_position_from_counts(
    frame: pd.DataFrame,
    position_columns: dict[str, str],
    output_column: str,
) -> pd.Series:
    """Return a row-wise modal position, marking ties/empty rows as NA."""
    columns = list(position_columns.values())
    counts = frame[columns].fillna(0)

    row_max = counts.max(axis=1)
    tied = counts.eq(row_max, axis=0).sum(axis=1).gt(1)
    no_valid_votes = counts.sum(axis=1).eq(0)

    result = (
        counts.idxmax(axis=1)
        .map({column: position for position, column in position_columns.items()})
        .astype("object")
    )
    result.loc[tied | no_valid_votes] = pd.NA
    result.name = output_column
    return result


group_position_columns = {
    "FOR": "group_FOR",
    "AGAINST": "group_AGAINST",
    "ABSTENTION": "group_ABSTENTION",
}
country_position_columns = {
    "FOR": "country_FOR",
    "AGAINST": "country_AGAINST",
    "ABSTENTION": "country_ABSTENTION",
}

analysis_df["party.pos"] = majority_position_from_counts(
    analysis_df, group_position_columns, "party.pos"
)
analysis_df["country.pos"] = majority_position_from_counts(
    analysis_df, country_position_columns, "country.pos"
)


# ---------------------------------------------------------------------------
# 5. CALCULATE THE COUNTRY × POLITICAL-GROUP MAJORITY POSITION
# ---------------------------------------------------------------------------

# For every vote, count the positions of MEPs who belong to the same country
# and political group. The resulting modal position is therefore specific to
# a country–group pairing, rather than using either the country-wide or
# Europe-wide political-group majority.

country_party_group_counts = (
    analysis_df
    .groupby(
        [VOTE_KEY, COUNTRY_KEY, PARTY_GROUP_KEY, "position"],
        dropna=False,
    )
    .size()
    .unstack("position", fill_value=0)
    .reindex(columns=VALID_POSITIONS, fill_value=0)
)

country_party_group_max = country_party_group_counts.max(axis=1)
country_party_group_ties = (
    country_party_group_counts
    .eq(country_party_group_max, axis=0)
    .sum(axis=1)
    .gt(1)
)

country_party_group_majority = (
    country_party_group_counts[VALID_POSITIONS]
    .idxmax(axis=1)
    .astype("object")
)

# A zero-count group is not expected after filtering, but handle it explicitly.
country_party_group_majority.loc[
    country_party_group_ties | country_party_group_max.eq(0)
] = pd.NA

country_party_group_majority = country_party_group_majority.rename(
    "country_party_group.pos"
)

analysis_df = analysis_df.merge(
    country_party_group_majority.reset_index(),
    on=[VOTE_KEY, COUNTRY_KEY, PARTY_GROUP_KEY],
    how="left",
    validate="many_to_one",
)


# ---------------------------------------------------------------------------
# 6. CALCULATE DEFECTION INDICATORS
# ---------------------------------------------------------------------------

analysis_df["country_party_group_defected"] = (
    analysis_df["position"].isin(VALID_POSITIONS)
    & analysis_df["country_party_group.pos"].notna()
    & (analysis_df["position"] != analysis_df["country_party_group.pos"]).fillna(False)
).astype("boolean")

# Explicitly retain missing values where no unambiguous reference majority
# exists; groupby mean/count then exclude them from numerator/denominator.
analysis_df.loc[
    analysis_df["country_party_group.pos"].isna(),
    "country_party_group_defected",
] = pd.NA


# ---------------------------------------------------------------------------
# 7. INDIVIDUAL MEP SCORES WITHIN THEIR COUNTRY × POLITICAL GROUP
# ---------------------------------------------------------------------------

analysis_df["mep_country_party_group_defection_rate"] = (
    analysis_df
    .groupby(
        [MEMBER_KEY, COUNTRY_KEY, PARTY_GROUP_KEY],
        dropna=False,
    )["country_party_group_defected"]
    .transform("mean")
    * 100
)


# ---------------------------------------------------------------------------
# 8. AGGREGATE DEFECTION SCORES BY COUNTRY × POLITICAL GROUP
# ---------------------------------------------------------------------------

country_party_group_defection_rates = (
    analysis_df
    .groupby([COUNTRY_KEY, PARTY_GROUP_KEY], dropna=False)
    .agg(
        total_votes=("country_party_group_defected", "count"),
        defections=("country_party_group_defected", "sum"),
        country_party_group_defection_rate=(
            "country_party_group_defected", "mean"
        ),
    )
    .reset_index()
)

country_party_group_defection_rates[
    "country_party_group_defection_rate_pct"
] = (
    country_party_group_defection_rates[
        "country_party_group_defection_rate"
    ]
    * 100
)

country_party_group_defection_rates = (
    country_party_group_defection_rates
    .sort_values(
        "country_party_group_defection_rate_pct",
        ascending=False,
        na_position="last",
    )
    .reset_index(drop=True)
)


# ---------------------------------------------------------------------------
# 9. OPTIONAL MEMBER-LEVEL SUMMARY TABLE
# ---------------------------------------------------------------------------

# One row per MEP × country × political group; includes the number of
# classifiable votes so that individual scores can be interpreted alongside
# their denominator. Each MEP's score is calculated against the majority of
# their own country × political-group subgroup, not the Europe-wide group.
mep_country_party_group_defection_rates = (
    analysis_df
    .groupby([MEMBER_KEY, COUNTRY_KEY, PARTY_GROUP_KEY], dropna=False)
    .agg(
        total_votes=("country_party_group_defected", "count"),
        defections=("country_party_group_defected", "sum"),
        mep_country_party_group_defection_rate=(
            "country_party_group_defected", "mean"
        ),
    )
    .reset_index()
)
mep_country_party_group_defection_rates[
    "mep_country_party_group_defection_rate_pct"
] = (
    mep_country_party_group_defection_rates[
        "mep_country_party_group_defection_rate"
    ]
    * 100
)


# ---------------------------------------------------------------------------
# 10. SAVE OUTPUTS (SAME GENERAL FORMAT AS all_defections.py)
# ---------------------------------------------------------------------------

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

analysis_df.to_csv(
    OUTPUT_DIR
    / f"vote_level_defections.csv",
    index=False,
)

country_party_group_defection_rates.to_csv(
    OUTPUT_DIR / f"delegation_level_defections.csv",
    index=False,
)

mep_country_party_group_defection_rates.to_csv(
    OUTPUT_DIR / f"mep_level_defections.csv",
    index=False,
)


# ---------------------------------------------------------------------------
# 11. DISPLAY RESULTS
# ---------------------------------------------------------------------------

print("Combined vote-level dataset:")
print(analysis_df.head())

print("\nDefection rates by country × political group:")
print(country_party_group_defection_rates)

print("\nIndividual MEP defection rates (first rows):")
print(mep_country_party_group_defection_rates.head())

print("\nSummary:")
print(f"  MEP-vote observations: {len(analysis_df):,}")
print(
    "  Classifiable MEP-vote observations: "
    f"{analysis_df['country_party_group_defected'].count():,}"
)
print(
    "  Defections: "
    f"{int(analysis_df['country_party_group_defected'].sum()):,}"
)
print(
    "  Country × political-group combinations: "
    f"{len(country_party_group_defection_rates):,}"
)
print(f"\nOutputs saved in: {OUTPUT_DIR.resolve()}")
