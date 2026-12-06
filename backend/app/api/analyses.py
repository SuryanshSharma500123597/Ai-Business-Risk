"""Analysis, results and scenario-confirmation routes (Phase E).

- POST /api/v1/companies/{company_id}/analyses      202, run scheduled in the background
- GET  /api/v1/companies/{company_id}/analyses      the company's analyses ({total, items})
- GET  /api/v1/analyses/{id}                        status (+ pending_scenario_id)
- GET  /api/v1/analyses/{id}/risks                  dimension + composite scores
- GET  /api/v1/analyses/{id}/anomalies              Isolation Forest findings (include_ml)
- GET  /api/v1/analyses/{id}/findings               specialist agents' evidence
- POST /api/v1/analyses/{id}/ai-explanation         grounded explanation, deterministic fallback
- GET  /api/v1/analyses/{id}/counterfactuals        permitted what-if changes and the baseline
- POST /api/v1/analyses/{id}/counterfactuals        baseline vs simulated (nothing is stored)
- POST /api/v1/analyses/{id}/minimum-intervention   smallest searched change meeting a goal
- GET  /api/v1/analyses/{id}/mitigations            library-grounded mitigation candidates
- GET  /api/v1/analyses/{id}/report                 report + numeric verification + stress summary
- GET  /api/v1/analyses/{id}/trace                  agent steps, LLM calls, usage, guardrail events
- GET  /api/v1/analyses/{id}/progress               journal events after a seq cursor (polling)
- GET  /api/v1/analyses/{id}/events                 the same journal as a Server-Sent Events stream
- POST /api/v1/analyses/{id}/cancel                 while pending or awaiting confirmation
- POST /api/v1/analyses/{id}/scenarios              add a scenario to a finished analysis
- GET  /api/v1/analyses/{id}/scenarios              the analysis's stored scenarios, newest first
- GET  /api/v1/scenarios/presets                    the frozen preset library
- POST /api/v1/scenarios/{id}/confirm               confirm an AI scenario, resume the run
- POST /api/v1/scenarios/{id}/cancel                drop an AI scenario, resume without it

Ownership: an analysis or scenario belongs to the owner of its company; anything
else is reported as 404. Result endpoints answer 409 ``RUN_STATE_INVALID`` until
the run has stored a final state.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from backend.agents.llm import get_chat_model
from backend.agents.nodes.deterministic import run_ranges
from backend.agents.state import RiskState
from backend.app import progress_stream
from backend.app.api.deps import get_current_user, oauth2_scheme, user_from_token
from backend.app.schemas.analyses import (
    AnalysisAccepted,
    AnalysisCreate,
    AnalysisList,
    AnalysisScenarioCreate,
    AnalysisStatus,
    AnomaliesOut,
    AnomalyOut,
    BankruptcyModelsOut,
    CompositeOut,
    CoverageOut,
    DimensionOut,
    MetricScore,
    MitigationOut,
    MitigationsOut,
    PossibleRangeOut,
    PresetOut,
    ProgressOut,
    RankStabilityOut,
    ReportOut,
    RiskFactorOut,
    RisksOut,
    ScenarioCancelled,
    ScenarioConfirmed,
    ScenarioHistoryItem,
    ScenarioHistoryList,
    ScenarioTranslatedOut,
    ScenarioValidatedOut,
    SensitivityOut,
    TraceOut,
    WeightSensitivity,
)
from backend.app.schemas.counterfactuals import (
    CounterfactualOptionsOut,
    CounterfactualOut,
    CounterfactualRequest,
    MinimumInterventionOut,
    MinimumInterventionRequest,
)
from backend.app.schemas.intelligence import AiExplanationOut, FindingsOut
from backend.app.security import decode_access_token
from backend.app.services.analyses import (
    AnalysisRunner,
    AnalysisService,
    build_trace,
    dataset_sha256,
)
from backend.app.services.audit import record_audit
from backend.app.services.companies import CompanyService
from backend.app.services.counterfactuals import analysis_dataset
from backend.app.services.intelligence import build_facts, explain, specialist_findings
from backend.app.timestamps import iso_utc, iso_utc_or_none
from backend.core.errors import AppError, ErrorCode
from backend.data_engine.storage import load_company
from backend.database.models import Analysis, Scenario, User
from backend.database.session import get_db
from backend.ml_engine.supervised.inference import predict as predict_bankruptcy
from backend.observability.run_progress import read_progress
from backend.risk_engine.contracts import get_severity_label
from backend.risk_engine.score_range import PossibleRange
from backend.risk_engine.sensitivity import top_driver_group
from backend.simulation import counterfactual
from backend.simulation.scenarios import list_presets

company_router = APIRouter(tags=["analyses"])
analysis_router = APIRouter(tags=["analyses"])
scenario_router = APIRouter(tags=["scenarios"])


def get_analysis_service(session: Session = Depends(get_db)) -> AnalysisService:
    return AnalysisService(session)


def get_runner(request: Request) -> AnalysisRunner:
    runner: AnalysisRunner = request.app.state.analysis_runner
    return runner


def _session_factory(request: Request) -> Any:
    return request.app.state.session_factory


def _severity(score: float | None) -> str | None:
    label = get_severity_label(score)
    return str(label) if label is not None else None


def _range_out(found: PossibleRange | None) -> PossibleRangeOut | None:
    return None if found is None else PossibleRangeOut.model_validate(found.as_dict())


def _definite_severity(score: float | None, found: PossibleRange | None) -> str | None:
    """No category is assigned when the possible range spans more than one."""
    if found is not None and not found.category_determined:
        return None
    return _severity(score)


def _iso(value: Any) -> str | None:
    return iso_utc_or_none(value)


def _status(service: AnalysisService, analysis: Analysis) -> AnalysisStatus:
    state = service.final_state(analysis)
    composite = state.composite if state is not None else None
    pending = service.pending_scenario(analysis)
    found, _ = run_ranges(composite, state.dimension_scores if state is not None else {})
    return AnalysisStatus(
        id=str(analysis.id),
        company_id=str(analysis.company_id),
        status=analysis.status,
        composite_score=composite.score if composite is not None else None,
        severity=(
            _definite_severity(composite.score, found) if composite is not None else None
        ),
        possible_range=_range_out(found),
        engine_version=analysis.engine_version,
        registry_version=analysis.registry_version,
        graph_version=analysis.graph_version,
        started_at=_iso(analysis.started_at),
        finished_at=_iso(analysis.finished_at),
        error=analysis.error,
        pending_scenario_id=str(pending.id) if pending is not None else None,
        indicators_missing_history=(
            None
            if composite is None or composite.coverage is None
            else sum(len(c.insufficient_history) for c in composite.coverage.values())
        ),
        indicators_missing_input=(
            None
            if composite is None
            or composite.coverage is None
            or any(c.missing_input is None for c in composite.coverage.values())
            else sum(len(c.missing_input or []) for c in composite.coverage.values())
        ),
    )


RANK_STABILITY_CAVEATS = [
    "measures sensitivity to the weight choice, not to data uncertainty",
    "one dimension weight perturbed at a time (+/-20%, others renormalized); "
    "joint perturbations are not covered",
    "+/-20% is the frozen perturbation size, not a calibrated uncertainty",
    "with at most 7 ranked dimensions the correlation moves in coarse steps",
]


def _rank_stability(state: RiskState) -> RankStabilityOut | None:
    """The four D1 measures from the run's sensitivity summary (omitted key = null)."""
    composite = state.composite
    if composite is None:
        return None
    summary = composite.sensitivity_summary
    if "scenarios_evaluated" not in summary:
        return None  # run stored before D1: the old measure is not reported
    available = {
        key: composite.contributions.get(key, 0.0) for key in state.dimension_scores
    }
    return RankStabilityOut(
        method="spearman_of_weighted_contributions",
        perturbation="each available dimension weight x1.2 and x0.8, one at a time, "
        "other weights renormalized",
        scenarios_evaluated=int(summary["scenarios_evaluated"]),
        scenarios_excluded=int(summary.get("scenarios_excluded", 0.0)),
        spearman_mean=summary.get("rank_spearman_mean"),
        spearman_min=summary.get("rank_spearman_min"),
        top_driver_consistency=summary.get("top_driver_consistency"),
        severity_band_consistency=summary.get("severity_band_consistency"),
        top_drivers_baseline=top_driver_group(available),
        caveats=list(RANK_STABILITY_CAVEATS),
    )


def _require_state(service: AnalysisService, analysis: Analysis) -> RiskState:
    state = service.final_state(analysis)
    if state is None:
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            "results are not available yet",
            {"status": analysis.status},
        )
    return state


# --- company-scoped ----------------------------------------------------------------------------


@company_router.post(
    "/{company_id}/analyses",
    response_model=AnalysisAccepted,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_analysis(
    company_id: str,
    payload: AnalysisCreate,
    request: Request,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
    runner: AnalysisRunner = Depends(get_runner),
) -> AnalysisAccepted:
    company = CompanyService(service.session).get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise AppError(ErrorCode.NOT_FOUND, "company not found")
    analysis = service.create(company, payload, current_user.id)
    background.add_task(runner.start, analysis.id, _session_factory(request))
    return AnalysisAccepted(
        analysis_id=str(analysis.id),
        status=analysis.status,
        scenario_confirmation_required=payload.scenario.mode == "text",
    )


@company_router.get("/{company_id}/analyses", response_model=AnalysisList)
def list_analyses(
    company_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisList:
    company = CompanyService(service.session).get_company(company_id, owner_id=current_user.id)
    if company is None:
        raise AppError(ErrorCode.NOT_FOUND, "company not found")
    total, rows = service.list_for_company(company, limit=limit, offset=offset)
    return AnalysisList(total=total, items=[_status(service, a) for a in rows])


# --- analysis results --------------------------------------------------------------------------


@analysis_router.get("/{analysis_id}", response_model=AnalysisStatus)
def get_analysis(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnalysisStatus:
    return _status(service, service.owned_analysis(analysis_id, current_user.id))


@analysis_router.get("/{analysis_id}/risks", response_model=RisksOut)
def get_risks(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> RisksOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    state = _require_state(service, analysis)
    composite = state.composite
    if composite is None:
        raise AppError(ErrorCode.RUN_STATE_INVALID, "the run produced no risk scores")
    assessments = {row.dimension: row for row in service.risk_assessments(analysis)}
    found, dimension_ranges = run_ranges(composite, state.dimension_scores)
    dimensions: dict[str, DimensionOut] = {}
    per_weight: list[WeightSensitivity] = []
    for name, dim in sorted(state.dimension_scores.items()):
        stored = assessments.get(name)
        detail = (stored.metric_scores or {}) if stored is not None else {}
        by_id = {m["formula_id"]: m for m in detail.get("metrics", [])}
        dimensions[name] = DimensionOut(
            score=dim.score,
            severity=_definite_severity(dim.score, dimension_ranges.get(name)) or "",
            possible_range=_range_out(dimension_ranges.get(name)),
            metrics=[
                MetricScore(
                    formula_id=formula_id,
                    value=by_id.get(formula_id, {}).get("value"),
                    score=score,
                    band_source=by_id.get(formula_id, {}).get("band_source"),
                    contribution=dim.contributions.get(formula_id),
                )
                for formula_id, score in sorted(dim.metric_scores.items())
            ],
        )
        sensitivity = detail.get("weight_sensitivity")
        if sensitivity:
            per_weight.append(
                WeightSensitivity(
                    dimension=name,
                    minus20=sensitivity.get("minus20"),
                    plus20=sensitivity.get("plus20"),
                )
            )
    factors = [
        RiskFactorOut(
            dimension=f.dimension,
            factor=f.factor,
            formula_id=f.formula_id,
            value=f.value,
            score=f.score,
            severity=f.severity,
            explanation=f.explanation,
        )
        for f in service.risk_factors(analysis)
    ]
    return RisksOut(
        dimensions=dimensions,
        composite=CompositeOut(
            score=composite.score,
            severity=_definite_severity(composite.score, found) or "",
            possible_range=_range_out(found),
            weights_used=composite.weights,
            weights_version=composite.weights_version,
            contributions=composite.contributions,
            sensitivity=SensitivityOut(
                per_weight=per_weight,
                score_range=composite.sensitivity_summary.get("score_range"),
                rank_stability=_rank_stability(state),
            ),
        ),
        factors=factors,
        detail_available=bool(assessments),
        coverage=(
            None
            if composite.coverage is None
            else {
                name: CoverageOut.model_validate(item.model_dump())
                for name, item in composite.coverage.items()
            }
        ),
    )


@analysis_router.get("/{analysis_id}/bankruptcy-models", response_model=BankruptcyModelsOut)
def get_bankruptcy_models(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> BankruptcyModelsOut:
    """Run the experimental supervised models on the data this analysis used. Nothing is stored."""
    analysis = service.owned_analysis(analysis_id, current_user.id)
    _require_state(service, analysis)
    dataset = load_company(service.session, analysis.company_id)
    expected = (analysis.input_snapshot or {}).get("dataset_sha256")
    if dataset is None or expected is None or dataset_sha256(dataset) != expected:
        raise AppError(
            ErrorCode.RUN_STATE_INVALID,
            "the company's financial data changed after this analysis; start a new analysis",
        )
    return BankruptcyModelsOut.model_validate(predict_bankruptcy(dataset))


@analysis_router.get("/{analysis_id}/anomalies", response_model=AnomaliesOut)
def get_anomalies(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> AnomaliesOut:
    state = _require_state(service, service.owned_analysis(analysis_id, current_user.id))
    if state.ml is None:
        if not state.config.include_ml:
            return AnomaliesOut(enabled=False, items=[], status="not_requested")
        event = next(
            (
                e
                for e in state.guardrail_events
                if e.rule == "ml_anomaly" and e.action in ("skipped", "failed")
            ),
            None,
        )
        return AnomaliesOut(
            enabled=False,
            items=[],
            status="failed" if event is not None and event.action == "failed" else "skipped",
            reason=(
                event.detail
                if event is not None
                else "the anomaly step produced no findings for this run"
            ),
        )
    return AnomaliesOut(
        enabled=True,
        status="completed",
        run=state.ml.run.model_dump(mode="json") if state.ml.run is not None else None,
        items=[
            AnomalyOut(
                period=a.period,
                score=a.score,
                top_drivers=[d.model_dump() for d in a.top_drivers],
                explainer=a.explainer,
                explainer_version=a.explainer_version,
            )
            for a in state.ml.anomalies
        ],
    )


@analysis_router.get("/{analysis_id}/findings", response_model=FindingsOut)
def get_findings(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> FindingsOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    state = _require_state(service, analysis)
    return specialist_findings(state, service.risk_assessments(analysis))


@analysis_router.post("/{analysis_id}/ai-explanation", response_model=AiExplanationOut)
def create_ai_explanation(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> AiExplanationOut:
    """Explain stored results on demand. Nothing about the analysis is changed or stored."""
    analysis = service.owned_analysis(analysis_id, current_user.id)
    state = _require_state(service, analysis)
    if state.composite is None:
        raise AppError(ErrorCode.RUN_STATE_INVALID, "the run produced no risk scores")
    facts = build_facts(
        state, service.risk_assessments(analysis), service.risk_factors(analysis)
    )
    result = explain(get_chat_model(), facts)
    record_audit(
        service.session,
        actor=str(current_user.id),
        action="analysis.ai_explanation",
        object_type="analysis",
        object_id=str(analysis.id),
        payload={"source": result.source, "fallback_reason": result.fallback_reason},
    )
    service.session.commit()
    return result


@analysis_router.get("/{analysis_id}/counterfactuals", response_model=CounterfactualOptionsOut)
def get_counterfactual_options(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> CounterfactualOptionsOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    dataset = analysis_dataset(service.session, analysis)
    return CounterfactualOptionsOut.model_validate(counterfactual.options(dataset))


@analysis_router.post("/{analysis_id}/counterfactuals", response_model=CounterfactualOut)
def create_counterfactual(
    analysis_id: str,
    payload: CounterfactualRequest,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> CounterfactualOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    dataset = analysis_dataset(service.session, analysis)
    return CounterfactualOut.model_validate(
        counterfactual.compare(
            dataset, payload.changes, payload.horizon_months, payload.ramp_months
        )
    )


@analysis_router.post(
    "/{analysis_id}/minimum-intervention", response_model=MinimumInterventionOut
)
def create_minimum_intervention(
    analysis_id: str,
    payload: MinimumInterventionRequest,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> MinimumInterventionOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    dataset = analysis_dataset(service.session, analysis)
    goal = payload.goal
    if goal.type == "target" and goal.value is None:
        raise AppError(ErrorCode.VALIDATION_ERROR, "a target goal needs a value")
    return MinimumInterventionOut.model_validate(
        counterfactual.minimum_intervention(
            dataset,
            counterfactual.Goal(
                goal.type, tuple(goal.rules), goal.metric, float(goal.value or 0.0)
            ),
            payload.levers,
            payload.horizon_months,
            payload.ramp_months,
        )
    )


@analysis_router.get("/{analysis_id}/mitigations", response_model=MitigationsOut)
def get_mitigations(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> MitigationsOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    state = _require_state(service, analysis)
    verified = state.verification is not None and state.verification.passed
    return MitigationsOut(
        items=[
            MitigationOut(
                id=f"{analysis.id}:{index}",
                risk_addressed=m.risk_addressed,
                library_id=m.library_id,
                action=m.action,
                expected_effect=m.expected_effect,
                assumptions=list(m.assumptions),
                trade_offs=list(m.trade_offs),
                confidence=m.confidence,
                verified_numbers=verified,
            )
            for index, m in enumerate(state.mitigations)
        ]
    )


@analysis_router.get("/{analysis_id}/report", response_model=ReportOut)
def get_report(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> ReportOut:
    state = _require_state(service, service.owned_analysis(analysis_id, current_user.id))
    report = state.report
    if report is None:
        raise AppError(
            ErrorCode.NOT_FOUND,
            "this analysis has no report (reports are produced for scenario runs)",
        )
    verification = state.verification
    stress = state.stress_comparison
    return ReportOut(
        status="verified" if verification is not None and verification.passed else "unverified",
        summary=report.summary,
        sections=[s.model_dump() for s in report.sections],
        disclaimers=list(report.disclaimers),
        result_pack_ref=report.result_pack_ref,
        verification=verification.model_dump() if verification is not None else None,
        stress=stress.model_dump() if stress is not None else None,
    )


@analysis_router.get("/{analysis_id}/trace", response_model=TraceOut)
def get_trace(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> TraceOut:
    analysis = service.owned_analysis(analysis_id, current_user.id)  # 404 unless owned
    run = service.latest_run(analysis)
    if run is None:
        raise AppError(ErrorCode.RUN_STATE_INVALID, "the run has not started yet")
    return TraceOut.model_validate(build_trace(service.session, run))


@analysis_router.get(
    "/{analysis_id}/progress",
    response_model=ProgressOut,
    summary="Progress events after a sequence cursor (polling fallback)",
)
def get_progress(
    analysis_id: str,
    after: int = Query(-1, ge=-1, description="last seq already received; -1 = from the start"),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> ProgressOut:
    """Read-only. ``after`` is a cursor (a ``seq``), not an offset; events come in ``seq`` order."""
    analysis = service.owned_analysis(analysis_id, current_user.id)  # 404 unless owned
    page = read_progress(service.session, analysis.id, after, limit)
    return ProgressOut(
        events=[progress_stream.envelope(analysis.id, row) for row in page.events],
        last_seq=page.last_seq,
        status=page.status,
        terminal=page.terminal,
    )


def _authorize_stream(factory: Any, token: str | None, analysis_id: str) -> tuple[Any, Any, float]:
    """Authenticate and check ownership in ONE short session, closed before streaming starts."""
    with factory() as session:
        user = user_from_token(token, session)
        analysis = AnalysisService(session).owned_analysis(analysis_id, user.id)
        expires_at = float(decode_access_token(token or "")["exp"])
        return user.id, analysis.id, expires_at


@analysis_router.get(
    "/{analysis_id}/events",
    summary="Server-Sent Events stream of the analysis' progress journal",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def stream_progress(
    analysis_id: str,
    request: Request,
    last_event_id: str | None = Header(default=None),
    token: str | None = Depends(oauth2_scheme),
) -> StreamingResponse:
    """Replays from ``Last-Event-ID`` (a ``seq``), then streams live until the terminal event.

    Authenticated with the usual bearer header (so clients use ``fetch``, not ``EventSource``).
    """
    factory = _session_factory(request)
    user_id, analysis_uuid, expires_at = await run_in_threadpool(
        _authorize_stream, factory, token, analysis_id
    )
    after = -1
    if last_event_id not in (None, ""):
        try:
            after = int(str(last_event_id))
            if after < 0:
                raise ValueError
        except ValueError:
            raise AppError(
                ErrorCode.VALIDATION_ERROR, "Last-Event-ID must be a non-negative integer"
            ) from None
    if not progress_stream.limiter.acquire(user_id):
        raise AppError(
            ErrorCode.RATE_LIMITED,
            "too many open progress streams",
            {"limit": progress_stream.limiter.limit},
        )
    released = False

    def release() -> None:
        nonlocal released
        if not released:
            released = True
            progress_stream.limiter.release(user_id)

    async def body() -> Any:
        try:
            async for chunk in progress_stream.stream_events(
                lambda cursor: progress_stream.read_page(
                    factory, analysis_uuid, cursor, progress_stream.PAGE_SIZE
                ),
                analysis_id=analysis_uuid,
                after=after,
                is_disconnected=request.is_disconnected,
                expires_at=expires_at,
            ):
                yield chunk
        finally:
            release()

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
        background=BackgroundTask(release),
    )


@analysis_router.post("/{analysis_id}/cancel", response_model=AnalysisStatus)
def cancel_analysis(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
    runner: AnalysisRunner = Depends(get_runner),
) -> AnalysisStatus:
    analysis = service.owned_analysis(analysis_id, current_user.id)
    return _status(service, service.cancel(analysis, runner, current_user.id))


# --- scenarios ---------------------------------------------------------------------------------


@scenario_router.get("/presets", response_model=list[PresetOut])
def get_presets(current_user: User = Depends(get_current_user)) -> list[PresetOut]:
    del current_user
    return [
        PresetOut(
            preset_id=p["preset_id"],
            name=p["name"],
            params=p["params"],
            description=p["description"],
        )
        for p in list_presets()
    ]


@scenario_router.post("/{scenario_id}/confirm", response_model=ScenarioConfirmed)
def confirm_scenario(
    scenario_id: str,
    request: Request,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
    runner: AnalysisRunner = Depends(get_runner),
) -> ScenarioConfirmed:
    scenario, analysis = service.owned_scenario(scenario_id, current_user.id)
    decision = service.confirm(scenario, analysis, runner, current_user.id)
    if decision is not None:  # run-origin: resume the paused run with these params
        background.add_task(runner.resume, analysis.id, decision, _session_factory(request))
    return ScenarioConfirmed(
        scenario_id=str(scenario.id),
        validated_params=dict(scenario.params),
        clamped=list(scenario.clamped or []),
    )


@scenario_router.post("/{scenario_id}/cancel", response_model=ScenarioCancelled)
def cancel_scenario(
    scenario_id: str,
    request: Request,
    background: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
    runner: AnalysisRunner = Depends(get_runner),
) -> ScenarioCancelled:
    scenario, analysis = service.owned_scenario(scenario_id, current_user.id)
    decision = service.cancel_scenario(scenario, analysis, runner, current_user.id)
    if decision is not None:  # run-origin: resume the paused run without a scenario
        background.add_task(runner.resume, analysis.id, decision, _session_factory(request))
    return ScenarioCancelled(scenario_id=str(scenario.id), status="cancelled")


@analysis_router.post(
    "/{analysis_id}/scenarios",
    response_model=ScenarioValidatedOut | ScenarioTranslatedOut,
    status_code=status.HTTP_201_CREATED,
)
def create_scenario(
    analysis_id: str,
    payload: AnalysisScenarioCreate,
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> ScenarioValidatedOut | ScenarioTranslatedOut:
    """Add a scenario to a completed analysis (api.md shapes; nothing is re-run).

    ``params`` returns ``{scenario_id, validated_params, clamped}``; ``text`` returns
    ``{scenario_id, translated_params, mapping_notes, status: awaiting_confirmation}``
    and needs ``POST /scenarios/{id}/confirm`` before a stress test can use it.
    """
    analysis = service.owned_analysis(analysis_id, current_user.id)
    row = service.create_standalone_scenario(analysis, payload, current_user.id)
    if row.status == "validated":
        return ScenarioValidatedOut(
            scenario_id=str(row.id),
            validated_params=dict(row.params),
            clamped=list(row.clamped or []),
        )
    return ScenarioTranslatedOut(
        scenario_id=str(row.id),
        translated_params=dict(row.params),
        mapping_notes=list((row.translation or {}).get("mapping_notes") or []),
        status="awaiting_confirmation",
    )


def _scenario_item(row: Scenario) -> ScenarioHistoryItem:
    return ScenarioHistoryItem(
        id=str(row.id),
        name=row.name,
        type=row.type,  # the database CHECK constraints keep these to the literals
        origin=row.origin,
        status=row.status,
        params=dict(row.params or {}),
        clamped=list(row.clamped or []),
        mapping_notes=[str(n) for n in ((row.translation or {}).get("mapping_notes") or [])],
        source_text=row.source_text,
        created_at=iso_utc(row.created_at),
        updated_at=iso_utc(row.updated_at),
    )


@analysis_router.get("/{analysis_id}/scenarios", response_model=ScenarioHistoryList)
def list_scenarios(
    analysis_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    service: AnalysisService = Depends(get_analysis_service),
) -> ScenarioHistoryList:
    """Every stored scenario of the analysis, newest first (read-only).

    Includes the scenarios sent with the analysis request and the ones added later, in
    every status. A scenario that awaits confirmation carries the translated ``params``
    and ``mapping_notes`` so they can be reviewed before ``POST /scenarios/{id}/confirm``.
    """
    analysis = service.owned_analysis(analysis_id, current_user.id)  # 404 unless owned
    total, rows = service.list_scenarios(analysis, limit=limit, offset=offset)
    return ScenarioHistoryList(total=total, items=[_scenario_item(r) for r in rows])
