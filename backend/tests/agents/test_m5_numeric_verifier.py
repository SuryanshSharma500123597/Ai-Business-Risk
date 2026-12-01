"""Phase 9 M5-F: numeric-verifier node tests.

Every pass/fail test supplies a real ``composite`` so the verifier reaches the
actual matching path (an empty result pack short-circuits to a trivial failure).
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from backend.agents.graph_state import GraphState
from backend.agents.nodes.numeric_verifier import (
    MAX_REGEN_ATTEMPTS,
    _extract_numbers,
    make_numeric_verifier_node,
)
from backend.agents.state import (
    CompositeResult,
    ReportPack,
    ReportSection,
    RunConfig,
)


def _report_pack(
    summary: str = "Score: 0.95",
    sections: list[ReportSection] | None = None,
) -> ReportPack:
    if sections is None:
        sections = [
            ReportSection(title="Risk Summary", body_md="Score: 0.95", figures_ref=["fig: risk"])
        ]
    return ReportPack(
        sections=sections,
        summary=summary,
        disclaimers=["test disclaimer"],
        result_pack_ref="test-ref",
    )


def _composite(score: float) -> CompositeResult:
    return CompositeResult(
        score=score, weights={}, weights_version="", contributions={}, sensitivity_summary={}
    )


def _state(
    report: ReportPack | None = None,
    composite: CompositeResult | None = None,
    extra: dict[str, Any] | None = None,
) -> GraphState:
    state: GraphState = {
        "config": RunConfig(seed=1001),
        "report": report,
        "composite": composite,
        "guardrail_events": [],
        "status": "running",
    }
    if extra:
        state.update(cast(GraphState, extra))
    return state


def _verify(report: ReportPack, composite: CompositeResult | None) -> dict[str, Any]:
    node = make_numeric_verifier_node()
    return cast(dict[str, Any], node(_state(report=report, composite=composite)))


# --- Section 1: correct values pass -------------------------------------------------


def test_correct_numeric_value_passes() -> None:
    result = _verify(_report_pack(summary="Score: 0.95"), _composite(0.95))
    assert result["verification"].passed is True
    assert result["verification"].mismatches == []


def test_multiple_correct_values_pass() -> None:
    report = _report_pack(
        summary="Composite score: 0.95",
        sections=[ReportSection(title="Detail", body_md="Overall 0.95 again", figures_ref=[])],
    )
    result = _verify(report, _composite(0.95))
    assert result["verification"].passed is True


# --- Section 2: incorrect values are detected, with a real mismatch message --------


def test_incorrect_numeric_value_fails() -> None:
    result = _verify(_report_pack(summary="Score: 0.80", sections=[]), _composite(0.95))
    verification = result["verification"]
    assert verification.passed is False
    assert any("0.8" in m and "not found in result pack" in m for m in verification.mismatches)


def test_incorrect_composite_score_detected() -> None:
    result = _verify(_report_pack(summary="Composite score: 0.10", sections=[]), _composite(0.95))
    verification = result["verification"]
    assert verification.passed is False
    assert any("0.1" in m for m in verification.mismatches)


# --- Section 3/4: tolerances ---------------------------------------------------------


def test_value_within_absolute_tolerance_passes() -> None:
    # |0.953 - 0.95| = 0.003 <= ABS_TOL (0.05)
    result = _verify(_report_pack(summary="Score: 0.953", sections=[]), _composite(0.95))
    assert result["verification"].passed is True


def test_value_within_relative_tolerance_passes_beyond_absolute() -> None:
    # |200.5 - 200| = 0.5 > ABS_TOL, but relative error 0.25% <= REL_TOL (0.5%)
    result = _verify(_report_pack(summary="Score: 200.5", sections=[]), _composite(200.0))
    assert result["verification"].passed is True


def test_value_outside_relative_tolerance_fails() -> None:
    # |202 - 200| = 2 > ABS_TOL and relative error 1% > REL_TOL
    result = _verify(_report_pack(summary="Score: 202", sections=[]), _composite(200.0))
    assert result["verification"].passed is False


def test_value_outside_absolute_tolerance_near_zero_fails() -> None:
    result = _verify(_report_pack(summary="Score: 0.20", sections=[]), _composite(0.0))
    assert result["verification"].passed is False


def test_zero_pack_value_accepts_small_absolute_error() -> None:
    result = _verify(_report_pack(summary="Score: 0.04", sections=[]), _composite(0.0))
    assert result["verification"].passed is True


# --- Section 5/6: missing data handled safely ---------------------------------------


def test_number_absent_from_pack_is_reported() -> None:
    result = _verify(_report_pack(summary="Metric X: 12.5", sections=[]), _composite(0.95))
    verification = result["verification"]
    assert verification.passed is False
    assert any("not found in result pack" in m for m in verification.mismatches)


def test_empty_result_pack_is_reported_as_degraded() -> None:
    result = _verify(_report_pack(summary="Score: 0.95"), None)
    verification = result["verification"]
    assert verification.passed is False
    assert verification.mismatches == ["empty result pack"]
    assert verification.attempts == 0
    events = result["guardrail_events"]
    assert any(e.rule == "numeric_verifier" and e.action == "skipped" for e in events)


def test_missing_report_returns_failed_verification() -> None:
    node = make_numeric_verifier_node()
    result = node(_state(report=None))
    assert result["verification"].passed is False
    assert result["verification"].mismatches == ["no report to verify"]
    assert result["verification"].attempts == 0


def test_failed_run_is_not_verified() -> None:
    node = make_numeric_verifier_node()
    state = _state(report=_report_pack(), composite=_composite(0.95))
    state["status"] = "failed"
    result = node(state)
    assert "verification" not in result


# --- Section 7: result propagation and ownership -------------------------------------


def test_failed_verification_records_single_attempt() -> None:
    result = _verify(_report_pack(summary="Score: 1.05", sections=[]), _composite(0.95))
    assert result["verification"].passed is False
    assert result["verification"].attempts == 1


def test_passing_verification_writes_only_owned_channels() -> None:
    result = _verify(_report_pack(summary="Score: 0.95"), _composite(0.95))
    assert set(result) == {"verification", "guardrail_events"}
    assert result["verification"].passed is True


# --- Section 8: audit integrity (real path, composite supplied) ----------------------


def test_verification_audit_sequence() -> None:
    node = make_numeric_verifier_node()
    state = _state(report=_report_pack(summary="Score: 0.95"), composite=_composite(0.95))
    events = node(state)["guardrail_events"]
    assert [e.seq for e in events] == [0, 1]
    assert [e.rule for e in events] == ["node_execution", "numeric_verifier"]
    assert events[1].action == "executed"
    assert events[1].severity == "info"


def test_mismatch_audit_event_is_blocking() -> None:
    node = make_numeric_verifier_node()
    state = _state(
        report=_report_pack(summary="Score: 0.50", sections=[]), composite=_composite(0.95)
    )
    events = node(state)["guardrail_events"]
    assert events[1].rule == "numeric_verifier"
    assert events[1].action == "mismatch"
    assert events[1].severity == "block"


# --- Tokenizer: identifiers are not claims; real claims keep their units ---------------
# (The first two tests were strict xfails pinning the Phase D defects.)


def test_identifier_digits_are_not_numeric_claims() -> None:
    text = "Apply MIT-DSCR-002 per rule dscr_below_1_2."
    assert [value for value, _ in _extract_numbers(text)] == []


@pytest.mark.parametrize(
    "text",
    [
        "weights version 1.1.0",
        "seed_1001 and stress_seed_1005",
        "model v2 and the 3rd period",
        "rule interest_coverage_below_1_5",
        "MIT-COVERAGE-003",
        "sha256:1198b561f7",
    ],
)
def test_codes_versions_and_ids_yield_no_claims(text: str) -> None:
    assert _extract_numbers(text) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Composite risk score: 42.48.", [(42.48, "")]),
        ("credit=7.10; macro=7.86", [(7.10, ""), (7.86, "")]),
        ("revenue fell -10.5% over 12 months", [(-10.5, "%"), (12.0, "months")]),
        ("rate +2 pp", [(2.0, "pp")]),
        ("cash of $5M and ₹3", [(5.0, "M"), (3.0, "₹")]),
        ("12 KPI deltas; 2 breach(es)", [(12.0, ""), (2.0, "")]),
        ("(confidence 0.75).", [(0.75, "")]),
    ],
)
def test_standalone_claims_are_extracted(text: str, expected: list[tuple[float, str]]) -> None:
    assert _extract_numbers(text) == expected


def test_mismatch_message_is_readable() -> None:
    result = _verify(_report_pack(summary="Score: 0.50%", sections=[]), _composite(0.95))
    assert "number 0.5% not found in result pack" in result["verification"].mismatches


# --- Escalation: a failed or impossible verification is never silently shipped ------


def test_failed_verification_escalates_to_needs_review() -> None:
    result = _verify(_report_pack(summary="Score: 0.50", sections=[]), _composite(0.95))
    assert result["verification"].attempts <= MAX_REGEN_ATTEMPTS
    assert result["verification"].attempts == 1
    assert result.get("status") == "needs_review"


def test_passed_verification_does_not_touch_status() -> None:
    result = _verify(_report_pack(summary="Score: 0.95", sections=[]), _composite(0.95))
    assert result["verification"].passed is True
    assert "status" not in result


def test_missing_report_escalates_to_needs_review() -> None:
    node = make_numeric_verifier_node()
    result = cast(dict[str, Any], node(_state(report=None, composite=_composite(0.95))))
    assert result["verification"].passed is False
    assert result.get("status") == "needs_review"


def test_empty_result_pack_escalates_to_needs_review() -> None:
    result = _verify(_report_pack(summary="Score: 0.95"), None)
    assert result["verification"].mismatches == ["empty result pack"]
    assert result.get("status") == "needs_review"


def test_failed_run_is_left_untouched() -> None:
    node = make_numeric_verifier_node()
    state = _state(report=_report_pack(summary="Score: 0.50"), composite=_composite(0.95))
    state["status"] = "failed"
    result = cast(dict[str, Any], node(state))
    assert set(result) == {"guardrail_events"}


def test_stress_and_mitigation_counts_are_in_the_pack() -> None:
    from backend.agents.nodes.numeric_verifier import _build_result_pack
    from backend.agents.state import Mitigation, StressComparison

    comparison = StressComparison(
        deltas={"revenue.trough": -0.1, "ebitda.end": -0.2, "cash.end": 0.3},
        breaches=["dscr_below_1_2", "interest_coverage_below_1_5"],
        waterfall=[],
    )
    mitigation = Mitigation(
        risk_addressed="dscr",
        library_id="MIT-DSCR-002",
        action="restructure",
        expected_effect="",
        assumptions=[],
        trade_offs=[],
        confidence=0.75,
    )
    pack = _build_result_pack(
        _state(
            composite=_composite(0.95),
            extra={"stress_comparison": comparison, "mitigations": [mitigation]},
        )
    )
    assert pack["stress.deltas.count"] == 3.0
    assert pack["stress.breaches.count"] == 2.0
    assert pack["mitigations.count"] == 1.0
