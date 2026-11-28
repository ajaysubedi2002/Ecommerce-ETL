"""Optional local orchestration with Prefect (no cloud account needed).

    pip install -e ".[orchestration]"
    python flows/prefect_flow.py            # run once (Prefect starts a temporary local API)
    python flows/prefect_flow.py --serve    # run every day at 06:00 until stopped

The pipeline already audits itself (ops.pipeline_runs); Prefect adds scheduling,
automatic retries and a run history UI (`prefect server start` -> localhost:4200).
"""

from __future__ import annotations

import sys

from prefect import flow, get_run_logger, task

from ecommerce_pipeline.logging_setup import setup_logging
from ecommerce_pipeline.pipeline import run


@task(name="elt-run", retries=2, retry_delay_seconds=60)
def elt_run(source: str | None) -> None:
    setup_logging()
    if run(source, triggered_by="prefect") != 0:
        raise RuntimeError("pipeline run failed - see ops.pipeline_runs and logs/alerts.log")


@flow(name="ecommerce-elt", log_prints=True)
def ecommerce_elt(source: str | None = None) -> None:
    elt_run(source)
    get_run_logger().info("ELT finished; dashboard data refreshed")


if __name__ == "__main__":
    if "--serve" in sys.argv:
        ecommerce_elt.serve(name="daily-0600", cron="0 6 * * *")
    else:
        ecommerce_elt()
