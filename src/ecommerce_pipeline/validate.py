"""VALIDATE & CLEAN: row-level data-quality rules, PII hashing and Pandera contracts.

Each raw row is checked against RULES in order; the first rule a row fails is
recorded and the row goes to quarantine (nothing is silently dropped).
Passing rows are typed and split into sales and returns (cancelled invoices).
Both outputs must then satisfy a Pandera contract; a contract failure, a
completeness gap or too many rejects fails the whole run before anything
is loaded.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, field

import pandas as pd
import pandera.pandas as pa
from pandera.errors import SchemaErrors

from ecommerce_pipeline.audit import DQCheck

log = logging.getLogger(__name__)

DATE_FORMAT = "%m/%d/%Y %H:%M"
INVOICE_RE = r"C?\d{6}"                # 536365 = sale, C536379 = cancellation
PRODUCT_CODE_RE = r"\d{5}[A-Z]{0,2}"   # 85123A; POST/DOT/M/BANK CHARGES are not products
CUSTOMER_ID_RE = r"\d+"
DEDUPE_COLUMNS = ["invoice_no", "stock_code_n", "description", "qty", "price", "invoice_date",
                  "customer_id_n", "country"]


@dataclass(frozen=True)
class Rule:
    name: str
    reason: str
    fails: Callable[[pd.DataFrame], pd.Series]


RULES: list[Rule] = [
    Rule("missing_customer_id", "CustomerID is missing or not numeric, so the line cannot be attributed",
         lambda d: ~d["customer_id_n"].str.fullmatch(CUSTOMER_ID_RE)),
    Rule("invalid_invoice_no", "InvoiceNo must be 6 digits, optionally prefixed with C (cancellation)",
         lambda d: ~d["invoice_no"].str.fullmatch(INVOICE_RE)),
    Rule("non_product_stock_code", "StockCode is postage, a fee or a manual adjustment, not a product",
         lambda d: ~d["stock_code_n"].str.fullmatch(PRODUCT_CODE_RE)),
    Rule("invalid_quantity", "Quantity is missing, zero or not a whole number",
         lambda d: d["qty"].isna() | d["qty"].eq(0) | (d["qty"] % 1 != 0)),
    Rule("invalid_invoice_date", f"InvoiceDate does not match {DATE_FORMAT}",
         lambda d: d["ts"].isna()),
    Rule("non_positive_price", "UnitPrice is missing, zero or negative",
         lambda d: ~(d["price"] > 0)),
    Rule("missing_country", "Country is blank",
         lambda d: d["country"].eq("")),
    Rule("quantity_sign_mismatch", "Quantity sign must match invoice type (sale > 0, cancellation < 0)",
         lambda d: (d["is_cancel"] & (d["qty"] > 0)) | (~d["is_cancel"] & (d["qty"] < 0))),
    Rule("duplicate_row", "Exact duplicate of an earlier line in the same file",
         lambda d: d.duplicated(subset=DEDUPE_COLUMNS, keep="first")),
]

CLEAN_COLUMNS = ["line_key", "invoice_no", "stock_code", "description", "quantity", "unit_price",
                 "line_total", "invoice_ts", "customer_key", "country"]


def _contract(invoice_pattern: str, name: str) -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {
            "line_key": pa.Column(str, pa.Check.str_matches(r"^[0-9a-f]{32}$"), unique=True),
            "invoice_no": pa.Column(str, pa.Check.str_matches(invoice_pattern)),
            "stock_code": pa.Column(str, pa.Check.str_matches(rf"^{PRODUCT_CODE_RE}$")),
            "description": pa.Column(str, pa.Check.str_length(min_value=1)),
            "quantity": pa.Column("int64", pa.Check.gt(0)),
            "unit_price": pa.Column(float, pa.Check.gt(0)),
            "line_total": pa.Column(float, pa.Check.gt(0)),
            "invoice_ts": pa.Column(pa.DateTime),
            "customer_key": pa.Column(str, pa.Check.str_matches(r"^[0-9a-f]{16}$")),
            "country": pa.Column(str, pa.Check.str_length(min_value=1)),
        },
        checks=[
            pa.Check(lambda df: (df["quantity"] * df["unit_price"] - df["line_total"]).abs() < 0.001,
                     name="line_total_equals_quantity_x_price"),
        ],
        strict=True,
        ordered=True,
        name=name,
    )


SALES_CONTRACT = _contract(r"^\d{6}$", "sales_contract")
RETURNS_CONTRACT = _contract(r"^C\d{6}$", "returns_contract")


# ---------------------------------------------------------------- helpers
def hash_customer_ids(ids: pd.Series, salt: str) -> pd.Series:
    """Salted SHA-256, truncated to 16 hex chars. Deterministic for joins, not reversible."""
    cache = {v: hashlib.sha256(f"{salt}:{v}".encode()).hexdigest()[:16] for v in ids.dropna().unique() if v}
    return ids.map(cache)


def _line_keys(d: pd.DataFrame) -> pd.Series:
    if d.empty:  # e.g. a file with no cancellations: agg(axis=1) would return a DataFrame
        return pd.Series([], index=d.index, dtype="str")
    parts = d[DEDUPE_COLUMNS].astype(str).agg("|".join, axis=1)
    return parts.map(lambda s: hashlib.md5(s.encode()).hexdigest())


def prepare(raw: pd.DataFrame) -> pd.DataFrame:
    """Normalise text and derive typed helper columns without changing raw values."""
    d = raw.copy()
    for c in ("invoice_no", "stock_code", "description", "quantity", "invoice_date",
              "unit_price", "customer_id", "country"):
        d[c] = d[c].fillna("").astype(str).str.strip()
    d["invoice_no"] = d["invoice_no"].str.upper()
    d["stock_code_n"] = d["stock_code"].str.upper()
    d["customer_id_n"] = d["customer_id"].str.replace(r"\.0$", "", regex=True)
    d["qty"] = pd.to_numeric(d["quantity"], errors="coerce")
    d["price"] = pd.to_numeric(d["unit_price"], errors="coerce")
    d["ts"] = pd.to_datetime(d["invoice_date"], format=DATE_FORMAT, errors="coerce")
    d["is_cancel"] = d["invoice_no"].str.startswith("C")
    return d


def apply_rules(d: pd.DataFrame) -> tuple[pd.Series, dict[str, int]]:
    """Return the first failed rule per row (NaN = passed) and the count per rule."""
    failed = pd.Series(pd.NA, index=d.index, dtype="object")
    counts: dict[str, int] = {}
    for rule in RULES:
        hit = rule.fails(d).fillna(True).astype(bool) & failed.isna()
        failed[hit] = rule.name
        counts[rule.name] = int(hit.sum())
    return failed, counts


def to_clean(d: pd.DataFrame, salt: str) -> pd.DataFrame:
    out = pd.DataFrame(
        {
            "line_key": _line_keys(d),
            "invoice_no": d["invoice_no"],
            "stock_code": d["stock_code_n"],
            "description": d["description"].replace("", "NO DESCRIPTION"),
            "quantity": d["qty"].abs().astype("int64"),
            "unit_price": d["price"].round(3).astype(float),
            "line_total": 0.0,
            "invoice_ts": d["ts"],
            "customer_key": hash_customer_ids(d["customer_id_n"], salt),
            "country": d["country"],
        }
    )
    out["line_total"] = (out["quantity"] * out["unit_price"]).round(3)
    return out[CLEAN_COLUMNS].reset_index(drop=True)


# ---------------------------------------------------------------- main entry
@dataclass
class ValidationResult:
    rows_raw: int
    sales: pd.DataFrame
    returns: pd.DataFrame
    rejected: pd.DataFrame
    rule_counts: dict[str, int]
    checks: list[DQCheck] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not any(c.failed for c in self.checks)


def _run_contract(schema: pa.DataFrameSchema, df: pd.DataFrame) -> DQCheck:
    try:
        schema.validate(df, lazy=True)
        return DQCheck("validate", f"contract:{schema.name}", "pass", observed=len(df))
    except SchemaErrors as exc:
        cases = exc.failure_cases
        summary = "; ".join(
            f"{r.column}:{r.check}" for r in cases[["column", "check"]].drop_duplicates().head(5).itertuples()
        )
        return DQCheck("validate", f"contract:{schema.name}", "fail", observed=len(cases), expected=0,
                       details=summary)


def validate(raw: pd.DataFrame, salt: str, max_reject_ratio: float = 0.4) -> ValidationResult:
    d = prepare(raw)
    failed_rule, counts = apply_rules(d)
    ok = failed_rule.isna()

    good = d[ok]
    sales = to_clean(good[~good["is_cancel"]], salt)
    returns = to_clean(good[good["is_cancel"]], salt)

    bad = d[~ok]
    reasons = {r.name: r.reason for r in RULES}
    rejected = pd.DataFrame(
        {
            "raw_row_num": bad["_row_num"].astype("int64"),
            "rule_name": failed_rule[~ok].astype(str),
            "reason": failed_rule[~ok].map(reasons),
            "invoice_no": bad["invoice_no"],
            "stock_code": bad["stock_code"],
            "description": bad["description"],
            "quantity": bad["quantity"],
            "invoice_date": bad["invoice_date"],
            "unit_price": bad["unit_price"],
            "customer_key": hash_customer_ids(bad["customer_id_n"], salt),
            "country": bad["country"],
        }
    ).reset_index(drop=True)

    n = len(raw)
    accounted = len(sales) + len(returns) + len(rejected)
    ratio = len(rejected) / n if n else 0.0
    checks = [
        DQCheck("validate", f"rule:{name}", "pass" if cnt == 0 else "warn", observed=cnt,
                details=reasons[name])
        for name, cnt in counts.items()
    ]
    checks += [
        DQCheck("validate", "completeness: raw = sales + returns + rejected",
                "pass" if accounted == n else "fail", observed=accounted, expected=n),
        DQCheck("validate", "reject_ratio within threshold",
                "pass" if ratio <= max_reject_ratio else "fail", observed=round(ratio, 4),
                expected=max_reject_ratio),
        DQCheck("validate", "source not empty", "pass" if n > 0 else "fail", observed=n),
        _run_contract(SALES_CONTRACT, sales),
        _run_contract(RETURNS_CONTRACT, returns),
    ]
    log.info(
        "validate: %s raw -> %s sales, %s returns, %s rejected (%.1f%%)",
        f"{n:,}", f"{len(sales):,}", f"{len(returns):,}", f"{len(rejected):,}", ratio * 100,
    )
    return ValidationResult(n, sales, returns, rejected, counts, checks)
