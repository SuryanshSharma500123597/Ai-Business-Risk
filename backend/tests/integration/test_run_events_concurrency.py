"""Stage 4C-1: sequence allocation and transition races under real concurrency.

These tests need real concurrent connections, so they do not use the in-memory SQLite fixtures.
They run on a file-backed SQLite database configured like production (NullPool, WAL, 30 s busy
timeout) or, when ``ABR_VERIFY_PG_URL`` names a scratch PostgreSQL database (the verification
plugin does this), on PostgreSQL. The target database's tables are dropped and recreated.
"""

from __future__ import annotations

import os
import random
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from backend.database.models import AgentRun, Analysis, Base, Company, RunEvent, User
from backend.observability import run_progress as rp
from backend.observability.run_progress import (
    CANCEL_PAUSED,
    CANCEL_PENDING,
    COMPLETE,
    FAIL,
    RECOVER,
    START,
    RunProgress,
    append_events,
    apply_transition,
    commit_transition,
    events_after,
    make_draft,
    pause_run,
    resume_run,
)

Factory = sessionmaker[Session]
ITERATIONS = 200
FAILED = {"code": "INTERNAL_ERROR", "message": "boom"}


@pytest.fixture()
def engine(tmp_path: Path) -> Iterator[Engine]:
    url = os.environ.get("ABR_VERIFY_PG_URL")
    if url:
        eng = create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=30)
        Base.metadata.drop_all(eng)
    else:
        eng = create_engine(
            f"sqlite+pysqlite:///{tmp_path / 'concurrent.db'}",
            connect_args={"timeout": 30},
            poolclass=NullPool,
        )

        @event.listens_for(eng, "first_connect")
        def _wal(dbapi_connection: Any, _record: Any) -> None:
            dbapi_connection.execute("PRAGMA journal_mode=WAL")

    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def factory(engine: Engine) -> Factory:
    return sessionmaker(bind=engine, expire_on_commit=False)


def make_analysis(factory: Factory, status: str, run_status: str | None = None) -> Any:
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
        return events_after(session, analysis_id, -1, 100_000)


def statuses(factory: Factory, analysis_id: Any, run_id: Any) -> tuple[str, str | None]:
    with factory() as session:
        analysis = session.get(Analysis, analysis_id)
        run = session.get(AgentRun, run_id) if run_id is not None else None
        assert analysis is not None
        return analysis.status, (run.status if run is not None else None)


TERMINAL_EVENT_FOR = {
    "completed": "completed",
    "needs_review": "completed",
    "failed": "failed",
    "cancelled": "cancelled",
}


def assert_consistent(factory: Factory, analysis_id: Any, run_id: Any = None) -> str:
    """Status and journal agree: a contiguous seq, at most one terminal event, and it is last."""
    status, _run = statuses(factory, analysis_id, run_id)
    events = journal(factory, analysis_id)
    assert [e.seq for e in events] == list(range(len(events)))
    terminal = [e for e in events if e.source_key == rp.TERMINAL_SOURCE_KEY]
    assert len(terminal) <= 1
    if status in rp.TERMINAL_STATUSES:
        assert len(terminal) == 1 and terminal[0].type == TERMINAL_EVENT_FOR[status]
        assert events[-1] is not None and events[-1].source_key == rp.TERMINAL_SOURCE_KEY
    else:
        assert terminal == []
    return status


def run_in_threads(jobs: list[Callable[[], Any]]) -> list[Any]:
    """Run ``jobs`` together (released by a barrier); return each result or the exception."""
    barrier = threading.Barrier(len(jobs))
    results: list[Any] = [None] * len(jobs)

    def worker(index: int) -> None:
        barrier.wait(timeout=30)
        try:
            results[index] = jobs[index]()
        except Exception as exc:  # noqa: BLE001 - reported by the test
            results[index] = exc

    threads = [threading.Thread(target=worker, args=(i,), name=f"w{i}") for i in range(len(jobs))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
        assert not thread.is_alive(), "a worker hung"
    return results


def transition_job(factory: Factory, spec: rp.TransitionSpec, analysis: Any, **kw: Any) -> Any:
    def job() -> rp.TransitionResult:
        return commit_transition(
            factory, lambda s, _i: apply_transition(s, spec, analysis, **kw)
        ).result

    return job


def resume_job(factory: Factory, analysis: Any, run: Any) -> Callable[[], rp.TransitionResult]:
    def job() -> rp.TransitionResult:
        return commit_transition(factory, lambda s, _i: resume_run(s, analysis, run)).result

    return job


# --- sequence allocation --------------------


@pytest.mark.parametrize("threads", [2, 8])
def test_concurrent_appenders_allocate_unique_gapless_sequences(
    factory: Factory, threads: int
) -> None:
    analysis, _ = make_analysis(factory, "running")
    per_thread, batch = 25, 3

    def appender(tag: int) -> Callable[[], int]:
        def job() -> int:
            for i in range(per_thread):
                drafts = [
                    make_draft("node_started", {"node": f"t{tag}-{i}-{k}"}) for k in range(batch)
                ]
                with factory() as session:  # no retry wrapper: any error fails the test
                    result = append_events(session, analysis, drafts)
                    assert not result.closed
                    session.commit()
            return per_thread

        return job

    results = run_in_threads([appender(t) for t in range(threads)])
    assert results == [per_thread] * threads  # no exception escaped (no lock error, no collision)
    events = journal(factory, analysis)
    total = threads * per_thread * batch
    assert [e.seq for e in events] == list(range(total))  # unique and gapless
    for tag in range(threads):  # each writer's own order is preserved
        mine = [e.payload["node"] for e in events if e.payload["node"].startswith(f"t{tag}-")]
        assert mine == [f"t{tag}-{i}-{k}" for i in range(per_thread) for k in range(batch)]


def test_two_sinks_flushing_concurrently_share_one_ordered_journal(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sinks = [RunProgress(factory, analysis, uuid.uuid4()) for _ in range(2)]

    def job(sink: RunProgress, tag: str) -> Callable[[], bool]:
        def run_sink() -> bool:
            ok = True
            for i in range(30):
                sink.emit("node_started", {"node": f"{tag}{i}"})
                if i % 3 == 2:
                    ok = sink.flush() and ok
            return sink.flush() and ok

        return run_sink

    results = run_in_threads([job(sinks[0], "a"), job(sinks[1], "b")])
    assert results == [True, True]
    events = journal(factory, analysis)
    assert [e.seq for e in events] == list(range(60))
    for tag in ("a", "b"):
        nodes = [e.payload["node"] for e in events if e.payload["node"].startswith(tag)]
        assert nodes == [f"{tag}{i}" for i in range(30)]
    assert len({e.source_key for e in events}) == 60  # no event twice


def test_a_late_flush_after_the_terminal_commit_is_closed_not_appended(factory: Factory) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    sink = RunProgress(factory, analysis, run)
    sink.emit("node_started", {"node": "late"})
    commit_transition(
        factory, lambda s, _i: apply_transition(s, FAIL, analysis, payload={"error": FAILED})
    )
    assert sink.flush() is True and sink.closed
    assert [e.type for e in journal(factory, analysis)] == ["failed"]


# --- deterministic interleavings (a barrier holds the winner open) ------------------


class HoldWinner:
    """Makes thread ``A`` pause inside its transaction after it has won its conditional update."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()
        original = rp._insert_events

        def held(session: Session, analysis_id: Any, drafts: Any) -> Any:
            if threading.current_thread().name == "A":
                self.entered.set()
                assert self.release.wait(60)
            return original(session, analysis_id, drafts)

        monkeypatch.setattr(rp, "_insert_events", held)


def _hold_and_race(
    monkeypatch: pytest.MonkeyPatch, winner: Callable[[], Any], rival: Callable[[], Any]
) -> tuple[Any, Any, float]:
    hold = HoldWinner(monkeypatch)
    out: dict[str, Any] = {}

    def run(name: str, fn: Callable[[], Any]) -> None:
        try:
            out[name] = fn()
        except Exception as exc:  # noqa: BLE001
            out[name] = exc

    a = threading.Thread(target=run, args=("A", winner), name="A")
    b = threading.Thread(target=run, args=("B", rival), name="B")
    a.start()
    assert hold.entered.wait(30), "the winner never reached its commit point"
    b.start()
    time.sleep(0.6)  # B must be waiting on A's lock, not racing past it
    blocked = b.is_alive()
    started = time.monotonic()
    hold.release.set()
    a.join(60)
    b.join(60)
    assert blocked, "the rival finished while the winner still held the analysis lock"
    return out["A"], out["B"], time.monotonic() - started


def test_a_rival_waits_for_the_winner_and_then_loses(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis, run = make_analysis(factory, "running", "running")
    winner = transition_job(factory, COMPLETE, analysis, run_id=run)
    rival = transition_job(factory, FAIL, analysis, payload={"error": FAILED})
    a, b, _ = _hold_and_race(monkeypatch, winner, rival)
    assert a.won and not b.won and b.current_status == "completed"
    assert assert_consistent(factory, analysis, run) == "completed"
    assert [e.type for e in journal(factory, analysis)] == ["completed"]


def test_a_paused_cancel_loses_to_a_resume_without_any_in_memory_claim(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    a, b, _ = _hold_and_race(
        monkeypatch,
        resume_job(factory, analysis, run),
        transition_job(factory, CANCEL_PAUSED, analysis, run_id=run),
    )
    assert a.won and not b.won
    assert statuses(factory, analysis, run) == ("running", "running")
    assert [e.type for e in journal(factory, analysis)] == ["resumed"]  # no terminal event


def test_a_resume_loses_to_a_paused_cancel_without_any_in_memory_claim(
    factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis, run = make_analysis(factory, "running", "awaiting_confirmation")
    a, b, _ = _hold_and_race(
        monkeypatch,
        transition_job(factory, CANCEL_PAUSED, analysis, run_id=run),
        resume_job(factory, analysis, run),
    )
    assert a.won and not b.won
    assert statuses(factory, analysis, run) == ("cancelled", "cancelled")
    assert assert_consistent(factory, analysis, run) == "cancelled"


# --- looped races: exactly one transition wins --------------------


def _race(
    factory: Factory,
    setup: tuple[str, str | None],
    make_jobs: Callable[[Any, Any], list[Callable[[], Any]]],
    expect: Callable[[list[rp.TransitionResult], str, str | None, list[RunEvent]], None],
) -> None:
    wins = [0, 0]
    for _ in range(ITERATIONS):
        analysis, run = make_analysis(factory, *setup)
        results = run_in_threads(make_jobs(analysis, run))
        errors = [r for r in results if isinstance(r, Exception)]
        assert not errors, errors
        assert sum(1 for r in results if r.won) == 1, results  # exactly one winner
        wins[0 if results[0].won else 1] += 1
        status, run_status = statuses(factory, analysis, run)
        assert_consistent(factory, analysis, run)
        expect(results, status, run_status, journal(factory, analysis))
    # both orders really happen (the race is real), unless the scheduler is extremely lopsided
    assert sum(wins) == ITERATIONS


def test_race_start_versus_pending_cancel(factory: Factory) -> None:
    def expect(results: list[Any], status: str, run: str | None, events: list[RunEvent]) -> None:
        if results[0].won:
            assert status == "running" and [e.type for e in events] == ["run_started"]
        else:
            assert status == "cancelled" and [e.type for e in events] == ["cancelled"]

    _race(
        factory,
        ("pending", None),
        lambda a, r: [
            transition_job(factory, START, a),
            transition_job(factory, CANCEL_PENDING, a),
        ],
        expect,
    )


def test_race_paused_cancel_versus_resume(factory: Factory) -> None:
    def expect(results: list[Any], status: str, run: str | None, events: list[RunEvent]) -> None:
        if results[0].won:  # cancel
            assert (status, run) == ("cancelled", "cancelled")
            assert [e.type for e in events] == ["cancelled"]
        else:  # resume
            assert (status, run) == ("running", "running")
            assert [e.type for e in events] == ["resumed"]

    _race(
        factory,
        ("running", "awaiting_confirmation"),
        lambda a, r: [
            transition_job(factory, CANCEL_PAUSED, a, run_id=r),
            resume_job(factory, a, r),
        ],
        expect,
    )


def test_race_failure_versus_paused_cancel(factory: Factory) -> None:
    def expect(results: list[Any], status: str, run: str | None, events: list[RunEvent]) -> None:
        assert status == ("failed" if results[0].won else "cancelled")
        assert [e.type for e in events] == [status]

    _race(
        factory,
        ("running", "awaiting_confirmation"),
        lambda a, r: [
            transition_job(factory, FAIL, a, run_id=r, payload={"error": FAILED}, error=FAILED),
            transition_job(factory, CANCEL_PAUSED, a, run_id=r),
        ],
        expect,
    )


def test_race_recovery_versus_completion(factory: Factory) -> None:
    def expect(results: list[Any], status: str, run: str | None, events: list[RunEvent]) -> None:
        assert status == ("failed" if results[0].won else "completed")
        assert run == ("running" if results[0].won else "completed")
        assert [e.type for e in events] == [status]

    _race(
        factory,
        ("running", "running"),
        lambda a, r: [
            transition_job(factory, RECOVER, a, payload={"error": FAILED}, error=FAILED),
            transition_job(factory, COMPLETE, a, run_id=r),
        ],
        expect,
    )


def test_race_recovery_versus_pending_cancel(factory: Factory) -> None:
    def expect(results: list[Any], status: str, run: str | None, events: list[RunEvent]) -> None:
        assert status == ("failed" if results[0].won else "cancelled")
        assert [e.type for e in events] == [status]

    _race(
        factory,
        ("pending", None),
        lambda a, r: [
            transition_job(factory, RECOVER, a, payload={"error": FAILED}, error=FAILED),
            transition_job(factory, CANCEL_PENDING, a),
        ],
        expect,
    )


def test_race_three_way_terminal_transitions(factory: Factory) -> None:
    for _ in range(60):
        analysis, run = make_analysis(factory, "running", "running")
        results = run_in_threads(
            [
                transition_job(factory, COMPLETE, analysis, run_id=run),
                transition_job(factory, FAIL, analysis, run_id=run, payload={"error": FAILED}),
                transition_job(factory, RECOVER, analysis, payload={"error": FAILED}),
            ]
        )
        assert not [r for r in results if isinstance(r, Exception)], results
        assert sum(1 for r in results if r.won) == 1
        assert_consistent(factory, analysis, run)


# --- mixed operations: no deadlock, no inconsistent state --------------------


def _mixed_operation(factory: Factory, rng: random.Random, analysis: Any, run: Any) -> None:
    """One random operation on one analysis (a function, so no loop variable is captured)."""
    choice = rng.randrange(6)

    def pause(s: Session, _i: bool) -> rp.TransitionResult:
        return pause_run(s, analysis, run)

    def resume(s: Session, _i: bool) -> rp.TransitionResult:
        return resume_run(s, analysis, run)

    def cancel(s: Session, _i: bool) -> rp.TransitionResult:
        return apply_transition(s, CANCEL_PAUSED, analysis, run_id=run)

    def fail(s: Session, _i: bool) -> rp.TransitionResult:
        return apply_transition(s, FAIL, analysis, run_id=run, payload={"error": FAILED})

    def complete(s: Session, _i: bool) -> rp.TransitionResult:
        return apply_transition(s, COMPLETE, analysis, run_id=run)

    if choice == 0:
        commit_transition(factory, pause)
    elif choice == 1:
        commit_transition(factory, resume)
    elif choice == 2 and rng.random() < 0.15:
        commit_transition(factory, cancel)
    elif choice == 3 and rng.random() < 0.1:
        commit_transition(factory, fail)
    elif choice == 4 and rng.random() < 0.1:
        commit_transition(factory, complete)
    else:
        with factory() as session:
            append_events(session, analysis, [make_draft("node_started", {"node": "x"})])
            session.commit()


def test_mixed_pause_resume_cancel_fail_and_progress_never_deadlock_or_diverge(
    factory: Factory,
) -> None:
    analyses = [make_analysis(factory, "running", "running") for _ in range(6)]
    seeds = [random.Random(1000 + i) for i in range(6)]

    def operate(index: int) -> Callable[[], int]:
        rng = seeds[index]

        def job() -> int:
            for _ in range(60):
                analysis, run = rng.choice(analyses)
                _mixed_operation(factory, rng, analysis, run)
            return 60

        return job

    results = run_in_threads([operate(i) for i in range(6)])
    assert results == [60] * 6, results  # nobody raised: no deadlock, no unhandled lock error
    for analysis, run in analyses:
        assert_consistent(factory, analysis, run)
