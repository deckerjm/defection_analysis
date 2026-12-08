import sys
from pathlib import Path

# Add project root to Python search path
sys.path.insert(0, str(Path.cwd()))

import pandas as pd
from pathlib import Path

#-----------------------------
# SETTINGS
#-----------------------------

output_path = 'data/clean/all_votes_CLEANED.parquet'

# -----------------------------
# 1. Load all votes data
# -----------------------------

df = pd.read_parquet("data/raw/votes_all.parquet")

# Record original number of rows
original_rows = len(df)

# -----------------------------
# 2. Rename GUE/NGL to The Left
# -----------------------------

# Rename instances of 'GUE/NGL' to 'The Left' in the column 'member_group_short_label'
df['member_group_short_label'] = df['member_group_short_label'].replace('GUE/NGL', 'The Left')

# -----------------------------
# 3. Remove duplicate data entries
# -----------------------------

df = df.drop_duplicates()

# Calculate number of removed rows
cleaned_rows = len(df)
removed_rows = original_rows - cleaned_rows

# -----------------------------
# 3. Remove duplicate data entries
# -----------------------------

print("Data cleaning completed.")
print(f"Original number of rows: {original_rows:,}")
print(f"Cleaned number of rows: {cleaned_rows:,}")
print(f"Number of duplicate rows removed: {removed_rows:,}")
print(f"Percentage of rows removed: {removed_rows / original_rows * 100:.2f}%")
print(f"Cleaned dataset saved to: {output_path}")


# Save the updated dataset
df.to_parquet(output_path, index=False)

print("Renaming completed and dataset saved.")