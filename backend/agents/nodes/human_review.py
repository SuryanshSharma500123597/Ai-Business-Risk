"""Guardrail 11: human-review triggers, evaluated by the orchestration graph's ``finalize`` node.

Master specification section 24, guardrail 11: a run is flagged for human review when

- the composite risk score is **above 85**;
- **three or more** applicable guardrail events were recorded;
- required-data coverage is **below 70%**;
- the agents disagree on a dimension's direction (**not evaluable**, see below).

``finalize`` is the one node every terminal path goes through (the scenario path via
``numeric_verifier``, the no-scenario path straight from ``supervisor_gate``), so evaluating here
covers both paths before the run ends. The deterministic risk engine is never consulted again and
nothing here changes a score: the node only reads committed state and decides the terminal status.

Definitions (frozen by this module, tested):

- **Applicable guardrail event:** a recorded event with severity ``degrade`` or ``block`` (something
  was skipped, degraded or refused). ``info`` events are ordinary outcomes and are not violations;
  the ``node_execution`` lifecycle events are never counted, and neither are this guardrail's own
  ``human_review`` events. Events are unique by ``seq``, so none is counted twice.
- **One cause, one event:** when no scenario was committed (denied by validation, translation
  unavailable, or cancelled by the user), the stress engine, mitigation and report nodes
  necessarily skip or degrade. Those events are consequences of the scenario-stage event that is
  already counted, so they are not counted again (``DOWNSTREAM_OF_MISSING_SCENARIO``). With a
  committed scenario every one of them counts.
- **Coverage:** the same figure and the same 70% threshold as the data-coverage gate
  (``COVERAGE_GATE_PCT``). A run below it is already ``failed`` by that gate; this guardrail then
  records the trigger for the trace but never changes ``failed`` into anything else.
- **Agent disagreement:** *not evaluable*. Findings carry free-text narratives and a severity
  label, but no structured per-dimension direction, and no disagreement measure is invented from
  narrative text. Every review event says so, and the trigger can never fire until structured
  direction data exists.

Outcome:

- no trigger: nothing is recorded beyond the node's lifecycle event, and the status is as before
  (``completed``, or the ``failed``/``needs_review`` the run already had);
- one or more triggers: exactly one ``human_review`` event lists every trigger and its values; a
  ``completed`` run becomes ``needs_review``; ``needs_review`` stays (the verifier may already have
  set it, and it is not recorded twice); ``failed`` stays ``failed``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from backend.agents.graph_state import GraphState
from backend.agents.state import GuardrailEvent
from backend.data_engine.contracts import COVERAGE_GATE_PCT

NODE = "finalize"
RULE = "human_review"

#: Spec thresholds (master specification section 24, guardrail 11): composite *above* 85,
#: *three or more* applicable events, coverage *below* the 70% gate.
COMPOSITE_REVIEW_THRESHOLD = 85.0
EVENT_COUNT_REVIEW_THRESHOLD = 3

TRIGGER_COMPOSITE = "composite_score_above_85"
TRIGGER_EVENTS = "guardrail_events_3_or_more"
TRIGGER_COVERAGE = "coverage_below_70"
AGENT_DISAGREEMENT_NOTE = (
    "agent disagreement not evaluable (agents report no structured per-dimension direction)"
)

#: Only these severities mark an event as a guardrail event worth counting.
APPLICABLE_SEVERITIES = frozenset({"degrade", "block"})
#: Never counted: lifecycle records, and this guardrail's own review event.
EXCLUDED_RULES = frozenset({"node_execution", RULE})
#: Nodes that can only skip or degrade because no scenario was committed: their events repeat the
#: cause (already recorded by the scenario stage) and are counted only when a scenario exists.
DOWNSTREAM_OF_MISSING_SCENARIO = frozenset({"stress_engine", "mitigation", "report"})


@dataclass(frozen=True)
class ReviewTrigger:
    code: str
    detail: str


@dataclass(frozen=True)
class ReviewDecision:
    triggers: tuple[ReviewTrigger, ...]
    applicable_event_count: int
    #: Always ``"not_evaluable"``: there is no structured direction data to compare.
    agent_disagreement: str = "not_evaluable"

    @property
    def required(self) -> bool:
        return bool(self.triggers)

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(t.code for t in self.triggers)


def applicable_events(
    events: Iterable[GuardrailEvent], *, scenario_committed: bool = True
) -> list[GuardrailEvent]:
    """The guardrail events that count towards the trigger (unique by ``seq``).

    ``scenario_committed=False`` additionally drops the events that merely follow from the missing
    scenario (see the module docstring), so one cause is never counted several times.
    """
    seen: set[int] = set()
    counted: list[GuardrailEvent] = []
    for event in events:
        if event.seq in seen:
            continue
        seen.add(event.seq)
        if event.rule in EXCLUDED_RULES or event.severity not in APPLICABLE_SEVERITIES:
            continue
        if not scenario_committed and event.rule in DOWNSTREAM_OF_MISSING_SCENARIO:
            continue
        counted.append(event)
    return counted


def evaluate_human_review(state: GraphState) -> ReviewDecision:
    """Evaluate the guardrail-11 triggers against committed state (pure; changes nothing)."""
    triggers: list[ReviewTrigger] = []

    composite = state.get("composite")
    if composite is not None and composite.score > COMPOSITE_REVIEW_THRESHOLD:
        triggers.append(
            ReviewTrigger(
                TRIGGER_COMPOSITE,
                f"composite score {composite.score:.2f} is above {COMPOSITE_REVIEW_THRESHOLD:g}",
            )
        )

    counted = applicable_events(
        state.get("guardrail_events") or [], scenario_committed=state.get("scenario") is not None
    )
    if len(counted) >= EVENT_COUNT_REVIEW_THRESHOLD:
        names = ", ".join(f"{e.rule}/{e.action}" for e in counted)
        triggers.append(
            ReviewTrigger(
                TRIGGER_EVENTS,
                f"{len(counted)} guardrail events "
                f"(threshold {EVENT_COUNT_REVIEW_THRESHOLD}): {names}",
            )
        )

    data = state.get("data")
    if data is not None and data.required_pct < COVERAGE_GATE_PCT:
        triggers.append(
            ReviewTrigger(
                TRIGGER_COVERAGE,
                f"required-data coverage {data.required_pct:.1f}% is below {COVERAGE_GATE_PCT:g}%",
            )
        )

    return ReviewDecision(triggers=tuple(triggers), applicable_event_count=len(counted))


def _event_detail(decision: ReviewDecision, *, failed: bool) -> str:
    parts = [f"{t.code}: {t.detail}" for t in decision.triggers]
    text = "human review required: " + "; ".join(parts) + "; " + AGENT_DISAGREEMENT_NOTE
    if failed:
        text += "; the run had already failed, its status is unchanged"
    return text


def make_finalize_node() -> Callable[[GraphState], dict[str, Any]]:
    """The orchestration graph's terminal node: sets the final status and applies guardrail 11.

    A raw, self-auditing node (like ``numeric_verifier``): it emits its own lifecycle event plus at
    most one ``human_review`` event through the trusted system path. It writes only ``status`` and
    ``guardrail_events``, both of which ``finalize`` owns or the system manages.
    """

    def finalize(state: GraphState) -> dict[str, Any]:
        base = len(state.get("guardrail_events") or [])
        events = [
            GuardrailEvent(
                seq=base,
                rule="node_execution",
                severity="info",
                action="executed",
                detail=f"node '{NODE}' completed",
            )
        ]
        status = state.get("status")
        terminal_non_success = status in ("failed", "needs_review")
        update: dict[str, Any] = {"guardrail_events": events}
        if not terminal_non_success:
            update["status"] = "completed"  # the pre-existing finalize behaviour

        decision = evaluate_human_review(state)
        if decision.required:
            events.append(
                GuardrailEvent(
                    seq=base + 1,
                    rule=RULE,
                    severity="degrade",
                    action="human_review",
                    detail=_event_detail(decision, failed=status == "failed"),
                )
            )
            if status != "failed":
                update["status"] = "needs_review"
        return update

    return finalize
