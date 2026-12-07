import sys
from pathlib import Path
import ast

# Add project root to Python search path
sys.path.insert(0, str(Path.cwd()))

import pandas as pd
import matplotlib.pyplot as plt


# ============================================================
# 1. SETTINGS
# ============================================================

selected_topic = "digital"

input_file = Path("data/clean/all_votes_CLEANED.parquet")
output_dir = Path("output/combined_defections")
graphics_dir = Path("output/combined_defections/graphics")

output_dir.mkdir(parents=True, exist_ok=True)
graphics_dir.mkdir(parents=True, exist_ok=True)

valid_positions = ["FOR", "AGAINST", "ABSTENTION"]
vote_categories = ["DIGITAL", "NON-DIGITAL"]


# ============================================================
# 2. LOAD VOTES AND IDENTIFY DIGITAL / NON-DIGITAL VOTES
# ============================================================

df = pd.read_parquet(input_file)

# Topics may be stored as lists or as stringified Python lists.
df["topics"] = df["topics"].apply(
    lambda value: ast.literal_eval(value) if isinstance(value, str) else value
)

df["DIGITAL"] = df["topics"].apply(
    lambda topics: any(
        isinstance(topic, dict) and topic.get("code") == selected_topic
        for topic in topics
    ) if isinstance(topics, list) else False
)

df["vote_category"] = df["DIGITAL"].map({
    True: "DIGITAL",
    False: "NON-DIGITAL"
})


# ============================================================
# 3. EXCLUDE NON-VOTES AND INVALID INDIVIDUAL POSITIONS
# ============================================================

analysis_df = df[
    df["position"].isin(valid_positions)
].copy()

# Exclude non-attached members (NI = Non-Inscrits)
analysis_df = analysis_df[
    analysis_df["member_group_code"] != "NI"
].copy()

# ============================================================
# 4. CALCULATE PARTY MAJORITY POSITION (TIES EXCLUDED)
# ============================================================

group_position_columns = {
    "FOR": "group_FOR",
    "AGAINST": "group_AGAINST",
    "ABSTENTION": "group_ABSTENTION",
}
group_cols = list(group_position_columns.values())

group_max = analysis_df[group_cols].fillna(0).max(axis=1)
group_ties = analysis_df[group_cols].eq(group_max, axis=0).sum(axis=1) > 1

analysis_df["party.pos"] = (
    analysis_df[group_cols]
    .idxmax(axis=1)
    .map({column: position for position, column in group_position_columns.items()})
)

analysis_df.loc[
    group_ties | (analysis_df[group_cols].fillna(0).sum(axis=1) == 0),
    "party.pos"
] = pd.NA


# ============================================================
# 5. CALCULATE COUNTRY MAJORITY POSITION (TIES EXCLUDED)
# ============================================================

country_position_columns = {
    "FOR": "country_FOR",
    "AGAINST": "country_AGAINST",
    "ABSTENTION": "country_ABSTENTION",
}
country_cols = list(country_position_columns.values())

country_max = analysis_df[country_cols].fillna(0).max(axis=1)
country_ties = analysis_df[country_cols].eq(country_max, axis=0).sum(axis=1) > 1

analysis_df["country.pos"] = (
    analysis_df[country_cols]
    .idxmax(axis=1)
    .map({column: position for position, column in country_position_columns.items()})
)

analysis_df.loc[
    country_ties | (analysis_df[country_cols].fillna(0).sum(axis=1) == 0),
    "country.pos"
] = pd.NA


# ============================================================
# 6. CALCULATE NATIONAL PARTY POSITION
# ============================================================

national_party_counts = (
    analysis_df
    .groupby(
        ["id", "member_country_code", "member_national_party_label", "position"]
    )
    .size()
    .unstack(fill_value=0)
    .reindex(columns=valid_positions, fill_value=0)
)

national_party_max = national_party_counts.max(axis=1)
national_party_ties = (
    national_party_counts.eq(national_party_max, axis=0).sum(axis=1) > 1
)

national_party_counts["national_party.pos"] = (
    national_party_counts[valid_positions].idxmax(axis=1)
)

national_party_counts.loc[
    national_party_ties | (national_party_max == 0),
    "national_party.pos"
] = pd.NA

analysis_df = analysis_df.merge(
    national_party_counts[["national_party.pos"]],
    left_on=["id", "member_country_code", "member_national_party_label"],
    right_index=True,
    how="left"
)


# ============================================================
# 7. CALCULATE DEFECTION INDICATORS
# ============================================================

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

# Missing/tied reference majorities are not classified as non-defections.
analysis_df.loc[analysis_df["party.pos"].isna(), "party_defected"] = pd.NA
analysis_df.loc[analysis_df["country.pos"].isna(), "country_defected"] = pd.NA
analysis_df.loc[
    analysis_df["national_party.pos"].isna(), "national_party_defected"
] = pd.NA


# ============================================================
# 8. INDIVIDUAL MEP DEFECTION RATES
#    Calculated separately for each category
# ============================================================

# Individual MEP defection rate within their political group
analysis_df["mep_party_defection_rate"] = (
    analysis_df
    .groupby([
        "member_id",
        "member_group_short_label",
        "vote_category"
    ])["party_defected"]
    .transform("mean") * 100
)

# Individual MEP defection rate within their country
analysis_df["mep_country_defection_rate"] = (
    analysis_df
    .groupby([
        "member_id",
        "member_country_code",
        "vote_category"
    ])["country_defected"]
    .transform("mean") * 100
)

# Individual MEP defection rate within their national party
analysis_df["mep_national_party_defection_rate"] = (
    analysis_df
    .groupby([
        "member_id",
        "member_country_code",
        "member_national_party_label",
        "vote_category"
    ])["national_party_defected"]
    .transform("mean") * 100
)

# ============================================================
# 9. OVERALL DIGITAL VS NON-DIGITAL COMPARISON
# ============================================================

overall_comparison = (
    analysis_df
    .groupby("vote_category")
    .agg(
        total_votes=("position", "size"),
        party_votes=("party_defected", "count"),
        party_defections=("party_defected", "sum"),
        country_votes=("country_defected", "count"),
        country_defections=("country_defected", "sum"),
        national_party_votes=("national_party_defected", "count"),
        national_party_defections=("national_party_defected", "sum"),
        party_defection_rate=("party_defected", "mean"),
        country_defection_rate=("country_defected", "mean"),
        national_party_defection_rate=("national_party_defected", "mean")
    )
    .reset_index()
)

for measure in [
    "party_defection_rate",
    "country_defection_rate",
    "national_party_defection_rate"
]:
    overall_comparison[f"{measure}_pct"] = overall_comparison[measure] * 100


# ============================================================
# 10. DEFECTION RATES BY POLITICAL GROUP
# ============================================================

party_comparison = (
    analysis_df
    .groupby(["member_group_short_label", "vote_category"])
    .agg(
        total_votes=("party_defected", "count"),
        defections=("party_defected", "sum"),
        defection_rate=("party_defected", "mean")
    )
    .reset_index()
)
party_comparison["defection_rate_pct"] = party_comparison["defection_rate"] * 100

party_comparison_wide = (
    party_comparison
    .pivot(
        index="member_group_short_label",
        columns="vote_category",
        values="defection_rate_pct"
    )
    .reset_index()
)

if set(vote_categories).issubset(party_comparison_wide.columns):
    party_comparison_wide["difference_pp"] = (
        party_comparison_wide["DIGITAL"] - party_comparison_wide["NON-DIGITAL"]
    )


# ============================================================
# 11. DEFECTION RATES BY COUNTRY
# ============================================================

country_comparison = (
    analysis_df
    .groupby(["member_country_code", "vote_category"])
    .agg(
        total_votes=("country_defected", "count"),
        defections=("country_defected", "sum"),
        defection_rate=("country_defected", "mean")
    )
    .reset_index()
)
country_comparison["defection_rate_pct"] = country_comparison["defection_rate"] * 100

country_comparison_wide = (
    country_comparison
    .pivot(
        index="member_country_code",
        columns="vote_category",
        values="defection_rate_pct"
    )
    .reset_index()
)

if set(vote_categories).issubset(country_comparison_wide.columns):
    country_comparison_wide["difference_pp"] = (
        country_comparison_wide["DIGITAL"] - country_comparison_wide["NON-DIGITAL"]
    )


# ============================================================
# 12. DEFECTION RATES BY NATIONAL PARTY
# ============================================================

national_party_comparison = (
    analysis_df
    .groupby([
        "member_country_code",
        "member_national_party_label",
        "vote_category"
    ])
    .agg(
        total_votes=("national_party_defected", "count"),
        defections=("national_party_defected", "sum"),
        defection_rate=("national_party_defected", "mean")
    )
    .reset_index()
)
national_party_comparison["defection_rate_pct"] = (
    national_party_comparison["defection_rate"] * 100
)

national_party_comparison_wide = (
    national_party_comparison
    .pivot(
        index=["member_country_code", "member_national_party_label"],
        columns="vote_category",
        values="defection_rate_pct"
    )
    .reset_index()
)

if set(vote_categories).issubset(national_party_comparison_wide.columns):
    national_party_comparison_wide["difference_pp"] = (
        national_party_comparison_wide["DIGITAL"]
        - national_party_comparison_wide["NON-DIGITAL"]
    )


# ============================================================
# 13. DEFECTION RATES OVER TIME (MONTHLY)
# ============================================================

# Create a copy for time analysis
time_df = analysis_df.copy()

# Convert ISO 8601 timestamps into datetime objects
time_df["timestamp"] = pd.to_datetime(
    time_df["timestamp"],
    format="ISO8601",
    errors="coerce"
)

# Remove observations with invalid dates
time_df = time_df.dropna(
    subset=["timestamp"]
).copy()

# Extract month
time_df["month"] = time_df["timestamp"].dt.to_period("M").dt.to_timestamp()

# Party defection over time
party_time = (
    time_df
    .groupby(["month", "vote_category"])
    .agg(
        total_votes=("party_defected", "count"),
        defections=("party_defected", "sum"),
        defection_rate=("party_defected", "mean")
    )
    .reset_index()
)
party_time["defection_rate_pct"] = party_time["defection_rate"] * 100

# Country defection over time
country_time = (
    time_df
    .groupby(["month", "vote_category"])
    .agg(
        total_votes=("country_defected", "count"),
        defections=("country_defected", "sum"),
        defection_rate=("country_defected", "mean")
    )
    .reset_index()
)
country_time["defection_rate_pct"] = country_time["defection_rate"] * 100

# National party defection over time
national_party_time = (
    time_df
    .groupby(["month", "vote_category"])
    .agg(
        total_votes=("national_party_defected", "count"),
        defections=("national_party_defected", "sum"),
        defection_rate=("national_party_defected", "mean")
    )
    .reset_index()
)
national_party_time["defection_rate_pct"] = (
    national_party_time["defection_rate"] * 100
)


# ============================================================
# 14. SAVE COMPARISON TABLES
# ============================================================

tables = {
    "digital_vs_non_digital_overall.csv": overall_comparison,
    "digital_vs_non_digital_party.csv": party_comparison,
    "digital_vs_non_digital_party_wide.csv": party_comparison_wide,
    "digital_vs_non_digital_country.csv": country_comparison,
    "digital_vs_non_digital_country_wide.csv": country_comparison_wide,
    "digital_vs_non_digital_national_party.csv": national_party_comparison,
    "digital_vs_non_digital_national_party_wide.csv": national_party_comparison_wide,
    "digital_vs_non_digital_party_time.csv": party_time,
    "digital_vs_non_digital_country_time.csv": country_time,
    "digital_vs_non_digital_national_party_time.csv": national_party_time,
    "mep_votes_with_defection_positions_COMBINED.csv": analysis_df,
}

for filename, table in tables.items():
    table.to_csv(output_dir / filename, index=False)


# ============================================================
# 15. VISUALISATIONS
# ============================================================

def save_category_bar_plot(data, index_column, title, xlabel, filename, figsize):
    plot_data = data.pivot(
        index=index_column,
        columns="vote_category",
        values="defection_rate_pct"
    )
    plot_data.plot(kind="bar", figsize=figsize)
    plt.title(title)
    plt.xlabel(xlabel)
    plt.ylabel("Defection Rate (%)")
    plt.xticks(rotation=45)
    plt.legend(title="Vote Category")
    plt.tight_layout()
    plt.savefig(graphics_dir / filename, dpi=300)
    plt.close()

# Overall comparison: Party, Country and National Party
overall_plot_data = (
    overall_comparison
    .set_index("vote_category")[
        [
            "party_defection_rate_pct",
            "country_defection_rate_pct",
            "national_party_defection_rate_pct"
        ]
    ]
)

overall_plot_data.columns = [
    "Political Group",
    "Country",
    "National Party"
]

overall_plot_data.plot(
    kind="bar",
    figsize=(10, 6),
    width=0.75
)

plt.title("Overall Defection Rates: Digital vs Non-Digital Votes")
plt.xlabel("Vote Category")
plt.ylabel("Average Defection Rate (%)")
plt.xticks(rotation=0)
plt.legend(title="Defection Reference")
plt.tight_layout()

plt.savefig(
    graphics_dir / "digital_vs_non_digital_overall.png",
    dpi=300
)

plt.close()

save_category_bar_plot(
    party_comparison,
    "member_group_short_label",
    "Party Defection Rates: Digital vs Non-Digital Votes",
    "Political Group",
    "digital_vs_non_digital_party.png",
    (12, 6)
)

save_category_bar_plot(
    country_comparison,
    "member_country_code",
    "Country Defection Rates: Digital vs Non-Digital Votes",
    "Country",
    "digital_vs_non_digital_country.png",
    (14, 6)
)

# National-party labels are plotted with country prefixes to distinguish
# parties that share a label in different countries.
national_party_plot_data = national_party_comparison.copy()
national_party_plot_data["national_party_display"] = (
    national_party_plot_data["member_country_code"].astype(str)
    + " - "
    + national_party_plot_data["member_national_party_label"].astype(str)
)
save_category_bar_plot(
    national_party_plot_data,
    "national_party_display",
    "National Party Defection Rates: Digital vs Non-Digital Votes",
    "National Party",
    "digital_vs_non_digital_national_party.png",
    (16, 7)
)


def save_time_plot(data, title, filename):
    for category in vote_categories:
        subset = data[data["vote_category"] == category]
        plt.plot(
            subset["month"],
            subset["defection_rate_pct"],
            marker="o",
            label=category
        )
    plt.title(title)
    plt.xlabel("Year")
    plt.ylabel("Defection Rate (%)")
    plt.legend(title="Vote Category")
    plt.tight_layout()
    plt.savefig(graphics_dir / filename, dpi=300)
    plt.close()


save_time_plot(
    party_time,
    "Party Defection Over Time: Digital vs Non-Digital",
    "digital_vs_non_digital_party_time.png"
)

save_time_plot(
    country_time,
    "Country Defection Over Time: Digital vs Non-Digital",
    "digital_vs_non_digital_country_time.png"
)

save_time_plot(
    national_party_time,
    "National Party Defection Over Time: Digital vs Non-Digital",
    "digital_vs_non_digital_national_party_time.png"
)



# ============================================================
# 16. BOX PLOTS: DIGITAL VS NON-DIGITAL
# ============================================================

from matplotlib.patches import Patch


# ------------------------------------------------------------
# Prepare individual MEP observations
# ------------------------------------------------------------

# One observation per MEP, political group and vote category

mep_party_rates = (
    analysis_df[
        [
            "member_id",
            "member_group_short_label",
            "vote_category",
            "mep_party_defection_rate"
        ]
    ]
    .dropna(subset=["mep_party_defection_rate"])
    .drop_duplicates(
        subset=[
            "member_id",
            "member_group_short_label",
            "vote_category"
        ]
    )
)

# One observation per MEP, country and vote category

mep_country_rates = (
    analysis_df[
        [
            "member_id",
            "member_country_code",
            "vote_category",
            "mep_country_defection_rate"
        ]
    ]
    .dropna(subset=["mep_country_defection_rate"])
    .drop_duplicates(
        subset=[
            "member_id",
            "member_country_code",
            "vote_category"
        ]
    )
)


# ------------------------------------------------------------
# Function to generate comparative boxplots
# ------------------------------------------------------------

def save_comparison_boxplot(
    data,
    group_column,
    rate_column,
    title,
    xlabel,
    filename,
    figsize
):

    # Order groups by their median individual defection rate
    group_order = (
        data
        .groupby(group_column)[rate_column]
        .median()
        .sort_values()
        .index
    )

    plt.figure(figsize=figsize)

    categories = [
        ("DIGITAL", -0.18, "C0"),
        ("NON-DIGITAL", 0.18, "C1")
    ]

    # Generate side-by-side boxplots
    for category, offset, color in categories:

        boxplot_data = []
        boxplot_positions = []

        for i, group in enumerate(group_order):

            values = data.loc[
                (data[group_column] == group)
                & (data["vote_category"] == category),
                rate_column
            ].dropna()

            if len(values) > 0:
                boxplot_data.append(values)
                boxplot_positions.append(i + offset)

        if boxplot_data:

            bp = plt.boxplot(
                boxplot_data,
                positions=boxplot_positions,
                widths=0.32,
                patch_artist=True,
                showfliers=True
            )

            for box in bp["boxes"]:
                box.set_facecolor(color)
                box.set_alpha(0.7)

    # Legend
    legend_handles = [
        Patch(
            facecolor="C0",
            alpha=0.7,
            label="DIGITAL"
        ),
        Patch(
            facecolor="C1",
            alpha=0.7,
            label="NON-DIGITAL"
        )
    ]

    plt.legend(
        handles=legend_handles,
        title="Vote Category"
    )

    plt.xticks(
        range(len(group_order)),
        group_order,
        rotation=45,
        ha="right"
    )

    plt.xlabel(xlabel)
    plt.ylabel("Individual MEP Defection Rate (%)")
    plt.title(title)

    plt.grid(
        axis="y",
        linestyle="--",
        alpha=0.5
    )

    plt.tight_layout()

    plt.savefig(
        graphics_dir / filename,
        dpi=300,
        bbox_inches="tight"
    )

    plt.show()
    plt.close()


# ------------------------------------------------------------
# 16.1 Political group boxplot
# ------------------------------------------------------------

save_comparison_boxplot(
    data=mep_party_rates,
    group_column="member_group_short_label",
    rate_column="mep_party_defection_rate",
    title="Individual MEP Defection Rates by Political Group:\nDigital vs Non-Digital Votes",
    xlabel="Political Group",
    filename="digital_vs_non_digital_party_boxplot.png",
    figsize=(15, 9)
)


# ------------------------------------------------------------
# 16.2 Country boxplot
# ------------------------------------------------------------

save_comparison_boxplot(
    data=mep_country_rates,
    group_column="member_country_code",
    rate_column="mep_country_defection_rate",
    title="Individual MEP Defection Rates by Country:\nDigital vs Non-Digital Votes",
    xlabel="Country",
    filename="digital_vs_non_digital_country_boxplot.png",
    figsize=(17, 10)
)


# ============================================================
# 17. DISPLAY RESULTS
# ============================================================

print("\\nOVERALL COMPARISON")
print(overall_comparison)

print("\\nDEFECTION BY POLITICAL GROUP")
print(party_comparison_wide)

print("\\nDEFECTION BY COUNTRY")
print(country_comparison_wide)

print("\\nDEFECTION BY NATIONAL PARTY")
print(national_party_comparison_wide)

print("\\nPARTY DEFECTION OVER TIME")
print(party_time)

print("\\nCOUNTRY DEFECTION OVER TIME")
print(country_time)

print("\\nNATIONAL PARTY DEFECTION OVER TIME")
print(national_party_time)

print("- digital_vs_non_digital_party_boxplot.png")
print("- digital_vs_non_digital_country_boxplot.png")

print("\\nAll comparison tables and graphics saved successfully.")
