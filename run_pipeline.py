#!/usr/bin/env python3
"""Run the repository's reproducible European Parliament defection workflow.

Run from the repository root:
    python run_pipeline.py

Options:
    --fetch                   Retrieve fresh vote data from HowTheyVote.eu.
    --skip-cleaning            Reuse data/clean/all_votes_CLEANED.parquet.
    --extended                 Run supplementary comparison, Greens/EFA and topic analyses.
    --r-influence {general,2024-2029,both}
                               Run the selected R delegation-influence model(s).
    --skip-graphics            Skip the configured digital-dataset MEP graphics.
    --skip-digital             Skip digital-only defection analysis.
    --skip-delegation          Skip country-by-group cohesion analysis.

The default run expects data/raw/votes_all.parquet, cleans it, runs the
all-vote, digital-topic and country-by-political-group analyses, and generates
the MEP charts using the graphics script's current DIGITAL dataset setting. The extended analyses and R models are
opt-in. Every subprocess runs with the repository root as its working directory.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
RAW_FILE = ROOT / "data" / "raw" / "votes_all.parquet"
CLEAN_FILE = ROOT / "data" / "clean" / "all_votes_CLEANED.parquet"

RUNTIME_DIRECTORIES = (
    "data/raw",
    "data/clean",
    "output/all_defections",
    "output/all_defections/graphics",
    "output/digital_defections",
    "output/DGITAL_vote_topics",
    "output/DGITAL_vote_topics/graphics",
    "output/combined_defections",
    "output/combined_defections/graphics",
    "output/delegation_defections",
    "output/legislativeperiods_defections",
    "output/legislativeperiods_defections/graphics",
    "output/legislativeperiods_topics",
    "output/legislativeperiods_topics/graphics",
    "output/greens_delegation_decomposition",
    "output/greens_delegation_decomposition/graphics",
    "output/greens_constantMEPs",
    "output/greens_constantMEPs/graphics",
    "output/national_delegation_influence",
    "output/national_delegation_influence/graphics",
    "output/2024-2029_national_delegation_influence",
    "output/2024-2029_national_delegation_influence/graphics",
)


def run_step(label: str, command: list[str]) -> None:
    """Run one command from the repository root and stop on failure."""
    print(f"\n{'=' * 78}\n{label}\n{'=' * 78}", flush=True)
    env = os.environ.copy()
    env.setdefault("MPLBACKEND", "Agg")
    subprocess.run(command, cwd=ROOT, env=env, check=True)


def ensure_runtime_directories() -> None:
    """Create expected local data and generated-output directories."""
    for relative in RUNTIME_DIRECTORIES:
        (ROOT / relative).mkdir(parents=True, exist_ok=True)


def run_python_script(relative_path: str, label: str) -> None:
    """Run a tracked Python script, failing clearly if it is missing."""
    script = ROOT / relative_path
    if not script.is_file():
        raise FileNotFoundError(f"Required script not found: {script}")
    run_step(label, [sys.executable, str(script)])


def run_r_workflow(term_specific: bool) -> None:
    """Run one R model and its matching graphics script."""
    if term_specific:
        analysis_script = "analysis/LEGISLATIVEPERIODS2024-2029_nation_delegation_influence.r"
        input_dir = ROOT / "output" / "2024-2029_national_delegation_influence"
        plot_script = "graphics/LEGISLATIVEPERIODS_national_delegation_influence_graphics.py"
        label = "2024–2029 national-delegation influence model"
    else:
        analysis_script = "analysis/nation_delegation_influence.r"
        input_dir = ROOT / "output" / "national_delegation_influence"
        plot_script = "graphics/national_delegation_influence_graphics.py"
        label = "National-delegation influence model"

    rscript = os.environ.get("RSCRIPT", "Rscript")
    run_step(label, [rscript, analysis_script])
    run_step(
        f"{label}: generate charts",
        [
            sys.executable,
            str(ROOT / plot_script),
            "--input-dir",
            str(input_dir),
            "--output-dir",
            str(input_dir / "graphics"),
        ],
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the European Parliament defection-analysis workflow."
    )
    parser.add_argument(
        "--fetch",
        action="store_true",
        help=(
            "Retrieve votes from HowTheyVote.eu before analysis. This makes "
            "API requests and replaces data/raw/votes_all.parquet."
        ),
    )
    parser.add_argument(
        "--skip-cleaning",
        action="store_true",
        help="Reuse the cleaned Parquet file instead of rebuilding it from raw data.",
    )
    parser.add_argument(
        "--extended",
        action="store_true",
        help=(
            "Also run digital/non-digital, legislative-term, topic-frequency, "
            "Greens/EFA decomposition and common-MEP analyses."
        ),
    )
    parser.add_argument(
        "--r-influence",
        choices=("none", "general", "2024-2029", "both"),
        default="none",
        help="Optionally run the R national-delegation influence model(s).",
    )
    parser.add_argument(
        "--skip-graphics",
        action="store_true",
        help="Skip the standard MEP defection graphics step.",
    )
    parser.add_argument(
        "--skip-digital",
        action="store_true",
        help="Skip the core digital-topic defection analysis.",
    )
    parser.add_argument(
        "--skip-delegation",
        action="store_true",
        help="Skip country-by-political-group delegation cohesion analysis.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    ensure_runtime_directories()

    if args.fetch:
        run_python_script(
            "data_import/MEP_defectionrates_apidata.py",
            "Retrieve roll-call data from HowTheyVote.eu",
        )

    if args.skip_cleaning:
        if not CLEAN_FILE.is_file():
            raise FileNotFoundError(
                f"Cleaned input not found: {CLEAN_FILE}. "
                "Run without --skip-cleaning first."
            )
        print(f"\nReusing cleaned dataset: {CLEAN_FILE}")
    else:
        if not RAW_FILE.is_file():
            raise FileNotFoundError(
                f"Raw input not found: {RAW_FILE}. "
                "Run with --fetch to retrieve it, or place the expected "
                "Parquet file at that location."
            )
        run_python_script(
            "data_import/cleaningcentraldatatset.py",
            "Clean and standardise the raw vote dataset",
        )

    if not CLEAN_FILE.is_file():
        raise FileNotFoundError(
            f"Cleaning did not produce the expected file: {CLEAN_FILE}"
        )

    run_python_script(
        "analysis/all_defections.py",
        "Calculate all-vote political-group, country and national-party defection measures",
    )

    if not args.skip_digital:
        run_python_script(
            "analysis/digital_defections.py",
            "Calculate defection rates for digital-topic votes",
        )

    if not args.skip_delegation:
        run_python_script(
            "analysis/delegation_defections.py",
            "Calculate country-by-political-group delegation cohesion",
        )

    if not args.skip_graphics:
        run_python_script(
            "graphics/MEP_defection_graphics.py",
            "Generate MEP defection charts for the configured DIGITAL dataset",
        )

    if args.extended:
        extended_steps = (
            (
                "analysis/combined_defections.py",
                "Compare digital and non-digital defection rates",
            ),
            (
                "analysis/legislativeperiods_defections.py",
                "Compare defection across legislative periods",
            ),
            (
                "analysis/vote_topics.py",
                "Compare topic frequencies across legislative periods",
            ),
            (
                "analysis/DIGITAL_vote_topics.py",
                "Compare topics associated with digital and non-digital votes",
            ),
            (
                "analysis/GREENS_decomposition.py",
                "Decompose Greens/EFA changes by national delegation",
            ),
            (
                "analysis/GREENS_constantMEPS.py",
                "Compare Greens/EFA defection among MEPs present in both terms",
            ),
        )
        for script, label in extended_steps:
            run_python_script(script, label)

    if args.r_influence in ("general", "both"):
        run_r_workflow(term_specific=False)
    if args.r_influence in ("2024-2029", "both"):
        run_r_workflow(term_specific=True)

    print("\nPipeline completed successfully.")
    print(f"Cleaned dataset: {CLEAN_FILE}")
    print(f"Analysis outputs: {ROOT / 'output'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        print(
            f"\nPipeline stopped: command exited with status {exc.returncode}.",
            file=sys.stderr,
        )
        raise SystemExit(exc.returncode)
    except (FileNotFoundError, RuntimeError) as exc:
        print(f"\nPipeline stopped: {exc}", file=sys.stderr)
        raise SystemExit(1)
