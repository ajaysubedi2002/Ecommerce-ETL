# E-commerce Analytics Pipeline

A local, production-style **ELT pipeline** for 541,909 e-commerce transactions:
**Python + SQL + PostgreSQL + dbt**. It runs data-quality gates, quarantines bad
rows with a reason, hashes PII, keeps an audit trail for every run and serves a
**Streamlit dashboard**. Everything runs on a laptop with Docker; no cloud services are needed.

![Architecture](docs/architecture.png)

## What it does

| Stage | What happens | Where |
|---|---|---|
| **1. Extract** | Bulk `COPY` of the CSV into `raw.transactions`, all columns as text, plus lineage (`_source_file`, `_run_id`) | `extract.py` |
| **2. Validate** | 9 row-level rules; failing rows go to `quarantine.rejected_rows` with the rule and the reason. Pandera contracts check the clean output. Customer IDs are salted SHA-256 hashed | `validate.py` |
| **Gate** | The run stops **before loading** if rows are unaccounted for, the reject ratio is above the threshold, or a contract fails | `pipeline.py` |
| **3. Load** | One transaction: `INSERT … ON CONFLICT` upsert, then deletion of lines no longer in the source. Reruns are idempotent | `load.py` |
| **4. dbt build** | Star schema (`mart`) and KPI marts (`analytics`): 13 models, 49 tests | `dbt/` |
| **5. Reconcile** | 10 checks prove revenue and row counts match source → staging → mart → marts | `reconcile.py` |
| **Audit** | Every run goes to `ops.pipeline_runs` and every check to `ops.dq_results`. Failures are logged as CRITICAL to `logs/alerts.log` | `audit.py` |

### Data model

```
raw.transactions ─► staging.sales / staging.returns ─► mart (star schema)                ─► analytics (KPI marts)
        │                                               fact_sales, fact_returns              kpi_summary, monthly_revenue,
        └─► quarantine.rejected_rows                    dim_customer, dim_product,            country_revenue, product_performance,
                                                        dim_date, dim_country                 rfm_segments(+summary), cohort_retention
ops.pipeline_runs · ops.dq_results   (run audit + data-quality history)
```

### Data-quality rules

| Rule | Rows on full data | Why |
|---|---:|---|
| `missing_customer_id` | 135,080 | A sale can't be attributed without a customer |
| `duplicate_row` | 5,220 | Exact duplicate lines in the source |
| `non_product_stock_code` | 1,920 | Postage, fees and manual adjustments (`POST`, `M`, `BANK CHARGES`…) |
| `non_positive_price` | 33 | Zero or negative price |
| `invalid_invoice_no`, `invalid_quantity`, `invalid_invoice_date`, `missing_country`, `quantity_sign_mismatch` | 0 | Guard rails for future files |

Cancelled invoices (`C…`) aren't thrown away. They become `fact_returns`, which gives a 5.4% return rate.

### Security
- Credentials live only in `.env` (git-ignored); `.env.example` is the template.
- The dashboard and BI tools use a **read-only `analyst` role**. It can read `mart`, `analytics`, `ops` and `quarantine`, and gets *permission denied* on `raw` and `staging`.
- Customer IDs are **salted SHA-256 hashes** from staging onwards, including in quarantine.

## Dashboard

Streamlit, 4 pages, reading as the read-only analyst role:

| Overview | Customers |
|---|---|
| ![Overview](docs/images/dashboard-overview.png) | ![Customers](docs/images/dashboard-customers.png) |
| **Products & Returns** | **Pipeline & Data Quality** |
| ![Products](docs/images/dashboard-products.png) | ![Data quality](docs/images/dashboard-data-quality.png) |

- **Overview:** net revenue, orders, customers, AOV and return rate with period-over-period deltas; monthly trend; top countries and products; weekday × hour heatmap; new vs returning customers. Filters for date range and market (UK, international or custom).
- **Customers:** RFM segments (Champions bring in 65.8% of revenue) and a monthly cohort retention heatmap.
- **Products & Returns:** product table with search, return-rate trend, most-returned products.
- **Pipeline & Data Quality:** latest run status, every check, quarantined rows by rule, run history.

The original Power BI report is kept in `dashboard/`. Point it at the `analytics.*` tables using the analyst login.

## Quick start

**Requirements:** Docker Desktop. The full dataset is the [UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail) file saved as CSV at `data/raw/online_retail.csv`. A 10,066-row sample is committed in `data/sample/`.

```bash
cp .env.example .env        # then change the passwords and the PII salt
docker compose up --build   # postgres -> pipeline (runs once) -> dashboard
open http://localhost:8501
```

Without the full file, set `SOURCE_FILE=data/sample/online_retail_sample.csv` in `.env`.

### Local development (Python 3.12)

```bash
make setup        # .venv + dependencies + .env
make db           # PostgreSQL 17 in Docker on DB_PORT (default 5433)
make etl          # full run (~20 s for 541,909 rows)
make dashboard    # http://localhost:8501
make test         # 25 tests: unit + integration (separate _test database)
make status       # last runs from ops.pipeline_runs
make dbt-docs     # dbt lineage graph on :8081
```

```text
$ make etl
extract:  541,909 rows from online_retail.csv -> raw.transactions
validate: 541,909 raw -> 391,150 sales, 8,506 returns, 142,253 rejected (26.3%)
load:     staging.sales 391,150 rows | staging.returns 8,506 rows | quarantine 142,253 rows
dbt:      13/13 models built, 49/49 tests passed
reconcile: 10/10 checks passed
run 4 SUCCESS in 18.9s
```

**Optional scheduling:** `pip install -e ".[orchestration]"`, then `python flows/prefect_flow.py --serve` runs the pipeline daily at 06:00 with retries using a local Prefect server.

## Results (full dataset, Dec 2010 – Dec 2011)

| Metric | Value |
|---|---:|
| Gross revenue | £8.74M |
| Returns | £471.8K (5.4%) |
| Net revenue | £8.27M |
| Orders / customers / products | 18,402 / 4,334 / 3,659 |
| Average order value | **£474.80** |
| Repeat-purchase rate | 65.3% |

### Fixes compared with v1
- **AOV was wrong.** v1 divided revenue by line items (£22.45). It now uses distinct invoices (£474.80), and a dbt test guards it.
- **Products were silently dropped.** v1 kept only numeric stock codes, losing 874 products (`85123A` …) worth about £744K.
- **Cleaning was manual.** It ran in a notebook, so results couldn't be reproduced. It is now a tested pipeline step.
- **Order times were lost** (truncated to dates). Timestamps are now kept, which enables the weekday × hour analysis.
- **Loads were slow and could be left partial.** Row-by-row inserts with per-batch commits are replaced by `COPY` plus one transaction (~20 s total).
- **The ETL container restarted in a loop.** It is now a one-off job, and the dashboard starts only after it succeeds.
- **Passwords were committed** and the database used `trust` auth. Both are gone.

## Project structure

```
├── src/ecommerce_pipeline/   # extract, validate, load, dbt_runner, reconcile, audit, pipeline, cli
├── sql/001_schemas.sql       # raw / staging / quarantine / ops schemas
├── dbt/                      # models/mart, models/analytics, tests, macros
├── app/                      # Streamlit dashboard (views/, ui/)
├── tests/                    # pytest: unit + integration
├── flows/prefect_flow.py     # optional local scheduling
├── data/sample/              # committed 10K-row sample (full file stays local)
├── docs/                     # architecture diagram, screenshots
├── dashboard/                # Power BI report (v1)
├── docker-compose.yml · Dockerfile · Makefile · .env.example
└── .github/workflows/ci.yml  # ruff + pytest + pipeline run against Postgres 17
```

## Tech stack
Python 3.12 · pandas · Pandera · psycopg 3 · PostgreSQL 17 · dbt-postgres · Streamlit · Plotly · pytest · ruff · Docker Compose · GitHub Actions
