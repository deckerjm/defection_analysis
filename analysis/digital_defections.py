import sys
from pathlib import Path

# Add project root to Python search path
sys.path.insert(0, str(Path.cwd()))

import pandas as pd
from pathlib import Path
import ast


# -----------------------------
# Load all votes data
# -----------------------------

df = pd.read_parquet("data/clean/all_votes_CLEANED.parquet")

# -----------------------------
# 2. Exclusions
# -----------------------------

df["topics"] = df["topics"].apply(
    lambda x: ast.literal_eval(x) if isinstance(x, str) else x
)

selected_topic = "digital"

analysis_df = df[
    df["topics"].apply(
        lambda topics: any(
            topic["code"] == selected_topic
            for topic in topics
        ) if isinstance(topics, list) else False
    )
].copy()

analysis_df = analysis_df[analysis_df["position"] != "DID_NOT_VOTE"].copy()

analysis_df = analysis_df[
    analysis_df["position"].isin(["FOR", "AGAINST", "ABSTENTION"])
].copy()

# Exclude non-attached members (NI = Non-Inscrits)
analysis_df = analysis_df[
    analysis_df["member_group_code"] != "NI"
].copy()

# -----------------------------
# 3. Calculate party majority position
# -----------------------------

group_position_columns = {
    "FOR": "group_FOR",
    "AGAINST": "group_AGAINST",
    "ABSTENTION": "group_ABSTENTION",
}

group_cols = list(group_position_columns.values())

# Calculate maximum vote count
group_max = analysis_df[group_cols].fillna(0).max(axis=1)

# Identify rows where the maximum is shared by multiple positions
group_ties = (
    analysis_df[group_cols].eq(group_max, axis=0).sum(axis=1) > 1
)

# Calculate majority position
analysis_df["party.pos"] = (
    analysis_df[group_cols]
    .idxmax(axis=1)
    .map({
        value: key
        for key, value in group_position_columns.items()
    })
)

# Remove ties and rows without valid votes
analysis_df.loc[
    group_ties | (analysis_df[group_cols].fillna(0).sum(axis=1) == 0),
    "party.pos"
] = pd.NA


# -----------------------------
# 4. Calculate country majority position
# -----------------------------

country_position_columns = {
    "FOR": "country_FOR",
    "AGAINST": "country_AGAINST",
    "ABSTENTION": "country_ABSTENTION",
}

country_cols = list(country_position_columns.values())

country_max = analysis_df[country_cols].fillna(0).max(axis=1)

country_ties = (
    analysis_df[country_cols].eq(country_max, axis=0).sum(axis=1) > 1
)

analysis_df["country.pos"] = (
    analysis_df[country_cols]
    .idxmax(axis=1)
    .map({
        value: key
        for key, value in country_position_columns.items()
    })
)

analysis_df.loc[
    country_ties | (analysis_df[country_cols].fillna(0).sum(axis=1) == 0),
    "country.pos"
] = pd.NA


# -----------------------------
# 5. Calculate national party position
# -----------------------------

valid_positions = ["FOR", "AGAINST", "ABSTENTION"]

national_party_counts = (
    analysis_df
    .groupby(["id", "member_country_code", "member_national_party_label", "position"])
    .size()
    .unstack(fill_value=0)
    .reindex(columns=valid_positions, fill_value=0)
)

national_party_max = national_party_counts.max(axis=1)

national_party_ties = (
    national_party_counts.eq(national_party_max, axis=0)
    .sum(axis=1) > 1
)

national_party_counts["national_party.pos"] = (
    national_party_counts[valid_positions]
    .idxmax(axis=1)
)

national_party_counts.loc[
    national_party_ties | (national_party_max == 0),
    "national_party.pos"
] = pd.NA

analysis_df = analysis_df.merge(
    national_party_counts[["national_party.pos"]],
    left_on=[
        "id",
        "member_country_code",
        "member_national_party_label"
    ],
    right_index=True,
    how="left"
)


# -----------------------------
# 6. Calculate defection indicators
# -----------------------------

valid_positions = ["FOR", "AGAINST", "ABSTENTION"]

analysis_df["party_defected"] = (
    analysis_df["position"].isin(valid_positions)
    & analysis_df["party.pos"].notna()
    & (analysis_df["position"] != analysis_df["party.pos"])
).astype("boolean")

analysis_df["country_defected"] = (
    analysis_df["position"].isin(valid_positions)
    & analysis_df["country.pos"].notna()
    & (analysis_df["position"] != analysis_df["country.pos"])
).astype("boolean")

analysis_df["national_party_defected"] = (
    analysis_df["position"].isin(valid_positions)
    & analysis_df["national_party.pos"].notna()
    & (analysis_df["position"] != analysis_df["national_party.pos"])
).astype("boolean")


# Exclude observations without a valid reference position

analysis_df.loc[
    analysis_df["party.pos"].isna(),
    "party_defected"
] = pd.NA

analysis_df.loc[
    analysis_df["country.pos"].isna(),
    "country_defected"
] = pd.NA

analysis_df.loc[
    analysis_df["national_party.pos"].isna(),
    "national_party_defected"
] = pd.NA

# -----------------------------
# 7. Calculate individual MEP defection rates
# -----------------------------

# Individual MEP defection rate within their political group
analysis_df["mep_party_defection_rate"] = (
    analysis_df
    .groupby(
        ["member_id", "member_group_short_label"]
    )["party_defected"]
    .transform("mean") * 100
)

# Individual MEP defection rate within their country
analysis_df["mep_country_defection_rate"] = (
    analysis_df
    .groupby(
        ["member_id", "member_country_code"]
    )["country_defected"]
    .transform("mean") * 100
)

# Individual MEP defection rate within their national party
analysis_df["mep_national_party_defection_rate"] = (
    analysis_df
    .groupby([
        "member_id",
        "member_country_code",
        "member_national_party_label"
    ])["national_party_defected"]
    .transform("mean") * 100
)

# -----------------------------
# 8. Calculate defection rate by party and by country
# -----------------------------

party_defection_rates = (
    analysis_df
    .groupby("member_group_short_label")
    .agg(
        total_votes=("party_defected", "count"),
        defections=("party_defected", "sum"),
        party_defection_rate=("party_defected", "mean")
    )
    .reset_index()
)

party_defection_rates["party_defection_rate_pct"] = (
    party_defection_rates["party_defection_rate"] * 100
)

party_defection_rates = party_defection_rates.sort_values(
    "party_defection_rate_pct",
    ascending=False
)

country_defection_rates = (
    analysis_df
    .groupby("member_country_code")
    .agg(
        total_votes=("country_defected", "count"),
        defections=("country_defected", "sum"),
        country_defection_rate=("country_defected", "mean")
    )
    .reset_index()
)

country_defection_rates["country_defection_rate_pct"] = (
    country_defection_rates["country_defection_rate"] * 100
)

country_defection_rates = country_defection_rates.sort_values(
    "country_defection_rate_pct",
    ascending=False
)

national_party_defection_rates = (
    analysis_df
    .groupby([
    "member_country_code",
    "member_national_party_label"
    ])
    .agg(
        total_votes=("national_party_defected", "count"),
        defections=("national_party_defected", "sum"),
        national_party_defection_rate=(
            "national_party_defected", "mean"
        )
    )
    .reset_index()
)

national_party_defection_rates[
    "national_party_defection_rate_pct"
] = (
    national_party_defection_rates[
        "national_party_defection_rate"
    ] * 100
)

national_party_defection_rates = (
    national_party_defection_rates.sort_values(
        "national_party_defection_rate_pct",
        ascending=False
    )
)

# -----------------------------
# 8. Save outputs
# -----------------------------

analysis_df.to_csv(
    "output/digital_defections/mep_votes_with_party_position_DIGITAL.csv",
    index=False
)

party_defection_rates.to_csv(
    "output/digital_defections/party_defection_rates_DIGITAL.csv",
    index=False
)

country_defection_rates.to_csv(
    "output/digital_defections/country_defection_rates_DIGITAL.csv",
    index=False
)

national_party_defection_rates.to_csv(
    "output/digital_defections/national_party_defection_rates_DIGITAL.csv",
    index=False
)

# -----------------------------
# 9. View results
# -----------------------------

print("Combined vote-level dataset:")
print(analysis_df.head())

print("\nParty defection rates:")
print(party_defection_rates)

print("\nCountry defection rates:")
print(country_defection_rates)