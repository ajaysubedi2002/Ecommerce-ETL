"""Logging: console + logs/pipeline.log, and CRITICAL alerts also go to logs/alerts.log."""

from __future__ import annotations

import logging

from ecommerce_pipeline.config import LOG_DIR

_FMT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    if any(getattr(h, "_ecom", False) for h in root.handlers):
        return
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(_FMT)

    handlers: list[logging.Handler] = [
        logging.StreamHandler(),
        logging.FileHandler(LOG_DIR / "pipeline.log"),
    ]
    alerts = logging.FileHandler(LOG_DIR / "alerts.log")
    alerts.setLevel(logging.CRITICAL)
    handlers.append(alerts)

    for h in handlers:
        h.setFormatter(formatter)
        h._ecom = True  # type: ignore[attr-defined]
        root.addHandler(h)
    root.setLevel(level)
