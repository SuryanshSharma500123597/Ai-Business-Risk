"""Stage 3 M4: the evaluation script follows the frozen protocol.

Series generated here use seeds from 30001, outside the protocol's 20001-20090.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from backend.agents.nodes import orchestration
from backend.data_engine.contracts import (
    AnomalyType,
    CompanyDataset,
    HealthStatus,
    Sector,
    SyntheticCompanyConfig,
)
from backend.data_engine.ingest.synthetic import generate_company
from backend.ml_engine.evaluate import _pr_auc
from backend.tests.agents.test_ml_anomaly_node import _state
from scripts import evaluate_anomaly_methods as m4

TEST_SEED = 30001


def test_the_plan_matches_the_protocol() -> None:
    plan = m4.company_plan()
    assert [c.seed for c in plan] == list(range(20001, 20091))
    assert (plan[0].sector, plan[0].health) == (Sector.MANUFACTURING, HealthStatus.HEALTHY)
    assert (plan[10].sector, plan[10].health) == (Sector.MANUFACTURING, HealthStatus.STABLE)
    assert (plan[30].sector, plan[89].health) == (Sector.RETAIL, HealthStatus.STRESSED)
    assert len(plan) * len(m4.SCENARIOS) == 630
    assert m4.LENGTHS == (36, 24)
    assert (m4.start_month(20001, 36), m4.start_month(20001, 24)) == (
        13 + 20001 % 18,
        13 + 20001 % 7,
    )
    assert {n: s and s[1] for n, s in m4.SCENARIOS.items()} == {
        "clean": None,
        "margin_mild": 0.2,
        "margin_strong": 0.5,
        "receivable_mild": 0.4,
        "receivable_strong": 0.8,
        "cost_mild": 0.2,
        "cost_strong": 0.5,
    }
    injection = m4.injection_for("cost_strong", 20001, 36)
    assert injection is not None
    assert (injection.type, injection.duration_months) == (AnomalyType.COST_EXPLOSION, 3)
    assert m4.injection_for("clean", 20001, 36) is None


def test_the_fingerprinted_files_are_the_protocols_five_and_two_more() -> None:
    assert set(m4.HASHED_FILES) == {
        "backend/ml_engine/baseline.py",
        "backend/ml_engine/models.py",
        "backend/ml_engine/features.py",
        "backend/data_engine/ingest/synthetic.py",
        "scripts/evaluate_anomaly_methods.py",
        "backend/ml_engine/evaluate.py",
        "backend/agents/nodes/orchestration.py",
    }
    assert all((m4.ROOT / name).is_file() for name in m4.HASHED_FILES)


def test_the_fingerprint_is_the_frozen_one() -> None:
    assert m4.lf_sha256(m4.PROTOCOL) == m4.PROTOCOL_SHA256


@pytest.mark.parametrize("scenario", [n for n in m4.SCENARIOS if n != "clean"])
@pytest.mark.parametrize("length", m4.LENGTHS)
def test_injected_months_only_differ_from_the_clean_series(scenario: str, length: int) -> None:
    company = m4.Company(TEST_SEED, Sector.RETAIL, HealthStatus.STRESSED)
    clean = m4.series_periods(company, "clean", length)
    hurt = m4.series_periods(company, scenario, length)
    first = m4.start_month(TEST_SEED, length) - 1
    differing = [i for i, (a, b) in enumerate(zip(clean, hurt, strict=True)) if a != b]
    assert differing == list(range(first, first + 3))


def test_eligible_periods_start_at_month_nine_and_need_a_complete_row() -> None:
    frame = pd.DataFrame({"a": [1.0] * 12, "b": [1.0] * 12})
    frame.loc[[3, 10], "b"] = None
    assert m4.eligible_positions(frame) == [8, 9, 11]


def test_isolation_forest_flags_what_the_application_flags() -> None:
    company = generate_company(SyntheticCompanyConfig(seed=TEST_SEED, periods=36))
    output = m4.run_methods(list(company.periods), None)
    dataset = CompanyDataset.model_validate(company.model_dump(mode="json"))
    findings = orchestration.make_ml_anomaly_node()(_state(dataset))["ml"]
    ends = [str(p.period_end) for p in company.periods]
    in_app = {ends.index(a.period) for a in findings.anomalies}
    flagged = {i for i, f in output.flags["isolation_forest"].items() if f}
    assert flagged == in_app & set(output.eligible)
    assert set(output.flags["rule"]) == set(output.flags["isolation_forest"])


def _output(flags: list[int], scores: dict[int, float]) -> m4.SeriesOutput:
    eligible = list(range(8, 20))
    return m4.SeriesOutput(
        eligible=eligible,
        labels=[12 <= i < 15 for i in range(20)],
        flags={"rule": {i: i in flags for i in eligible}},
        scores={"rule": {i: scores.get(i, 0.0) for i in eligible}},
        removed=0,
        removed_labelled=0,
    )


def test_measures_match_a_hand_calculation() -> None:
    injection = m4.injection_for("margin_mild", 0, 36)
    assert injection is not None and injection.start_month == 13  # positions 12, 13, 14
    got = m4.measure(_output([9, 13, 14, 16], {13: 3.0, 9: 2.0, 14: 1.0}), "rule", injection)
    assert got["precision"] == pytest.approx(2 / 4)
    assert got["recall"] == pytest.approx(2 / 3)
    assert got["f1"] == pytest.approx(4 / 7)
    assert got["fpr"] == pytest.approx(2 / 9)
    # ranking 13, 9, 14, then ties in period order: 8, 10, 11, 12
    assert got["pr_auc"] == pytest.approx((1 / 1 + 2 / 3 + 3 / 7) / 3)
    assert (got["event_detected"], got["delay_months"]) == (1.0, 1.0)
    assert got["false_flags_after_share"] == pytest.approx(1 / 2)  # 16 is in 15-16


def test_undefined_measures_stay_undefined() -> None:
    injection = m4.injection_for("margin_mild", 0, 36)
    got = m4.measure(_output([], {}), "rule", injection)
    assert (got["precision"], got["event_detected"]) == (0.0, 0.0)
    assert got["delay_months"] is None and got["false_flags_after_share"] is None
    assert m4.measure(_output([9], {}), "rule", None) == {
        "flagged_share": pytest.approx(1 / 12),
        "any_flag": 1.0,
    }


def test_series_without_false_flags_are_counted_as_left_out_not_as_zero() -> None:
    # Ten series; only one has a false flag, and it falls just after the injection.
    shares = [1.0] + [None] * 9
    records = [
        {
            "labelled_share": 0.1,
            "methods": {m: {"false_flags_after_share": share} for m in m4.METHODS},
        }
        for share in shares
    ]
    summary = m4.summarise(records, ["false_flags_after_share"])
    entry = summary["false_flags_after_share"]["rule"]
    assert entry == {"mean": 1.0, "series": 1, "undefined": 9}  # counting zeros would give 0.1
    table = m4._table(summary, ["false_flags_after_share"], None)
    assert "1.000 (n=1; 9 not defined)" in table


def test_tied_ranking_scores_go_to_the_earlier_period() -> None:
    # The existing PR-AUC keeps the given order within a tie (a stable sort).
    assert _pr_auc([1.0, 1.0], [True, False]) == 1.0
    assert _pr_auc([1.0, 1.0], [False, True]) == 0.5
    # The script passes periods in time order: all tied, positives rank 5th, 6th and 7th.
    injection = m4.injection_for("margin_mild", 0, 36)
    got = m4.measure(_output([], {}), "rule", injection)
    assert got["pr_auc"] == pytest.approx((1 / 5 + 2 / 6 + 3 / 7) / 3)


def test_a_series_with_no_eligible_injected_month_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(m4, "eligible_positions", lambda frame: [8, 9])
    company = m4.Company(TEST_SEED, Sector.RETAIL, HealthStatus.STABLE)
    record = m4.evaluate_series(company, "margin_strong", 36)
    assert "no injected month is eligible" in record["error"]
    assert "methods" not in record


def _record(company_id: int, model: float, rule: float) -> dict[str, Any]:
    return {
        "company_id": company_id,
        "methods": {"isolation_forest": {"f1": model}, "rule": {"f1": rule}},
    }


def test_the_bootstrap_is_paired_by_company_and_repeatable() -> None:
    # Companies differ widely, but each has the same difference within it.
    records = [
        _record(c, base + 0.1, base) for c, base in enumerate([0.0, 0.3, 0.8]) for _ in range(2)
    ]
    first = m4.bootstrap_differences(records, ["f1"], resamples=500)["f1"]
    assert (first["difference"], first["low"], first["high"]) == pytest.approx((0.1, 0.1, 0.1))
    mixed = [_record(1, 0.9, 0.1), _record(2, 0.1, 0.9), _record(3, 0.5, 0.4)]
    again = m4.bootstrap_differences(mixed, ["f1"], resamples=500)
    assert again == m4.bootstrap_differences(mixed, ["f1"], resamples=500)
    assert again["f1"]["low"] < 0 < again["f1"]["high"]  # type: ignore[operator]


@pytest.mark.parametrize(
    ("f1", "pr", "model_clean", "rule_clean", "expected"),
    [
        ((0.1, 0.2), (0.1, 0.2), 0.2, 0.2, 0),
        ((0.1, 0.2), (0.1, 0.2), 0.3, 0.2, 2),  # better, but flags more on clean series
        ((0.0, 0.2), (0.1, 0.2), 0.1, 0.2, 2),  # an interval touching zero is not above it
        ((0.1, 0.2), (-0.1, 0.2), 0.1, 0.2, 2),
        ((-0.2, -0.1), (-0.2, -0.1), 0.2, 0.2, 1),
        ((-0.2, -0.1), (-0.2, -0.1), 0.1, 0.2, 2),
    ],
)
def test_verdict_rule(
    f1: tuple[float, float],
    pr: tuple[float, float],
    model_clean: float,
    rule_clean: float,
    expected: int,
) -> None:
    got = m4.verdict(
        {"low": f1[0], "high": f1[1]}, {"low": pr[0], "high": pr[1]}, model_clean, rule_clean
    )
    assert got == m4.VERDICTS[expected]


def test_any_failed_series_withholds_the_verdict() -> None:
    failed_secondary: dict[str, dict[str, Any]] = {
        "36": {"errors": []},
        "24": {"errors": [{"company_id": 1}]},
    }
    assert m4.primary_verdict(failed_secondary) == m4.WITHHELD


def test_a_small_run_writes_both_outputs_and_will_not_replace_them(tmp_path: Path) -> None:
    companies = m4.company_plan(first_seed=TEST_SEED, replicates=1)[:2]
    results = m4.run(tmp_path, companies=companies, resamples=200)
    assert len(results["series"]) == 2 * 7 * 2
    assert set(results["lengths"]) == {"36", "24"}
    assert results["verdict"] in (*m4.VERDICTS, m4.WITHHELD)
    assert results["provenance"]["protocol_sha256"] == m4.PROTOCOL_SHA256
    assert set(results["provenance"]["file_sha256"]) == set(m4.HASHED_FILES)
    report = (tmp_path / m4.REPORT_NAME).read_text("utf-8")
    for heading in ("## Verdict", "## 36 months (primary)", "## 24 months (secondary)",
                    "By scenario", "By sector", "By health", "## Limitations"):
        assert heading in report
    for measure in (*m4.INJECTED_MEASURES, *m4.CLEAN_MEASURES):
        assert measure in report
    with pytest.raises(SystemExit, match="already exist"):
        m4.run(tmp_path, companies=companies)


def test_a_changed_protocol_stops_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(m4, "PROTOCOL_SHA256", "0" * 64)
    monkeypatch.setattr(m4, "evaluate_series", pytest.fail)
    with pytest.raises(SystemExit, match="frozen fingerprint"):
        m4.run(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_without_the_run_flag_nothing_is_run(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(m4, "run", pytest.fail)
    monkeypatch.setattr(m4, "series_periods", pytest.fail)
    m4.main([])
    assert "Nothing was run" in capsys.readouterr().out
