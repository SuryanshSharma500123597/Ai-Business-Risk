"""Phase 9 M5-B: deterministic mitigation-analysis node for the orchestration graph.

Connects stress-test results to mitigation candidate generation using only
deterministic calculations from committed state (no LLM invention of financial
results). Writes ``mitigations`` (list[Mitigation]) — the channel owned by the
``mitigation`` node per the frozen FIELD_OWNERS contract.

Raw control node (self-auditing; same convention as ``supervisor_gate`` and the
scenario nodes): emits exactly one ``node_execution`` lifecycle event plus at
most one domain event per execution, allocated contiguously against committed
state through the trusted system path.

Failure policy (frozen, no new codes):
- No stress results → ``degrade`` event, empty mitigations list, run continues.
- Engine unavailable / no breaches → empty mitigations list (honest: nothing
  to mitigate), run continues.
- Never fabricates financial figures; every candidate references a deterministic
  library_id and states assumptions explicitly.
"""

from __future__ import annotations

from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import GuardrailEvent, Mitigation

_NODE = "mitigation"

#: Deterministic mitigation library entries keyed by breached rule.
#: Each entry is a proposed intervention (not a validated outcome). The
#: ``expected_effect`` is a qualitative description, never a fabricated number.
_LIBRARY: dict[str, dict[str, Any]] = {
    "runway_below_6_months": {
        "library_id": "MIT-RUNWAY-001",
        "action": "Extend runway by deferring non-capex and renegotiating receivables terms.",
        "expected_effect": "Increases cash runway months; reduces funding-gap risk.",
        "assumptions": [
            "AR collection acceleration is feasible within contractual terms.",
            "Non-essential opex can be deferred without revenue impact.",
        ],
        "trade_offs": [
            "Supplier relationships may strain if payments are extended.",
            "Growth initiatives may be delayed.",
        ],
    },
    "dscr_below_1_2": {
        "library_id": "MIT-DSCR-002",
        "action": "Restructure floating-rate debt to fixed-rate or extend maturities.",
        "expected_effect": "Reduces interest expense volatility; improves DSCR.",
        "assumptions": [
            "Lender consent for restructuring is obtainable.",
            "Fixed-rate pricing is available at or below current floating rate.",
        ],
        "trade_offs": [
            "May incur restructuring fees or prepayment penalties.",
            "Longer maturities may increase total interest paid.",
        ],
    },
    "interest_coverage_below_1_5": {
        "library_id": "MIT-COVERAGE-003",
        "action": "Reduce opex or reprice revenue to restore EBITDA above interest obligations.",
        "expected_effect": "Improves interest coverage ratio; protects covenant headroom.",
        "assumptions": [
            "Opex reductions do not impair revenue-generating capacity.",
            "Revenue repricing does not trigger material churn.",
        ],
        "trade_offs": [
            "Cost-cutting may reduce operational capacity.",
            "Price increases may reduce demand.",
        ],
    },
    "cash_below_buffer": {
        "library_id": "MIT-CASH-004",
        "action": (
            "Draw on available credit facilities or inject equity to restore "
            "minimum cash buffer."
        ),
        "expected_effect": "Restores cash above the minimum buffer threshold.",
        "assumptions": [
            "Credit facility has undrawn capacity.",
            "Equity injection is available on acceptable terms.",
        ],
        "trade_offs": [
            "Drawings increase debt service obligations.",
            "Equity injection dilutes existing holders.",
        ],
    },
    "funding_gap_occurred": {
        "library_id": "MIT-FUNDING-005",
        "action": "Secure short-term bridge financing or restructure debt amortization schedule.",
        "expected_effect": "Closes funding gap months; avoids cash insolvency.",
        "assumptions": [
            "Bridge financing is available on acceptable terms.",
            "Lender agrees to amortization rescheduling.",
        ],
        "trade_offs": [
            "Bridge financing carries higher interest cost.",
            "Rescheduling may extend debt tenor.",
        ],
    },
}


def _lifecycle(state: GraphState) -> list[GuardrailEvent]:
    base = len(state.get("guardrail_events") or [])
    return [
        GuardrailEvent(
            seq=base,
            rule="node_execution",
            severity="info",
            action="executed",
            detail=f"node '{_NODE}' completed",
        )
    ]


def _domain_event(
    state: GraphState,
    *,
    rule: str,
    severity: str,
    action: str,
    detail: str,
    seq_offset: int = 1,
) -> GuardrailEvent:
    base = len(state.get("guardrail_events") or [])
    return GuardrailEvent(
        seq=base + seq_offset,
        rule=rule,
        severity=severity,
        action=action,
        detail=detail,
    )


def _candidate_for_breach(rule: str, confidence: float) -> Mitigation:
    """Build one deterministic mitigation candidate from a breached rule.

    Returns ``NONE_FOUND``-style entry when the rule has no library match —
    honest about the gap, never inventing a candidate.
    """
    entry = _LIBRARY.get(rule)
    if entry is None:
        return Mitigation(
            risk_addressed=rule,
            library_id="NONE_FOUND",
            action="No library match for this breach rule.",
            expected_effect="None quantified; no intervention proposed.",
            assumptions=[],
            trade_offs=["No deterministic intervention available from the library."],
            confidence=0.0,
        )
    return Mitigation(
        risk_addressed=rule,
        library_id=entry["library_id"],
        action=entry["action"],
        expected_effect=entry["expected_effect"],
        assumptions=list(entry["assumptions"]),
        trade_offs=list(entry["trade_offs"]),
        confidence=confidence,
    )


def make_mitigation_node() -> Any:
    """Build the ``mitigation`` node (no injected dependencies)."""

    def mitigation(state: GraphState) -> dict[str, Any]:
        events = _lifecycle(state)
        if state.get("status") == "failed":
            return {"guardrail_events": events}
        comparison = state.get("stress_comparison")
        if comparison is None:
            events.append(
                _domain_event(
                    state,
                    rule="mitigation",
                    severity="degrade",
                    action="skipped",
                    detail="no stress_comparison in state; no mitigations generated",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events, "mitigations": []}
        breaches = comparison.breaches or []
        if not breaches:
            events.append(
                _domain_event(
                    state,
                    rule="mitigation",
                    severity="info",
                    action="executed",
                    detail="no breached rules; no mitigations required",
                    seq_offset=1,
                )
            )
            return {"guardrail_events": events, "mitigations": []}
        mitigations = [_candidate_for_breach(rule, confidence=0.75) for rule in breaches]
        events.append(
            _domain_event(
                state,
                rule="mitigation",
                severity="info",
                action="executed",
                detail=(
                    f"{len(mitigations)} mitigation candidate(s) generated "
                    f"from {len(breaches)} breach(es)"
                ),
                seq_offset=1,
            )
        )
        return {"guardrail_events": events, "mitigations": mitigations}

    return mitigation