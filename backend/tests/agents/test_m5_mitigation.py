"""Phase 9 M5-E: mitigation-analysis node tests.

Drives the real ``make_mitigation_node`` node directly — no test-only
substitutions. All library IDs, actions, assumptions and trade-offs are
derived from the actual implementation in ``backend.agents.nodes.mitigation``.

Covers:
- runway, DSCR, interest coverage, cash buffer, funding gap breaches
- current_ratio_proxy_below_1 → NONE_FOUND (no library match)
- multiple simultaneous breaches
- mixed known/unknown breach rules
- duplicate breach rules
- no breach → empty mitigations
- no stress results → degrade, empty list
- library ID traceability, explicit assumptions/trade-offs
- no invented interventions (NONE_FOUND is honest)
- deterministic output
- frozen breach ordering
- ownership and audit integrity
"""

from __future__ import annotations

from typing import Any, Literal

from backend.agents.graph_state import GraphState
from backend.agents.nodes.mitigation import _LIBRARY, make_mitigation_node
from backend.agents.state import (
    GuardrailEvent,
    StressComparison,
)


def _state(
    *,
    breaches: list[str] | None = None,
    comparison: StressComparison | None = None,
    status: Literal["running", "completed", "failed", "needs_review"] = "running",
    events: list[GuardrailEvent] | None = None,
) -> GraphState:
    """Build a partial ``GraphState`` for direct node invocation."""
    state: GraphState = {
        "status": status,
        "guardrail_events": events or [],
    }
    if comparison is not None:
        state["stress_comparison"] = comparison
    elif breaches is not None:
        state["stress_comparison"] = StressComparison(
            deltas={},
            breaches=breaches,
            waterfall=[],
        )
    return state


def _lifecycle_count(result: dict[str, Any]) -> int:
    events = result.get("guardrail_events") or []
    return sum(1 for e in events if e.rule == "node_execution")


def _domain_count(result: dict[str, Any]) -> int:
    events = result.get("guardrail_events") or []
    return sum(1 for e in events if e.rule != "node_execution")


def _seq_values(result: dict[str, Any]) -> list[int]:
    return [e.seq for e in (result.get("guardrail_events") or [])]


# Known breach rule → expected library_id mapping (from _LIBRARY)
KNOWN_LIBRARY_IDS: dict[str, str] = {
    "runway_below_6_months": "MIT-RUNWAY-001",
    "dscr_below_1_2": "MIT-DSCR-002",
    "interest_coverage_below_1_5": "MIT-COVERAGE-003",
    "cash_below_buffer": "MIT-CASH-004",
    "funding_gap_occurred": "MIT-FUNDING-005",
}


# ---------------------------------------------------------------------------
# Individual known breach rules
# ---------------------------------------------------------------------------




# ---------------------------------------------------------------------------
# Multiple, mixed, and unknown breach rules
# ---------------------------------------------------------------------------


def test_mitigation_multiple_known_breaches() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=[
        "runway_below_6_months",
        "dscr_below_1_2",
        "interest_coverage_below_1_5",
        "cash_below_buffer",
        "funding_gap_occurred",
    ]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 5
    # Frozen Phase 8 breach ordering preserved
    assert [m.risk_addressed for m in mitigations] == [
        "runway_below_6_months",
        "dscr_below_1_2",
        "interest_coverage_below_1_5",
        "cash_below_buffer",
        "funding_gap_occurred",
    ]
    assert [m.library_id for m in mitigations] == [
        "MIT-RUNWAY-001",
        "MIT-DSCR-002",
        "MIT-COVERAGE-003",
        "MIT-CASH-004",
        "MIT-FUNDING-005",
    ]


def test_mitigation_mixed_known_and_unknown_breaches() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=[
        "runway_below_6_months",
        "unknown_rule_999",
        "dscr_below_1_2",
    ]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 3
    # Known rules get library entries; unknown gets NONE_FOUND
    assert mitigations[0].library_id == "MIT-RUNWAY-001"
    assert mitigations[1].library_id == "NONE_FOUND"
    assert mitigations[1].risk_addressed == "unknown_rule_999"
    assert mitigations[2].library_id == "MIT-DSCR-002"


def test_mitigation_duplicate_breach_rules() -> None:
    node = make_mitigation_node()

    # Duplicate breach rules are not de-duplicated: one mitigation per listed breach.
    result = node(_state(breaches=["runway_below_6_months", "runway_below_6_months"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 2
    assert mitigations[0].library_id == "MIT-RUNWAY-001"
    assert mitigations[1].library_id == "MIT-RUNWAY-001"


# ---------------------------------------------------------------------------
# No breach and no stress results
# ---------------------------------------------------------------------------


def test_mitigation_no_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=[]))

    assert result["mitigations"] == []
    events = result["guardrail_events"]
    assert any(
        e.rule == "mitigation"
        and e.severity == "info"
        and "no breached rules" in e.detail
        for e in events
    )


def test_mitigation_no_stress_results_degrades() -> None:
    node = make_mitigation_node()
    result = node(_state(comparison=None))

    assert result["mitigations"] == []
    events = result["guardrail_events"]
    assert any(
        e.rule == "mitigation"
        and e.severity == "degrade"
        and e.action == "skipped"
        for e in events
    )


# ---------------------------------------------------------------------------
# Library ID traceability, assumptions, trade-offs
# ---------------------------------------------------------------------------


def test_mitigation_library_id_traceability() -> None:
    """Every candidate references a library_id matching a known entry or NONE_FOUND."""
    node = make_mitigation_node()
    all_rules = list(KNOWN_LIBRARY_IDS.keys()) + ["unknown_rule", "current_ratio_proxy_below_1"]
    result = node(_state(breaches=all_rules))

    mitigations = result["mitigations"]
    for m in mitigations:
        assert m.library_id in set(KNOWN_LIBRARY_IDS.values()) | {"NONE_FOUND"}


def test_mitigation_explicit_assumptions_and_trade_offs() -> None:
    """Known breaches carry non-empty assumptions and trade-offs."""
    node = make_mitigation_node()
    result = node(_state(breaches=["runway_below_6_months"]))

    m = result["mitigations"][0]
    assert len(m.assumptions) > 0
    assert len(m.trade_offs) > 0
    assert all(isinstance(a, str) and len(a) > 0 for a in m.assumptions)
    assert all(isinstance(t, str) and len(t) > 0 for t in m.trade_offs)


def test_mitigation_no_invented_interventions() -> None:
    """NONE_FOUND candidates never invent interventions."""
    node = make_mitigation_node()
    result = node(_state(breaches=["totally_fake_rule"]))

    m = result["mitigations"][0]
    assert m.library_id == "NONE_FOUND"
    assert "No library match" in m.action
    assert m.confidence == 0.0


# ---------------------------------------------------------------------------
# Deterministic output
# ---------------------------------------------------------------------------


def test_mitigation_deterministic_output() -> None:
    node = make_mitigation_node()
    result_a = node(_state(breaches=["runway_below_6_months", "dscr_below_1_2"]))
    result_b = node(_state(breaches=["runway_below_6_months", "dscr_below_1_2"]))

    mitigations_a = result_a["mitigations"]
    mitigations_b = result_b["mitigations"]
    assert len(mitigations_a) == len(mitigations_b)
    for ma, mb in zip(mitigations_a, mitigations_b, strict=True):
        assert ma.model_dump() == mb.model_dump()


# ---------------------------------------------------------------------------
# Library integrity (derived from actual implementation)
# ---------------------------------------------------------------------------


def test_mitigation_library_matches_known_ids() -> None:
    """The _LIBRARY dict contains exactly the expected known entries."""
    assert set(_LIBRARY.keys()) == set(KNOWN_LIBRARY_IDS.keys())
    for rule, lib_id in KNOWN_LIBRARY_IDS.items():
        assert _LIBRARY[rule]["library_id"] == lib_id
        assert "action" in _LIBRARY[rule]
        assert "expected_effect" in _LIBRARY[rule]
        assert "assumptions" in _LIBRARY[rule]
        assert "trade_offs" in _LIBRARY[rule]


# ---------------------------------------------------------------------------
# Ownership and audit integrity
# ---------------------------------------------------------------------------


def test_mitigation_only_writes_authorized_channels() -> None:
    """Only ``mitigations`` and ``guardrail_events`` are written."""
    node = make_mitigation_node()
    result = node(_state(breaches=["runway_below_6_months"]))

    assert set(result.keys()) == {"guardrail_events", "mitigations"}


def test_mitigation_audit_sequence_contiguous() -> None:
    """Lifecycle event first, then domain event, contiguous seq."""
    node = make_mitigation_node()
    state = _state(
        breaches=["runway_below_6_months"],
        events=[
            GuardrailEvent(
                seq=0, rule="prior", severity="info", action="executed", detail="prior"
            )
        ],
    )
    result = node(state)

    all_events = state["guardrail_events"] + (result["guardrail_events"] or [])
    seqs = [e.seq for e in all_events]
    assert seqs == [0, 1, 2]  # prior(0) + lifecycle(1) + domain(2)

    lifecycle = [e for e in all_events if e.rule == "node_execution"]
    assert len(lifecycle) == 1
    assert lifecycle[0].action == "executed"
    assert "mitigation" in lifecycle[0].detail

    domain = [e for e in all_events if e.rule == "mitigation"]
    assert len(domain) == 1
    assert domain[0].action == "executed"


def test_mitigation_unmatched_rule_returns_none_found() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["current_ratio_proxy_below_1"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "NONE_FOUND"
    assert mitigations[0].risk_addressed == "current_ratio_proxy_below_1"
    # Honest: no invented intervention
    assert mitigations[0].action == "No library match for this breach rule."
    assert mitigations[0].expected_effect == "None quantified; no intervention proposed."
    assert mitigations[0].confidence == 0.0
def test_mitigation_runway_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["runway_below_6_months"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "MIT-RUNWAY-001"
    assert mitigations[0].risk_addressed == "runway_below_6_months"
    assert len(mitigations[0].assumptions) > 0
    assert len(mitigations[0].trade_offs) > 0


def test_mitigation_dscr_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["dscr_below_1_2"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "MIT-DSCR-002"
    assert mitigations[0].risk_addressed == "dscr_below_1_2"


def test_mitigation_interest_coverage_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["interest_coverage_below_1_5"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "MIT-COVERAGE-003"
    assert mitigations[0].risk_addressed == "interest_coverage_below_1_5"


def test_mitigation_cash_buffer_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["cash_below_buffer"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "MIT-CASH-004"
    assert mitigations[0].risk_addressed == "cash_below_buffer"


def test_mitigation_funding_gap_breach() -> None:
    node = make_mitigation_node()
    result = node(_state(breaches=["funding_gap_occurred"]))

    mitigations = result["mitigations"]
    assert len(mitigations) == 1
    assert mitigations[0].library_id == "MIT-FUNDING-005"
    assert mitigations[0].risk_addressed == "funding_gap_occurred"
