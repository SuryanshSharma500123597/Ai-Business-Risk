"""The digital twin simulates months, so it refuses anything that is not consecutive months."""

from __future__ import annotations

import pytest

from backend.data_engine.contracts import CompanyDataset, Frequency, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.normalize.periods import to_frequency
from backend.simulation import scenarios as sc
from backend.simulation.assumptions import (
    InsufficientHistoryError,
    derive_assumptions,
    missing_twin_inputs,
)
from backend.simulation.stress import run_stress


def _company(**options: object) -> CompanyDataset:
    made = generate_company(SyntheticCompanyConfig(seed=1002, **options))
    return CompanyDataset.model_validate(made.model_dump(mode="json"))


def _refused(dataset: CompanyDataset, phrase: str) -> None:
    reason = missing_twin_inputs(dataset)
    assert reason is not None and phrase in reason
    with pytest.raises(InsufficientHistoryError, match=phrase):
        derive_assumptions(dataset)


def test_consecutive_months_are_accepted() -> None:
    dataset = _company(periods=24)
    assert missing_twin_inputs(dataset) is None
    assert derive_assumptions(dataset)


def test_twelve_or_more_quarters_are_not_read_as_months() -> None:
    long = _company(periods=36)
    quarters, _ = to_frequency(list(long.periods), "quarterly")
    assert len(quarters) == 12
    _refused(long.model_copy(update={"periods": quarters}), "needs monthly periods")


def test_twelve_or_more_years_are_not_read_as_months() -> None:
    long = _company(periods=36)
    years = [long.periods[-1].model_copy(update={"frequency": Frequency.ANNUAL})] * 12
    _refused(long.model_copy(update={"periods": years}), "needs monthly periods")


def test_a_gap_among_the_latest_months_is_refused() -> None:
    dataset = _company(periods=24)
    periods = list(dataset.periods)
    del periods[-4]
    _refused(dataset.model_copy(update={"periods": periods}), "consecutive months")


def test_a_gap_before_the_latest_year_is_accepted() -> None:
    dataset = _company(periods=24)
    periods = list(dataset.periods)
    del periods[2]
    assert missing_twin_inputs(dataset.model_copy(update={"periods": periods})) is None


def test_one_quarter_among_the_months_is_refused() -> None:
    dataset = _company(periods=24)
    periods = list(dataset.periods)
    periods[-3] = periods[-3].model_copy(update={"frequency": Frequency.QUARTERLY})
    _refused(dataset.model_copy(update={"periods": periods}), "monthly, quarterly")


def test_stress_testing_refuses_too() -> None:
    long = _company(periods=36)
    quarters, _ = to_frequency(list(long.periods), "quarterly")
    with pytest.raises(InsufficientHistoryError, match="needs monthly periods"):
        run_stress(long.model_copy(update={"periods": quarters}), sc.get_preset("recession"))
