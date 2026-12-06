"""Phase 9 M5-C: deterministic report node for the orchestration graph.

Builds reports from verified state and actual engine outputs. Assembles a
result pack from committed state (dimension_scores, composite, stress
comparison, mitigations) and generates report sections grounded in those
values — never inventing financial figures. Writes ``report`` (ReportPack) —
the channel owned by the ``report`` node per the frozen FIELD_OWNERS contract.

Raw control node (self-auditing; same convention as ``supervisor_gate`` and
the scenario nodes): emits exactly one ``node_execution`` lifecycle event plus
at most one domain event per execution, allocated contiguously against
committed state through the trusted system path.

Failure policy (frozen, no new codes):
- Missing stress/mitigation results → ``degrade`` event, report built from
  available data with explicit gaps disclosed.
- Never silently converts incomplete analysis into a successful result —
  missing or degraded data is represented honestly in the report.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.nodes.deterministic import run_ranges
from backend.agents.state import (
    GuardrailEvent,
    ReportPack,
    ReportSection,
)

_NODE = "report"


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


def _format_money(value: float | None, currency: str = "") -> str:
    if value is None:
        return "not available"
    return f"{value:,.2f} {currency}".strip()


def _format_pct(value: float | None) -> str:
    if value is None:
        return "not available"
    return f"{value:+.2%}"


def _build_result_pack(state: GraphState) -> dict[str, Any]:
    """Assemble the machine-readable result pack from committed state.

    Every number in the pack traces to an engine output; nothing is fabricated.
    """
    pack: dict[str, Any] = {}
    composite = state.get("composite")
    if composite is not None:
        pack["composite_score"] = composite.score
        pack["weights_version"] = composite.weights_version
        pack["contributions"] = dict(composite.contributions)
        found, _ = run_ranges(composite, state.get("dimension_scores") or {})
        if found is not None and found.indicators_left_out:
            pack["composite_possible_range"] = [found.low, found.high]
    comparison = state.get("stress_comparison")
    if comparison is not None:
        pack["stress_deltas"] = dict(comparison.deltas)
        pack["stress_breaches"] = list(comparison.breaches)
        pack["stress_waterfall"] = list(comparison.waterfall)
    mitigations = state.get("mitigations") or []
    pack["mitigations"] = [
        {
            "library_id": m.library_id,
            "risk_addressed": m.risk_addressed,
            "confidence": m.confidence,
        }
        for m in mitigations
    ]
    return pack


def _result_pack_ref(pack: dict[str, Any]) -> str:
    """Stable content reference for the result pack.

    A SHA-256 over the canonical JSON of the pack, so the same committed values
    always give the same reference and any change in a value changes it. (It
    replaces ``str(id(pack))``, a memory address that identified nothing.)
    """
    canonical = json.dumps(pack, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _incomplete_text(pack: dict[str, Any], composite: Any) -> str:
    if "composite_possible_range" not in pack:
        return ""
    low, high = pack["composite_possible_range"]
    return (
        f" Incomplete data: with every possible value of the indicators left out, the composite "
        f"would lie between {low:.2f} and {high:.2f}. It is not comparable with a score from "
        "complete data."
    )


def _build_sections(
    state: GraphState, pack: dict[str, Any]
) -> list[ReportSection]:
    """Build report sections from the result pack — no LLM invention."""
    sections: list[ReportSection] = []

    composite = state.get("composite")
    if composite is not None:
        sections.append(
            ReportSection(
                title="Composite Risk Score",
                body_md=(
                    f"Composite risk score: {composite.score:.2f} "
                    f"(weights version: {composite.weights_version or 'unspecified'}). "
                    "Dimension contributions: "
                    + "; ".join(
                        f"{k}={v:.2f}" for k, v in sorted(composite.contributions.items())
                    )
                    + "."
                    + _incomplete_text(pack, composite)
                ),
                figures_ref=[],
            )
        )

    comparison = state.get("stress_comparison")
    if comparison is not None:
        breach_text = (
            "No rules breached."
            if not comparison.breaches
            else "Breached rules: " + ", ".join(comparison.breaches) + "."
        )
        sections.append(
            ReportSection(
                title="Stress Test Results",
                body_md=(
                    f"Stress comparison evaluated {len(comparison.deltas)} KPI "
                    "deltas across trough and end-horizon scopes. "
                    + breach_text
                ),
                figures_ref=[],
            )
        )
    else:
        sections.append(
            ReportSection(
                title="Stress Test Results",
                body_md=(
                    "Stress test results not available: no committed stress_comparison "
                    "in state (scenario may not have been confirmed or stress engine "
                    "may have been skipped)."
                ),
                figures_ref=[],
            )
        )

    mitigations = state.get("mitigations") or []
    if mitigations:
        lines = [
            f"{len(mitigations)} mitigation candidate(s) generated from detected breaches."
        ]
        for m in mitigations:
            lines.append(
                f"- {m.library_id}: {m.action} (confidence {m.confidence:.2f}). "
                f"Assumptions: {'; '.join(m.assumptions) or 'none stated'}."
            )
        sections.append(
            ReportSection(
                title="Mitigation Analysis",
                body_md="\n".join(lines),
                figures_ref=[],
            )
        )
    else:
        sections.append(
            ReportSection(
                title="Mitigation Analysis",
                body_md=(
                    "No mitigation candidates generated: no breached rules detected, "
                    "or stress results not available."
                ),
                figures_ref=[],
            )
        )

    # Result pack reference for the numeric verifier.
    pack_ref = "; ".join(
        f"{k}={v}" for k, v in sorted(pack.items()) if isinstance(v, (int, float, str))
    )
    sections.append(
        ReportSection(
            title="Result Pack Reference",
            body_md=(
                "Machine-readable result pack: " + pack_ref
                + ". All values trace to committed engine outputs."
            ),
            figures_ref=[],
        )
    )

    sections.append(
        ReportSection(
            title="Disclaimers",
            body_md=(
                "Outputs are reproducible engineering artifacts, not financial "
                "recommendations or forecasts. Mitigation candidates are proposed "
                "interventions, not validated outcomes. Stress results show what "
                "the documented twin equations imply under the stated assumptions, "
                "not why the business behaves that way."
            ),
            figures_ref=[],
        )
    )

    return sections


def make_report_node() -> Any:
    """Build the ``report`` node (no injected dependencies)."""

    def report(state: GraphState) -> dict[str, Any]:
        events = _lifecycle(state)
        if state.get("status") == "failed":
            return {"guardrail_events": events}

        # Honest degradation: build what we can from available state.
        degraded = False
        if state.get("stress_comparison") is None:
            degraded = True
        if state.get("composite") is None:
            degraded = True

        pack = _build_result_pack(state)
        sections = _build_sections(state, pack)

        summary_parts: list[str] = []
        composite = state.get("composite")
        if composite is not None:
            summary_parts.append(f"composite score {composite.score:.2f}")
            if "composite_possible_range" in pack:
                low, high = pack["composite_possible_range"]
                summary_parts.append(f"incomplete data, possible range {low:.2f} to {high:.2f}")
        comparison = state.get("stress_comparison")
        if comparison is not None:
            summary_parts.append(f"{len(comparison.breaches)} breach(es)")
        if not summary_parts:
            summary_parts.append("partial results only")
        summary = "Risk assessment: " + "; ".join(summary_parts) + "."

        disclaimers = [
            "Outputs are reproducible engineering artifacts, not financial advice or forecasts.",
            "Mitigation candidates are proposed interventions, not validated outcomes.",
        ]
        if degraded:
            disclaimers.append(
                "Some results are degraded or unavailable due to missing upstream state."
            )

        events.append(
            _domain_event(
                state,
                rule="report",
                severity="degrade" if degraded else "info",
                action="executed",
                detail=(
                    "report built from committed state"
                    + (" (degraded: incomplete upstream data)" if degraded else "")
                ),
                seq_offset=1,
            )
        )
        return {
            "guardrail_events": events,
            "report": ReportPack(
                sections=sections,
                summary=summary,
                disclaimers=disclaimers,
                result_pack_ref=_result_pack_ref(pack),
            ),
        }

    return report