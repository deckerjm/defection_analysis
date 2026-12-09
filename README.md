# European Parliament Voting Defection Analysis

This repository contains Python and R workflows for analysing voting behaviour in the European Parliament (EP). It uses individual MEP roll-call records to measure defection from collective voting positions and to examine cohesion across European political groups, national delegations, national parties, policy topics and legislative periods.

The current analysis suite includes all-vote and digital-topic defection measures, country-by-political-group cohesion, legislative-term comparisons, topic-frequency comparisons, two Greens/EFA-focused analyses, and national-delegation contribution/influence models.

> **Data note:** Raw and cleaned datasets are local inputs and are not tracked in the source repository. Obtain or generate the required Parquet dataset before running downstream analyses. Generated tables and graphics are written under `output/`.

## Contents

- [Research design and measures](#research-design-and-measures)
- [Repository structure](#repository-structure)
- [Requirements](#requirements)
- [Getting started](#getting-started)
- [Pipeline runner](#pipeline-runner)
- [Analysis scripts](#analysis-scripts)
- [R influence models](#r-influence-models)
- [Outputs](#outputs)
- [Methodological decisions and limitations](#methodological-decisions-and-limitations)
- [Troubleshooting and reproducibility](#troubleshooting-and-reproducibility)

## Research design and measures

### Data source and unit of analysis

The principal source is the [HowTheyVote.eu API](https://howtheyvote.eu/), which provides EP vote metadata, individual MEP voting positions, and aggregated statistics by political group and country.

The API import workflow retrieves votes dated on or after 1 July 2019. The helper in `src/howtheyvote_api.py` paginates vote lists, spaces API requests, retries HTTP 429 rate-limit responses and retrieves detailed records for individual votes.

The core analytical unit is an **MEP–vote observation**: one MEP's recorded position on one parliamentary vote. Vote metadata and group/country aggregates are attached to each observation.

The main analyses treat `FOR`, `AGAINST` and `ABSTENTION` as substantive positions. `DID_NOT_VOTE` and other non-substantive positions are excluded from the main defection-rate denominators. Non-attached members (`NI`) are generally excluded from group-based analyses.

### Defection definition

Defection compares an MEP's substantive position with the unique modal position of a specified collective on the same vote:

```text
defected = 1  if the MEP's position differs from the collective's unique modal position
defected = 0  if the MEP's position matches the collective's unique modal position
```

Rates are calculated as classifiable defections divided by classifiable observations, multiplied by 100. If two or more positions tie for the highest count, the collective's majority is undefined. Those observations remain missing and are excluded from the relevant denominator; they are not treated as non-defections.

The repository uses several distinct reference groups:

- **European political group:** the modal position among the MEP's political-group colleagues.
- **Country / national delegation:** the modal position among MEPs from the same country.
- **National party:** the modal position among MEPs sharing the country and national-party label.
- **Country × political group:** the modal position among MEPs from the same national delegation *within the same European political group*.

These measures answer different questions and should not be described interchangeably.

### National delegation contribution and influence

The R workflow extends descriptive defection rates with delegation contribution, excess defections relative to the group rate, vote-adjusted expected defections, adjusted country associations with vote fixed effects, and leave-one-delegation-out majority sensitivity measures. The adjusted model uses a grouped-binomial logistic specification and clusters standard errors by vote. Country estimates are observational associations, not causal effects; leave-one-out changes are counterfactual sensitivity measures.

## Repository structure

The tracked source tree on the current default branch is:

```text
.
├── .gitignore
├── README.md
├── requirements.txt
├── run_pipeline.py
├── src/
│   ├── __init__.py
│   └── howtheyvote_api.py
├── data_import/
│   ├── MEP_defectionrates_apidata.py
│   ├── MEP_defectionrates_csvdata.py
│   └── cleaningcentraldatatset.py
├── analysis/
│   ├── all_defections.py
│   ├── combined_defections.py
│   ├── delegation_defections.py
│   ├── digital_defections.py
│   ├── legislativeperiods_defections.py
│   ├── vote_topics.py
│   ├── DIGITAL_vote_topics.py
│   ├── GREENS_decomposition.py
│   ├── GREENS_constantMEPS.py
│   ├── nation_delegation_influence.r
│   └── LEGISLATIVEPERIODS2024-2029_nation_delegation_influence.r
└── graphics/
    ├── MEP_defection_graphics.py
    ├── national_delegation_influence_graphics.py
    └── LEGISLATIVEPERIODS_national_delegation_influence_graphics.py
```

The `data/` and `output/` directories are runtime locations rather than tracked source directories. The API import and analysis scripts create some output folders, and the pipeline creates the known output folders before running the workflow.

## Requirements

### Python

Python 3.10 or later is recommended. Install the repository's declared dependencies from `requirements.txt`:

- pandas
- pyarrow
- requests
- matplotlib
- numpy

```bash
python -m venv .venv
source .venv/bin/activate       # macOS/Linux
# .venv\Scripts\Activate.ps1   # Windows PowerShell

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### R (optional)

The national-delegation influence scripts require R and the following packages:

```r
install.packages(c("arrow", "dplyr", "tidyr", "tibble", "fixest"))
```

The 2024–2029-specific R script also requires `lubridate`:

```r
install.packages("lubridate")
```

The R workflows are optional and are not run by the default Python pipeline.

## Getting started

Run commands from the repository root because the analysis scripts use project-relative input paths.

```bash
git clone https://github.com/deckerjm/defection_analysis.git
cd defection_analysis

mkdir -p data/raw data/clean output
```

The standard raw input is `data/raw/votes_all.parquet`. The cleaner produces `data/clean/all_votes_CLEANED.parquet`. Either retrieve the raw file using the API import stage or place a compatible Parquet export at the expected path.

## Pipeline runner

The pipeline runner coordinates the common workflow and keeps all subprocesses rooted at the repository directory.

```bash
python run_pipeline.py --help
```

### Standard run

```bash
python run_pipeline.py
```

The default run:

1. Reads the existing `data/raw/votes_all.parquet` input.
2. Runs `data_import/cleaningcentraldatatset.py` to create/update the cleaned Parquet dataset.
3. Runs `analysis/all_defections.py`.
4. Runs `analysis/digital_defections.py`.
5. Runs `analysis/delegation_defections.py`.
6. Runs `graphics/MEP_defection_graphics.py` using its checked-in `DIGITAL` dataset setting.

### Optional pipeline switches

| Command | Effect |
|---|---|
| `python run_pipeline.py --fetch` | Retrieve vote data from HowTheyVote.eu before cleaning. This makes API requests and replaces the raw Parquet file. |
| `python run_pipeline.py --skip-cleaning` | Reuse `data/clean/all_votes_CLEANED.parquet`; fails clearly if it does not exist. |
| `python run_pipeline.py --extended` | Also run digital/non-digital comparison, legislative-term comparison, both topic analyses and both Greens/EFA analyses. |
| `python run_pipeline.py --r-influence general` | Run the general R delegation-influence analysis and its graphics. |
| `python run_pipeline.py --r-influence 2024-2029` | Run the 2024–2029 R model and its graphics. |
| `python run_pipeline.py --r-influence both` | Run both R model workflows. |
| `python run_pipeline.py --skip-graphics` | Skip the MEP graphics stage (currently configured for digital-only output). |
| `python run_pipeline.py --skip-digital` | Skip the core digital-topic defection stage. |
| `python run_pipeline.py --skip-delegation` | Skip the country-by-political-group cohesion stage. |

Examples:

```bash
# Retrieve current API data, rebuild cleaned data and run the standard workflow
python run_pipeline.py --fetch

# Reuse the cleaned file and run the core analysis again
python run_pipeline.py --skip-cleaning

# Run every Python analysis, including extended comparisons
python run_pipeline.py --extended

# Run extended Python analyses and both R influence models
python run_pipeline.py --extended --r-influence both
```

The runner stops when a stage fails and returns the failing subprocess's exit status. It sets `MPLBACKEND=Agg` by default for non-interactive chart generation; an existing environment setting is preserved. Set `RSCRIPT` to the Rscript executable path if it is not available as `Rscript` on `PATH`.

## Analysis scripts

All Python analysis scripts below read `data/clean/all_votes_CLEANED.parquet` unless otherwise stated. They can also be run individually from the repository root after the cleaned input exists.

### Core defection analyses

| Script | Purpose | Output location |
|---|---|---|
| `analysis/all_defections.py` | Main all-vote comparison against political-group, country and national-party majorities. | `output/all_defections/` |
| `analysis/digital_defections.py` | Focused defection analysis for votes carrying HowTheyVote topic code `digital`. | `output/digital_defections/` |
| `analysis/delegation_defections.py` | Measures cohesion within each country × European political-group subgroup. | `output/delegation_defections/` |
| `graphics/MEP_defection_graphics.py` | Generates group/country MEP charts using its current settings (`analysis = `digital_defections``, `dataset = `DIGITAL``). | `output/digital_defections/graphics/` |

The graphics script is currently configured for digital-only results; change its `analysis` and `dataset` settings near the top of the file to plot another saved analysis. The API importer is `data_import/MEP_defectionrates_apidata.py`; its shared client is `src/howtheyvote_api.py`. The alternative `data_import/MEP_defectionrates_csvdata.py` is a legacy CSV-based workflow for individual `*_members.csv` files under `data/raw/individualvotes/`. The central cleaner is `data_import/cleaningcentraldatatset.py`.

### Digital and non-digital comparison

Run `analysis/combined_defections.py` to classify votes as `DIGITAL` or `NON-DIGITAL` based on topic metadata and compare the political-group, country and national-party measures across categories. It also produces monthly summaries, wide comparison tables and charts.

Output: `output/combined_defections/`, including its `graphics/` directory.

### Legislative-term comparisons

Run `analysis/legislativeperiods_defections.py` to compare the 2019–2024 and 2024–2029 terms, using vote timestamps. It exports overall, political-group, country and national-party comparisons, MEP-level rate distributions and charts.

The current term boundary in these scripts is 16 July 2024; the 2019–2024 observation window begins 2 July 2019.

Output: `output/legislativeperiods_defections/`.

### Topic-frequency analyses

Two scripts analyse the topic metadata attached to unique votes (rather than counting each MEP row as a separate vote):

- `analysis/vote_topics.py` counts topics by legislative term, exports `topic_frequencies_by_legislative_term.csv`, and plots the most frequent topics for each term.
- `analysis/DIGITAL_vote_topics.py` classifies each vote as digital or non-digital, excludes the `digital` topic itself from the topic co-occurrence table, exports `topic_frequencies_by_vote_category.csv`, and plots the top five associated topics for each category plus a cross-category comparison.

Outputs: `output/legislativeperiods_topics/` and `output/DGITAL_vote_topics/` respectively. The latter directory spelling follows the current script setting (`DGITAL`).

### Greens/EFA analyses

Two separate scripts address different research questions:

**Delegation decomposition — `analysis/GREENS_decomposition.py`**

Compares national-delegation defection rates against the European Greens/EFA group majority across 2019–2024 and 2024–2029. It estimates each delegation's change in percentage points and its additive contribution to the pooled overall rate change, alongside within-delegation cohesion comparisons and charts.

Output: `output/greens_delegation_decomposition/`, including a `graphics/` subdirectory.

**Common-MEP cohort — `analysis/GREENS_constantMEPS.py`**

Restricts the Greens/EFA analysis to MEPs observed as Greens/EFA in both terms and with valid substantive votes in each term. It compares each MEP's defection rate against the European group majority, and exports the cohort, term-level summaries, paired MEP changes, country/national-party comparisons and plots.

Output: `output/greens_constantMEPs/`.

The module docstrings for these newer scripts still contain legacy example filenames; use the tracked filenames shown in this README.

## R influence models

The general model is:

```bash
Rscript analysis/nation_delegation_influence.r
```

The term-specific model is:

```bash
Rscript analysis/LEGISLATIVEPERIODS2024-2029_nation_delegation_influence.r
```

Both read `data/clean/all_votes_CLEANED.parquet` and write delegation contribution, influence, adjusted-effect, ranking and diagnostic tables under their respective output directories:

- `output/national_delegation_influence/`
- `output/2024-2029_national_delegation_influence/`

The general model uses all available terms from the cleaned input. The term-specific model filters to observations from 16 July 2024 onward and requires the additional `lubridate` package.

The plotting scripts under `graphics/` generate figures from the corresponding R output tables. They accept `--input-dir` and `--output-dir` overrides; the pipeline supplies the matching directories explicitly.

Both R scripts accept optional positional arguments for input Parquet path, output directory and minimum support threshold. The default minimum support for country effects is 30 classifiable MEP votes within a political group.

## Outputs

Analysis output is grouped under `output/`. Depending on the workflow, generated files include:

- **Vote-level CSVs:** MEP-vote observations, positions, reference majorities and defection indicators.
- **Aggregate CSVs:** counts, denominators and rates by political group, country, national party, delegation, period or topic.
- **Model tables:** adjusted country associations, odds ratios, confidence intervals and diagnostics.
- **Graphics:** PNG charts for rate comparisons, distributions, topic frequencies and model estimates.

Inspect classifiable counts and denominators alongside percentages. Some analyses have different filters or reference-majority definitions by design, so similarly named rates are not necessarily directly comparable.

## Methodological decisions and limitations

1. **Reference group matters.** Defection relative to a European political group is not the same as defection relative to a country, national party or country × political-group subgroup.
2. **Abstention is substantive.** `ABSTENTION` is treated as a distinct voting position.
3. **Non-votes are excluded.** The main analytical denominators retain `FOR`, `AGAINST` and `ABSTENTION`.
4. **Ties are unclassifiable.** A tied/undefined reference majority is missing, not a non-defection.
5. **Denominators vary.** Participation, missing identifiers and tied majorities affect classifiable counts; compare denominators as well as percentages.
6. **Topic metadata is vote-level.** Topic-frequency scripts deduplicate by vote ID before counting topic incidence.
7. **Legislative-term boundaries are explicit.** Term-comparison scripts use the timestamp boundaries documented above; preserve these choices for replication.
8. **Greens/EFA analyses use different estimands.** The decomposition describes delegation contributions to pooled rate change; the common-MEP analysis fixes the cohort to members observed in both terms.
9. **The R models are observational.** Vote fixed effects do not make country associations causal, and leave-one-delegation-out results are sensitivity calculations.
10. **Source data can change.** Preserve the raw Parquet snapshot, extraction date, repository commit and package versions for reproducibility.

## Troubleshooting and reproducibility

- **Missing raw file:** run `python run_pipeline.py --fetch` or place the expected `data/raw/votes_all.parquet` file manually.
- **Missing cleaned file with `--skip-cleaning`:** run the pipeline without `--skip-cleaning` first.
- **Missing Parquet support:** install dependencies from `requirements.txt`, especially `pyarrow`.
- **API rate limiting:** the API helper spaces requests and retries HTTP 429 responses; retry after the configured wait if a network request ultimately fails.
- **Missing R packages:** install the packages listed above; the R scripts check dependencies before analysis.
- **Plot input not found:** run the upstream analysis first or pass the matching `--input-dir` and `--output-dir`.
- **Different denominators:** inspect classifiable and unclassifiable counts; tied majorities are excluded from each measure independently.

For reproducible analysis, record the HowTheyVote.eu extraction date, raw Parquet file checksum, repository commit, Python/R versions, package versions, term boundaries, topic filters, exclusion rules and model support thresholds. The pipeline runner automates common stages but leaves every analysis script runnable independently.

AI Disclaimer: AI was used to produce parts of this analysis. 
