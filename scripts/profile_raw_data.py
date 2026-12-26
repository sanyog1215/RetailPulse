"""CLI entrypoint to run RetailPulse Phase 1A schema-agnostic CSV profiling."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from retailpulse.config import DATA_RAW_DIR, DOCS_DIR, REPORTS_DIR
from retailpulse.profiling import DEFAULT_CHUNKSIZE, profile_directory


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(
        description="Recursively inspect CSV files in data/raw/ and generate Phase 1A profiling reports."
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DATA_RAW_DIR,
        help="Directory containing input CSV files (default: data/raw).",
    )
    parser.add_argument(
        "--reports-dir",
        type=Path,
        default=REPORTS_DIR,
        help="Directory for CSV and markdown profiling reports (default: reports).",
    )
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=DOCS_DIR,
        help="Directory for generated data dictionary (default: docs).",
    )
    parser.add_argument(
        "--chunksize",
        type=int,
        default=DEFAULT_CHUNKSIZE,
        help=f"Number of rows per read_csv chunk (default: {DEFAULT_CHUNKSIZE}).",
    )
    args = parser.parse_args()

    result = profile_directory(
        raw_dir=args.raw_dir,
        reports_dir=args.reports_dir,
        docs_dir=args.docs_dir,
        chunksize=args.chunksize,
    )
    print(f"Profiled {len(result.datasets)} CSV file(s) from {result.source_dir}:")
    print(f"  - {result.inventory_csv_path}")
    print(f"  - {result.column_profile_csv_path}")
    print(f"  - {result.relationship_candidates_csv_path}")
    print(f"  - {result.quality_report_path}")
    print(f"  - {result.data_dictionary_path}")


if __name__ == "__main__":
    main()
