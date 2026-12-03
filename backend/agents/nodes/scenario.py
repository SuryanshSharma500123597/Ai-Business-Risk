"""Phase 9 M4-C1: scenario translation + deterministic bounds guardrail nodes.

Scope: the C1 node foundations, the C3 ``scenario_confirm`` interrupt inside
the translator (pause/resume contract documented next to
``confirmation_payload``), and ``route_after_bounds`` (enforces a bounds
``block``). No persistence.

- ``scenario_translator`` reads ``config.scenario_request`` (never the
  supervisor's plan — the frozen agents.md §3 contract): a ``params`` request
  validates directly through the frozen scenario engine with no LLM call; a
  ``text`` request is translated via the existing ``ChatModel`` protocol and
  strictly parsed against the frozen ``TranslationCandidate`` receiving dock;
  a ``none`` request produces no scenario at all.
- ``guardrail_scenario_bounds`` re-derives the engine's canonical answer for a
  committed scenario and compares (defense in depth). Clamp/reject semantics
  belong to ``backend.simulation.scenarios`` and are never re-implemented
  here; no stress/simulation execution exists in this module.

Commit semantics: validation and the ``scenario`` channel write are atomic
within the translator step — the engine call must succeed before anything
reaches the channel, so no unvalidated payload can ever be committed, and
degraded/blocked outcomes commit nothing.

Audit conventions (mirrors ``supervisor_gate`` in orchestration.py): both
nodes are **raw** control nodes. The ``guarded_node`` wrapper strips any
node-supplied ``guardrail_events``, so nodes that must record domain audit
records are added to the graph directly and allocate ``seq`` contiguously
against committed state through the same trusted system path — exactly one
``node_execution`` lifecycle event per execution, followed by at most one
domain event. C2 wiring must therefore add these two nodes raw, exactly as
it adds ``supervisor_gate`` (business nodes wrapped by ``guarded_node`` can
never write these fields).

Approved failure policy (M4 plan decisions):

- provider failure or malformed output after the bounded retry → no scenario,
  one ``degrade`` audit event, deterministic analysis unaffected;
- deterministic validation failure after the bounded retry → no scenario,
  one ``block`` audit event, deterministic analysis unaffected;
- fatal invariant errors (any ``AppError`` outside the two validation codes)
  propagate unchanged.

Bounded retry mirrors the M2 ``_MAX_OUTPUT_RETRIES`` convention: an initial
attempt plus 2 retries (3 model calls maximum) on one shared budget across
malformed and validation failures; the terminal failure's class decides the
event severity. Provider unavailability is hard and non-retryable (the
``ProviderUnavailable`` contract), and a ``params`` request has no provider
at all, so its deterministic failure blocks on the first attempt.
"""

from __future__ import annotations

import json
from typing import Any, Literal, NamedTuple
from uuid import UUID

from langgraph.types import interrupt
from pydantic import ValidationError

from backend.agents import prompts
from backend.agents.graph_state import GraphState
from backend.agents.llm import ChatModel, ProviderUnavailable, model_label
from backend.agents.state import (
    GuardrailEvent,
    RunConfig,
    ScenarioRequest,
    ValidatedScenario,
)
from backend.core.errors import AppError, ErrorCode
from backend.simulation.scenarios import (
    ScenarioConfirmationStatus,
    ScenarioOrigin,
    TranslationCandidate,
    validate_candidate,
    validate_params,
)
from backend.simulation.scenarios import (
    ValidatedScenario as EngineValidatedScenario,
)
from backend.simulation.scenarios import confirm as confirm_scenario

#: Frozen node names (agents.md §2 topology; ``scenario_translator`` is also
#: the ``FIELD_OWNERS`` entry for the ``scenario`` field).
_TRANSLATOR_NODE = "scenario_translator"
_BOUNDS_NODE = "guardrail_scenario_bounds"

#: M2 convention (orchestration.py): initial attempt + 2 retries before the
#: safe degraded/blocked outcome.
_MAX_OUTPUT_RETRIES = 2

#: The only engine failure codes meaning "candidate rejected". Any other
#: ``AppError`` is a fatal invariant and propagates.
_VALIDATION_CODES = frozenset({ErrorCode.VALIDATION_ERROR, ErrorCode.SCENARIO_OUT_OF_BOUNDS})

#: Free-form ``GuardrailEvent.severity`` values used by this module stay
#: inside the frozen Literal ({"info", "degrade", "block"}).
DomainSeverity = Literal["info", "degrade", "block"]


class _Domain(NamedTuple):
    """One domain audit record; ``seq`` is assigned by the emitting node."""

    rule: str
    severity: DomainSeverity
    action: str
    detail: str
    #: Engine error code behind a ``block`` (e.g. SCENARIO_OUT_OF_BOUNDS); not audited.
    code: str | None = None


# --- raw-node audit helpers (supervisor_gate pattern) ----------------------


def _lifecycle(state: GraphState, node_name: str) -> list[GuardrailEvent]:
    """Single ``node_execution`` event allocated at the committed base."""
    base = len(state.get("guardrail_events") or [])
    return [
        GuardrailEvent(
            seq=base,
            rule="node_execution",
            severity="info",
            action="executed",
            detail=f"node '{node_name}' completed",
        )
    ]


def _domain_event(state: GraphState, domain: _Domain) -> GuardrailEvent:
    """The one permitted domain record, contiguous after the lifecycle event."""
    base = len(state.get("guardrail_events") or [])
    return GuardrailEvent(
        seq=base + 1,
        rule=domain.rule,
        severity=domain.severity,
        action=domain.action,
        detail=domain.detail,
    )


# --- translation helpers ---------------------------------------------------


def _config(state: GraphState) -> RunConfig:
    return state.get("config") or RunConfig()


def _parse_json_object(text: str) -> dict[str, Any]:
    """Parse the first JSON object in ``text`` (tolerates code-fenced output).

    Mirrors ``orchestration._parse_json_object`` (same layer; deliberately
    duplicated rather than imported across module-private names).
    """
    stripped = text.strip()
    try:
        obj = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("no JSON object in model output") from None
        obj = json.loads(stripped[start : end + 1])
    if not isinstance(obj, dict):
        raise ValueError("model output is not a JSON object")
    return obj


def _parse_candidate(text: str, *, source_text: str, model: str) -> TranslationCandidate:
    """Strict parse into the frozen dock (``extra="forbid"`` everywhere)."""
    obj = _parse_json_object(text)
    parsed = TranslationCandidate.model_validate(obj)
    return TranslationCandidate(
        candidate=parsed.candidate,
        mapping_notes=list(parsed.mapping_notes),
        source_text=source_text,
        model=model,
    )


def _to_state_scenario(validated: EngineValidatedScenario) -> ValidatedScenario:
    """Map the engine result onto the frozen state contract (agents.md §3:
    ``{params, provenance, mapping_notes}``). The engine's confirmation status
    and clamp audit are intentionally not part of the frozen state schema —
    confirmation is required iff ``provenance == "ai"`` (api.md FD-3).
    """
    return ValidatedScenario(
        params=validated.params.model_dump(),
        provenance=validated.origin.value,
        mapping_notes=list(validated.mapping_notes),
    )


def _rejected(exc: AppError, *, after_retries: bool) -> _Domain:
    """Sanitized ``block`` record: error code only, never raw values."""
    suffix = " after bounded retries" if after_retries else ""
    return _Domain(
        rule="scenario_validation",
        severity="block",
        action="denied",
        detail=f"scenario validation failed{suffix} ({exc.code}); no scenario committed",
        code=exc.code,
    )


def _run_params(
    request: ScenarioRequest,
) -> tuple[EngineValidatedScenario | None, _Domain | None]:
    """Deterministic ``params`` request — no LLM, single bounded attempt.

    A structured payload has no provider to retry against, so its
    deterministic rejection blocks on the first attempt (same approved
    outcome: no scenario + ``block`` event).
    """
    raw = request.params
    if raw is None:
        return None, _Domain(
            rule="scenario_translation",
            severity="degrade",
            action="degraded",
            detail="scenario request 'params' payload missing; translation skipped",
        )
    try:
        validated = validate_params(
            raw,
            origin=ScenarioOrigin.FORM,
            mapping_notes=[],
            source_text="",
            model="",
        )
    except AppError as exc:
        if exc.code not in _VALIDATION_CODES:
            raise
        return None, _rejected(exc, after_retries=False)
    return validated, None


def _run_text(
    request: ScenarioRequest, model: ChatModel
) -> tuple[EngineValidatedScenario | None, _Domain | None]:
    """Model-mediated translation with the frozen bounded-retry budget."""
    source_text = request.text or ""
    system = prompts.scenario_translator_system()
    user = prompts.scenario_translator_user(text=source_text)
    model_id = model_label(model)  # the provider model's class, never the instrumentation
    attempts = 0
    while True:
        attempts += 1
        try:
            text = model.complete(system=system, user=user)
        except ProviderUnavailable:
            return None, _Domain(
                rule="scenario_translation",
                severity="degrade",
                action="degraded",
                detail="scenario translation degraded: provider unavailable",
            )
        try:
            candidate = _parse_candidate(text, source_text=source_text, model=model_id)
        except (ValueError, KeyError, TypeError, ValidationError):
            if attempts > _MAX_OUTPUT_RETRIES:
                return None, _Domain(
                    rule="scenario_translation",
                    severity="degrade",
                    action="degraded",
                    detail="scenario translation degraded: malformed output after retries",
                )
            continue
        try:
            return validate_candidate(candidate), None
        except AppError as exc:
            if exc.code not in _VALIDATION_CODES:
                raise
            if attempts > _MAX_OUTPUT_RETRIES:
                return None, _rejected(exc, after_retries=True)
            continue


class TextTranslation(NamedTuple):
    """Outcome of translating free text into a validated AI scenario (no graph)."""

    validated: EngineValidatedScenario | None
    #: ``None`` on success; otherwise ``"unavailable"`` (provider unavailable or
    #: malformed output after the bounded retries) or ``"rejected"`` (the candidate
    #: failed deterministic validation after the bounded retries).
    failure: Literal["unavailable", "rejected"] | None
    detail: str
    code: str | None


def translate_text(text: str, model: ChatModel) -> TextTranslation:
    """Translate ``text`` with the same bounded retries and validation as the node.

    Used for scenarios added to an existing analysis (M8 P1): no graph runs, so
    there is no interrupt; an AI-origin result is ``awaiting_confirmation`` and
    must be confirmed explicitly before use.
    """
    validated, domain = _run_text(ScenarioRequest(kind="text", text=text), model)
    if validated is not None:
        return TextTranslation(validated, None, "", None)
    if domain is None:  # pragma: no cover - _run_text returns exactly one of the two
        raise RuntimeError("translation returned neither a scenario nor a reason")
    failure: Literal["unavailable", "rejected"] = (
        "rejected" if domain.severity == "block" else "unavailable"
    )
    return TextTranslation(None, failure, domain.detail, domain.code)


# --- nodes -----------------------------------------------------------------


def make_scenario_translator_node(model: ChatModel | None) -> Any:
    """Build the raw ``scenario_translator`` node bound to ``model``.

    Reads ``config``/``status``/``guardrail_events``; writes only
    ``guardrail_events`` and, on success, ``scenario`` (the node is the frozen
    ``FIELD_OWNERS`` entry for that field).
    """
    # Candidates shown at a pending interrupt, keyed by (run_id, request text), so
    # that the resumed execution does not call the model again. It lives and dies
    # with this node, as the in-memory checkpoint of a paused run does.
    pending: dict[tuple[UUID, str], EngineValidatedScenario] = {}

    def scenario_translator(state: GraphState) -> dict[str, Any]:
        events = _lifecycle(state, _TRANSLATOR_NODE)
        if state.get("status") == "failed":
            return {"guardrail_events": events}
        request = _config(state).scenario_request
        run_id = state.get("run_id")
        key = (run_id, request.text) if run_id is not None and request.text else None
        if request.kind == "none":
            return {"guardrail_events": events}
        if request.kind == "params":
            validated, domain = _run_params(request)
        elif not request.text:
            validated, domain = None, _Domain(
                rule="scenario_translation",
                severity="degrade",
                action="degraded",
                detail="scenario request text missing; translation skipped",
            )
        elif key is not None and key in pending:
            validated, domain = pending[key], None  # resume: reuse the shown candidate
        elif model is None:
            validated, domain = None, _Domain(
                rule="scenario_translation",
                severity="degrade",
                action="degraded",
                detail="scenario translation degraded: no LLM configured",
            )
        else:
            validated, domain = _run_text(request, model)
        if domain is not None:
            events.append(_domain_event(state, domain))
        if validated is None:
            return {"guardrail_events": events}
        # C3: AI-origin candidates are awaiting confirmation -- interrupt before
        # committing to state.scenario. Form/preset requests validate directly
        # (VALIDATED) and never interrupt. See ``confirmation_payload`` and
        # ``parse_confirmation`` for the pause/resume contract.
        if (
            validated.confirmation_status
            is ScenarioConfirmationStatus.AWAITING_CONFIRMATION
        ):
            if key is not None:
                pending[key] = validated
            decision = parse_confirmation(interrupt(confirmation_payload(validated)))
            if key is not None:
                pending.pop(key, None)  # only once the decision is accepted
            if decision.action == "cancel":
                events.append(
                    _domain_event(
                        state,
                        _Domain(
                            rule="scenario_confirm",
                            severity="info",
                            action="cancelled",
                            detail="scenario cancelled; not committed to run state",
                        ),
                    )
                )
                return {"guardrail_events": events}
            committed, domain = _commit_confirmed(validated, decision)
            events.append(_domain_event(state, domain))
            if committed is None:
                return {"guardrail_events": events}
            validated = committed
        return {"guardrail_events": events, "scenario": _to_state_scenario(validated)}

    return scenario_translator


# --- scenario_confirm pause / resume contract --------------------------------
#
# LangGraph resumes an interrupted node by re-executing it from the top. The
# translator keeps the candidate it showed while the run is paused and reuses it
# on resume, so the model is not called again and a provider failure, malformed
# output or an exhausted token budget at that point cannot drop the confirmed
# scenario. Failures BEFORE a candidate exists are unaffected. What gets
# committed is what the human confirmed: the interrupt payload shows the
# validated candidate, and a confirmation must echo the params being confirmed.
# Those params are re-validated deterministically (``validate_params`` + engine
# ``confirm``) and committed with ``provenance="ai"``. The kept candidate is
# per-process, like the in-memory checkpoint; a durable checkpointer would need
# it stored durably too.

#: Interrupt payload ``type`` (the frozen interrupt name, agents.md §2).
CONFIRM_INTERRUPT = "scenario_confirm"


class ConfirmationDecision(NamedTuple):
    """A parsed resume value for the ``scenario_confirm`` interrupt."""

    action: Literal["confirm", "cancel"]
    params: dict[str, Any] | None = None
    mapping_notes: list[str] | None = None


def confirmation_payload(validated: EngineValidatedScenario) -> dict[str, Any]:
    """What the human is asked to confirm: the bounded, validated candidate."""
    return {
        "type": CONFIRM_INTERRUPT,
        "params": validated.params.model_dump(mode="json"),
        "provenance": validated.origin.value,
        "mapping_notes": list(validated.mapping_notes),
        "clamped": list(validated.clamped),
    }


def parse_confirmation(value: Any) -> ConfirmationDecision:
    """Parse a ``Command(resume=...)`` value; anything malformed raises ``ValueError``.

    Accepted: ``"cancel"``, ``{"decision": "cancel"}``, or
    ``{"decision": "confirm", "params": {...}}`` with optional
    ``"mapping_notes": [str, ...]``. A bare ``"confirm"`` is rejected because
    it does not say WHICH scenario was confirmed (see the contract above).
    """
    if value == "cancel" or value == {"decision": "cancel"}:
        return ConfirmationDecision("cancel")
    if value == "confirm":
        raise ValueError(
            "scenario_confirm resume must echo the confirmed params: "
            "{'decision': 'confirm', 'params': {...}}"
        )
    if (
        isinstance(value, dict)
        and value.get("decision") == "confirm"
        and isinstance(value.get("params"), dict)
        and set(value) <= {"decision", "params", "mapping_notes"}
    ):
        notes = value.get("mapping_notes")
        if notes is not None and not (
            isinstance(notes, list) and all(isinstance(n, str) for n in notes)
        ):
            raise ValueError("scenario_confirm 'mapping_notes' must be a list of strings")
        return ConfirmationDecision("confirm", dict(value["params"]), notes)
    raise ValueError(f"unexpected scenario_confirm resume value: {value!r}")


def _commit_confirmed(
    candidate: EngineValidatedScenario, decision: ConfirmationDecision
) -> tuple[EngineValidatedScenario | None, _Domain]:
    """Validate and confirm the human-confirmed params (whatever the candidate showed)."""
    if decision.params is None:
        raise ValueError("a 'confirm' decision must carry params")
    same_as_candidate = decision.params == candidate.params.model_dump(mode="json")
    if decision.mapping_notes is not None:
        notes = decision.mapping_notes
    else:
        # Notes describe a translation; keep them only if they describe these params.
        notes = list(candidate.mapping_notes) if same_as_candidate else []
    try:
        unconfirmed = validate_params(
            decision.params,
            origin=ScenarioOrigin.AI,
            mapping_notes=notes,
            source_text=candidate.provenance.source_text,
            model=candidate.provenance.model,
        )
        committed = confirm_scenario(unconfirmed)
    except AppError as exc:
        if exc.code not in _VALIDATION_CODES:
            raise
        return None, _Domain(
            rule="scenario_confirm",
            severity="block",
            action="denied",
            detail=f"confirmed scenario failed validation ({exc.code}); no scenario committed",
        )
    detail = "confirmed scenario committed"
    if not same_as_candidate:
        detail += " (differs from the translated candidate; the confirmed params were used)"
    return committed, _Domain(
        rule="scenario_confirm", severity="info", action="confirmed", detail=detail
    )


def guardrail_scenario_bounds(state: GraphState) -> dict[str, Any]:
    """Deterministic bounds re-check on the committed scenario (agents.md §2).

    Raw control node (audit semantics as in the module docstring). Writes no
    state field except ``guardrail_events`` — ``scenario`` is owned by
    ``scenario_translator``, so a failed re-check is reported for the C2
    routing step, never silently rewritten here. The engine's
    ``validate_params`` performs the clamp/reject rule; this node only
    compares the engine's canonical output with what is stored (any drift or
    typed rejection is a ``block`` record).
    """
    events = _lifecycle(state, _BOUNDS_NODE)
    if state.get("status") == "failed":
        return {"guardrail_events": events}
    scenario = state.get("scenario")
    if scenario is None:
        return {"guardrail_events": events}
    try:
        revalidated = validate_params(
            scenario.params,
            origin=ScenarioOrigin(scenario.provenance),
        )
    except AppError as exc:
        if exc.code not in _VALIDATION_CODES:
            raise
        events.append(
            _domain_event(
                state,
                _Domain(
                    rule="scenario_bounds",
                    severity="block",
                    action="denied",
                    detail=f"stored scenario failed bounds revalidation ({exc.code})",
                ),
            )
        )
        return {"guardrail_events": events}
    if revalidated.params.model_dump() != scenario.params:
        events.append(
            _domain_event(
                state,
                _Domain(
                    rule="scenario_bounds",
                    severity="block",
                    action="denied",
                    detail="stored scenario params not reproducible by revalidation",
                ),
            )
        )
        return {"guardrail_events": events}
    events.append(
        _domain_event(
            state,
            _Domain(
                rule="scenario_bounds",
                severity="info",
                action="executed",
                detail="stored scenario bounds verified deterministically",
            ),
        )
    )
    return {"guardrail_events": events}


def route_after_bounds(state: GraphState) -> Literal["stress_engine", "report"]:
    """Routing after ``guardrail_scenario_bounds``: enforce its ``block``.

    The bounds node cannot clear ``scenario`` (owned by the translator), so a
    rejected scenario is still in state when it finishes. Its verdict is the
    last committed audit record: a ``scenario_bounds``/``block`` record means
    the stored scenario failed deterministic revalidation, and the run skips
    ``stress_engine`` and ``mitigation`` (never stress-testing a rejected
    scenario) and goes to ``report``, which discloses the missing stress
    results. Every other outcome, including "no scenario committed" (the
    stress node then records its own skip), proceeds to ``stress_engine``.
    """
    events = state.get("guardrail_events") or []
    last = events[-1] if events else None
    if last is not None and last.rule == "scenario_bounds" and last.severity == "block":
        return "report"
    return "stress_engine"


