"""Command line interface.

    python -m ecommerce_pipeline init                 # create schemas, tables, analyst role
    python -m ecommerce_pipeline run                  # full ELT run on SOURCE_FILE
    python -m ecommerce_pipeline run --source data/sample/online_retail_sample.csv
    python -m ecommerce_pipeline status               # last runs
"""

from __future__ import annotations

import argparse
import sys

from ecommerce_pipeline import db
from ecommerce_pipeline.config import get_settings
from ecommerce_pipeline.logging_setup import setup_logging
from ecommerce_pipeline.pipeline import run, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ecommerce_pipeline", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="create schemas, tables and the analyst role")
    p_run = sub.add_parser("run", help="run the full pipeline")
    p_run.add_argument("--source", help="CSV to load (default: SOURCE_FILE from .env)")
    p_run.add_argument("--skip-dbt", action="store_true", help="stop after loading staging")
    p_run.add_argument("--triggered-by", default="cli")
    p_status = sub.add_parser("status", help="show recent runs")
    p_status.add_argument("-n", type=int, default=5)
    args = parser.parse_args(argv)

    setup_logging()
    if args.command == "init":
        s = get_settings()
        with db.connect(s, autocommit=True) as conn:
            db.init_database(conn, s)
        return 0
    if args.command == "run":
        return run(args.source, skip_dbt=args.skip_dbt, triggered_by=args.triggered_by)
    status(args.n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
