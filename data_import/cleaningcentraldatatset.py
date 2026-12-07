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

# -----------------------------
# 2. Rename GUE/NGL to The Left
# -----------------------------

# Rename instances of 'GUE/NGL' to 'The Left' in the column 'member_group_short_label'
df['member_group_short_label'] = df['member_group_short_label'].replace('GUE/NGL', 'The Left')

# Save the updated dataset
df.to_parquet(output_path, index=False)

print("Renaming completed and dataset saved.")