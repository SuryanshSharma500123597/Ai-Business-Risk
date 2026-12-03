"""Phase 1 correction: startup recovery is atomic per analysis.

An analysis left ``running`` by a previous process is failed, its ``failed`` journal event is
written, and its own run-origin ``awaiting_confirmation`` scenarios are cancelled in ONE
transaction: all of it or none of it. Standalone scenarios are never touched and no confirmation
audit entry is written.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from backend.app.services import analyses as svc
from backend.database.models import Analysis, AuditLog, Company, RunEvent, Scenario, User

Factory = sessionmaker[Session]


def _paused_analysis(factory: Factory) -> tuple[Any, Any, Any]:
    """A ``running`` analysis with a run-origin and a standalone scenario, both awaiting."""
    with factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@example.com", password_hash="x", role="analyst")
        session.add(user)
        session.flush()
        company = Company(name="c", sector="s", data_origin="synthetic", user_id=user.id)
        session.add(company)
        session.flush()
        analysis = Analysis(company_id=company.id, status="running", config={})
        session.add(analysis)
        session.flush()
        run_scenario = Scenario(
            analysis_id=analysis.id,
            type="ai",
            params={},
            status="awaiting_confirmation",
            origin="run",
        )
        standalone = Scenario(
            analysis_id=analysis.id,
            type="ai",
            params={},
            status="awaiting_confirmation",
            origin="standalone",
        )
        session.add_all([run_scenario, standalone])
        session.commit()
        return analysis.id, run_scenario.id, standalone.id


def _state(factory: Factory, analysis_id: Any, run_id: Any, standalone_id: Any) -> dict[str, Any]:
    with factory() as session:
        return {
            "analysis": session.get(Analysis, analysis_id).status,  # type: ignore[union-attr]
            "run_scenario": session.get(Scenario, run_id).status,  # type: ignore[union-attr]
            "standalone": session.get(Scenario, standalone_id).status,  # type: ignore[union-attr]
            "events": [
                e.type
                for e in session.scalars(
                    select(RunEvent).where(RunEvent.analysis_id == analysis_id)
                )
            ],
            "audit": [a.action for a in session.scalars(select(AuditLog))],
        }


def test_recovery_fails_the_analysis_and_cancels_its_run_scenario_together(
    api_session_factory: Factory,
) -> None:
    analysis_id, run_id, standalone_id = _paused_analysis(api_session_factory)
    assert svc.recover_orphaned_analyses(api_session_factory) == 1
    state = _state(api_session_factory, analysis_id, run_id, standalone_id)
    assert state["analysis"] == "failed" and state["run_scenario"] == "cancelled"
    assert state["standalone"] == "awaiting_confirmation"  # independent of the paused run
    assert state["events"] == ["failed"]  # exactly one terminal event
    assert not [a for a in state["audit"] if a.startswith("scenario.")]  # never a confirmation


def test_a_failure_at_the_scenario_step_rolls_the_whole_recovery_back(
    api_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If cancelling the run scenario fails, the analysis must NOT be left failed without it."""
    analysis_id, run_id, standalone_id = _paused_analysis(api_session_factory)

    def failing_update(*_a: Any, **_k: Any) -> Any:
        raise ProgrammingError("UPDATE scenarios", {}, Exception("simulated failure"))

    monkeypatch.setattr(svc, "update", failing_update)  # only the scenario updates use it
    assert svc.recover_orphaned_analyses(api_session_factory) == 0  # nothing was recovered
    state = _state(api_session_factory, analysis_id, run_id, standalone_id)
    assert state["analysis"] == "running"  # not failed
    assert state["run_scenario"] == "awaiting_confirmation"  # not cancelled
    assert state["events"] == []  # and no terminal event: all of it or none of it
    monkeypatch.undo()

    # the next startup recovers both together
    assert svc.recover_orphaned_analyses(api_session_factory) == 1
    state = _state(api_session_factory, analysis_id, run_id, standalone_id)
    assert (state["analysis"], state["run_scenario"]) == ("failed", "cancelled")
    assert state["events"] == ["failed"]


def test_a_failing_sweep_does_not_hide_the_analyses_already_recovered(
    api_session_factory: Factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id, run_id, standalone_id = _paused_analysis(api_session_factory)
    real_update = svc.update
    calls = {"n": 0}

    def second_call_fails(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] >= 2:  # the first is the in-transaction cancel, the second the sweep
            raise OperationalError("UPDATE scenarios", {}, Exception("simulated failure"))
        return real_update(*args, **kwargs)

    monkeypatch.setattr(svc, "update", second_call_fails)
    assert svc.recover_orphaned_analyses(api_session_factory) == 1  # the count stays truthful
    state = _state(api_session_factory, analysis_id, run_id, standalone_id)
    assert (state["analysis"], state["run_scenario"]) == ("failed", "cancelled")


def test_recovery_is_idempotent_and_never_touches_a_finished_analysis(
    api_session_factory: Factory,
) -> None:
    analysis_id, run_id, standalone_id = _paused_analysis(api_session_factory)
    assert svc.recover_orphaned_analyses(api_session_factory) == 1
    first = _state(api_session_factory, analysis_id, run_id, standalone_id)
    assert svc.recover_orphaned_analyses(api_session_factory) == 0
    assert svc.recover_orphaned_analyses(api_session_factory) == 0
    assert _state(api_session_factory, analysis_id, run_id, standalone_id) == first
    with api_session_factory() as session:  # a finished analysis keeps its own awaiting scenario
        done = Analysis(
            company_id=session.get(Analysis, analysis_id).company_id,  # type: ignore[union-attr]
            status="completed",
            config={},
        )
        session.add(done)
        session.flush()
        keep = Scenario(
            analysis_id=done.id, type="ai", params={}, status="awaiting_confirmation", origin="run"
        )
        session.add(keep)
        session.commit()
        done_id = done.id
    assert svc.recover_orphaned_analyses(api_session_factory) == 0
    with api_session_factory() as session:
        assert session.get(Analysis, done_id).status == "completed"  # type: ignore[union-attr]
