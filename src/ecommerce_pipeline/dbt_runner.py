"""Run `dbt build` (models + tests) and turn run_results.json into DQ checks."""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path

from ecommerce_pipeline.audit import DQCheck
from ecommerce_pipeline.config import DBT_DIR, LOG_DIR

log = logging.getLogger(__name__)


def _dbt_executable() -> str:
    local = Path(sys.executable).parent / "dbt"
    if local.exists():
        return str(local)
    found = shutil.which("dbt")
    if not found:
        raise RuntimeError("dbt executable not found; install dbt-postgres")
    return found


def run_dbt(args: tuple[str, ...] = ("build",)) -> list[DQCheck]:
    cmd = [
        _dbt_executable(), "--no-use-colors", *args,
        "--project-dir", str(DBT_DIR),
        "--profiles-dir", str(DBT_DIR),
        "--log-path", str(LOG_DIR / "dbt"),
        "--target-path", str(DBT_DIR / "target"),
    ]
    log.info("dbt: %s", " ".join(args))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    for line in proc.stdout.splitlines():
        if any(k in line for k in (" FAIL ", " ERROR ", " WARN ", "Done. PASS=")):
            log.info("dbt | %s", re.sub(r"^\d\d:\d\d:\d\d\s+", "", line.strip()))

    results_file = DBT_DIR / "target" / "run_results.json"
    if not results_file.exists():
        tail = (proc.stdout + proc.stderr)[-1500:]
        return [DQCheck("dbt", "dbt build executed", "fail", details=tail)]

    results = json.loads(results_file.read_text())["results"]
    models = [r for r in results if r["unique_id"].startswith("model.")]
    tests = [r for r in results if r["unique_id"].startswith("test.")]
    models_ok = sum(r["status"] == "success" for r in models)
    tests_ok = sum(r["status"] == "pass" for r in tests)

    checks = [
        DQCheck("dbt", "dbt models built", "pass" if models_ok == len(models) and models else "fail",
                observed=models_ok, expected=len(models)),
        DQCheck("dbt", "dbt tests passed", "pass" if tests_ok == len(tests) else "fail",
                observed=tests_ok, expected=len(tests)),
    ]
    for r in results:
        if r["status"] in ("fail", "error", "warn"):
            name = r["unique_id"].split(".", 2)[-1]
            checks.append(DQCheck("dbt", f"dbt:{name}", "warn" if r["status"] == "warn" else "fail",
                                  observed=r.get("failures"), details=(r.get("message") or "")[:500]))
    if proc.returncode != 0 and not any(c.failed for c in checks):
        checks.append(DQCheck("dbt", "dbt exit code", "fail", observed=proc.returncode, expected=0,
                              details=(proc.stdout + proc.stderr)[-500:]))
    log.info("dbt: %d/%d models built, %d/%d tests passed", models_ok, len(models), tests_ok, len(tests))
    return checks
