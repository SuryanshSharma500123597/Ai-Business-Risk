# ruff: noqa: F811
"""Stage 4C-2: the stream and service on a real database with real threads.

Uses the file-backed SQLite (or ``ABR_VERIFY_PG_URL`` PostgreSQL) fixtures of the concurrency
module, because these tests need genuinely concurrent connections.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from backend.agents.state import RunConfig
from backend.app import progress_stream as ps
from backend.app.services import analyses as analyses_service
from backend.app.services.analyses import AnalysisRunner, AnalysisService, _PausedRun
from backend.core.errors import AppError
from backend.database.models import Analysis
from backend.observability import run_progress as rp
from backend.observability.run_progress import (
    COMPLETE,
    RunProgress,
    apply_transition,
    commit_transition,
    make_draft,
)

# the real-concurrency fixtures and helpers are shared with the 4C-1 concurrency tests
from backend.tests.integration.test_run_events_concurrency import (  # noqa: F401
    engine,
    factory,
    journal,
    make_analysis,
    run_in_threads,
    statuses,
)

Factory = sessionmaker[Session]


class CountingFactory:
    """A session factory that counts the sessions open at any moment."""

    def __init__(self, inner: Factory) -> None:
        self._inner = inner
        self.open = 0
        self.max_open = 0
        self.opened = 0
        self._lock = threading.Lock()

    def __call__(self) -> Session:
        session = self._inner()
        outer = self
        original_close = session.close

        with self._lock:
            self.open += 1
            self.opened += 1
            self.max_open = max(self.max_open, self.open)

        def close() -> None:
            with outer._lock:
                if getattr(session, "_counted_open", True):
                    session._counted_open = False  # type: ignore[attr-defined]
                    outer.open -= 1
            original_close()

        session.close = close  # type: ignore[method-assign]
        return session


def test_the_stream_holds_no_database_session_while_it_waits(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    for i in range(3):
        sink.emit("node_started", {"node": f"n{i}"})
    assert sink.flush()
    counting = CountingFactory(factory)
    waits: list[int] = []
    polls = {"n": 0}

    async def sleep(seconds: float) -> None:
        waits.append(counting.open)  # no session may be open during a wait
        polls["n"] += 1

    async def disconnected() -> bool:
        return polls["n"] >= 4

    async def collect() -> list[str]:
        chunks: list[str] = []
        async for chunk in ps.stream_events(
            lambda cursor: ps.read_page(counting, analysis, cursor, ps.PAGE_SIZE),
            analysis_id=analysis,
            after=-1,
            is_disconnected=disconnected,
            expires_at=time.time() + 600,
            sleep=sleep,
        ):
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(collect())
    assert [c.split("\n")[0] for c in chunks[1:]] == ["id: 0", "id: 1", "id: 2"]
    assert waits and set(waits) == {0}  # nothing was held across any wait
    assert counting.max_open == 1  # and never two sessions at once for one stream
    assert counting.opened >= 5 and counting.open == 0  # a fresh short session per poll


def test_concurrent_readers_see_every_event_once_in_order_and_end_together(
    factory: Factory,
) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    total = 60
    seen: dict[int, list[int]] = {}

    def writer() -> str:
        sink = RunProgress(factory, analysis, run)
        for i in range(total):
            sink.emit("node_started", {"node": f"n{i}"})
            if i % 5 == 4:
                sink.flush()
                time.sleep(0.005)
        sink.flush()
        commit_transition(
            factory,
            lambda s, _i: apply_transition(s, COMPLETE, analysis, run_id=run),
        )
        return "written"

    def reader(index: int) -> Callable[[], str]:
        def job() -> str:
            cursor, collected = -1, []
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                page = ps.read_page(factory, analysis, cursor, 7)  # small pages: many reads
                for ev in page.events:
                    collected.append(ev["seq"])
                    cursor = ev["seq"]
                if page.terminal:
                    seen[index] = collected
                    return "done"
                if not page.events:
                    time.sleep(0.005)
            raise AssertionError("a reader never saw the terminal event")

        return job

    results = run_in_threads([writer, *[reader(i) for i in range(4)]])
    assert results == ["written", "done", "done", "done", "done"], results
    expected = list(range(total + 1))  # the events plus the single terminal event
    assert all(seen[i] == expected for i in range(4))  # complete, in order, no duplicate, no gap


def _paused_state(factory: Factory) -> tuple[Any, Any]:
    return make_analysis(factory, "running", "awaiting_confirmation")


def _cancel_resume_race(
    factory: Factory, resumed_runs: list[Any]
) -> tuple[str, str, Any, Any, AnalysisRunner]:
    """One paused analysis: cancel and resume start together (the claim decides in memory)."""
    analysis_id, run_id = _paused_state(factory)
    runner = AnalysisRunner()
    runner._keep(
        analysis_id,
        _PausedRun(
            graph=object(),
            run_id=run_id,
            company_id=uuid.uuid4(),
            config=RunConfig(),
            recorder=None,
            progress=None,
        ),
    )
    resumed_runs.clear()

    def do_cancel() -> str:
        with factory() as session:
            analysis = session.get(Analysis, analysis_id)
            assert analysis is not None
            try:
                AnalysisService(session).cancel(analysis, runner, uuid.uuid4())
            except AppError as exc:
                return f"rejected:{exc.code}"
            return "cancelled"

    def do_resume() -> str:
        runner.resume(analysis_id, {"decision": "cancel"}, factory)
        return "resumed" if resumed_runs else "no-op"

    cancel_result, resume_result = run_in_threads([do_cancel, do_resume])
    return cancel_result, resume_result, analysis_id, run_id, runner


def test_cancel_versus_resume_through_the_service_has_exactly_one_winner(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    resumed_runs: list[Any] = []
    monkeypatch.setattr(
        AnalysisRunner, "_invoke", lambda self, f, a, r, call, paused: resumed_runs.append(a)
    )
    cancel_wins = resume_wins = 0
    for _ in range(100):
        outcome_cancel, outcome_resume, analysis_id, run_id, runner = _cancel_resume_race(
            factory, resumed_runs
        )
        winners = (outcome_cancel == "cancelled") + (outcome_resume == "resumed")
        assert winners == 1, (outcome_cancel, outcome_resume)  # exactly one operation wins
        status, run_status = statuses(factory, analysis_id, run_id)
        events = [e.type for e in journal(factory, analysis_id)]
        assert runner.has_paused(analysis_id) is False  # the single claim was consumed
        if outcome_cancel == "cancelled":
            cancel_wins += 1
            assert (status, run_status) == ("cancelled", "cancelled")
            assert events == ["cancelled"]
        else:
            resume_wins += 1
            assert (status, run_status) == ("running", "running")
            assert events == ["resumed"] and outcome_cancel.startswith("rejected")
    assert cancel_wins + resume_wins == 100


def test_the_service_transitions_use_the_stage_4c1_primitives(factory: Factory) -> None:
    # a regression guard: the lock-first fix for run-guarded transitions is still in force
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    seen: list[str] = []
    original = rp.lock_analysis

    def spy(session: Session, analysis_id: Any) -> Any:
        seen.append("lock")
        return original(session, analysis_id)

    rp.lock_analysis = spy
    try:
        with factory() as session:
            result = apply_transition(session, rp.CANCEL_PAUSED, analysis, run_id=run)
            assert result.won
            session.commit()
    finally:
        rp.lock_analysis = original
    assert seen == ["lock"]  # the analysis lock is its own statement, before the guarded UPDATE
    assert make_draft("cancelled", {}).source_key == "terminal"
    assert analyses_service.recover_orphaned_analyses is not None
