"""Specialist agents: engine evidence, missing data, commentary grounding and failures.

Offline: the model is ``FakeChatModel`` and every value comes from the deterministic engine.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest

from backend.agents.graph import build_orchestration_graph
from backend.agents.nodes.orchestration import make_specialist_node
from backend.agents.nodes.specialists import (
    ASSUMPTION_PREFIX,
    PERIOD_LENGTH_METRICS,
    READING_WARNING,
    SPECIALIST_DIMENSIONS,
    classify_basis,
    collect_evidence,
    reading_warning,
)
from backend.agents.runner import run_graph_compact
from backend.agents.state import PlanItem, RunConfig, SupervisorPlan, ValidatedData
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.engine import QuantitativeRiskEngine
from backend.tests.agents.fakes import FakeChatModel

_ALL = tuple(SPECIALIST_DIMENSIONS)


def _dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _thin(dataset: CompanyDataset) -> CompanyDataset:
    """The same company with only a balance sheet and revenue: no exposures, shares or flows."""
    keep = {
        "period_start", "period_end", "frequency", "source", "revenue", "cash",
        "current_assets", "current_liabilities", "total_assets", "total_liabilities", "equity",
    }
    payload = dataset.model_dump(mode="json")
    payload["periods"] = [
        {k: v for k, v in p.items() if k in keep} for p in payload["periods"][-1:]
    ]
    return CompanyDataset.model_validate(payload)


def _state(dataset: CompanyDataset | None, agent: str = "financial") -> dict[str, Any]:
    data = ValidatedData(financials=dataset.model_dump(mode="json")) if dataset else None
    return {"data": data, "plan": SupervisorPlan(items=[PlanItem(agent=agent, ask="assess")])}


def _finding(agent: str, dataset: CompanyDataset | None = None, **kwargs: Any) -> Any:
    kwargs.setdefault("commentary", False)
    model = kwargs.pop("model", None)
    node = make_specialist_node(agent, model, **kwargs)
    return node(_state(dataset or _dataset(), agent))["findings"][agent]


@pytest.mark.parametrize("agent", _ALL)
def test_drivers_are_the_engines_own_values(agent: str) -> None:
    dataset = _dataset()
    report = QuantitativeRiskEngine().evaluate_company(dataset)
    engine_values = {
        m.metric_id: m.value
        for d in SPECIALIST_DIMENSIONS[agent]
        for m in report.composite.dimensions[d].metrics
    }
    finding = _finding(agent, dataset)
    assert finding.dimensions == list(SPECIALIST_DIMENSIONS[agent])
    assert finding.drivers
    for driver in finding.drivers:
        assert driver.value == engine_values[driver.ref]  # same dimension, same value
    assert finding.tool_calls_summary.startswith("Deterministic risk engine: ")


def test_financial_reports_weaknesses_and_what_is_missing() -> None:
    finding = _finding("financial")
    refs = {d.ref for d in finding.drivers}
    assert {"current_ratio", "net_margin", "debt_to_ebitda", "interest_coverage"} <= refs
    assert "Weaknesses:" in finding.narrative
    assert "Merton" in finding.narrative and "Not available:" in finding.narrative
    assert "merton_dd" not in refs
    assert 0.0 < finding.confidence < 1.0  # data coverage, not a probability


def test_new_runs_carry_no_reading_warning() -> None:
    # registry 2.0.0 reads these indicators over twelve months, so nothing is left to warn about
    for agent in _ALL:
        assert "Read with care" not in _finding(agent).narrative


def test_a_stored_reading_warning_can_still_be_read_back() -> None:
    found = READING_WARNING.search(reading_warning(["Days Sales Outstanding", "ROA"], "month"))
    assert found and found.groups() == ("Days Sales Outstanding, ROA", "month")
    assert len(PERIOD_LENGTH_METRICS) == 11


def test_annual_data_carries_no_reading_warning() -> None:
    dataset = generate_company(
        SyntheticCompanyConfig(seed=1001, periods=3, frequency="annual")
    )
    assert "Read with care" not in _finding("financial", dataset).narrative


def test_market_never_reports_unconnected_market_data() -> None:
    finding = _finding("market")
    refs = {d.ref for d in finding.drivers}
    assert not refs & {"beta", "var_95", "es_95", "equity_volatility"}
    assert "No market price or benchmark series is connected" in finding.narrative


def test_macro_is_unavailable_and_the_sector_value_is_labelled_an_assumption() -> None:
    finding = _finding("macro")
    assert finding.status == "degraded"
    assert finding.narrative.startswith("Unavailable: no macroeconomic series")
    assert finding.severity == "" and finding.confidence == 0.0
    assert [d.ref for d in finding.drivers] == ["gdp_sensitivity"]
    assert finding.drivers[0].note.startswith(ASSUMPTION_PREFIX)


def test_defaults_for_missing_inputs_are_not_reported_as_observations() -> None:
    thin = _thin(_dataset())
    engine = QuantitativeRiskEngine()
    state = _state(thin)
    market = collect_evidence("market", state, engine)  # type: ignore[arg-type]
    operational = collect_evidence("operational", state, engine)  # type: ignore[arg-type]
    # The engine scores these 0.0 when nothing was entered; the specialist lists them as gaps.
    assert not market.observed and not operational.observed
    gaps = dict(market.gaps + operational.gaps)
    assert gaps["FX Exposure Score"] == "no foreign-currency exposure was entered"
    assert gaps["Commodity Exposure Score"] == "no commodity exposure was entered"
    assert gaps["Single Source Supplier Flags"] == "no supplier shares were entered"
    finding = _finding("market", thin)
    assert finding.drivers == [] and finding.status == "degraded"
    assert finding.narrative.startswith("Unavailable:")


def test_no_validated_data_gives_an_explicit_unavailable_finding() -> None:
    node = make_specialist_node("financial", None, commentary=False)
    finding = node(_state(None))["findings"]["financial"]
    assert finding.status == "degraded" and finding.drivers == []
    assert "no validated financial data" in finding.narrative


def test_an_engine_failure_is_contained_in_the_finding() -> None:
    class Broken(QuantitativeRiskEngine):
        def evaluate_company(self, *args: Any, **kwargs: Any) -> Any:
            raise ZeroDivisionError("boom")

    finding = _finding("financial", engine=Broken())
    assert finding.status == "degraded"
    assert "ZeroDivisionError" in finding.narrative and "boom" not in finding.narrative


class _Recording(FakeChatModel):
    def __init__(self, reply: str) -> None:
        super().__init__({"financial": reply})
        self.users: list[str] = []

    def complete(self, *, system: str, user: str) -> str:
        self.users.append(user)
        return super().complete(system=system, user=user)


def _reply(narrative: str) -> str:
    return f'{{"narrative": "{narrative}", "status": "ok", "severity": "Low", "confidence": 1}}'


def test_the_model_receives_the_evidence_and_cannot_change_it() -> None:
    off = _finding("financial")
    model = _Recording(_reply("Debt service is the weakest area."))
    finding = _finding("financial", model=model, commentary=True)
    assert "Verified evidence" in model.users[0] and "Debt to EBITDA Ratio" in model.users[0]
    assert finding.status == "ok"
    assert "AI commentary (interpretation): Debt service is the weakest area." in finding.narrative
    # severity, confidence and values stay the engine's, whatever the model said
    assert (finding.severity, finding.confidence, finding.drivers) == (
        off.severity,
        off.confidence,
        off.drivers,
    )


def test_a_grounded_figure_is_accepted() -> None:
    value = next(d.value for d in _finding("financial").drivers if d.ref == "current_ratio")
    model = _Recording(_reply(f"The current ratio is {value:.2f}."))
    assert _finding("financial", model=model, commentary=True).status == "ok"


@pytest.mark.parametrize("claim", ["Revenue will fall 37 percent.", "Cash is 1,250,000."])
def test_an_unsupported_figure_withholds_the_commentary(claim: str) -> None:
    finding = _finding("financial", model=_Recording(_reply(claim)), commentary=True)
    assert claim not in finding.narrative
    assert "withheld" in finding.narrative
    assert finding.status == "degraded"
    assert finding.drivers  # the evidence is still there


def test_provider_failure_keeps_the_evidence() -> None:
    model = FakeChatModel(fail_for={"financial"})
    finding = _finding("financial", model=model, commentary=True)
    assert finding.status == "degraded" and "provider unavailable" in finding.narrative
    assert finding.drivers


def test_the_graph_records_evidence_for_all_four_without_any_model_call() -> None:
    model = FakeChatModel()
    dataset = _dataset()
    graph = build_orchestration_graph(lambda: dataset, model=model, agent_commentary=False)
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=RunConfig(include_ml=False, seed=1001),
    )
    assert outcome.status == "completed" and model.calls == {}
    state = outcome.state
    assert state is not None
    assert set(state.findings) == set(_ALL)
    assert all(state.findings[a].drivers for a in _ALL)


_FULL: dict[str, Any] = {
    "frequency": "monthly", "total_debt": 100.0, "st_debt": 40.0, "lt_debt": 60.0,
    "interest_expense": 5.0, "inventory": 10.0, "ocf": 3.0, "net_income": 4.0, "equity": 50.0,
    "revenue": 80.0, "fx_exposure": {"import_cost_share": 0.2},
    "commodity_exposure": {"cost_share": 0.1},
}


@pytest.mark.parametrize(
    ("metric_id", "changes", "kind"),
    [
        ("opex_rigidity", {}, "assumed"),
        ("debt_to_equity", {"total_debt": None, "lt_debt": None}, "partly"),
        ("debt_to_ebitda", {"total_debt": None, "st_debt": None}, "partly"),
        ("dscr", {"interest_expense": None}, "partly"),
        ("dscr", {"st_debt": None}, "partly"),
        ("dscr", {"st_debt": None, "interest_expense": None}, "assumed"),
        ("dscr", {"st_debt": 0.0, "interest_expense": 0.0}, "partly"),
        ("quick_ratio", {"inventory": None}, "partly"),
        ("cash_runway_months", {"ocf": None}, "assumed"),
        ("st_obligation_coverage", {"st_debt": None}, "partly"),
        ("st_obligation_coverage", {"st_debt": 0.0}, "partly"),
        ("fx_exposure_score", {}, "partly"),
        ("commodity_exposure_score", {}, "partly"),
        ("altman_z_distance", {}, "partly"),
        ("interest_coverage", {"interest_expense": 0.0}, "partly"),
    ],
)
def test_a_hidden_fallback_is_not_called_observed(
    metric_id: str, changes: dict[str, Any], kind: str
) -> None:
    found, why = classify_basis(metric_id, [{**_FULL, **changes}], "valid")
    assert found == kind and why


def test_complete_inputs_stay_observed() -> None:
    for metric_id in (
        "debt_to_equity", "debt_to_ebitda", "dscr", "quick_ratio", "cash_runway_months",
        "st_obligation_coverage", "revenue_volatility", "receivable_trend", "interest_coverage",
    ):
        assert classify_basis(metric_id, [_FULL], "valid") == ("observed", "")
    assert classify_basis("current_ratio", [_FULL], "flagged")[0] == "partly"


def test_classification_leaves_every_engine_value_and_score_alone() -> None:
    dataset = _thin(_dataset())
    engine = QuantitativeRiskEngine()
    before = engine.evaluate_company(dataset).composite
    metrics = {m.metric_id: m for d in before.dimensions.values() for m in d.metrics}
    items = []
    for agent in _ALL:
        evidence = collect_evidence(agent, _state(dataset, agent), engine)  # type: ignore[arg-type]
        items += [*evidence.observed, *evidence.assumed]
    for item in items:
        assert (item.value, item.score) == (metrics[item.ref].value, metrics[item.ref].score)
    after = engine.evaluate_company(dataset).composite
    assert after.score == before.score
    assert {k: v.score for k, v in after.dimensions.items()} == {
        k: v.score for k, v in before.dimensions.items()
    }
    # the thin company has no operating cash flow, so its runway is not an observation
    financial = collect_evidence("financial", _state(dataset), engine)  # type: ignore[arg-type]
    # cash flow was never entered, so there is no runway at all rather than an assumed one
    assert "cash_runway_months" not in {e.ref for e in items}
    assert "cash_runway_months" not in {e.ref for e in financial.observed}
    assert "Partly assumed: " in financial.narrative()
