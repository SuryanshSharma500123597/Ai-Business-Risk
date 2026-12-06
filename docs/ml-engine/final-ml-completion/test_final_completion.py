"""Checks of the final audit helpers, inference behaviour and the future test.

    .venv/Scripts/python.exe -m pytest <this folder> --no-cov

Not part of the application test suite. Skips what is not on this machine.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import audit as A  # noqa: E402
import evaluate_future as E  # noqa: E402
from app_model import RAW_COLUMNS, compute  # noqa: E402
from inputs import per_usd, to_usd, trailing_year  # noqa: E402

from backend.data_engine.contracts import PeriodFinancials  # noqa: E402
from backend.data_engine.normalize.periods import to_frequency  # noqa: E402

MODELS = A.R.MODELS
fitted = pytest.mark.skipif(
    not (MODELS / "CatBoost.joblib").exists(), reason="models not on this machine")


def statement(**values: object) -> pd.DataFrame:
    row: dict[str, object] = {c: np.nan for c in RAW_COLUMNS}
    row["sector"] = None
    return pd.DataFrame([row | values])


def months(n: int, first: str = "2024-01", **columns: object) -> pd.DataFrame:
    ends = pd.period_range(first, periods=n, freq="M").to_timestamp(how="end").normalize()
    base = {"period_end": ends, "revenue": 10.0, "interest_expense": 1.0, "ocf": 2.0,
            "capex": 1.0, "total_assets": np.arange(n) + 100.0, "cash": 5.0}
    return pd.DataFrame(base | columns)


def test_currency_uses_the_statement_month_and_never_a_fallback() -> None:
    assert per_usd("USD", date(2020, 6, 30)) == 1.0
    assert per_usd("INR", date(2020, 3, 31)) != per_usd("INR", date(2024, 3, 31))
    amount = to_usd(1_000_000.0, "INR", date(2020, 3, 31))
    assert amount * per_usd("INR", date(2020, 3, 31)) == pytest.approx(1_000_000.0)
    assert 0.5 < per_usd("EUR", date(2015, 12, 31)) < 1.5
    for currency, day in (("INR", date(2008, 12, 31)), ("EUR", date(2027, 1, 31))):
        with pytest.raises(ValueError):
            per_usd(currency, day)
    with pytest.raises(ValueError):
        per_usd("GBP", date(2020, 1, 31))


def test_restating_amounts_changes_only_the_size_feature() -> None:
    x = statement(total_assets=100.0, current_assets=40.0, current_liabilities=20.0, cash=5.0,
                  equity=30.0, revenue=80.0, ocf=-4.0, capex=2.0, prev_total_assets=90.0,
                  prev_revenue=70.0, prev_equity=35.0, prev_cash=8.0, prev_ocf=1.0)
    y = A.restate(x, np.array([83.0]), full=False)
    a, b = compute(x), compute(y)
    pd.testing.assert_frame_equal(a.drop(columns="size_log_assets"),
                                  b.drop(columns="size_log_assets"))
    assert b.size_log_assets[0] - a.size_log_assets[0] == pytest.approx(np.log(83.0))


def test_removal_blanks_only_the_named_fields() -> None:
    x = statement(ocf=1.0, prev_ocf=2.0, cash=3.0, prev_cash=4.0)
    y = A.remove(x, ("ocf",), full=False)
    assert np.isnan(y.ocf[0]) and np.isnan(y.prev_ocf[0]) and y.cash[0] == 3.0
    assert x.ocf[0] == 1.0  # the original is untouched
    z = A.remove(x, ("previous_year",), full=False)
    assert np.isnan(z.prev_cash[0]) and z.cash[0] == 3.0


def test_twelve_months_become_one_year() -> None:
    out = trailing_year(months(15), date(2025, 12, 31))
    assert out is not None
    assert out["revenue"] == 120.0 and out["total_assets"] == 114.0
    assert out["period_end"] == date(2025, 3, 31)


def test_months_after_the_prediction_date_are_never_read() -> None:
    table = months(24, revenue=np.arange(24.0))
    out = trailing_year(table, date(2024, 12, 31))
    assert out is not None and out["revenue"] == sum(range(12))


def test_short_gapped_or_partial_histories_are_not_filled() -> None:
    assert trailing_year(months(11), date(2030, 1, 1)) is None
    assert trailing_year(months(13).drop(index=6), date(2030, 1, 1)) is None
    partial = months(12)
    partial.loc[3, "ocf"] = np.nan
    out = trailing_year(partial, date(2030, 1, 1))
    assert out is not None and out["ocf"] is None and out["revenue"] == 120.0


def test_calendar_year_matches_the_application_aggregation() -> None:
    table = months(12)
    periods = [
        PeriodFinancials(
            period_start=end.replace(day=1).date(), period_end=end.date(), frequency="monthly",
            source="manual", revenue=10.0, ocf=2.0, capex=1.0, interest_expense=1.0,
            total_assets=float(assets), cash=5.0)
        for end, assets in zip(table.period_end, table.total_assets, strict=True)]
    annual, _ = to_frequency(periods, "annual")
    mine = trailing_year(table, date(2024, 12, 31))
    assert mine is not None
    for field in ("revenue", "ocf", "capex", "interest_expense", "total_assets", "cash"):
        assert getattr(annual[0], field) == mine[field]


def test_outcome_matching_rules() -> None:
    rows = pd.DataFrame({"cik": [1, 2, 3, 4, 5],
                         "filing_date": pd.to_datetime(["2025-05-01"] * 5)})
    claims = pd.DataFrame({
        "cik": [1, 2, 3, 4, 5],
        "petition_date": pd.to_datetime(["2026-05-01", "2026-05-02", "2025-04-01",
                                         "2025-08-01", None]),
        "claim_class": ["accepted", "accepted", "accepted", "unknown", "none_found"]})
    assert list(E.match_outcomes(rows, claims)) == [
        "positive", "negative", "excluded_post_petition", "excluded_unknown_window", "negative"]


@pytest.mark.skipif(date.today() >= E.NOT_BEFORE, reason="the test date has arrived")
def test_future_outcomes_cannot_be_scored_early() -> None:
    with pytest.raises(SystemExit, match="not mature"):
        E.main(["evaluate", "anything.csv"])


@fitted
@pytest.mark.skipif(not (HERE / "preregistration.json").exists(), reason="not registered")
def test_reserved_cohort_is_complete_and_reproducible() -> None:
    result = E.verify()
    assert result["predictions_complete_and_reproduced"] is True
    assert result["outcome_columns_present"] is False
    assert result["reports"] == 3317


@fitted
def test_saved_models_accept_blank_inputs_and_report_coverage() -> None:
    import joblib

    nothing = statement(total_assets=1_000_000.0)
    for name in A.APP_MODELS:
        out = joblib.load(MODELS / f"{name}.joblib").predict(nothing)
        assert 0.0 <= out.probability[0] <= 1.0
        # there is no minimum-input guard in the model: any integration must add one
        assert out.feature_coverage[0] < 0.2


@fitted
def test_saved_model_rejects_a_missing_column() -> None:
    import joblib

    model = joblib.load(MODELS / "CatBoost.joblib")
    with pytest.raises(ValueError, match="missing input columns"):
        model.predict(statement(total_assets=1.0).drop(columns="ocf"))


def test_the_application_does_not_import_any_supervised_research_model() -> None:
    root = HERE.parents[2]
    needles = ("distress_model", "app_model", "distress_features", "final-v1",
               "application-compatible-v1", "currency-size-v1")
    for folder in ("backend", "scripts", "frontend/src"):
        for path in (root / folder).rglob("*"):
            if path.suffix in (".py", ".ts", ".tsx") and "__pycache__" not in path.parts:
                text = path.read_text(encoding="utf-8", errors="ignore")
                assert not any(n in text for n in needles), path
