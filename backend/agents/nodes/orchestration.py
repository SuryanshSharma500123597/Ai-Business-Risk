"""Phase 9 M2 orchestration nodes: supervisor, specialists, ML, and gate.

Scope (approved M2): a supervisor that plans, four sequential LLM specialists,
a deterministic Isolation-Forest ``ml_anomaly`` node, the deterministic
``aggregator`` (reused from M1b), and a bounded ``supervisor_gate``. Tools,
scenarios, stress, mitigation, reporting, persistence, and API work are
explicitly deferred to later milestones.

Determinism vs. interpretation: every financial number in this layer comes from
the frozen engines (``ml_anomaly`` via ``backend.ml_engine``; ``aggregator`` via
``backend.risk_engine``). Each specialist reports the risk engine's metric results for
its own dimensions as evidence (``nodes.specialists``); the LLM only adds optional
commentary, kept when its figures are all in that evidence. Nothing here invents a
financial figure.

Degraded policy (approved): the deterministic core is authoritative. A provider
failure or malformed output degrades the affected specialist finding
(``status="degraded"``) and the run still completes when the deterministic
core succeeds. The coverage gate / engine invariant still produce ``failed`` /
a propagating ``AppError`` respectively (M1b/M1c behaviour, unchanged).
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pandas as pd
import sklearn
from langgraph.types import Command
from pydantic import ValidationError

from backend.agents import prompts
from backend.agents.graph_state import GraphState
from backend.agents.llm import ChatModel, ProviderUnavailable
from backend.agents.nodes.specialists import build_finding, collect_evidence
from backend.agents.state import (
    AgentFinding,
    GuardrailEvent,
    MLAnomaly,
    MLFindings,
    MLRunMetadata,
    MLUnscoredPeriod,
    PlanItem,
    RunConfig,
    RunCounters,
    SHAPDriver,
    SupervisorPlan,
)
from backend.data_engine.contracts import CompanyDataset
from backend.ml_engine.contracts import FEATURE_SCHEMA_VERSION, MODEL_VERSION
from backend.ml_engine.explain import explain_flagged_period
from backend.ml_engine.features import build_feature_frame, fingerprint_frame
from backend.ml_engine.models import (
    fit_isolation_forest,
    threshold_from_expected_rate,
)
from backend.risk_engine.engine import QuantitativeRiskEngine

logger = logging.getLogger(__name__)

#: The four frozen specialists, in topology order.
SPECIALIST_AGENTS: tuple[str, ...] = ("financial", "market", "operational", "macro")

#: Operating anomaly rate for the deterministic ML node (matches the frozen
#: Phase 5 expected-rate convention 4/24).
EXPECTED_ANOMALY_RATE = 4 / 24

_MAX_OUTPUT_RETRIES = 2  # initial attempt + 2 retries before degrading


# --- small helpers ---------------------------------------------------------


def _parse_json_object(text: str) -> dict[str, Any]:
    """Parse the first JSON object in ``text`` (tolerates code-fenced output)."""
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


def _config(state: GraphState) -> RunConfig:
    return state.get("config") or RunConfig()


def _counters(state: GraphState) -> RunCounters:
    return state.get("counters") or RunCounters()


def _plan_items(state: GraphState) -> list[PlanItem]:
    plan = state.get("plan")
    return list(plan.items) if plan is not None else []


def _planned_agents(state: GraphState) -> set[str]:
    return {item.agent for item in _plan_items(state)}


def _ask_for(state: GraphState, agent: str) -> str:
    for item in _plan_items(state):
        if item.agent == agent:
            return item.ask
    return prompts.default_ask(agent)


def _period_end(period: Any) -> str:
    return str(getattr(period, "period_end", ""))


# --- supervisor ------------------------------------------------------------


def _default_plan() -> SupervisorPlan:
    return SupervisorPlan(
        items=[PlanItem(agent=agent, ask=prompts.default_ask(agent)) for agent in SPECIALIST_AGENTS]
    )


def _plan_from_model(model: ChatModel | None, state: GraphState) -> SupervisorPlan:
    if model is None:
        return _default_plan()
    cfg = _config(state)
    system = prompts.supervisor_system()
    user = prompts.supervisor_user(
        include_ml=cfg.include_ml,
        has_market=False,  # no market channel in the frozen 24-field state (M3 tools)
        has_macro=state.get("macro") is not None,
    )
    attempts = 0
    while True:
        attempts += 1
        try:
            text = model.complete(system=system, user=user)
        except ProviderUnavailable:
            return _default_plan()  # deterministic fallback plan
        try:
            body = _parse_json_object(text)
            items = [
                PlanItem(agent=str(entry["agent"]), ask=str(entry.get("ask", "")))
                for entry in body.get("items", [])
                if isinstance(entry, dict) and entry.get("agent") in SPECIALIST_AGENTS
            ]
            if items:
                return SupervisorPlan(items=items)
            raise ValueError("empty or invalid plan")
        except (ValueError, KeyError, TypeError, ValidationError):
            if attempts > _MAX_OUTPUT_RETRIES:
                return _default_plan()
            continue


def make_supervisor_node(model: ChatModel | None) -> Any:
    """Build the ``supervisor`` node (owner of ``plan``/``next_agent``)."""

    def supervisor(state: GraphState) -> dict[str, Any]:
        if state.get("status") == "failed":
            return {}
        plan = _plan_from_model(model, state)
        next_agent = plan.items[0].agent if plan.items else None
        return {"plan": plan, "next_agent": next_agent}

    return supervisor


# --- specialists -----------------------------------------------------------


def _build_finding(agent: str, body: dict[str, Any]) -> AgentFinding:
    status = body.get("status", "ok")
    if status not in ("ok", "degraded"):
        status = "ok"
    dimensions = body.get("dimensions", [])
    return AgentFinding(
        agent=agent,
        dimensions=[str(d) for d in dimensions] if isinstance(dimensions, list) else [],
        severity=str(body.get("severity", "")),
        narrative=str(body.get("narrative", "")),
        confidence=float(body.get("confidence", 0.0) or 0.0),
        status=status,
        drivers=[],  # M2: no tools to supply verified driver values
    )


def _degraded_finding(agent: str, reason: str) -> AgentFinding:
    return AgentFinding(
        agent=agent,
        status="degraded",
        narrative=f"Degraded: {reason}.",
        confidence=0.0,
        drivers=[],
    )


def _run_specialist(
    agent: str, model: ChatModel | None, ask: str, evidence: str = ""
) -> AgentFinding:
    """The optional LLM remark for one specialist (never the source of any value)."""
    if model is None:
        return _degraded_finding(agent, "no LLM configured")
    system = prompts.specialist_system(agent)
    user = prompts.specialist_user(agent, ask, evidence)
    attempts = 0
    while True:
        attempts += 1
        try:
            text = model.complete(system=system, user=user)
        except ProviderUnavailable:
            return _degraded_finding(agent, "provider unavailable")
        try:
            return _build_finding(agent, _parse_json_object(text))
        except (ValueError, KeyError, TypeError, ValidationError):
            if attempts > _MAX_OUTPUT_RETRIES:
                return _degraded_finding(agent, "malformed model output after retries")
            continue


def make_specialist_node(
    agent: str,
    model: ChatModel | None,
    *,
    commentary: bool = True,
    engine: QuantitativeRiskEngine | None = None,
) -> Any:
    """Build a specialist node (writes only its own ``findings[agent]`` key).

    The finding always carries the risk engine's evidence for the specialist's dimensions. With
    ``commentary=False`` the node makes no LLM call and the finding is ``degraded``, saying the
    commentary is off (the run's scores never depend on it).
    """
    resolved_engine = engine or QuantitativeRiskEngine()

    def specialist(state: GraphState) -> dict[str, Any]:
        if state.get("status") == "failed":
            return {}
        if agent not in _planned_agents(state):
            return {}  # not in the plan -> skipped (no finding emitted)
        evidence = collect_evidence(agent, state, resolved_engine)
        if commentary:
            remark = _run_specialist(
                agent, model, _ask_for(state, agent), evidence.prompt_block()
            )
        else:
            remark = _degraded_finding(agent, "specialist commentary is turned off")
        return {"findings": {agent: build_finding(evidence, remark)}}

    return specialist


# --- deterministic ML anomaly node -----------------------------------------


#: Minimum number of complete feature rows (periods with every one of the 27 features defined)
#: required before the Isolation Forest is fitted. Below this the node skips and records a
#: degrade event instead of emitting unreliable anomalies (or crashing). Heuristic backed by the
#: Phase C length experiment on synthetic data: recall of injected anomalies at the train
#: quantile was ~0.39 at a median of 8 complete rows, ~0.57 at 11, ~0.88 at 17 and >=0.97 at 23+
#: (docs/PROJECT_DEVELOPMENT_PROGRESS.md, Phase C). The first 7 periods never produce a complete
#: row (rolling volatility needs 8 observations), so annual series (3-10 periods) cannot qualify.
MIN_ML_COMPLETE_ROWS = 10

#: Value fed to the Isolation Forest for ``debt_to_ebitda`` when EBITDA <= 0 (ratio undefined,
#: which the risk engine already maps to its worst band). Without it those rows have a NaN
#: feature, ``dropna()`` removes them, and the model never sees the periods that matter most
#: (Phase C measurement on synthetic anomalies: recall of an injected margin collapse 0.00 -> 0.94,
#: cost explosion 0.68 -> 0.98). 999 is the risk engine's existing sentinel for undefined
#: leverage-type ratios; the model scales features by median/IQR, so it behaves as a far outlier.
#: Applied only when debt is known: a ratio that is missing because inputs are absent is never
#: imputed. Done in the node, not in ``build_feature_frame``, so the 27-feature builder and its
#: golden files are unchanged.
UNDEFINED_LEVERAGE_SENTINEL = 999.0

_NODE_ML = "ml_anomaly"
_ROLLING_SUFFIXES = ("_delta", "_rollvol")


def _impute_undefined_leverage(
    frame: pd.DataFrame, periods: list[Any]
) -> tuple[pd.DataFrame, int]:
    """Fill ``debt_to_ebitda`` with the sentinel where EBITDA <= 0 and debt is known.

    Returns the (copied) frame and how many periods were filled. Frame rows follow the sorted
    period order used by ``build_feature_frame``.
    """
    column = "debt_to_ebitda"
    ordered = sorted(periods, key=_period_end)
    filled = frame[column].copy()
    count = 0
    for position, period in enumerate(ordered):
        if not pd.isna(filled.iloc[position]):
            continue
        ebitda = getattr(period, "ebitda", None)
        debt = getattr(period, "total_debt", None)
        if debt is None:
            st_debt = getattr(period, "st_debt", None)
            lt_debt = getattr(period, "lt_debt", None)
            if st_debt is not None or lt_debt is not None:
                debt = (st_debt or 0.0) + (lt_debt or 0.0)
        if ebitda is not None and debt is not None and ebitda <= 0:
            filled.iloc[position] = UNDEFINED_LEVERAGE_SENTINEL
            count += 1
    return frame.assign(**{column: filled}), count


def _ml_events(
    state: GraphState, notes: list[tuple[str, str, str]]
) -> list[GuardrailEvent]:
    """Lifecycle event plus domain notes ``(severity, action, detail)``, contiguous in ``seq``.

    ``ml_anomaly`` is a raw self-auditing node (same convention as the scenario and M5 nodes):
    ``guarded_node`` strips domain audit records, which would hide the degrade reason. Its state
    writes stay inside the frozen ``FIELD_OWNERS`` contract by construction (``ml`` only).
    """
    base = len(state.get("guardrail_events") or [])
    events = [
        GuardrailEvent(
            seq=base,
            rule="node_execution",
            severity="info",
            action="executed",
            detail=f"node '{_NODE_ML}' completed",
        )
    ]
    for offset, (severity, action, detail) in enumerate(notes, start=1):
        events.append(
            GuardrailEvent(
                seq=base + offset,
                rule=_NODE_ML,
                severity=severity,
                action=action,
                detail=detail,
            )
        )
    return events


def _unscored_periods(frame: pd.DataFrame, labels: list[str]) -> list[MLUnscoredPeriod]:
    """Why each incomplete feature row was left out. Rows follow the sorted period order."""
    base_columns = [c for c in frame.columns if not c.endswith(_ROLLING_SUFFIXES)]
    unscored: list[MLUnscoredPeriod] = []
    for position, label in enumerate(labels):
        missing = frame.iloc[position].isna()
        if not missing.any():
            continue
        ratios = [c for c in base_columns if missing[c]]
        unscored.append(
            MLUnscoredPeriod(
                period=label,
                reason="missing_ratio" if ratios else "insufficient_history",
                missing_features=ratios,
            )
        )
    return unscored


def _score_anomalies(
    periods: list[Any], expected_rate: float, notes: list[tuple[str, str, str]]
) -> MLFindings | None:
    """Fit, score and explain. Appends domain notes; returns ``None`` when skipped."""
    built = build_feature_frame(periods)
    frame, imputed = _impute_undefined_leverage(built, periods)
    complete_rows = len(frame.dropna())
    if complete_rows < MIN_ML_COMPLETE_ROWS:
        detail = (
            f"anomaly detection skipped: {complete_rows} complete feature row(s) from "
            f"{len(periods)} period(s); at least {MIN_ML_COMPLETE_ROWS} are required "
            "(the first 7 periods lack rolling features, so annual series are too short)"
        )
        notes.append(("degrade", "skipped", detail))
        return None
    if imputed:
        notes.append(
            (
                "info",
                "imputed",
                f"{imputed} of {len(periods)} period(s) have EBITDA <= 0; debt_to_ebitda "
                f"is undefined there and was set to the worst-band sentinel "
                f"{UNDEFINED_LEVERAGE_SENTINEL:g} so the period is still scored",
            )
        )
    base_columns = [c for c in frame.columns if not c.endswith(_ROLLING_SUFFIXES)]
    undefined = int(frame[base_columns].isna().any(axis=1).sum())
    if undefined:
        notes.append(
            (
                "degrade",
                "partial",
                f"{undefined} of {len(periods)} period(s) have a missing or undefined "
                "base ratio and are excluded from anomaly scoring",
            )
        )
    fitted = fit_isolation_forest(frame)
    scored = frame.dropna().reset_index(drop=True)
    kept = list(frame.dropna().index)  # positions within the sorted frame
    order = sorted(range(len(periods)), key=lambda i: _period_end(periods[i]))
    labels = [_period_end(periods[i]) for i in order]
    scores = fitted.anomaly_scores(scored)
    decisions = fitted.decision_values(scored)
    threshold = threshold_from_expected_rate(fitted.train_decision, expected_rate)
    anomalies: list[MLAnomaly] = []
    unexplained: list[str] = []
    for j, (score, decision) in enumerate(zip(scores, decisions, strict=True)):
        if -decision >= threshold:
            period_label = labels[kept[j]]
            method: Any = None
            version: str | None = None
            try:
                explanation = explain_flagged_period(
                    fitted, scored, j, period_end=period_label, top_k=5
                )
                drivers = [
                    SHAPDriver(feature=driver.feature, value=float(driver.attribution))
                    for driver in explanation.drivers
                ]
                method, version = explanation.explainer, explanation.explainer_version
            except Exception as exc:  # noqa: BLE001 - keep the flag without drivers
                unexplained.append(type(exc).__name__)
                drivers = []
            anomalies.append(
                MLAnomaly(
                    period=period_label,
                    score=float(score),
                    top_drivers=drivers,
                    explainer=method,
                    explainer_version=version,
                )
            )
    if unexplained:
        kinds = ", ".join(sorted(set(unexplained)))
        logger.warning("anomaly explanation failed: %s", kinds)
        notes.append(
            (
                "degrade",
                "explanation_failed",
                f"{len(unexplained)} flagged period(s) could not be explained ({kinds}); "
                "they are kept without drivers",
            )
        )
    column = "debt_to_ebitda"
    filled = built[column].isna() & frame[column].notna()
    settings = fitted.config
    run = MLRunMetadata(
        model="isolation_forest",
        model_version=MODEL_VERSION,
        feature_schema_version=FEATURE_SCHEMA_VERSION,
        feature_count=len(fitted.feature_names),
        library_version=sklearn.__version__,
        n_estimators=int(settings["n_estimators"]),
        max_samples=str(settings["max_samples"]),
        max_features=float(settings["max_features"]),
        random_state=fitted.random_state,
        expected_anomaly_rate=expected_rate,
        threshold=threshold,
        periods_total=len(periods),
        periods_scored=len(scored),
        unscored_periods=_unscored_periods(frame, labels),
        imputed_periods=[label for label, was in zip(labels, filled, strict=True) if was],
        input_fingerprint=fingerprint_frame(
            frame, config={**settings, "expected_anomaly_rate": expected_rate}
        ),
    )
    return MLFindings(anomalies=anomalies, run=run)


def make_ml_anomaly_node(*, expected_rate: float = EXPECTED_ANOMALY_RATE) -> Any:
    """Build the deterministic ``ml_anomaly`` node (owner of ``ml``).

    Reads committed ``data.financials``, builds the frozen Phase 5 feature
    frame, fits the frozen Isolation Forest, scores complete rows, and emits
    top-driver explanations for flagged periods. No LLM, no retraining-policy
    change, no fabricated anomalies.

    Degradation is explicit: when ML is disabled the node is silent (``ml`` stays ``None``);
    when it is enabled but there are fewer than ``MIN_ML_COMPLETE_ROWS`` complete feature rows
    it skips (``ml`` stays ``None``) and records a ``degrade`` event with the reason. Periods
    with EBITDA <= 0 (``debt_to_ebitda`` undefined) are kept in scoring using
    ``UNDEFINED_LEVERAGE_SENTINEL`` and reported in an ``imputed`` info event; periods still
    unscoreable because some other base ratio is undefined or missing are reported in a
    ``partial`` degrade event.

    A successful run records its settings, threshold, scored and unscored periods and an input
    fingerprint in ``ml.run``. A failure while preparing, fitting or scoring does not fail the
    analysis: ``ml`` stays ``None`` and a ``failed`` degrade event names the error type. A failed
    explanation keeps the flag without drivers (``explanation_failed``).
    """

    def ml_anomaly(state: GraphState) -> dict[str, Any]:
        cfg = _config(state)
        data = state.get("data")
        if not cfg.include_ml or state.get("status") == "failed" or data is None or data.blocked:
            return {"guardrail_events": _ml_events(state, [])}
        dataset = CompanyDataset.model_validate(data.financials)
        notes: list[tuple[str, str, str]] = []
        try:
            findings = _score_anomalies(dataset.periods, expected_rate, notes)
        except Exception as exc:  # noqa: BLE001 - ML is optional; never fail the analysis
            # Only the error type is recorded: messages can carry company values.
            kind = type(exc).__name__
            logger.warning("anomaly detection failed: %s", kind)
            notes.append(
                (
                    "degrade",
                    "failed",
                    f"anomaly detection failed ({kind}); this run has no anomaly findings",
                )
            )
            findings = None
        update: dict[str, Any] = {"guardrail_events": _ml_events(state, notes)}
        if findings is not None:
            update["ml"] = findings
        return update

    return ml_anomaly


# --- supervisor gate (bounded replan) --------------------------------------


def _findings_complete(state: GraphState) -> bool:
    findings = state.get("findings") or {}
    return all(agent in findings for agent in SPECIALIST_AGENTS)


def _system_node_event(node_name: str, state: GraphState) -> list[GuardrailEvent]:
    """Single ``node_execution`` audit event for a raw (unwrapped) control node.

    ``supervisor_gate`` is added to the graph directly (not via ``guarded_node``)
    because it returns a ``Command`` for atomic replan routing. It still honours
    the audit contract: exactly one ``node_execution`` event, ``seq`` contiguous
    against committed state, written through the same trusted system path the
    wrapper uses (business nodes can never write these fields).
    """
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


def _proceed_target(state: GraphState) -> str:
    """Frozen M4 routing for the gate's forward edge (agents.md §2).

    A run with a non-``none`` ``config.scenario_request`` proceeds through
    ``scenario_translator`` -> ``guardrail_scenario_bounds`` before finalize;
    otherwise the M2 behaviour (direct to finalize) is preserved exactly.
    Failed runs never reach this helper (the gate routes them straight to
    finalize, preserving M1b fail-fast semantics).
    """
    config = state.get("config") or RunConfig()
    if config.scenario_request.kind != "none":
        return "scenario_translator"
    return "finalize"


def supervisor_gate(state: GraphState) -> Command:
    """Completeness gate with a single bounded replan (owner of ``counters``).

    Returns a ``Command`` so the replan decision is atomic with the increment:
    - ``failed`` run -> ``finalize`` (fail-fast, no scenario work).
    - complete findings or an exhausted replan budget -> the frozen forward
      target: ``scenario_translator`` when a scenario is requested, else
      ``finalize`` (M4-C2 routing; M2 behaviour preserved for ``kind="none"``).
    - first incompleteness -> one replan: increment ``counters.replans`` and
      route back to ``supervisor`` (which re-plans and re-dispatches).
    """

    event = _system_node_event("supervisor_gate", state)
    if state.get("status") == "failed":
        return Command(goto="finalize", update={"guardrail_events": event})
    if _findings_complete(state):
        return Command(goto=_proceed_target(state), update={"guardrail_events": event})
    counters = _counters(state)
    if counters.replans >= 1:
        return Command(goto=_proceed_target(state), update={"guardrail_events": event})
    return Command(
        goto="supervisor",
        update={
            "counters": counters.model_copy(update={"replans": counters.replans + 1}),
            "guardrail_events": event,
        },
    )
