"""M1b deterministic-path tests — the approved 3-test roster."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from langgraph.graph import END, START

from backend.agents.graph import build_deterministic_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import RiskState, RunConfig
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.contracts import CompanyDataset, SyntheticCompanyConfig
from backend.data_engine.ingest.synthetic import generate_company
from backend.risk_engine.contracts import REGISTRY_VERSION, RiskAssessmentReport
from backend.risk_engine.engine import QuantitativeRiskEngine

RUN_ID = uuid4()
ANALYSIS_ID = uuid4()
COMPANY_ID = uuid4()
CONFIG = RunConfig(include_ml=False, seed=1001)


def _canonical_dataset() -> CompanyDataset:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _low_coverage_dataset() -> CompanyDataset:
    base = _canonical_dataset()
    stripped = [
        p.model_copy(
            update={
                "revenue": None,
                "cogs": None,
                "cash": None,
                "current_assets": None,
                "current_liabilities": None,
                "total_assets": None,
                "total_liabilities": None,
                "equity": None,
            }
        )
        for p in base.periods
    ]
    return base.model_copy(update={"periods": stripped})


def test_m1b_deterministic_path_completes_on_canonical_fixture() -> None:
    dataset = _canonical_dataset()
    graph = build_deterministic_graph(lambda: dataset)
    drawable = graph.get_graph()
    edges = {(edge.source, edge.target) for edge in drawable.edges}
    assert edges == {
        (START, "validate_data"),
        ("validate_data", "aggregator"),
        ("aggregator", "finalize"),
        ("finalize", END),
    }
    out_degree: dict[str, int] = {}
    for source, _target in edges:
        out_degree[source] = out_degree.get(source, 0) + 1
    assert max(out_degree.values()) <= 1

    outcome = run_graph_compact(
        graph, run_id=RUN_ID, analysis_id=ANALYSIS_ID, company_id=COMPANY_ID,
        config=CONFIG,
    )
    assert outcome.status == "completed"
    assert outcome.error is None
    assert isinstance(outcome.state, RiskState)
    state = outcome.state
    assert (state.run_id, state.analysis_id, state.company_id) == (
        RUN_ID, ANALYSIS_ID, COMPANY_ID,
    )
    assert state.status == "completed"
    assert state.data is not None
    assert state.data.blocked is False
    assert state.composite is not None
    assert len(state.dimension_scores) == 7
    assert [e.seq for e in state.guardrail_events] == [0, 1, 2]
    assert [e.rule for e in state.guardrail_events] == ["node_execution"] * 3
    assert [e.detail for e in state.guardrail_events] == [
        "node 'validate_data' completed",
        "node 'aggregator' completed",
        "node 'finalize' completed",
    ]
    assert state.errors == []

def test_m1b_quantitative_output_matches_direct_engine_execution() -> None:
    dataset = _canonical_dataset()
    engine = QuantitativeRiskEngine()
    expected = engine.evaluate_company(dataset)

    graph = build_deterministic_graph(lambda: dataset, engine)
    outcome = run_graph_compact(
        graph, run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(),
        config=CONFIG,
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.composite is not None
    assert expected.composite.score is not None

    assert state.composite.score == expected.composite.score
    assert state.composite.weights == {
        key: dim.weight for key, dim in expected.composite.dimensions.items()
    }
    assert state.composite.weights_version == expected.composite.registry_version
    assert expected.composite.registry_version == REGISTRY_VERSION
    assert state.composite.contributions == {
        key: dim.contribution for key, dim in expected.composite.dimensions.items()
    }
    assert set(state.dimension_scores) == set(expected.composite.dimensions)
    for key, dim in expected.composite.dimensions.items():
        assert dim.score is not None
        assert state.dimension_scores[key].score == dim.score
        assert state.dimension_scores[key].metric_scores == {
            m.metric_id: m.score for m in dim.metrics if m.score is not None
        }
        assert state.dimension_scores[key].contributions == {
            m.metric_id: m.contribution_to_dimension for m in dim.metrics
        }

def test_m1b_coverage_gate_failure_yields_failed_without_fabricated_composite() -> None:
    dataset = _low_coverage_dataset()
    graph = build_deterministic_graph(lambda: dataset)
    outcome = run_graph_compact(
        graph, run_id=uuid4(), analysis_id=uuid4(), company_id=uuid4(),
        config=CONFIG,
    )
    assert outcome.status == "failed"
    state = outcome.state
    assert state is not None
    assert state.status == "failed"
    assert state.data is not None
    assert state.data.blocked is True
    assert state.data.required_pct < 70.0
    assert state.composite is None
    assert state.dimension_scores == {}
    assert [e.seq for e in state.guardrail_events] == [0, 1, 2]


def test_m1b_aggregator_missing_score_invariant_propagates() -> None:
    """The aggregator refuses to fabricate a composite when the engine returns
    ``composite.score is None``.

    Validation and the coverage gate still pass on the canonical fixture, so the
    failure comes solely from the aggregator's missing-score guard
    (``deterministic._map_*`` / composite check). That domain invariant raises
    ``AppError(RUN_STATE_INVALID)`` and ``run_graph_compact`` must **propagate**
    it unchanged: this is NOT an audit-integrity failure, and converting it to a
    structured ``failed`` outcome would conceal a programming/engine defect.
    """

    class _NoneCompositeScoreEngine(QuantitativeRiskEngine):
        """Test seam: delegate to the real engine, then force ``score=None``.

        ``model_copy(update=...)`` does not re-validate, so the frozen
        ``CompositeResult`` ``ge/le`` bounds are bypassed without any change to
        production models; ``None`` is a legal value for the field type.
        """

        def evaluate_company(
            self, dataset: Any, *args: Any, **kwargs: Any
        ) -> RiskAssessmentReport:
            report = super().evaluate_company(dataset, *args, **kwargs)
            broken = report.composite.model_copy(update={"score": None})
            return report.model_copy(update={"composite": broken})

    dataset = _canonical_dataset()
    graph = build_deterministic_graph(lambda: dataset, _NoneCompositeScoreEngine())
    with pytest.raises(AppError) as excinfo:
        run_graph_compact(
            graph,
            run_id=uuid4(),
            analysis_id=uuid4(),
            company_id=uuid4(),
            config=CONFIG,
        )
    assert excinfo.value.code == ErrorCode.RUN_STATE_INVALID


def test_m1b_financials_payload_round_trips_full_dataset() -> None:
    """Documents current M1b behavior as a regression guard (not an endorsement).

    ``validate_data`` stores the COMPLETE ``CompanyDataset`` payload under
    ``data.financials`` and the aggregator reconstructs it losslessly. This pins
    the current representation; payload minimization/redaction is deferred to a
    separately approved persistence/state-design milestone and is NOT changed
    here.
    """
    dataset = _canonical_dataset()
    graph = build_deterministic_graph(lambda: dataset)
    outcome = run_graph_compact(
        graph,
        run_id=uuid4(),
        analysis_id=uuid4(),
        company_id=uuid4(),
        config=CONFIG,
    )
    assert outcome.status == "completed"
    state = outcome.state
    assert state is not None
    assert state.data is not None
    financials = state.data.financials
    assert financials  # populated, non-empty
    # full dataset retained: every period is present in the stored payload.
    reconstructed = CompanyDataset.model_validate(financials)
    assert len(reconstructed.periods) == len(dataset.periods)
    # Value-level equality (python + json dumps identical) proves the payload
    # round-trips losslessly. NOTE: a raw ``reconstructed == dataset`` is
    # intentionally NOT asserted — Pydantic ``__eq__`` also compares
    # ``__pydantic_fields_set__``, and the JSON round-trip marks ``edgar_cik``
    # (default ``None``, left unset by the generator) as explicitly set. That is
    # a serialization bookkeeping artifact, not data loss, so value equality is
    # the correct fidelity assertion here.
    assert reconstructed.model_dump(mode="python") == dataset.model_dump(mode="python")
    assert reconstructed.model_dump(mode="json") == dataset.model_dump(mode="json")


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("running", {"status": "completed"}),
        ("failed", {}),
        ("needs_review", {}),
    ],
)
def test_finalize_preserves_terminal_non_success_status(status: str, expected: dict) -> None:
    """finalize completes a running run but never overwrites failed/needs_review."""
    from backend.agents.nodes.deterministic import finalize

    assert finalize({"status": status}) == expected  # type: ignore[typeddict-item]
