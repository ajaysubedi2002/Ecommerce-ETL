-- Schemas and pipeline-owned tables. Idempotent: safe to run on every pipeline start.
-- mart.* and analytics.* tables are created by dbt.

CREATE SCHEMA IF NOT EXISTS raw;         -- bronze: source rows exactly as received (owner only)
CREATE SCHEMA IF NOT EXISTS staging;     -- silver: typed, de-duplicated, PII hashed
CREATE SCHEMA IF NOT EXISTS quarantine;  -- rows rejected by data-quality rules, with the reason
CREATE SCHEMA IF NOT EXISTS ops;         -- run audit + data-quality results
CREATE SCHEMA IF NOT EXISTS mart;        -- gold: star schema (dbt)
CREATE SCHEMA IF NOT EXISTS analytics;   -- KPI marts for dashboards (dbt)

-- ---------- raw ----------
CREATE TABLE IF NOT EXISTS raw.transactions (
    _row_num      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_no    text,
    stock_code    text,
    description   text,
    quantity      text,
    invoice_date  text,
    unit_price    text,
    customer_id   text,
    country       text,
    _source_file  text        NOT NULL,
    _run_id       bigint      NOT NULL,
    _loaded_at    timestamptz NOT NULL DEFAULT now()
);

-- ---------- staging ----------
CREATE TABLE IF NOT EXISTS staging.sales (
    line_key      char(32)      PRIMARY KEY,           -- md5 of the business columns
    invoice_no    text          NOT NULL,
    stock_code    text          NOT NULL,
    description   text          NOT NULL,
    quantity      integer       NOT NULL CHECK (quantity > 0),
    unit_price    numeric(12,3) NOT NULL CHECK (unit_price > 0),
    line_total    numeric(14,3) NOT NULL CHECK (line_total > 0),
    invoice_ts    timestamp     NOT NULL,
    customer_key  char(16)      NOT NULL,              -- salted SHA-256 of CustomerID
    country       text          NOT NULL,
    _run_id       bigint        NOT NULL,
    _loaded_at    timestamptz   NOT NULL DEFAULT now()
);

-- returns = cancelled invoices (InvoiceNo 'C…'); quantity/line_total stored as positive values
CREATE TABLE IF NOT EXISTS staging.returns (LIKE staging.sales INCLUDING ALL);

-- ---------- quarantine ----------
CREATE TABLE IF NOT EXISTS quarantine.rejected_rows (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        bigint      NOT NULL,
    source_file   text        NOT NULL,
    raw_row_num   bigint      NOT NULL,
    rule_name     text        NOT NULL,
    reason        text        NOT NULL,
    invoice_no    text,
    stock_code    text,
    description   text,
    quantity      text,
    invoice_date  text,
    unit_price    text,
    customer_key  text,                                 -- hashed, never the raw ID
    country       text,
    rejected_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_rejected_rows_rule ON quarantine.rejected_rows (rule_name);

-- ---------- ops ----------
CREATE TABLE IF NOT EXISTS ops.pipeline_runs (
    run_id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz,
    status         text        NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    source_file    text,
    triggered_by   text,
    rows_raw       bigint,
    rows_sales     bigint,
    rows_returns   bigint,
    rows_rejected  bigint,
    failed_step    text,
    error          text
);

CREATE TABLE IF NOT EXISTS ops.dq_results (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id      bigint      NOT NULL REFERENCES ops.pipeline_runs (run_id),
    step        text        NOT NULL,
    check_name  text        NOT NULL,
    status      text        NOT NULL CHECK (status IN ('pass', 'warn', 'fail')),
    observed    numeric,
    expected    numeric,
    details     text,
    checked_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_dq_results_run ON ops.dq_results (run_id);
