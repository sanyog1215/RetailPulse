"""CLI entrypoint to execute RetailPulse Phase 2 PostgreSQL ETL pipeline."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from retailpulse.config import DATA_RAW_DIR, REPORTS_DIR, SQL_DIR
from retailpulse.etl import DEFAULT_ETL_CHUNKSIZE, run_phase2_etl


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(
        description="Execute RetailPulse Phase 2 raw ingestion, core 3NF SQL transformation, and validation."
    )
    parser.add_argument("--raw-dir", type=Path, default=DATA_RAW_DIR)
    parser.add_argument("--sql-dir", type=Path, default=SQL_DIR)
    parser.add_argument("--reports-dir", type=Path, default=REPORTS_DIR)
    parser.add_argument("--chunksize", type=int, default=DEFAULT_ETL_CHUNKSIZE)
    args = parser.parse_args()

    result = run_phase2_etl(
        raw_dir=args.raw_dir,
        sql_dir=args.sql_dir,
        reports_dir=args.reports_dir,
        chunksize=args.chunksize,
    )
    print(f"Phase 2 ETL complete (core_status={result.core_status}). Report: {result.report_path}")


if __name__ == "__main__":
    main()
