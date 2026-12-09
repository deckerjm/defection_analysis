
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

input_file = Path("data/clean/all_votes_CLEANED.parquet")

output_dir = Path("output/legislativeperiods_topics")
graphics_dir = output_dir / "graphics"

output_dir.mkdir(parents=True, exist_ok=True)
graphics_dir.mkdir(parents=True, exist_ok=True)

legislative_terms = ["2019-2024", "2024-2029"]

TOP_N = 5


# ============================================================
# 2. LOAD VOTE DATA
# ============================================================

df = pd.read_parquet(input_file)

print(f"Total observations loaded: {len(df):,}")


# ============================================================
# 3. IDENTIFY UNIQUE VOTES
# ============================================================

# Each vote appears multiple times because the dataset contains
# one observation per MEP per vote.
#
# We therefore retain one record per unique vote before
# counting topics.

if "id" not in df.columns:
    raise KeyError("The dataset does not contain the vote ID column 'id'.")

if "timestamp" not in df.columns:
    raise KeyError("The dataset does not contain the vote date column 'timestamp'.")

if "topics" not in df.columns:
    raise KeyError("The dataset does not contain the 'topics' column.")

votes_df = df.drop_duplicates(subset="id").copy()

print(f"Unique votes identified: {len(votes_df):,}")


# ============================================================
# 4. CONVERT TOPICS INTO PYTHON LISTS
# ============================================================

# Topics may be stored either as actual Python lists or as
# stringified Python lists in the Parquet dataset.

def parse_topics(value):

    if isinstance(value, list):
        return value

    if isinstance(value, str):

        try:
            parsed = ast.literal_eval(value)

            if isinstance(parsed, list):
                return parsed

        except (ValueError, SyntaxError):
            return []

    return []


votes_df["topics"] = votes_df["topics"].apply(parse_topics)


# ============================================================
# 5. ASSIGN LEGISLATIVE PERIODS
# ============================================================

# Parse ISO 8601 timestamps and classify each vote
# by European Parliament legislative term.

votes_df["timestamp"] = pd.to_datetime(
    votes_df["timestamp"],
    format="ISO8601",
    errors="coerce",
    utc=True
)

votes_df["legislative_term"] = pd.NA

votes_df.loc[
    (votes_df["timestamp"] >= pd.Timestamp("2019-07-02", tz="UTC"))
    & (votes_df["timestamp"] < pd.Timestamp("2024-07-16", tz="UTC")),
    "legislative_term"
] = "2019-2024"

votes_df.loc[
    votes_df["timestamp"] >= pd.Timestamp("2024-07-16", tz="UTC"),
    "legislative_term"
] = "2024-2029"

# Keep only observations that fall within the two requested terms.

votes_df = votes_df[
    votes_df["legislative_term"].isin(legislative_terms)
].copy()


# ============================================================
# 6. EXTRACT TOPICS FROM EACH VOTE
# ============================================================

# Each vote can have multiple topics.
# Expand the topic list so that each row represents one
# vote-topic combination.

topic_records = []

for _, row in votes_df.iterrows():

    vote_id = row["id"]
    legislative_term = row["legislative_term"]
    vote_timestamp = row["timestamp"]

    for topic in row["topics"]:

        if not isinstance(topic, dict):
            continue

        topic_code = topic.get("code")
        topic_name = topic.get("name")

        # Use the topic name as the display label.
        # Fall back to its code if no name is available.

        if not topic_name:
            topic_name = topic_code

        if not topic_name:
            continue

        topic_records.append({
            "id": vote_id,
            "timestamp": vote_timestamp,
            "legislative_term": legislative_term,
            "topic_code": topic_code,
            "topic": topic_name
        })


topics_df = pd.DataFrame(topic_records)

if topics_df.empty:
    raise ValueError(
        "No topics were extracted. Check the structure of "
        "the 'topics' column in the input dataset."
    )

# Avoid counting duplicate topic assignments within the same vote.

topics_df = topics_df.drop_duplicates(
    subset=["id", "topic_code", "topic"]
)

print(f"Vote-topic observations identified: {len(topics_df):,}")


# ============================================================
# 7. COUNT TOPIC FREQUENCIES BY LEGISLATIVE PERIOD
# ============================================================

topic_frequencies = (
    topics_df
    .groupby(
        ["legislative_term", "topic_code", "topic"]
    )
    .agg(
        number_of_votes=("id", "nunique")
    )
    .reset_index()
)

# Calculate the proportion of votes in each legislative
# period associated with each topic.

period_vote_totals = (
    votes_df
    .groupby("legislative_term")["id"]
    .nunique()
    .rename("total_votes_in_period")
    .reset_index()
)

topic_frequencies = topic_frequencies.merge(
    period_vote_totals,
    on="legislative_term",
    how="left"
)

topic_frequencies["percentage_of_votes"] = (
    topic_frequencies["number_of_votes"]
    / topic_frequencies["total_votes_in_period"]
    * 100
)

# Sort by frequency within each legislative period.

topic_frequencies = topic_frequencies.sort_values(
    ["legislative_term", "number_of_votes"],
    ascending=[True, False]
)


# ============================================================
# 8. SAVE COMPLETE TOPIC FREQUENCY TABLE
# ============================================================

topic_frequencies.to_csv(
    output_dir / "topic_frequencies_by_legislative_term.csv",
    index=False
)

print("\nTOPIC FREQUENCIES BY LEGISLATIVE PERIOD")

for period in legislative_terms:

    print(f"\n{period}")

    period_results = topic_frequencies[
        topic_frequencies["legislative_term"] == period
    ]

    print(
        period_results[
            ["topic", "number_of_votes", "percentage_of_votes"]
        ].to_string(index=False)
    )


# ============================================================
# 9. GENERATE TOP FIVE TOPIC CHARTS
# ============================================================

def plot_top_topics(data, period, top_n=5):

    period_data = data[
        data["legislative_term"] == period
    ].copy()

    # Select the five most frequently occurring topics.

    top_topics = (
        period_data
        .sort_values("number_of_votes", ascending=False)
        .head(top_n)
        .sort_values("number_of_votes", ascending=True)
    )

    if top_topics.empty:
        print(f"No topic data available for {period}.")
        return

    plt.figure(figsize=(11, 6))

    plt.barh(
        top_topics["topic"],
        top_topics["number_of_votes"]
    )

    plt.xlabel("Number of votes")
    plt.ylabel("Topic")

    plt.title(
        f"Five Most Frequent Voting Topics\n"
        f"European Parliament, {period}"
    )

    plt.grid(
        axis="x",
        linestyle="--",
        alpha=0.5
    )

    plt.tight_layout()

    filename = f"top_5_topics_{period}.png"

    plt.savefig(
        graphics_dir / filename,
        dpi=300,
        bbox_inches="tight"
    )

    plt.show()
    plt.close()

    print(f"Chart saved: {graphics_dir / filename}")


# Generate one chart per legislative period.

for period in legislative_terms:

    plot_top_topics(
        data=topic_frequencies,
        period=period,
        top_n=TOP_N
    )



# ============================================================
# 10. COMPARE TOP FIVE TOPICS ACROSS LEGISLATIVE PERIODS
# ============================================================

import textwrap

# Pivot the data so each topic has one column per legislative term.
comparison = topic_frequencies.pivot_table(
    index=["topic_code", "topic"],
    columns="legislative_term",
    values="percentage_of_votes",
    fill_value=0
)

# Ensure both legislative periods are represented,
# including where a topic has no observations in one period.
comparison = comparison.reindex(
    columns=legislative_terms,
    fill_value=0
)

# Select the five topics with the highest average percentage
# across the two legislative periods.
comparison["average_percentage"] = comparison.mean(axis=1)

top_topics = (
    comparison
    .sort_values("average_percentage", ascending=False)
    .head(TOP_N)
    .drop(columns="average_percentage")
)

# Plot vertical grouped bars.
ax = top_topics.plot(
    kind="bar",
    figsize=(14, 8),
    width=0.8
)

ax.set_title(
    "Comparison of Top Five Voting Topics Across Legislative Periods",
    fontsize=14
)

ax.set_xlabel("Topic", fontsize=11)
ax.set_ylabel("Share of Votes (%)", fontsize=11)

ax.legend(title="Legislative Period")

# Wrap long topic names to improve readability.
# Replace hyphens with spaces and wrap long topic names.
wrapped_labels = [
    "\n".join(textwrap.wrap(str(label).replace("-", " "), width=25))
    for label in top_topics.index.get_level_values("topic")
]

ax.set_xticklabels(
    wrapped_labels,
    rotation=0,
    ha="center"
)

ax.grid(
    axis="y",
    linestyle="--",
    alpha=0.4
)

ax.set_axisbelow(True)

plt.tight_layout()

comparison_path = graphics_dir / "top_5_topics_comparison.png"

plt.savefig(
    comparison_path,
    dpi=300,
    bbox_inches="tight"
)

plt.show()
plt.close()

print(f"Comparison chart saved: {comparison_path}")



# ============================================================
# 11. COMPLETION MESSAGE
# ============================================================

print("\nLegislative-period topic analysis completed.")

print(f"Output directory: {output_dir}")

print("\nGenerated files:")
print("- topic_frequencies_by_legislative_term.csv")
print("- graphics/top_5_topics_2019-2024.png")
print("- graphics/top_5_topics_2024-2029.png")
print("- graphics/top_5_topics_comparison.png")
