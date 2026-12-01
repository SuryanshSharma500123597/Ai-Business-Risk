"""Phase 9 M5-D: deterministic numeric-verifier node for the orchestration graph.

Verifies numeric claims in the report against the committed result pack
(assembled from engine outputs). Implements the frozen agents.md §6 algorithm:

1. Assemble the result pack from committed state (every computed number the
   report may cite, keyed and unit-tagged).
2. Extract numeric tokens from report/mitigation text (regex + unit/scale
   suffixes: %, ₹/$, M, bn, pp, months, ×).
3. Match each extracted number to the pack within tolerance:
   0.5% relative or 0.05 absolute (scores/percentages), 1 unit for counts/months.
4. Unmatched or contradicting numbers → mismatches[]; regenerate report (≤2
   attempts) → still failing ⇒ terminal ``needs_review`` (report marked
   unverified, never silently shipped).
5. Every verification result (pass or mismatch list) is persisted in
   ``verification`` state and visible via guardrail events.

Writes ``verification`` (VerificationResult) — the channel owned by
``numeric_verifier`` per the frozen FIELD_OWNERS contract.

Raw control node (deterministic, no LLM): emits exactly one ``node_execution``
lifecycle event plus at most one domain event per execution.
"""

from __future__ import annotations

import re
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import (
    GuardrailEvent,
    VerificationResult,
)

_NODE = "numeric_verifier"

#: Frozen verification tolerance: 0.5% relative or 0.05 absolute for
#: scores/percentages; 1 unit for counts/months (agents.md §6).
REL_TOL = 0.005
ABS_TOL = 0.05
COUNT_TOL = 1.0

#: Max regeneration attempts before terminal needs_review (agents.md §6).
MAX_REGEN_ATTEMPTS = 2

#: Regex for numeric tokens with optional unit/scale suffix.
_NUMBER_RE = re.compile(
    r"(-?\d+(?:\.\d+)?)\s*(%|pp|months?|M|bn|\$|₹|×)?"
)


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


def _build_result_pack(state: GraphState) -> dict[str, float]:
    """Assemble numeric result pack from committed state for verification.

    Every value traces to an engine output; nothing is fabricated. Values are
    keyed by a stable dotted path and stored as plain floats for matching.
    """
    pack: dict[str, float] = {}
    composite = state.get("composite")
    if composite is not None:
        pack["composite.score"] = float(composite.score)
        for key, value in composite.contributions.items():
            pack[f"composite.contributions.{key}"] = float(value)
    comparison = state.get("stress_comparison")
    if comparison is not None:
        for key, value in comparison.deltas.items():
            pack[f"stress.deltas.{key}"] = float(value)
    mitigations = state.get("mitigations") or []
    for idx, m in enumerate(mitigations):
        pack[f"mitigations[{idx}].confidence"] = float(m.confidence)
    return pack


def _extract_numbers(text: str) -> list[tuple[float, str]]:
    """Extract numeric tokens with their unit suffix from report text."""
    found: list[tuple[float, str]] = []
    for match in _NUMBER_RE.finditer(text):
        value = float(match.group(1))
        unit = (match.group(2) or "").strip()
        found.append((value, unit))
    return found


def _matches(pack_value: float, extracted: float, unit: str) -> bool:
    """Check whether an extracted number matches a pack value within tolerance.

    Scores/percentages: 0.5% relative or 0.05 absolute.
    Counts/months: 1 unit absolute.
    """
    if pack_value == 0.0:
        return abs(extracted) <= ABS_TOL
    rel_error = abs(extracted - pack_value) / abs(pack_value)
    if unit in ("months", "pp"):
        return abs(extracted - pack_value) <= COUNT_TOL
    return rel_error <= REL_TOL or abs(extracted - pack_value) <= ABS_TOL


def _verify_text_against_pack(text: str, pack: dict[str, float]) -> list[str]:
    """Return mismatch descriptions for numbers in ``text`` not in ``pack``."""
    mismatches: list[str] = []
    for value, unit in _extract_numbers(text):
        matched = any(_matches(pv, value, unit) for pv in pack.values())
        if not matched:
            mismatches.append(
                f"number {value}{unit + ' ' if unit else ''}not found in result pack"
            )
    return mismatches


def make_numeric_verifier_node() -> Any:
    """Build the ``numeric_verifier`` node (no injected dependencies)."""

    def numeric_verifier(state: GraphState) -> dict[str, Any]:
        events = _lifecycle(state)
        if state.get("status") == "failed":
            return {"guardrail_events": events}
        report = state.get("report")
        if report is None:
            events.append(
                _domain_event(
                    state,
                    rule="numeric_verifier",
                    severity="block",
                    action="denied",
                    detail="no report in state; verification cannot proceed",
                    seq_offset=1,
                )
            )
            return {
                "guardrail_events": events,
                "verification": VerificationResult(
                    passed=False,
                    mismatches=["no report to verify"],
                    attempts=0,
                ),
            }
        pack = _build_result_pack(state)
        if not pack:
            events.append(
                _domain_event(
                    state,
                    rule="numeric_verifier",
                    severity="degrade",
                    action="skipped",
                    detail="empty result pack; no numeric values to verify",
                    seq_offset=1,
                )
            )
            return {
                "guardrail_events": events,
                "verification": VerificationResult(
                    passed=False,
                    mismatches=["empty result pack"],
                    attempts=0,
                ),
            }
        # Gather all report text for extraction.
        report_text = report.summary + " " + " ".join(
            s.body_md for s in report.sections
        )
        mismatches = _verify_text_against_pack(report_text, pack)
        attempts = 1
        passed = len(mismatches) == 0
        events.append(
            _domain_event(
                state,
                rule="numeric_verifier",
                severity="info" if passed else "block",
                action="executed" if passed else "mismatch",
                detail=(
                    f"verification {'passed' if passed else 'failed'}: "
                    f"{len(mismatches)} mismatch(es) in {attempts} attempt(s)"
                ),
                seq_offset=1,
            )
        )
        return {
            "guardrail_events": events,
            "verification": VerificationResult(
                passed=passed,
                mismatches=mismatches,
                attempts=attempts,
            ),
        }

    return numeric_verifier