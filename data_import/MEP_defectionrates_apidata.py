########
# use API data from howtheyvote.eu to analyze MEP defection rates. 
########

import sys
from pathlib import Path

# Add project root to Python search path
sys.path.insert(0, str(Path.cwd()))

import pandas as pd
from pathlib import Path
import src.howtheyvote_api as htv


# -----------------------------
# Load all votes data
# -----------------------------

df = htv.get_votes_for_list(
    #date = None  # Filter votes by date and return only votes that were cast on the given date.

    date_gte ="2019-07-01" # Filter votes by date and return only votes that were cast on or after the given date

    #date_lte = None # Filter votes by date and return only votes that were cast on or before the given date

    #facets =  # Return facet options for the given fields. Can be set multiple times (Allowed values are geo_areas, responsible_committees, topics, month)
)

df.to_parquet("data/raw/votes_all.parquet", index=False)
