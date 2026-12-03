"""Stage 4C-1: the journal on a real database (SQLite here; PostgreSQL through the test plugin).

Covers allocation and idempotency, every transition with its source guards, terminal
immutability, rollback on a lost transition, the retry wrapper, the reader helpers, and the
recorder hooks driving the real orchestration graph.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.agents.graph import build_orchestration_graph
from backend.agents.runner import run_graph_compact
from backend.agents.state import RunConfig, ScenarioRequest
from backend.data_engine.ingest.synthetic import SyntheticCompanyConfig, generate_company
from backend.database.models import AgentRun, Analysis, Company, RunEvent, User
from backend.observability import run_progress as rp
from backend.observability.run_progress import (
    CANCEL_PAUSED,
    CANCEL_PENDING,
    COMPLETE,
    FAIL,
    RECOVER,
    REJECT_AT_START,
    START,
    RunProgress,
    append_events,
    apply_transition,
    commit_transition,
    events_after,
    make_draft,
    pause_run,
    read_progress,
    recovery_journal,
    resume_run,
    terminal_event,
)
from backend.observability.run_trace import RunRecorder, instrument_model
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel

Factory = sessionmaker[Session]
FAILED_ERROR = {"code": "INTERNAL_ERROR", "message": "boom"}


def make_analysis(factory: Factory, status: str = "pending", run_status: str | None = None) -> Any:
    """An analysis (and optionally its run) in the given statuses; returns (analysis_id, run_id)."""
    with factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@example.com", password_hash="x", role="analyst")
        session.add(user)
        session.flush()
        company = Company(name="c", sector="s", data_origin="synthetic", user_id=user.id)
        session.add(company)
        session.flush()
        analysis = Analysis(company_id=company.id, status=status, config={})
        session.add(analysis)
        session.flush()
        run_id = None
        if run_status is not None:
            run = AgentRun(analysis_id=analysis.id, status=run_status)
            session.add(run)
            session.flush()
            run_id = run.id
        session.commit()
        return analysis.id, run_id


def journal(factory: Factory, analysis_id: Any) -> list[RunEvent]:
    with factory() as session:
        return events_after(session, analysis_id, -1, 10_000)


def terminal_of(factory: Factory, analysis_id: Any) -> RunEvent | None:
    with factory() as session:
        return terminal_event(session, analysis_id)


def status_of(factory: Factory, analysis_id: Any) -> str:
    with factory() as session:
        return str(session.get(Analysis, analysis_id).status)  # type: ignore[union-attr]


def run_status_of(factory: Factory, run_id: Any) -> str:
    with factory() as session:
        return str(session.get(AgentRun, run_id).status)  # type: ignore[union-attr]


def draft(n: int, key: str | None = None) -> rp.EventDraft:
    return make_draft("node_started", {"node": f"n{n}"}, key)


def transition(
    factory: Factory, spec: rp.TransitionSpec, analysis_id: Any, **kwargs: Any
) -> rp.TransitionResult:
    outcome = commit_transition(
        factory, lambda session, _inc: apply_transition(session, spec, analysis_id, **kwargs)
    )
    return outcome.result


@pytest.fixture()
def factory(api_session_factory: Factory) -> Factory:
    return api_session_factory


# --- allocation, ordering, idempotency --------------------


def test_sequence_starts_at_zero_and_continues_per_analysis(factory: Factory) -> None:
    first, _ = make_analysis(factory, "running")
    second, _ = make_analysis(factory, "running")
    for batch in ([draft(0), draft(1)], [draft(2)]):
        with factory() as session:
            result = append_events(session, first, batch)
            session.commit()
        assert not result.closed
    with factory() as session:
        append_events(session, second, [draft(0)])
        session.commit()
    assert [e.seq for e in journal(factory, first)] == [0, 1, 2]
    assert [e.seq for e in journal(factory, second)] == [0]  # independent sequences


def test_events_commit_in_emit_order(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(i) for i in range(20)])
        session.commit()
    rows = journal(factory, analysis)
    assert [e.payload["node"] for e in rows] == [f"n{i}" for i in range(20)]
    assert [e.seq for e in rows] == list(range(20))


def test_the_same_source_key_is_inserted_once(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    batch = [draft(0, "r:1"), draft(1, "r:2")]
    with factory() as session:
        first = append_events(session, analysis, batch)
        session.commit()
    with factory() as session:  # an ambiguous commit is retried with the same keys
        again = append_events(session, analysis, [*batch, draft(2, "r:3")])
        session.commit()
    assert first.written == (0, 1) and again.duplicates == 2 and again.written == (2,)
    assert [e.source_key for e in journal(factory, analysis)] == ["r:1", "r:2", "r:3"]


def test_a_key_repeated_inside_one_batch_is_inserted_once(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        result = append_events(session, analysis, [draft(0, "k"), draft(1, "k")])
        session.commit()
    assert result.written == (0,) and result.duplicates == 1


def test_unkeyed_events_never_collide(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(0), draft(1), draft(2)])
        session.commit()
    assert [e.source_key for e in journal(factory, analysis)] == [None, None, None]


@pytest.mark.parametrize("status", ["completed", "needs_review", "failed", "cancelled"])
def test_nothing_is_appended_after_the_analysis_is_terminal(factory: Factory, status: str) -> None:
    analysis, _ = make_analysis(factory, status)
    with factory() as session:
        result = append_events(session, analysis, [draft(0)])
        session.commit()
    assert result.closed and result.written == () and journal(factory, analysis) == []


def test_a_missing_analysis_is_closed(factory: Factory) -> None:
    with factory() as session:
        assert append_events(session, uuid.uuid4(), [draft(0)]).closed


def test_terminal_events_cannot_be_appended_directly(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session, pytest.raises(ValueError):
        append_events(session, analysis, [make_draft("cancelled", {})])


def test_a_rolled_back_batch_consumes_no_seq(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(0), draft(1)])
        session.rollback()
    with factory() as session:
        result = append_events(session, analysis, [draft(2)])
        session.commit()
    assert result.written == (0,)  # numbering comes from committed rows only: no gap


# --- transitions: source guards, winners, immutability --------------------


def test_start_moves_pending_to_running_with_one_event(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "pending")
    result = transition(factory, START, analysis)
    assert result.won and result.current_status == "running"
    assert status_of(factory, analysis) == "running"
    (event,) = journal(factory, analysis)
    assert (event.type, event.seq, event.source_key) == ("run_started", 0, "run_started")
    with factory() as session:
        row = session.get(Analysis, analysis)
        assert row is not None and row.started_at is not None and row.finished_at is None


def test_start_is_refused_unless_the_analysis_is_pending(factory: Factory) -> None:
    for status in ("running", "completed", "failed", "cancelled", "needs_review"):
        analysis, _ = make_analysis(factory, status)
        result = transition(factory, START, analysis)
        assert not result.won and result.current_status == status
        assert status_of(factory, analysis) == status and journal(factory, analysis) == []


def test_a_pending_analysis_can_still_be_cancelled(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "pending")
    result = transition(factory, CANCEL_PENDING, analysis)
    assert result.won and status_of(factory, analysis) == "cancelled"
    (event,) = journal(factory, analysis)
    assert (event.type, event.source_key) == ("cancelled", "terminal")
    with factory() as session:
        row = session.get(Analysis, analysis)
        assert row is not None and row.finished_at is not None


def test_cancel_pending_does_not_apply_to_a_running_analysis(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running", "running")
    result = transition(factory, CANCEL_PENDING, analysis)  # running, executing: not cancellable
    assert not result.won and status_of(factory, analysis) == "running"


def test_an_analysis_paused_for_confirmation_can_still_be_cancelled(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    result = transition(factory, CANCEL_PAUSED, analysis, run_id=run)
    assert result.won and status_of(factory, analysis) == "cancelled"
    assert run_status_of(factory, run) == "cancelled"
    (event,) = journal(factory, analysis)
    assert event.type == "cancelled"
    with factory() as session:
        assert session.get(AgentRun, run).ended_at is not None  # type: ignore[union-attr]


def test_an_executing_run_cannot_be_cancelled_as_paused(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    result = transition(factory, CANCEL_PAUSED, analysis, run_id=run)
    assert not result.won
    assert status_of(factory, analysis) == "running" and run_status_of(factory, run) == "running"
    assert journal(factory, analysis) == []


def test_cancel_paused_requires_a_run_id(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running", "awaiting_confirmation")
    with factory() as session, pytest.raises(ValueError):
        apply_transition(session, CANCEL_PAUSED, analysis)


def test_pause_then_resume_moves_only_the_run_row(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    with factory() as session:
        assert pause_run(session, analysis, run).won
        session.commit()
    assert run_status_of(factory, run) == "awaiting_confirmation"
    assert status_of(factory, analysis) == "running"  # a paused analysis stays running
    with factory() as session:
        assert resume_run(session, analysis, run).won
        session.commit()
    assert run_status_of(factory, run) == "running" and status_of(factory, analysis) == "running"
    assert [e.type for e in journal(factory, analysis)] == ["paused", "resumed"]
    assert [e.seq for e in journal(factory, analysis)] == [0, 1]


def test_a_paused_run_resumes_once_and_a_running_run_cannot_resume(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    with factory() as session:
        assert resume_run(session, analysis, run).won
        session.commit()
    with factory() as session:  # a repeated (or ambiguous-commit retried) resume is a no-op
        again = resume_run(session, analysis, run)
    assert not again.won and [e.type for e in journal(factory, analysis)] == ["resumed"]


def test_pause_and_resume_need_a_running_analysis(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "cancelled", "awaiting_confirmation")
    with factory() as session:
        assert not resume_run(session, analysis, run).won
    assert run_status_of(factory, run) == "awaiting_confirmation"
    assert journal(factory, analysis) == []


def test_resume_makes_a_later_paused_cancel_impossible(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    with factory() as session:
        resume_run(session, analysis, run)
        session.commit()
    result = transition(factory, CANCEL_PAUSED, analysis, run_id=run)  # the DB alone decides
    assert not result.won and status_of(factory, analysis) == "running"


def test_complete_records_the_final_status_on_analysis_run_and_event(factory: Factory) -> None:
    for final in ("completed", "needs_review"):
        analysis, run = make_analysis(factory, "running", "running")
        result = transition(
            factory,
            COMPLETE,
            analysis,
            new_status=final,
            run_id=run,
            payload={"composite_score": 41.5},
        )
        assert result.won and status_of(factory, analysis) == final
        assert run_status_of(factory, run) == final
        event = terminal_of(factory, analysis)
        assert event is not None
        assert event.type == "completed"
        assert event.payload == {"status": final, "composite_score": 41.5}


def test_fail_and_reject_at_start_write_a_failed_event(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    result = transition(
        factory, FAIL, analysis, run_id=run, error=FAILED_ERROR, payload={"error": FAILED_ERROR}
    )
    assert result.won and status_of(factory, analysis) == "failed"
    assert run_status_of(factory, run) == "failed"
    with factory() as session:
        row = session.get(Analysis, analysis)
        assert row is not None and row.error == FAILED_ERROR

    early, _ = make_analysis(factory, "pending")  # the weights error path: failed, no run
    result = transition(
        factory, REJECT_AT_START, early, error=FAILED_ERROR, payload={"error": FAILED_ERROR}
    )
    assert result.won and status_of(factory, early) == "failed"
    assert [e.type for e in journal(factory, early)] == ["failed"]


def test_fail_does_not_start_from_pending_and_reject_does_not_start_from_running(
    factory: Factory,
) -> None:
    pending, _ = make_analysis(factory, "pending")
    assert not transition(factory, FAIL, pending, payload={"error": FAILED_ERROR}).won
    running, _ = make_analysis(factory, "running", "running")
    assert not transition(factory, REJECT_AT_START, running, payload={"error": FAILED_ERROR}).won


def test_recovery_fails_pending_and_running_analyses(factory: Factory) -> None:
    for status in ("pending", "running"):
        analysis, _ = make_analysis(factory, status)
        with factory() as session:
            meta = recovery_journal(session, analysis)
        result = transition(
            factory,
            RECOVER,
            analysis,
            error=FAILED_ERROR,
            payload={"error": FAILED_ERROR, "journal": meta},
        )
        assert result.won and status_of(factory, analysis) == "failed"
        event = terminal_of(factory, analysis)
        assert event is not None
        assert event.payload["journal"] == {"recovered": True, "last_persisted_seq": None}
        assert "complete" not in event.payload["journal"]  # unknowable after a crash


def test_recovery_reports_the_last_committed_seq(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(0), draft(1), draft(2)])
        session.commit()
        assert recovery_journal(session, analysis) == {"recovered": True, "last_persisted_seq": 2}


@pytest.mark.parametrize("final", ["completed", "needs_review", "failed", "cancelled"])
@pytest.mark.parametrize(
    "spec",
    [START, REJECT_AT_START, COMPLETE, FAIL, CANCEL_PENDING, CANCEL_PAUSED, RECOVER],
    ids=lambda s: s.name,
)
def test_a_terminal_analysis_cannot_be_transitioned_again(
    factory: Factory, spec: rp.TransitionSpec, final: str
) -> None:
    analysis, run = make_analysis(factory, final, "awaiting_confirmation")
    with factory() as session:  # give it its one terminal event
        before = session.get(Analysis, analysis)
        assert before is not None
        finished = before.finished_at
    kwargs: dict[str, Any] = {"run_id": run}
    if spec.event_type == "failed":
        kwargs["payload"] = {"error": FAILED_ERROR}
    result = transition(factory, spec, analysis, **kwargs)
    assert not result.won and result.current_status == final
    assert status_of(factory, analysis) == final and journal(factory, analysis) == []
    assert run_status_of(factory, run) == "awaiting_confirmation"  # the run row is untouched
    with factory() as session:
        row = session.get(Analysis, analysis)
        assert row is not None and row.finished_at == finished


def test_the_first_terminal_transition_wins_and_the_second_is_a_noop(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    first = transition(factory, CANCEL_PAUSED, analysis, run_id=run)
    second = transition(
        factory, FAIL, analysis, error=FAILED_ERROR, payload={"error": FAILED_ERROR}
    )
    third = transition(factory, RECOVER, analysis, payload={"error": FAILED_ERROR})
    assert first.won and not second.won and not third.won
    assert second.current_status == third.current_status == "cancelled"
    events = journal(factory, analysis)
    assert [e.type for e in events] == ["cancelled"]  # exactly one terminal event
    assert status_of(factory, analysis) == "cancelled"
    with factory() as session:
        assert session.get(Analysis, analysis).error is None  # type: ignore[union-attr]


def test_a_lost_transition_rolls_back_everything_it_staged(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "completed", "running")
    staged_email = f"staged-{uuid.uuid4().hex}@example.com"
    with factory() as session:
        session.add(User(email=staged_email, password_hash="x", role="analyst"))
        result = apply_transition(
            session,
            FAIL,
            analysis,
            run_id=run,
            payload={"error": FAILED_ERROR},
            progress=[draft(0)],
        )
        assert not result.won
        session.commit()  # the primitive already rolled back: this commits nothing
    assert journal(factory, analysis) == [] and run_status_of(factory, run) == "running"
    with factory() as session:
        staged = session.scalar(
            select(func.count()).select_from(User).where(User.email == staged_email)
        )
        assert staged == 0


def test_a_win_carries_the_buffered_progress_before_its_own_event(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    progress = [draft(0, "r:1"), draft(1, "r:2")]
    result = transition(
        factory, COMPLETE, analysis, run_id=run, progress=progress, payload={"composite_score": 1.0}
    )
    assert result.won and result.progress_seqs == (0, 1) and result.event_seq == 2
    assert [e.type for e in journal(factory, analysis)] == [
        "node_started",
        "node_started",
        "completed",
    ]


def test_the_terminal_event_is_the_last_event(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(0)])
        session.commit()
    transition(factory, FAIL, analysis, payload={"error": FAILED_ERROR})
    with factory() as session:  # a late progress flush after the terminal commit is refused
        assert append_events(session, analysis, [draft(1)]).closed
    assert [e.type for e in journal(factory, analysis)] == ["node_started", "failed"]


def test_a_duplicate_terminal_event_aborts_the_win_and_leaves_the_status(
    factory: Factory,
) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:  # an impossible state: a terminal event for a running analysis
        session.add(
            RunEvent(
                analysis_id=analysis,
                seq=0,
                type="cancelled",
                payload={},
                source_key=rp.TERMINAL_SOURCE_KEY,
            )
        )
        session.commit()
    with factory() as session, pytest.raises(rp.JournalInconsistency):
        apply_transition(session, FAIL, analysis, payload={"error": FAILED_ERROR})
    assert status_of(factory, analysis) == "running"  # never half-applied
    assert [e.type for e in journal(factory, analysis)] == ["cancelled"]


def test_the_status_must_be_a_target_of_the_transition(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    with factory() as session, pytest.raises(ValueError):
        apply_transition(session, COMPLETE, analysis, new_status="failed", run_id=run)


# --- the retry wrapper --------------------


def test_commit_transition_retries_transient_errors_per_transaction(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    attempts: list[int] = []
    sleeps: list[float] = []

    def build(session: Session, include: bool) -> rp.TransitionResult:
        attempts.append(1)
        if len(attempts) < 3:
            raise OperationalError("stmt", {}, Exception("database is locked"))
        return apply_transition(session, COMPLETE, analysis, run_id=run)

    outcome = commit_transition(factory, build, sleep=sleeps.append)
    assert outcome.result.won and outcome.attempts == 3
    assert sleeps == [0.2, 0.5]
    assert status_of(factory, analysis) == "completed"


def test_commit_transition_gives_up_after_five_attempts(factory: Factory) -> None:
    sleeps: list[float] = []
    calls: list[int] = []

    def build(session: Session, include: bool) -> rp.TransitionResult:
        calls.append(1)
        raise OperationalError("stmt", {}, Exception("locked"))

    with pytest.raises(OperationalError):
        commit_transition(factory, build, sleep=sleeps.append)
    assert len(calls) == 5 and sleeps == [0.2, 0.5, 1.0, 3.0]


def test_commit_transition_does_not_retry_a_lost_transition(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "cancelled")
    calls: list[int] = []

    def build(session: Session, include: bool) -> rp.TransitionResult:
        calls.append(1)
        return apply_transition(session, FAIL, analysis, payload={"error": FAILED_ERROR})

    outcome = commit_transition(factory, build, sleep=lambda _s: None)
    assert not outcome.result.won and len(calls) == 1


def test_commit_transition_does_not_retry_a_non_retryable_error(factory: Factory) -> None:
    calls: list[int] = []

    def build(session: Session, include: bool) -> rp.TransitionResult:
        calls.append(1)
        raise ValueError("programming error")

    with pytest.raises(ValueError):
        commit_transition(factory, build, sleep=lambda _s: None)
    assert len(calls) == 1


def test_bad_buffered_progress_reruns_the_transaction_once_without_it(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    seen: list[bool] = []

    def build(session: Session, include: bool) -> rp.TransitionResult:
        seen.append(include)
        batch = [draft(0, "r:1")] if include else []
        return apply_transition(
            session,
            COMPLETE,
            analysis,
            run_id=run,
            progress=batch,
            payload={"journal": {"unflushed": 0 if include else 1}},
        )

    # a progress insert that fails with a non-retryable error is signalled by the primitive
    original = rp._insert_events

    def flaky(session: Session, analysis_id: Any, drafts: Any) -> Any:
        if any(d.source_key == "r:1" for d in drafts):
            raise ValueError("bad progress row")
        return original(session, analysis_id, drafts)

    rp._insert_events = flaky
    try:
        outcome = commit_transition(factory, build, sleep=lambda _s: None)
    finally:
        rp._insert_events = original
    assert seen == [True, False]
    assert outcome.result.won and outcome.attempts == 1 and outcome.progress_included is False
    assert status_of(factory, analysis) == "completed"  # a bad progress event never blocks it
    assert [e.type for e in journal(factory, analysis)] == ["completed"]


# --- reading --------------------


def test_read_progress_pages_by_cursor_and_flags_the_terminal_page(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    with factory() as session:
        append_events(session, analysis, [draft(i) for i in range(5)])
        session.commit()
    transition(factory, COMPLETE, analysis, run_id=run)
    with factory() as session:
        page = read_progress(session, analysis, after_seq=-1, limit=4)
        assert [e.seq for e in page.events] == [0, 1, 2, 3] and page.last_seq == 3
        assert page.status == "completed" and not page.terminal  # more events follow
        rest = read_progress(session, analysis, after_seq=page.last_seq, limit=4)
        assert [e.type for e in rest.events] == ["node_started", "completed"]
        assert rest.terminal and not rest.legacy_terminal and rest.last_seq == 5
        end = read_progress(session, analysis, after_seq=5)
        assert end.events == [] and end.terminal and end.last_seq == 5


def test_a_running_analysis_is_never_terminal(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        page = read_progress(session, analysis)
    assert page.events == [] and not page.terminal and page.last_seq == -1


def test_an_analysis_finished_before_the_journal_existed_is_a_legacy_terminal(
    factory: Factory,
) -> None:
    analysis, _ = make_analysis(factory, "completed")
    with factory() as session:
        page = read_progress(session, analysis)
    assert page.terminal and page.legacy_terminal and page.events == []


def test_event_rows_serialise_to_the_envelope_fields(factory: Factory) -> None:
    analysis, _ = make_analysis(factory, "running")
    with factory() as session:
        append_events(session, analysis, [draft(0)])
        session.commit()
    (row,) = journal(factory, analysis)
    data = rp.event_as_dict(row)
    assert data["seq"] == 0 and data["type"] == "node_started"
    assert data["payload"] == {"node": "n0"} and data["ts"].endswith("Z")


# --- the sink against the database --------------------


def test_the_sink_persists_in_order_and_survives_a_second_flush(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    for i in range(6):
        sink.emit("node_started", {"node": f"n{i}"})
    assert sink.flush() is True
    sink.emit("node_completed", {"node": "n5", "status": "ok"})
    assert sink.flush() is True and sink.flush() is True  # an empty flush is a no-op
    rows = journal(factory, analysis)
    assert [e.seq for e in rows] == list(range(7))
    assert [e.source_key for e in rows] == [f"{run}:{i}" for i in range(1, 8)]


def test_the_sink_closes_when_the_analysis_is_cancelled_mid_run(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "pending")
    sink = RunProgress(factory, analysis, run)
    sink.emit("node_started", {"node": "a"})
    transition(factory, CANCEL_PENDING, analysis)
    assert sink.flush() is True and sink.closed
    assert [e.type for e in journal(factory, analysis)] == ["cancelled"]  # terminal stays last
    assert sink.stats()["dropped"] == {"closed": 1}


def test_the_terminal_transaction_can_carry_the_sinks_buffer(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    sink.emit("node_started", {"node": "a"})
    sink.emit("llm_call", {"purpose": "a", "status": "ok"})
    outcome = commit_transition(
        factory,
        lambda session, include: apply_transition(
            session,
            COMPLETE,
            analysis,
            run_id=run,
            progress=sink.pending_drafts() if include else [],
            payload={"journal": sink.journal(included=include)},
        ),
    )
    sink.close()
    assert outcome.result.won and outcome.progress_included
    rows = journal(factory, analysis)
    assert [e.type for e in rows] == ["node_started", "llm_call", "completed"]
    assert rows[-1].payload["journal"]["complete"] is True


# --- the recorder hooks drive the real graph --------------------


def _dataset() -> Any:
    return generate_company(SyntheticCompanyConfig(seed=1001, periods=24))


def _run_graph(
    model: Any, recorder: RunRecorder, analysis_id: Any, config: RunConfig | None = None
) -> Any:
    graph = build_orchestration_graph(
        _dataset, model=instrument_model(model, recorder), recorder=recorder
    )
    return run_graph_compact(
        graph,
        run_id=uuid.uuid4(),
        analysis_id=analysis_id,
        company_id=uuid.uuid4(),
        config=config or RunConfig(include_ml=False, seed=1001),
    )


def test_the_recorder_hooks_report_nodes_calls_and_guardrail_events(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    recorder = RunRecorder(progress=sink)
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(
            kind="params", params={"name": "shock", "revenue_change_pct": -10.0}
        ),
    )
    outcome = _run_graph(UsageFakeChatModel(usage=(10, 5)), recorder, analysis, config)
    assert outcome.status in ("completed", "needs_review")
    assert sink.flush() is True
    rows = journal(factory, analysis)
    types = [e.type for e in rows]
    nodes = [s.node for s in recorder.steps]
    started = [e.payload["node"] for e in rows if e.type == "node_started"]
    completed = [e.payload["node"] for e in rows if e.type == "node_completed"]
    assert started == nodes and completed == nodes  # one start and one completion per node
    assert all(e.payload["status"] == "ok" for e in rows if e.type == "node_completed")
    assert types.count("llm_call") == len(recorder.calls) == 5
    llm = next(e for e in rows if e.type == "llm_call")
    assert llm.payload["tokens_in"] == 10 and llm.payload["tokens_out"] == 5
    assert llm.payload["status"] == "ok" and llm.payload["purpose"]
    # a node's llm_call events sit between its node_started and node_completed
    first_call = types.index("llm_call")
    assert types[first_call - 1] in ("node_started", "llm_call")
    # guardrail events are streamed without the per-node lifecycle records
    assert outcome.state is not None
    expected = [e for e in outcome.state.guardrail_events if e.rule != "node_execution"]
    streamed = [e for e in rows if e.type == "guardrail_event"]
    assert [e.payload["rule"] for e in streamed] == [e.rule for e in expected]
    assert "node_execution" not in {e.payload["rule"] for e in streamed}
    assert [e.seq for e in rows] == list(range(len(rows)))


def test_a_sink_changes_nothing_about_the_run(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    plain_recorder = RunRecorder()
    plain = _run_graph(UsageFakeChatModel(usage=(7, 3)), plain_recorder, analysis)
    sink_recorder = RunRecorder(progress=RunProgress(factory, analysis, run))
    with_sink = _run_graph(UsageFakeChatModel(usage=(7, 3)), sink_recorder, analysis)
    assert plain.status == with_sink.status
    assert plain.state is not None and with_sink.state is not None
    assert plain.state.composite == with_sink.state.composite
    assert plain.state.counters == with_sink.state.counters
    assert [e.model_dump() for e in plain.state.guardrail_events] == [
        e.model_dump() for e in with_sink.state.guardrail_events
    ]
    assert [(s.node, s.status) for s in plain_recorder.steps] == [
        (s.node, s.status) for s in sink_recorder.steps
    ]
    # trace persistence semantics are unchanged: every record is still pending, none is marked
    assert plain_recorder.pending()[0] == list(plain_recorder.steps)
    assert sink_recorder.pending()[0] == list(sink_recorder.steps)
    assert len(sink_recorder.pending()[1]) == len(sink_recorder.calls)


class ExplodingSink:
    def __init__(self) -> None:
        self.calls = 0

    def emit(self, event_type: str, payload: Any = None) -> None:
        self.calls += 1
        raise RuntimeError("sink exploded")

    def flush(self) -> bool:
        raise RuntimeError("sink exploded")


def test_a_failing_sink_never_reaches_graph_execution() -> None:
    sink = ExplodingSink()
    recorder = RunRecorder(progress=sink)
    outcome = _run_graph(FakeChatModel(), recorder, uuid.uuid4())
    assert outcome.status == "completed" and sink.calls > 0
    assert len(recorder.steps) > 0 and all(s.status == "ok" for s in recorder.steps)


def test_a_database_failure_in_the_sink_never_reaches_the_graph(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis, run = make_analysis(factory, "running", "running")

    def broken(*_a: Any, **_k: Any) -> Any:
        raise OperationalError("stmt", {}, Exception("database is down"))

    monkeypatch.setattr(rp, "append_events", broken)
    sink = RunProgress(factory, analysis, run, sleep=lambda _s: None)
    outcome = _run_graph(FakeChatModel(), RunRecorder(progress=sink), analysis)
    assert outcome.status == "completed"
    stats = sink.stats()
    assert stats["buffered"] > 0 and stats["flush_failures"] > 0  # kept, counted, not discarded
    assert journal(factory, analysis) == []


def test_an_interrupted_node_is_reported_as_node_interrupted(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    recorder = RunRecorder(progress=sink)
    scenario = (
        '{"candidate": {"name": "ai shock", "revenue_change_pct": -12.0},'
        ' "mapping_notes": ["mapped"]}'
    )
    config = RunConfig(
        include_ml=False,
        seed=1001,
        scenario_request=ScenarioRequest(kind="text", text="revenue falls"),
    )
    outcome = _run_graph(
        FakeChatModel(responses={"scenario": scenario}), recorder, analysis, config
    )
    assert outcome.status == "awaiting_confirmation"
    sink.flush()
    rows = journal(factory, analysis)
    interrupted = [e for e in rows if e.type == "node_interrupted"]
    assert len(interrupted) == 1 and interrupted[0].payload["node"] == "scenario_translator"
    # an interrupted node has no completion event
    assert [e.payload["node"] for e in rows if e.type == "node_completed"].count(
        "scenario_translator"
    ) == 0


def test_a_refused_node_is_not_announced(factory: Factory) -> None:
    from backend.core.errors import AppError

    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    clock = {"now": 0.0}
    recorder = RunRecorder(timeout_seconds=1, clock=lambda: clock["now"], progress=sink)
    recorder.resume_clock()
    clock["now"] = 5.0  # the deadline has passed before the first node
    graph = build_orchestration_graph(
        _dataset, model=instrument_model(FakeChatModel(), recorder), recorder=recorder
    )
    with pytest.raises(AppError):
        run_graph_compact(
            graph,
            run_id=uuid.uuid4(),
            analysis_id=analysis,
            company_id=uuid.uuid4(),
            config=RunConfig(include_ml=False, seed=1001),
        )
    sink.flush()
    assert journal(factory, analysis) == []  # never announced, never completed
