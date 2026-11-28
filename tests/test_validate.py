"""Unit tests: data-quality rules, PII hashing, sales/returns split and Pandera contracts."""

import pandas as pd
import pytest

from ecommerce_pipeline.validate import (
    RULES,
    SALES_CONTRACT,
    _run_contract,
    hash_customer_ids,
    validate,
)

SALT = "test-salt"
COLS = ["_row_num", "invoice_no", "stock_code", "description", "quantity",
        "invoice_date", "unit_price", "customer_id", "country"]


def frame(*rows):
    return pd.DataFrame([(i + 1, *r) for i, r in enumerate(rows)], columns=COLS)


GOOD_SALE = ("536365", "85123A", "WHITE HANGING HEART T-LIGHT HOLDER", "6", "12/1/2010 8:26", "2.55",
             "17850", "United Kingdom")
GOOD_RETURN = ("C536379", "22556", "PLASTERS IN TIN", "-12", "12/1/2010 9:41", "1.65", "14527",
               "United Kingdom")


def test_clean_rows_split_into_sales_and_returns():
    r = validate(frame(GOOD_SALE, GOOD_RETURN), SALT)
    assert len(r.sales) == 1 and len(r.returns) == 1 and r.rejected.empty
    assert r.passed
    ret = r.returns.iloc[0]
    assert ret.quantity == 12 and ret.line_total == pytest.approx(19.8)  # stored as positive
    assert r.sales.iloc[0].line_total == pytest.approx(15.3)


def test_alphanumeric_stock_codes_are_kept():
    # the old notebook dropped every non-numeric code (e.g. 85123A) - a £896K bug
    r = validate(frame(GOOD_SALE), SALT)
    assert r.sales.iloc[0].stock_code == "85123A"


@pytest.mark.parametrize(
    ("override", "expected_rule"),
    [
        ({6: ""}, "missing_customer_id"),
        ({0: "A563185"}, "invalid_invoice_no"),
        ({1: "POST"}, "non_product_stock_code"),
        ({1: "BANK CHARGES"}, "non_product_stock_code"),
        ({3: "0"}, "invalid_quantity"),
        ({3: "1.5"}, "invalid_quantity"),
        ({4: "2010-12-01"}, "invalid_invoice_date"),
        ({5: "0"}, "non_positive_price"),
        ({7: ""}, "missing_country"),
        ({3: "-6"}, "quantity_sign_mismatch"),
    ],
)
def test_each_rule_quarantines_with_reason(override, expected_rule):
    row = list(GOOD_SALE)
    for idx, value in override.items():
        row[idx] = value
    r = validate(frame(tuple(row)), SALT)
    assert r.sales.empty
    assert r.rejected.iloc[0].rule_name == expected_rule
    assert r.rejected.iloc[0].reason  # every reject carries a human-readable reason


def test_exact_duplicates_keep_first_only():
    r = validate(frame(GOOD_SALE, GOOD_SALE, GOOD_SALE), SALT)
    assert len(r.sales) == 1
    assert (r.rejected.rule_name == "duplicate_row").sum() == 2


def test_completeness_every_row_is_accounted_for():
    rows = [GOOD_SALE, GOOD_RETURN, GOOD_SALE, (*GOOD_SALE[:6], "", GOOD_SALE[7])]
    r = validate(frame(*rows), SALT)
    assert len(r.sales) + len(r.returns) + len(r.rejected) == len(rows)
    check = next(c for c in r.checks if c.name.startswith("completeness"))
    assert check.status == "pass"


def test_reject_ratio_gate_fails_the_run():
    bad = (*GOOD_SALE[:6], "", GOOD_SALE[7])  # missing customer id
    r = validate(frame(GOOD_SALE, bad, bad), SALT, max_reject_ratio=0.5)
    assert not r.passed
    assert any(c.name == "reject_ratio within threshold" and c.failed for c in r.checks)


def test_customer_ids_are_hashed_deterministically_and_salted():
    ids = pd.Series(["17850", "17850", "12345"])
    h1 = hash_customer_ids(ids, "salt-a")
    assert h1[0] == h1[1] != h1[2]
    assert h1.str.fullmatch(r"[0-9a-f]{16}").all()
    assert "17850" not in "".join(h1)
    assert hash_customer_ids(ids, "salt-b")[0] != h1[0]  # different salt -> different key


def test_no_raw_customer_id_leaves_validation():
    r = validate(frame(GOOD_SALE, (*GOOD_SALE[:6], "", GOOD_SALE[7])), SALT)
    assert "customer_id" not in r.sales.columns
    assert "17850" not in r.sales.to_csv() + r.rejected.to_csv()


def test_sales_contract_catches_bad_frames():
    r = validate(frame(GOOD_SALE), SALT)
    broken = r.sales.copy()
    broken.loc[0, "line_total"] = 999.0  # violates line_total = quantity * unit_price
    check = _run_contract(SALES_CONTRACT, broken)
    assert check.failed and "line_total_equals_quantity_x_price" in check.details


def test_file_without_cancellations_still_validates():
    r = validate(frame(GOOD_SALE), SALT)  # regression: empty returns frame used to crash
    assert r.returns.empty and r.passed


def test_rules_have_unique_names():
    names = [r.name for r in RULES]
    assert len(names) == len(set(names))
