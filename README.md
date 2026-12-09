# European Parliament Voting Defection Analysis

This repository contains Python and R workflows for analysing voting behaviour in the European Parliament (EP). It uses individual MEP roll-call records to measure defection from collective voting positions and to examine how voting cohesion varies across European political groups, national delegations, national parties, policy topics and legislative periods.

The project also includes a more detailed analysis of the contribution and potential influence of national delegations within European political groups.

> **Data note:** The scripts expect local input and output directories under `data/` and `output/`. These datasets are not part of the tracked source-code structure. You must obtain or generate the input data locally before running downstream analyses.

## Contents

- [Research design and measures](#research-design-and-measures)
- [Repository structure](#repository-structure)
- [Requirements](#requirements)
- [Getting started](#getting-started)
- [Main workflow](#main-workflow)
- [Additional analyses](#additional-analyses)
- [Outputs](#outputs)
- [Methodological decisions and limitations](#methodological-decisions-and-limitations)
- [Troubleshooting](#troubleshooting)

## Research design and measures

### Data source and unit of analysis

The primary source is the [HowTheyVote.eu API](https://howtheyvote.eu/), which provides EP vote metadata, individual MEP voting positions, and aggregated voting statistics by political group and country.

The main API import script retrieves votes dated on or after **1 July 2019**. The API helper handles pagination, spaces requests to respect rate limits, retries rate-limited requests, and retrieves the detail record for each vote.

The core analytical unit is an **MEP–vote observation**: one MEP's recorded position on one parliamentary vote. The combined dataset attaches vote metadata and the relevant political-group and country voting counts to each individual record.

The substantive voting positions used in the principal analyses are:

- `FOR`
- `AGAINST`
- `ABSTENTION`

`DID_NOT_VOTE` and other non-substantive positions are not included in the principal defection-rate denominators.

### What counts as a defection?

Defection is measured by comparing an MEP's position with the modal (most frequently recorded) position of a specified collective on the same vote. The repository calculates this against several reference groups:

1. **European political group:** the prevailing position among the MEP's EP political-group colleagues.
2. **National delegation:** the prevailing position among MEPs from the same country.
3. **National party:** the prevailing position among MEPs belonging to the same national party in the EP.

For a classifiable MEP–vote observation, the defection indicator is:

```
defected = 1  if the MEP's position differs from the collective's modal position
defected = 0  if the MEP's position matches the collective's modal position
```

A defection rate is the number of defections divided by the number of classifiable observations, multiplied by 100. Rates are calculated at individual and aggregate levels, depending on the analysis.

**Ties are not resolved arbitrarily.** If two or more positions share the highest count within the relevant reference group, that group's modal position is undefined for that vote. The corresponding defection observation is set to missing and excluded from that measure's denominator.

The main analysis excludes non-attached MEPs (`NI`) from the political-group-based comparisons. Specific scripts may apply additional filters; see the relevant script notes below.

### National delegation contribution and influence

The national-delegation influence workflow adds measures beyond a simple defection rate:

- **Delegation contribution:** the share of all classifiable defections within a European political group attributable to a particular national delegation.
- **Excess defections:** the difference between a delegation's observed defections and the number expected at the political group's overall defection rate.
- **Vote-adjusted excess defections:** expected defections are calculated using the political group's defection rate on the same vote, helping account for differences in the voting contexts in which delegations participate.
- **Adjusted country association:** a grouped-binomial logistic model estimates country differences in defection while including vote fixed effects. Standard errors are clustered by vote. Countries need at least 30 classifiable MEP votes within a political group to enter the adjusted model.
- **Leave-one-delegation-out majority influence:** for each group–vote, the group's majority is recalculated after removing one national delegation. The analysis records whether the majority changes or becomes undefined.

The regression estimates are associations relative to a reference country, not causal effects. Leave-one-delegation-out results are counterfactual sensitivity measures, not proof that a delegation caused a voting outcome.

## Repository structure

```
.
├── analysis/
│   ├── all_defections.py
│   ├── combined_defections.py
│   ├── delegation_defections.py
│   ├── digital_defections.py
│   ├── legislativeperiods_defections.py
│   ├── GREENS_decomposition.py
│   ├── nation_delegation_influence.r
│   └── LEGISLATIVEPERIODS2024-2029_nation_delegation_influence.r
├── data_import/
│   ├── MEP_defectionrates_apidata.py
│   ├── MEP_defectionrates_csvdata.py
│   └── cleaningcentraldatatset.py
├── graphics/
│   ├── MEP_defection_graphics.py
│   ├── national_delegation_influence_graphics.py
│   └── LEGISLATIVEPERIODS_national_delegation_influence_graphics.py
├── src/
│   └── howtheyvote_api.py
├── requirements.txt\n├── run_pipeline.py\n└── README.md
```

The `data/` and `output/` directories are used by the scripts but are not shown in the tracked source tree. The scripts create some output directories automatically; the raw-data directory and its input files must be available locally.

## Requirements

### Python

Use Python 3.10 or later if possible. The scripts use:

- `pandas`
- `requests`
- `pyarrow` (Parquet read/write support)
- `matplotlib`
- `numpy` (used by some plotting/analysis scripts)

Install the commonly required packages in a virtual environment:

```bash
python -m venv .venv
source .venv/bin/activate       # macOS/Linux
# .venv\Scripts\activate      # Windows PowerShell

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The tracked `requirements.txt` lists the Python dependencies used by the repository. Install them with `python -m pip install -r requirements.txt`.

### R

The national-delegation modelling scripts require R and the following packages:

```r
install.packages(c("arrow", "dplyr", "tidyr", "tibble", "fixest"))
```

The 2024–2029-specific R script also imports `lubridate`:

```r
install.packages("lubridate")
```

## Getting started

Clone the repository and run commands from the repository root. The scripts use relative paths such as `data/raw/votes_all.parquet` and `data/clean/all_votes_CLEANED.parquet`, so running them from another working directory may cause file-not-found errors.

```bash
git clone https://github.com/deckerjm/defection_analysis.git
cd defection_analysis
```

Create the local data directories:

```bash
mkdir -p data/raw data/clean output
```

On Windows, create the same directories using File Explorer or PowerShell.

## Main workflow

The recommended end-to-end workflow is:

```text
HowTheyVote.eu API
       |
       v
data_import/MEP_defectionrates_apidata.py
       |
       v
data/raw/votes_all.parquet
       |
       v
data_import/cleaningcentraldatatset.py
       |
       v
data/clean/all_votes_CLEANED.parquet
       |
       +-----------------------------+
       |              |              |
       v              v              v
all_defections.py  digital_       delegation_
                   defections.py  defections.py
       |              |              |
       v              v              v
all-vote rates    digital-only     country × group
                  rates            cohesion
       |
       +--> combined_defections.py (digital vs non-digital)
       +--> legislativeperiods_defections.py
       +--> nation_delegation_influence.r
                  |
                  v
          delegation tables/estimates
                  |
                  v
          graphics/national_delegation_influence_graphics.py
```

### 1. Retrieve vote data from the API

From the repository root:

```bash
python data_import/MEP_defectionrates_apidata.py
```

This calls `src/howtheyvote_api.py`, retrieves votes dated on or after 1 July 2019, expands each vote into individual MEP records, and attaches vote metadata plus political-group and country aggregates.

**Output:**

- `data/raw/votes_all.parquet`

The API helper paginates through the vote list and applies request spacing and retry handling for HTTP 429 rate limits. A complete extraction can take some time because individual vote details are requested separately.

### 2. Clean the consolidated dataset

```bash
python data_import/cleaningcentraldatatset.py
```

This reads the raw Parquet file, standardises the political-group label `GUE/NGL` to `The Left`, removes exact duplicate rows, reports the number of rows removed, and saves the cleaned dataset.

**Input:** `data/raw/votes_all.parquet`

**Output:** `data/clean/all_votes_CLEANED.parquet`

Run this step again whenever the raw dataset is refreshed.

### 3. Run the main multi-level defection analysis

```bash
python analysis/all_defections.py
```

This is the principal all-votes descriptive analysis. It:

- retains the substantive voting positions;
- excludes non-attached members (`NI`);
- identifies the majority position within the European political group and national delegation;
- calculates the national-party majority from MEP votes grouped by vote, country, national-party label and position;
- marks ties or undefined majorities as missing;
- calculates individual MEP and aggregate defection rates at the relevant levels.

**Input:** `data/clean/all_votes_CLEANED.parquet`

**Outputs** are written under `output/all_defections/`, including the vote-level file and summary CSVs for political groups, countries and national parties.

Generate the associated standard charts with:

```bash
python graphics/MEP_defection_graphics.py
```

This graphics script reads the `ALL` outputs from `output/all_defections/` and writes charts under `output/all_defections/graphics/`. It produces group and country defection-rate bar charts and boxplots of individual MEP defection rates.

### 4. Run country-by-political-group delegation comparisons

```bash
python analysis/delegation_defections.py
```

This calculates defection within each **country × European political-group** subgroup. For each vote, it derives the subgroup's own majority position and compares each member's vote with that position. Tied or undefined subgroup majorities are excluded from the rate denominator.

**Input:** `data/clean/all_votes_CLEANED.parquet`

**Output directory:** `output/delegation_defections/`

This is a distinct measure from defection against the whole European political group's majority. It asks how cohesive MEPs are within their national delegation *inside* a particular European political group.

## Additional analyses

These scripts are optional extensions to the standard pipeline. They all use the cleaned Parquet dataset unless stated otherwise.

### Digital-policy analysis

`analysis/digital_defections.py` is run automatically by `python run_pipeline.py`. To rerun the digital-only analysis independently after the cleaned dataset is available, use:

```bash
python analysis/digital_defections.py
```

It filters the vote records using the HowTheyVote topic code `digital`, then calculates defection against the political-group, country and national-party reference positions. Its outputs are saved separately under `output/digital_defections/`, at the same output-directory level as `output/all_defections/`.

For a direct comparison of digital and non-digital votes, run:

```bash
python analysis/combined_defections.py
```

This script classifies votes into `DIGITAL` and `NON-DIGITAL` using topic metadata, calculates the three defection measures for each category, compares the rates in percentage points, and produces monthly comparisons.

**Outputs:** `output/digital_defections/` for the focused digital analysis and `output/combined_defections/` for the digital-versus-non-digital comparison. The combined script also writes its charts to the corresponding `graphics/` subdirectory.

### Legislative-period comparisons

```bash
python analysis/legislativeperiods_defections.py
```

This classifies observations into the 2019–2024 and 2024–2029 parliamentary terms using vote timestamps, then compares defection patterns across terms.

**Output directory:** `output/legislativeperiods_defections/` (including a `graphics/` subdirectory).

### Greens/EFA delegation decomposition

```bash
python analysis/GREENS_decomposition.py
```

This focuses on Greens/EFA and decomposes the change in its defection rate across the 2019–2024 and 2024–2029 terms by national delegation.

**Output directory:** `output/greens_delegation_decomposition/`

The script's module docstring currently contains an older example command and filename; use the actual tracked filename shown above.

### National delegation contribution and influence (R)

For the general analysis:

```bash
Rscript analysis/nation_delegation_influence.r
```

For the 2024–2029-specific analysis:

```bash
Rscript analysis/LEGISLATIVEPERIODS2024-2029_nation_delegation_influence.r
```

Both scripts read `data/clean/all_votes_CLEANED.parquet` and write six CSV outputs: vote-level analysis, delegation contribution, delegation majority influence, adjusted effects, rankings and diagnostics.

The general script writes to `output/national_delegation_influence/`. The 2024–2029-specific script writes to `output/2024-2029_national_delegation_influence/` and filters observations to the current legislative term beginning 16 July 2024.

Both scripts accept optional positional arguments:

```bash
Rscript analysis/nation_delegation_influence.r INPUT.parquet OUTPUT_DIR MINIMUM_SUPPORT
```

The default minimum support for the adjusted country model is 30 classifiable MEP votes per country within a political group.

### Plot the national-delegation influence results

The plotting scripts consume the six CSV files produced by the corresponding R analysis. For the 2024–2029 workflow:

```bash
python graphics/LEGISLATIVEPERIODS_national_delegation_influence_graphics.py
```

The script defaults to reading from `output/2024-2029_national_delegation_influence/` and writing charts to its `graphics/` subdirectory. It also supports custom input and output directories through `--input-dir` and `--output-dir` arguments.

For the general workflow, use:

```bash
python graphics/national_delegation_influence_graphics.py
```

Check the script's configured default input directory before running it: the current plotting script defaults to the 2024–2029 output directory. You can override this with `--input-dir` and `--output-dir`.

## Outputs

Generated files are saved under `output/`, grouped by analysis. Common output types include:

- **Vote-level CSVs:** individual MEP-vote observations with collective positions and defection indicators.
- **Summary CSVs:** defection counts, denominators and rates by political group, country, national party or delegation.
- **Model outputs:** adjusted country coefficients, odds ratios, confidence intervals and p-values.
- **Diagnostics:** row counts and information about classifiable versus unclassifiable observations.
- **Graphics:** PNG charts for comparisons, distributions, rankings and model estimates.

The output directories are generated by individual scripts and may differ slightly between analysis variants. Treat the CSV files as the machine-readable analysis outputs and the PNGs as presentation outputs.

## Methodological decisions and limitations

1. **Defection is relative to a specified collective.** A vote can count as a defection relative to the European political group but not relative to the MEP's national delegation or national party. Always identify the reference group when reporting a rate.
2. **Abstention is a substantive position.** It is treated as a distinct position, not as a non-vote.
3. **Non-voting is excluded from the main denominators.** The principal analyses retain `FOR`, `AGAINST` and `ABSTENTION` only.
4. **Tied majorities are unclassifiable.** They are recorded as missing rather than assigned to an arbitrary position.
5. **Rates depend on the available and classifiable votes.** Differences in participation, group size, missing data and tie frequency can affect denominators and comparisons. Inspect the counts and diagnostics alongside percentages.
6. **National delegation measures are not interchangeable.** A delegation's share of all group defections, its excess defection rate and its effect on the group's majority answer different questions.
7. **The models are observational.** Vote fixed effects account for common differences across votes, but the estimated country associations should not be interpreted as causal effects.
8. **Data and classifications can change.** API records, political-group labels, national-party labels and topic metadata may be revised. Record the extraction date and preserve the input snapshot when reproducing an analysis.

## Troubleshooting

- **Missing input file:** run the API import and cleaning steps first, and make sure commands are run from the repository root.
- **Missing Parquet engine:** install `pyarrow` in the active Python environment.
- **API rate limiting:** the API helper waits and retries on HTTP 429 responses. If a run stops, retry after a pause.
- **Missing R packages:** install the packages listed in the R requirements section.
- **Different denominators between measures:** this is expected when a reference group has tied/undefined majorities or missing identifiers. Compare classifiable counts, not just percentages.
- **Plot script cannot find CSVs:** run its upstream analysis first and check that the plotting script's configured input directory matches the output directory used by the analysis.

## Reproducibility

For reproducible work, keep a record of:

- the date on which the HowTheyVote.eu data were retrieved;
- the exact raw Parquet file used;
- the commit or version of this repository;
- the Python and R versions and package versions;
- any changes to topic filters, legislative-period boundaries, minimum-support thresholds or exclusion rules.

The pipeline runner automates the standard Python workflow and can optionally invoke the extended analyses and R models. It does not replace the individual scripts: each stage can still be run separately when you need to inspect, rerun or customise a particular analysis. Retain the generated data and outputs needed for your project.
