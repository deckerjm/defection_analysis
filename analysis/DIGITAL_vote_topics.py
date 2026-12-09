
import sys
from pathlib import Path
import ast
import textwrap

# Add project root to Python search path
sys.path.insert(0, str(Path.cwd()))

import pandas as pd
import matplotlib.pyplot as plt


# ============================================================
# 1. SETTINGS
# ============================================================

input_file = Path("data/clean/all_votes_CLEANED.parquet")

output_dir = Path("output/DGITAL_vote_topics")
graphics_dir = output_dir / "graphics"

output_dir.mkdir(parents=True, exist_ok=True)
graphics_dir.mkdir(parents=True, exist_ok=True)

vote_categories = ["DIGITAL", "NON-DIGITAL"]

selected_topic = "digital"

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
# 5. CLASSIFY VOTES AS DIGITAL OR NON-DIGITAL
# ============================================================

# A vote is classified as DIGITAL if its topic list contains
# the topic code "digital".
#
# All other votes are classified as NON-DIGITAL.

votes_df["DIGITAL"] = votes_df["topics"].apply(
    lambda topics: any(
        isinstance(topic, dict)
        and topic.get("code") == selected_topic
        for topic in topics
    ) if isinstance(topics, list) else False
)

votes_df["vote_category"] = votes_df["DIGITAL"].map({
    True: "DIGITAL",
    False: "NON-DIGITAL"
})

print("\nUNIQUE VOTES BY CATEGORY")

vote_category_totals = (
    votes_df
    .groupby("vote_category")["id"]
    .nunique()
    .reindex(vote_categories, fill_value=0)
    .reset_index(name="number_of_votes")
)

print(vote_category_totals.to_string(index=False))


# ============================================================
# 6. EXTRACT OTHER TOPICS FROM EACH VOTE
# ============================================================

# Each vote can have multiple topics.
# Expand the topic list so that each row represents one
# vote-topic combination.
#
# Importantly, the Digital topic itself is excluded.
#
# For DIGITAL votes, this leaves the other topics assigned
# alongside Digital.
#
# For NON-DIGITAL votes, this retains all assigned topics.

topic_records = []

for _, row in votes_df.iterrows():

    vote_id = row["id"]
    vote_category = row["vote_category"]

    for topic in row["topics"]:

        if not isinstance(topic, dict):
            continue

        topic_code = topic.get("code")
        topic_name = topic.get("name")

        # Exclude the Digital topic itself.
        if topic_code == selected_topic:
            continue

        # Use the topic name as the display label.
        # Fall back to its code if no name is available.

        if not topic_name:
            topic_name = topic_code

        if not topic_name:
            continue

        topic_records.append({
            "id": vote_id,
            "vote_category": vote_category,
            "topic_code": topic_code,
            "topic": topic_name
        })


topics_df = pd.DataFrame(topic_records)

if topics_df.empty:
    raise ValueError(
        "No other topics were extracted. Check the structure "
        "of the 'topics' column in the input dataset."
    )

# Avoid counting duplicate topic assignments within the same vote.

topics_df = topics_df.drop_duplicates(
    subset=["id", "topic_code", "topic"]
)

print(f"\nVote-topic observations identified: {len(topics_df):,}")


# ============================================================
# 7. COUNT TOPIC FREQUENCIES BY VOTE CATEGORY
# ============================================================

topic_frequencies = (
    topics_df
    .groupby(
        ["vote_category", "topic_code", "topic"]
    )
    .agg(
        number_of_votes=("id", "nunique")
    )
    .reset_index()
)

# Calculate the total number of unique votes in each category.

category_vote_totals = (
    votes_df
    .groupby("vote_category")["id"]
    .nunique()
    .rename("total_votes_in_category")
    .reset_index()
)

topic_frequencies = topic_frequencies.merge(
    category_vote_totals,
    on="vote_category",
    how="left"
)

# Calculate the proportion of votes in each category
# associated with each topic.

topic_frequencies["percentage_of_votes"] = (
    topic_frequencies["number_of_votes"]
    / topic_frequencies["total_votes_in_category"]
    * 100
)

# Sort by frequency within each category.

topic_frequencies = topic_frequencies.sort_values(
    ["vote_category", "number_of_votes"],
    ascending=[True, False]
)


# ============================================================
# 8. SAVE COMPLETE TOPIC FREQUENCY TABLE
# ============================================================

topic_frequencies.to_csv(
    output_dir / "topic_frequencies_by_vote_category.csv",
    index=False
)

print("\nTOPIC FREQUENCIES BY VOTE CATEGORY")

for category in vote_categories:

    print(f"\n{category}")

    category_results = topic_frequencies[
        topic_frequencies["vote_category"] == category
    ]

    print(
        category_results[
            ["topic", "number_of_votes", "percentage_of_votes"]
        ].to_string(index=False)
    )


# ============================================================
# 9. GENERATE TOP FIVE TOPIC CHARTS
# ============================================================

def plot_top_topics(data, category, top_n=5):

    category_data = data[
        data["vote_category"] == category
    ].copy()

    # Select the five most frequently occurring topics.

    top_topics = (
        category_data
        .sort_values("number_of_votes", ascending=False)
        .head(top_n)
        .sort_values("number_of_votes", ascending=True)
    )

    if top_topics.empty:
        print(f"No topic data available for {category}.")
        return

    plt.figure(figsize=(11, 6))

    plt.barh(
        top_topics["topic"],
        top_topics["number_of_votes"]
    )

    plt.xlabel("Number of votes")
    plt.ylabel("Topic")

    if category == "DIGITAL":
        category_description = "Other Topics Paired with Digital Votes"
    else:
        category_description = "Topics in Non-Digital Votes"

    plt.title(
        f"Five Most Frequent Topics\n"
        f"{category_description}"
    )

    plt.grid(
        axis="x",
        linestyle="--",
        alpha=0.5
    )

    plt.tight_layout()

    filename = f"top_5_topics_{category.lower()}.png"

    plt.savefig(
        graphics_dir / filename,
        dpi=300,
        bbox_inches="tight"
    )

    plt.show()
    plt.close()

    print(f"Chart saved: {graphics_dir / filename}")


# Generate one chart for each category.

for category in vote_categories:

    plot_top_topics(
        data=topic_frequencies,
        category=category,
        top_n=TOP_N
    )


# ============================================================
# 10. COMPARE TOP FIVE TOPICS BETWEEN DIGITAL AND NON-DIGITAL
# ============================================================

# Pivot the data so each topic has one column per vote category.

comparison = topic_frequencies.pivot_table(
    index=["topic_code", "topic"],
    columns="vote_category",
    values="percentage_of_votes",
    fill_value=0
)

# Ensure both categories are represented.

comparison = comparison.reindex(
    columns=vote_categories,
    fill_value=0
)

# Select the five topics with the highest average percentage
# across Digital and Non-Digital votes.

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
    "Comparison of Top Five Other Topics:\n"
    "Digital vs Non-Digital Votes",
    fontsize=14
)

ax.set_xlabel("Topic", fontsize=11)
ax.set_ylabel("Share of Votes (%)", fontsize=11)

ax.legend(title="Vote Category")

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

comparison_path = graphics_dir / "top_5_topics_digital_vs_non_digital.png"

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

print("\nDigital and non-digital topic analysis completed.")

print(f"Output directory: {output_dir}")

print("\nGenerated files:")
print("- topic_frequencies_by_vote_category.csv")
print("- graphics/top_5_topics_digital.png")
print("- graphics/top_5_topics_non-digital.png")
print("- graphics/top_5_topics_digital_vs_non_digital.png")
