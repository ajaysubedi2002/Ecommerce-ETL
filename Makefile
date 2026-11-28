.PHONY: help setup up down db etl etl-sample status dbt-docs dashboard test test-unit lint clean

PY      ?= .venv/bin/python
SAMPLE  := data/sample/online_retail_sample.csv
export PYTHONPATH := src:app

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-12s %s\n", $$1, $$2}'

setup:           ## create .venv and install dependencies (+ .env from template)
	python3 -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r requirements.txt -e .
	@test -f .env || (cp .env.example .env && echo "created .env - change the passwords")

up:              ## full stack in Docker: postgres -> pipeline (once) -> dashboard on :8501
	docker compose up --build -d
	@echo "dashboard: http://localhost:8501   logs: docker compose logs -f pipeline"

down:            ## stop containers (data volume kept)
	docker compose down

db:              ## start only PostgreSQL (for running the pipeline from .venv)
	docker compose up -d --wait postgres

etl:             ## run the pipeline on the full dataset (SOURCE_FILE)
	$(PY) -m ecommerce_pipeline run

etl-sample:      ## run the pipeline on the committed sample file
	$(PY) -m ecommerce_pipeline run --source $(SAMPLE)

status:          ## recent pipeline runs
	$(PY) -m ecommerce_pipeline status

dbt-docs:        ## generate + serve dbt docs / lineage graph on :8081
	cd dbt && ../.venv/bin/dbt docs generate --profiles-dir . && ../.venv/bin/dbt docs serve --profiles-dir . --port 8081

dashboard:       ## run the Streamlit dashboard locally on :8501
	$(PY) -m streamlit run app/streamlit_app.py

test:            ## unit + integration tests (integration needs `make db`)
	$(PY) -m pytest

test-unit:       ## unit tests only (no database)
	$(PY) -m pytest -m "not integration"

lint:            ## ruff
	$(PY) -m ruff check src app tests

clean:           ## remove caches and dbt artifacts
	rm -rf .pytest_cache .ruff_cache dbt/target dbt/logs logs
	find . -name __pycache__ -not -path './.venv/*' -exec rm -rf {} +
