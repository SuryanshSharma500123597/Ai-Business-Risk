"""Phase E P0 contract gaps: /risks detail (values, band sources, per-weight
sensitivity, factors), the company periods list, and audit rows for every
mutating action."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.services import analyses as analyses_service
from backend.app.services.analyses import AnalysisRunner
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.data_engine.storage import load_company
from backend.database.models import Analysis, AuditLog, RiskAssessment, RiskFactor
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


def _company(client: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _risks(client: TestClient, headers: dict[str, str], company_id: str) -> dict[str, Any]:
    accepted = client.post(
        f"/api/v1/companies/{company_id}/analyses", json={}, headers=headers
    ).json()
    response = client.get(f"/api/v1/analyses/{accepted['analysis_id']}/risks", headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json(), analysis_id=accepted["analysis_id"])


# --- /risks -----------------------------------------------------------------------------------


def test_risk_metrics_carry_value_and_band_source(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    metrics = [m for d in risks["dimensions"].values() for m in d["metrics"]]
    assert metrics
    fields = {"formula_id", "value", "score", "band_source", "contribution"}
    assert all(set(m) == fields for m in metrics)
    assert all(m["band_source"] in ("anchors", "edge_case") for m in metrics)
    assert any(m["value"] is not None for m in metrics)


def test_risk_sensitivity_has_frozen_per_weight_shape(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    per_weight = risks["composite"]["sensitivity"]["per_weight"]
    assert set(risks["composite"]["sensitivity"]) == {"per_weight", "score_range", "rank_stability"}
    assert "rank_stability_score" not in str(risks)  # the old vacuous measure is gone
    perturbed = [row[k] for row in per_weight for k in ("minus20", "plus20")]
    assert risks["composite"]["sensitivity"]["score_range"] == pytest.approx(
        max(perturbed) - min(perturbed)
    )
    assert risks["detail_available"] is True
    assert {row["dimension"] for row in per_weight} == set(risks["dimensions"])
    for row in per_weight:
        assert set(row) == {"dimension", "minus20", "plus20"}
        assert 0.0 <= row["minus20"] <= 100.0 and 0.0 <= row["plus20"] <= 100.0


def test_risk_factors_are_scored_metrics_riskiest_first(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    factors = risks["factors"]
    scored = sum(len(d["metrics"]) for d in risks["dimensions"].values())
    assert len(factors) == scored
    scores = [f["score"] for f in factors]
    assert scores == sorted(scores, reverse=True)
    for factor in factors:
        assert factor["formula_id"] and factor["factor"] and factor["severity"]
        assert factor["explanation"]


def test_risk_results_are_persisted_and_consistent(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    with api_session_factory() as session:
        rows = session.scalars(select(RiskAssessment)).all()
        assert {r.dimension for r in rows} == set(risks["dimensions"])
        for row in rows:
            assert row.score == risks["dimensions"][row.dimension]["score"]
            assert row.method_version == "1.2.0"
        assert session.scalar(select(func.count()).select_from(RiskFactor)) == len(risks["factors"])


def test_values_match_an_independent_engine_evaluation(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    from backend.risk_engine.engine import QuantitativeRiskEngine

    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    dataset = generate_company(SyntheticCompanyConfig(seed=1001, periods=24))
    report = QuantitativeRiskEngine().evaluate_company(dataset)
    expected = {m.metric_id: m.value for m in report.metrics if m.score is not None}
    for dimension in risks["dimensions"].values():
        for metric in dimension["metrics"]:
            assert metric["value"] == expected[metric["formula_id"]]


def test_risks_fall_back_to_run_state_when_detail_was_not_stored(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(analyses_service, "write_risk_results", lambda *a, **k: False)
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    _assert_fallback(risks)


def test_changed_input_is_never_described_with_stale_detail(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    """If the stored dataset no longer matches the run's input hash, no engine
    detail is written (it would describe different data)."""
    company = _company(api_client, owner)
    real = analyses_service.write_risk_results

    def tamper_then_write(session: Session, analysis: Analysis, state: Any) -> bool:
        analysis.input_snapshot = {"dataset_sha256": "0" * 64, "period_count": 24}
        return real(session, analysis, state)

    import unittest.mock

    with unittest.mock.patch.object(analyses_service, "write_risk_results", tamper_then_write):
        risks = _risks(api_client, owner, company["id"])
    _assert_fallback(risks)
    _assert_no_detail_rows(api_session_factory)


# --- F1/F4/F5: every safeguard path is exercised --------------------------------------------------


def _assert_fallback(risks: dict[str, Any]) -> None:
    """The explicit fallback: run scores intact, detail marked unavailable."""
    assert risks["detail_available"] is False
    metrics = [m for d in risks["dimensions"].values() for m in d["metrics"]]
    assert metrics and all(m["value"] is None and m["band_source"] is None for m in metrics)
    assert all(isinstance(m["score"], float) for m in metrics)
    assert risks["factors"] == []
    assert risks["composite"]["sensitivity"]["per_weight"] == []
    assert risks["composite"]["sensitivity"]["score_range"] > 0  # still from the run
    assert risks["composite"]["sensitivity"]["rank_stability"] is not None  # from the run state


def _assert_no_detail_rows(factory: sessionmaker[Session]) -> None:
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(RiskAssessment)) == 0
        assert session.scalar(select(func.count()).select_from(RiskFactor)) == 0


def _status(client: TestClient, headers: dict[str, str], analysis_id: str) -> dict[str, Any]:
    return dict(client.get(f"/api/v1/analyses/{analysis_id}", headers=headers).json())


class _ShiftedComposite(QuantitativeRiskEngine):
    """Re-evaluation whose composite differs from the run's."""

    def evaluate_company(self, *args: Any, **kwargs: Any) -> Any:
        report = super().evaluate_company(*args, **kwargs)
        assert report.composite.score is not None
        report.composite.score = report.composite.score + 0.5
        return report


class _ShiftedMetric(QuantitativeRiskEngine):
    """Re-evaluation with the same composite but one different metric score."""

    def evaluate_company(self, *args: Any, **kwargs: Any) -> Any:
        report = super().evaluate_company(*args, **kwargs)
        for dimension in report.composite.dimensions.values():
            scores = [(m, m.score) for m in dimension.metrics if m.score is not None]
            if scores:
                metric, score = scores[0]
                metric.score = score + 1.0 if score < 99.0 else score - 1.0
                break
        return report


class _Exploding(QuantitativeRiskEngine):
    def evaluate_company(self, *args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("engine failure during detail re-evaluation")


@pytest.mark.parametrize("engine", [_ShiftedComposite, _ShiftedMetric, _Exploding])
def test_unverifiable_detail_is_not_stored_and_run_still_completes(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    engine: type[QuantitativeRiskEngine],
) -> None:
    """Composite mismatch, a single metric mismatch (composite equal) or a crash in
    the re-evaluation: nothing is stored, and the analysis result is unaffected."""
    monkeypatch.setattr(analyses_service, "QuantitativeRiskEngine", engine)
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    _assert_fallback(risks)
    _assert_no_detail_rows(api_session_factory)
    assert _status(api_client, owner, risks["analysis_id"])["status"] == "completed"


def test_weights_missing_at_save_time_stores_no_detail(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = analyses_service._resolve_weights
    calls = {"n": 0}

    def gone_on_second_call(session: Session, weights_id: Any) -> Any:
        calls["n"] += 1
        if calls["n"] > 1:  # run start succeeds, the detail writer finds them gone
            raise AppError(ErrorCode.NOT_FOUND, "weights not found")
        return real(session, weights_id)

    monkeypatch.setattr(analyses_service, "_resolve_weights", gone_on_second_call)
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    assert calls["n"] == 2
    _assert_fallback(risks)
    _assert_no_detail_rows(api_session_factory)


def test_save_failure_marks_analysis_failed_not_stuck_running(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_save(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("database write failed")

    monkeypatch.setattr(analyses_service, "_replace_events", broken_save)
    company_id = _company(api_client, owner)["id"]
    accepted = api_client.post(
        f"/api/v1/companies/{company_id}/analyses", json={}, headers=owner
    ).json()
    status = _status(api_client, owner, accepted["analysis_id"])
    assert status["status"] == "failed"
    assert status["finished_at"] is not None
    assert status["error"]["code"] == "INTERNAL_ERROR"
    assert "correlation_id" in status["error"]["details"]
    assert "database write failed" not in str(status)


def test_snapshot_describes_the_dataset_the_run_actually_used(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Data appended after the request but before the background run starts: the
    snapshot must record the run's real input (and keep the request-time hash)."""
    company = api_client.post(
        "/api/v1/companies",
        json={"name": "Hand Co", "sector": "manufacturing", "data_origin": "manual"},
        headers=owner,
    ).json()
    url = f"/api/v1/companies/{company['id']}/financials"
    periods = [
        dict(p.model_dump(mode="json"), source="manual")
        for p in generate_company(SyntheticCompanyConfig(seed=7, periods=12)).periods
    ]
    assert api_client.post(url, json={"periods": periods[:9]}, headers=owner).status_code == 201
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    real_start = AnalysisRunner.start
    with monkeypatch.context() as m:
        m.setattr(AnalysisRunner, "start", lambda self, *a, **k: None)  # delay the run
        accepted = api_client.post(
            f"/api/v1/companies/{company['id']}/analyses", json={}, headers=owner
        ).json()
    assert _status(api_client, owner, accepted["analysis_id"])["status"] == "pending"
    assert api_client.post(url, json={"periods": periods[9:]}, headers=owner).status_code == 201
    analysis_id = uuid.UUID(accepted["analysis_id"])
    real_start(runner, analysis_id, api_session_factory)
    with api_session_factory() as session:
        analysis = session.get(Analysis, analysis_id)
        assert analysis is not None and analysis.input_snapshot is not None
        snapshot = dict(analysis.input_snapshot)
        dataset = load_company(session, analysis.company_id)
        assert dataset is not None
    assert snapshot["period_count"] == 12
    assert snapshot["dataset_sha256"] == analyses_service.dataset_sha256(dataset)
    assert snapshot["requested_dataset_sha256"] != snapshot["dataset_sha256"]
    risks = api_client.get(f"/api/v1/analyses/{analysis_id}/risks", headers=owner).json()
    assert risks["detail_available"] is True  # detail now matches the input actually used


# --- company periods list -----------------------------------------------------------------------


def test_company_detail_lists_its_periods(api_client: TestClient, owner: dict[str, str]) -> None:
    company = _company(api_client, owner)
    detail = api_client.get(f"/api/v1/companies/{company['id']}", headers=owner).json()
    assert detail["period_count"] == len(detail["periods"]) == 24
    ends = [p["period_end"] for p in detail["periods"]]
    assert ends == sorted(ends)
    assert set(detail["periods"][0]) == {
        "period_start",
        "period_end",
        "fiscal_year",
        "quarter",
        "frequency",
        "source",
    }
    assert detail["periods"][0]["frequency"] == "monthly"
    assert detail["periods"][0]["source"] == "synthetic"


# --- audit of every mutating action ---------------------------------------------------------------


def test_every_mutating_action_is_audited(
    api_client: TestClient, make_user: Headers, api_session_factory: sessionmaker[Session]
) -> None:
    headers = make_user("audited@example.com")
    synthetic = _company(api_client, headers)
    manual = api_client.post(
        "/api/v1/companies",
        json={"name": "Hand Co", "sector": "manufacturing", "data_origin": "manual"},
        headers=headers,
    ).json()
    periods = generate_company(SyntheticCompanyConfig(seed=7, periods=12)).periods[:3]
    api_client.post(
        f"/api/v1/companies/{manual['id']}/financials",
        json={"periods": [dict(p.model_dump(mode="json"), source="manual") for p in periods]},
        headers=headers,
    )
    api_client.put(f"/api/v1/companies/{manual['id']}", json={"name": "Renamed"}, headers=headers)
    api_client.delete(f"/api/v1/companies/{manual['id']}", headers=headers)
    with api_session_factory() as session:
        rows = session.scalars(select(AuditLog).order_by(AuditLog.id)).all()
        trail = [(r.action, r.object_id) for r in rows]
        payloads = [r.payload for r in rows]
    assert [action for action, _ in trail] == [
        "user.register",
        "company.create",
        "company.create",
        "company.financials.add",
        "company.update",
        "company.delete",
    ]
    assert trail[1][1] == synthetic["id"] and trail[2][1] == manual["id"]
    assert payloads[3] == {"periods": 3} and payloads[4] == {"fields": ["name"]}
    assert "audited@example.com" not in str(payloads)  # no personal data in payloads


def test_rejected_mutations_leave_no_audit_row(
    api_client: TestClient, owner: dict[str, str], api_session_factory: sessionmaker[Session]
) -> None:
    bad = synthetic_company_body(generator_config={"seed": 1, "periods": 5})
    assert api_client.post("/api/v1/companies", json=bad, headers=owner).status_code == 422
    with api_session_factory() as session:
        actions = [r.action for r in session.scalars(select(AuditLog))]
    assert actions == ["user.register"]


# --- F4: every consistency check of the detail writer (unit level) ------------------------------


def _report_and_state() -> tuple[Any, Any]:
    from uuid import uuid4

    from backend.agents.nodes.deterministic import _map_dimension_result
    from backend.agents.state import CompositeResult, RiskState

    report = QuantitativeRiskEngine().evaluate_company(
        generate_company(SyntheticCompanyConfig(seed=1001, periods=24))
    )
    assert report.composite.score is not None
    state = RiskState(
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        dimension_scores={
            key: _map_dimension_result(dim)
            for key, dim in report.composite.dimensions.items()
            if dim.score is not None
        },
        composite=CompositeResult(score=report.composite.score),
    )
    return report, state


def _first_scored(report: Any) -> tuple[str, Any]:
    key = sorted(k for k, d in report.composite.dimensions.items() if d.score is not None)[0]
    return key, report.composite.dimensions[key]


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda r: None, None),
        (lambda r: setattr(r.composite, "score", r.composite.score + 1e-6), "composite score"),
        (lambda r: setattr(_first_scored(r)[1], "score", None), "set of scored dimensions"),
        (
            lambda r: setattr(_first_scored(r)[1], "score", _first_scored(r)[1].score + 1e-6),
            "dimension score",
        ),
        (
            lambda r: setattr(
                next(m for m in _first_scored(r)[1].metrics if m.score is not None), "score", None
            ),
            "set of scored metrics",
        ),
        (
            lambda r: setattr(
                next(m for m in _first_scored(r)[1].metrics if m.score is not None),
                "score",
                next(m for m in _first_scored(r)[1].metrics if m.score is not None).score + 1e-6,
            ),
            "metric score",
        ),
    ],
)
def test_first_mismatch_detects_every_difference(mutate: Any, expected: str | None) -> None:
    report, state = _report_and_state()
    mutate(report)
    found = analyses_service._first_mismatch(report, state)
    if expected is None:
        assert found is None
    else:
        assert found is not None and found.startswith(expected)


# --- D1: rank stability on /risks -----------------------------------------------------------------


def test_rank_stability_reports_four_separate_measures(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    rank = risks["composite"]["sensitivity"]["rank_stability"]
    assert rank["method"] == "spearman_of_weighted_contributions"
    assert rank["scenarios_evaluated"] == 14 and rank["scenarios_excluded"] == 0
    for key in ("spearman_mean", "spearman_min"):
        assert -1.0 <= rank[key] <= 1.0
    for key in ("top_driver_consistency", "severity_band_consistency"):
        assert 0.0 <= rank[key] <= 1.0
    assert rank["spearman_min"] <= rank["spearman_mean"]
    assert "stability_score" not in rank and "combined" not in str(rank)  # never combined
    assert rank["top_drivers_baseline"]
    assert set(rank["top_drivers_baseline"]) <= set(risks["dimensions"])
    contributions = risks["composite"]["contributions"]
    top = max(contributions[d] for d in risks["dimensions"])
    assert all(contributions[d] == pytest.approx(top) for d in rank["top_drivers_baseline"])
    assert any("weight choice" in c for c in rank["caveats"])
    assert any("20%" in c for c in rank["caveats"])


def test_rank_stability_matches_an_independent_engine_run(
    api_client: TestClient, owner: dict[str, str]
) -> None:
    risks = _risks(api_client, owner, _company(api_client, owner)["id"])
    rank = risks["composite"]["sensitivity"]["rank_stability"]
    report = QuantitativeRiskEngine().evaluate_company(
        generate_company(SyntheticCompanyConfig(seed=1001, periods=24))
    )
    assert rank["spearman_mean"] == pytest.approx(report.sensitivity.rank_spearman_mean)
    assert rank["spearman_min"] == pytest.approx(report.sensitivity.rank_spearman_min)
    assert rank["top_driver_consistency"] == pytest.approx(
        report.sensitivity.top_driver_consistency
    )
    assert rank["severity_band_consistency"] == pytest.approx(
        report.sensitivity.severity_band_consistency
    )


def test_rank_stability_null_semantics() -> None:
    """Omitted state keys serialize as null; a pre-D1 run reports no rank stability."""
    from uuid import uuid4

    from backend.agents.state import CompositeResult, DimensionScore, RiskState
    from backend.app.api.analyses import _rank_stability

    def state(summary: dict[str, float]) -> RiskState:
        return RiskState(
            run_id=uuid4(),
            analysis_id=uuid4(),
            company_id=uuid4(),
            dimension_scores={"liquidity": DimensionScore(score=40.0)},
            composite=CompositeResult(
                score=40.0, contributions={"liquidity": 40.0}, sensitivity_summary=summary
            ),
        )

    legacy = state({"score_range": 0.0, "rank_stability_score": 1.0})
    assert _rank_stability(legacy) is None
    single = _rank_stability(
        state({"score_range": 0.0, "scenarios_evaluated": 2.0, "scenarios_excluded": 0.0})
    )
    assert single is not None
    dumped = single.model_dump()
    assert dumped["spearman_mean"] is None and dumped["spearman_min"] is None
    assert dumped["top_driver_consistency"] is None
    assert dumped["severity_band_consistency"] is None
    assert dumped["top_drivers_baseline"] is None  # fewer than two dimensions
    assert dumped["scenarios_evaluated"] == 2
