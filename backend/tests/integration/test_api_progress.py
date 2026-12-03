"""Stage 4C-2 through the real API: the journal's lifecycle events, ``/progress`` and ``/events``.

Background tasks run inside the TestClient request cycle, so a run has finished (or paused) by the
time ``POST`` returns. Models are fakes; nothing sleeps except one bounded token-expiry wait.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from backend.agents import graph as graph_module
from backend.agents.nodes import human_review
from backend.app import progress_stream
from backend.app.security import create_access_token
from backend.app.services import analyses as analyses_service
from backend.core.config import Settings
from backend.database.models import Analysis, Company, RunEvent, Scenario, User
from backend.observability import run_progress as rp
from backend.tests.agents.fakes import FakeChatModel, UsageFakeChatModel
from backend.tests.integration.conftest import synthetic_company_body

Headers = Callable[[str], dict[str, str]]
pytestmark = pytest.mark.usefixtures("agent_commentary_on")


SCENARIO_TEXT = {"mode": "text", "text": "revenue drops about 12%"}
CANDIDATE = json.dumps(
    {
        "candidate": {"name": "AI revenue shock", "revenue_change_pct": -12.0},
        "mapping_notes": ["mapped the revenue decline"],
    }
)


@pytest.fixture()
def owner(make_user: Headers) -> dict[str, str]:
    return make_user("owner@example.com")


@pytest.fixture()
def other(make_user: Headers) -> dict[str, str]:
    return make_user("other@example.com")


def use_model(monkeypatch: pytest.MonkeyPatch, model: Any) -> None:
    monkeypatch.setattr(analyses_service, "get_chat_model", lambda: model)


def translator() -> FakeChatModel:
    return FakeChatModel(responses={"scenario": CANDIDATE})


def company(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/companies", json=synthetic_company_body(), headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def analyse(client: TestClient, headers: dict[str, str], **body: Any) -> str:
    response = client.post(
        f"/api/v1/companies/{company(client, headers)}/analyses", json=body, headers=headers
    )
    assert response.status_code == 202, response.text
    return str(response.json()["analysis_id"])


def get(client: TestClient, headers: dict[str, str], path: str) -> Any:
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def progress(
    client: TestClient, headers: dict[str, str], analysis_id: str, **params: Any
) -> dict[str, Any]:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    path = f"/api/v1/analyses/{analysis_id}/progress" + (f"?{query}" if query else "")
    return dict(get(client, headers, path))


def all_events(
    client: TestClient, headers: dict[str, str], analysis_id: str
) -> list[dict[str, Any]]:
    cursor, collected = -1, []
    while True:
        page = progress(client, headers, analysis_id, after=cursor, limit=200)
        collected.extend(page["events"])
        if not page["events"]:
            return collected
        cursor = page["last_seq"]


def types(events: list[dict[str, Any]]) -> list[str]:
    return [e["type"] for e in events]


def assert_ordered(events: list[dict[str, Any]]) -> None:
    assert [e["seq"] for e in events] == list(range(len(events)))
    assert all(e["ts"] for e in events)


def terminal_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] in ("completed", "failed", "cancelled")]


def pending_analysis(
    client: TestClient, headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> str:
    """An analysis the background task never started (it stays ``pending``)."""
    monkeypatch.setattr(analyses_service.AnalysisRunner, "start", lambda *a, **k: None)
    return analyse(client, headers)


def paused_analysis(
    client: TestClient, headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> tuple[str, str]:
    use_model(monkeypatch, translator())
    analysis_id = analyse(client, headers, scenario=SCENARIO_TEXT)
    status = get(client, headers, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "running" and status["pending_scenario_id"]
    return analysis_id, str(status["pending_scenario_id"])


# --- lifecycle events --------------------


def test_a_completed_run_journals_start_nodes_and_exactly_one_terminal(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel(usage=(10, 5)))
    analysis_id = analyse(api_client, owner)
    events = all_events(api_client, owner, analysis_id)
    assert_ordered(events)
    assert events[0]["type"] == "run_started" and types(events).count("run_started") == 1
    (terminal,) = terminal_events(events)
    assert terminal is events[-1] and terminal["type"] == "completed"
    assert terminal["status"] == "completed"
    score = get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["composite_score"]
    assert terminal["composite_score"] == score
    assert terminal["journal"]["recovered"] is False and terminal["journal"]["complete"] is True
    assert terminal["journal"]["dropped"] == 0 and terminal["journal"]["unflushed"] == 0
    page = progress(api_client, owner, analysis_id)
    assert page["status"] == "completed"


def test_the_journal_mirrors_the_trace_without_changing_it(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel(usage=(10, 5)))
    analysis_id = analyse(api_client, owner)
    events = all_events(api_client, owner, analysis_id)
    trace = get(api_client, owner, f"/api/v1/analyses/{analysis_id}/trace")
    nodes = [s["node"] for s in trace["steps"]]
    assert [e["node"] for e in events if e["type"] == "node_started"] == nodes
    assert [e["node"] for e in events if e["type"] == "node_completed"] == nodes
    assert types(events).count("llm_call") == len(trace["llm_calls"]) == 5
    rules = [e["rule"] for e in trace["guardrail_events"] if e["rule"] != "node_execution"]
    assert [e["rule"] for e in events if e["type"] == "guardrail_event"] == rules
    assert trace["usage"]["tokens_in"] == 50 and trace["usage"]["steps"] == len(nodes)
    risks = get(api_client, owner, f"/api/v1/analyses/{analysis_id}/risks")
    assert risks["composite"]["score"] == events[-1]["composite_score"]


def test_event_payloads_follow_the_contract(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, FakeChatModel())  # reports no token usage
    events = all_events(api_client, owner, analyse(api_client, owner))
    started = next(e for e in events if e["type"] == "node_started")
    assert set(started) >= {"analysis_id", "seq", "type", "ts", "node", "agent"}
    assert any(e["type"] == "node_started" and e["agent"] is None for e in events)  # nullable
    done = next(e for e in events if e["type"] == "node_completed")
    assert done["status"] == "ok" and set(done["summary"]) == {"llm_calls", "keys"}
    call = next(e for e in events if e["type"] == "llm_call")
    assert call["tokens_in"] is None and call["tokens_out"] is None  # unknown stays null
    assert call["status"] == "ok" and call["purpose"] and "latency_ms" in call
    assert "node_execution" not in {e["rule"] for e in events if e["type"] == "guardrail_event"}
    assert not {"prompt", "response", "text"} & set(call)  # no prompt or model content


def test_needs_review_is_a_completed_event_with_that_status(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(human_review, "COMPOSITE_REVIEW_THRESHOLD", 0.0)
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "needs_review"
    events = all_events(api_client, owner, analysis_id)
    (terminal,) = terminal_events(events)
    assert terminal["type"] == "completed" and terminal["status"] == "needs_review"
    assert any(e["type"] == "guardrail_event" and e["rule"] == "human_review" for e in events)


def test_a_crashed_run_journals_one_failed_terminal(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def crashing() -> Any:
        def ml_anomaly(state: Any) -> Any:
            raise RuntimeError("boom")

        return ml_anomaly

    monkeypatch.setattr(graph_module, "make_ml_anomaly_node", crashing)
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    status = get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "failed" and status["error"]["code"] == "INTERNAL_ERROR"
    events = all_events(api_client, owner, analysis_id)
    assert_ordered(events)
    (terminal,) = terminal_events(events)
    assert terminal is events[-1] and terminal["type"] == "failed"
    assert set(terminal["error"]) == {"code", "message"}
    assert terminal["error"]["code"] == "INTERNAL_ERROR"
    assert "boom" not in json.dumps(terminal)  # the exception text is never exposed
    last_node = [e for e in events if e["type"] in ("node_started", "node_completed")][-2:]
    assert [e["type"] for e in last_node] == ["node_started", "node_completed"]
    assert last_node[-1]["node"] == "ml_anomaly" and last_node[-1]["status"] == "error"
    trace = get(api_client, owner, f"/api/v1/analyses/{analysis_id}/trace")
    assert trace["steps"][-1]["status"] == "error"  # the existing partial trace is unchanged


def test_a_token_budget_stop_journals_the_guardrail_then_failed(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(_env_file=None).model_copy(update={"run_budget_tokens": 100})
    monkeypatch.setattr(analyses_service, "get_settings", lambda: settings)
    use_model(monkeypatch, UsageFakeChatModel(usage=(60, 50)))
    analysis_id = analyse(api_client, owner)
    events = all_events(api_client, owner, analysis_id)
    assert types(events)[-1] == "failed" and len(terminal_events(events)) == 1
    assert events[-1]["error"]["code"] == "GUARDRAIL_BLOCKED"
    stop = events[-2]
    assert stop["type"] == "guardrail_event" and stop["rule"] == "token_budget"
    assert (stop["severity"], stop["action"]) == ("block", "fail_run")


def test_a_missing_company_fails_with_a_failed_event_and_no_nodes(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(analyses_service, "load_company", lambda session, company_id: None)
    analysis_id = analyse(api_client, owner)
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "failed"
    events = all_events(api_client, owner, analysis_id)
    assert types(events) == ["run_started", "failed"]
    assert events[-1]["error"]["code"] == "NOT_FOUND"


def test_a_weights_error_is_rejected_at_start_without_a_run(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.core.errors import AppError, ErrorCode

    def refuse(session: Any, weights_id: Any) -> Any:
        raise AppError(ErrorCode.NOT_FOUND, "weights not found")

    monkeypatch.setattr(analyses_service, "_resolve_weights", refuse)
    analysis_id = analyse(api_client, owner)
    status = get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "failed" and status["error"]["code"] == "NOT_FOUND"
    assert status["started_at"] is None  # it never started
    events = all_events(api_client, owner, analysis_id)
    assert types(events) == ["failed"]  # no run_started, no fabricated run
    with api_session_factory() as session:
        from backend.database.models import AgentRun

        assert session.scalar(select(func.count()).select_from(AgentRun)) == 0


# --- pause, resume, cancel --------------------


def test_pause_then_confirm_journals_paused_resumed_and_one_terminal(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    paused = all_events(api_client, owner, analysis_id)
    assert types(paused)[-1] == "paused" and not terminal_events(paused)
    assert "node_interrupted" in types(paused)
    assert progress(api_client, owner, analysis_id)["terminal"] is False  # still running
    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200, confirmed.text
    events = all_events(api_client, owner, analysis_id)
    assert_ordered(events)
    assert events[: len(paused)] == paused  # the history never changes: replay is stable
    assert types(events)[len(paused)] == "resumed"
    (terminal,) = terminal_events(events)
    assert terminal is events[-1] and terminal["status"] == "completed"
    assert types(events).count("paused") == 1 and types(events).count("resumed") == 1
    # LangGraph re-runs the interrupted node on resume: it starts again, then completes
    interrupted = next(e["node"] for e in events if e["type"] == "node_interrupted")
    after_resume = events[len(paused) :]
    assert [e["type"] for e in after_resume if e.get("node") == interrupted][:2] == [
        "node_started",
        "node_completed",
    ]


def test_scenario_cancel_resumes_without_a_scenario_and_still_completes_once(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    assert (
        api_client.post(f"/api/v1/scenarios/{scenario_id}/cancel", headers=owner).status_code == 200
    )
    events = all_events(api_client, owner, analysis_id)
    assert "resumed" in types(events) and len(terminal_events(events)) == 1
    assert events[-1]["type"] == "completed"


def test_cancelling_a_pending_analysis_journals_one_cancelled_event(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id = pending_analysis(api_client, owner, monkeypatch)
    assert progress(api_client, owner, analysis_id) == {
        "events": [],
        "last_seq": -1,
        "status": "pending",
        "terminal": False,
    }
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    events = all_events(api_client, owner, analysis_id)
    assert types(events) == ["cancelled"] and events[0]["seq"] == 0
    assert progress(api_client, owner, analysis_id)["terminal"] is True
    again = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert again.status_code == 409  # a terminal analysis cannot be cancelled again
    assert types(all_events(api_client, owner, analysis_id)) == ["cancelled"]


def test_cancelling_a_paused_analysis_journals_one_cancelled_event_and_keeps_the_audit(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    from backend.database.models import AuditLog

    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    events = all_events(api_client, owner, analysis_id)
    assert_ordered(events)
    assert types(events)[-2:] == ["paused", "cancelled"] and len(terminal_events(events)) == 1
    assert "resumed" not in types(events)
    with api_session_factory() as session:
        scenario = session.get(Scenario, uuid.UUID(scenario_id))
        assert scenario is not None and scenario.status == "cancelled"
        actions = [a.action for a in session.scalars(select(AuditLog))]
        assert "analysis.cancel" in actions
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    assert runner.has_paused(uuid.UUID(analysis_id)) is False
    late = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert late.status_code == 409
    assert types(all_events(api_client, owner, analysis_id))[-1] == "cancelled"  # nothing later


def test_cancel_and_resume_share_one_claim_so_exactly_one_wins(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    claimed = runner.claim_paused(uuid.UUID(analysis_id))  # resume got there first
    assert claimed is not None
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 409  # cancel cannot also win
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "running"
    assert not terminal_events(all_events(api_client, owner, analysis_id))
    runner.restore_paused(uuid.UUID(analysis_id), claimed)
    assert (
        api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner).status_code == 200
    )
    # the reverse: the run is gone, so a resume that arrives later is a no-op
    runner.resume(
        uuid.UUID(analysis_id),
        {"decision": "cancel"},
        api_client.app.state.session_factory,  # type: ignore[attr-defined]
    )
    events = all_events(api_client, owner, analysis_id)
    assert types(events)[-1] == "cancelled" and "resumed" not in types(events)


def test_a_failed_cancel_transaction_restores_the_paused_run(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]

    def broken(*_a: Any, **_k: Any) -> Any:
        raise OperationalError("stmt", {}, Exception("database is down"))

    with monkeypatch.context() as patch:
        patch.setattr(analyses_service, "commit_transition", broken)
        failing = TestClient(api_client.app, raise_server_exceptions=False)
        response = failing.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
        assert response.status_code == 500
    assert runner.has_paused(uuid.UUID(analysis_id)) is True  # nothing committed: still resumable
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "running"
    confirmed = api_client.post(f"/api/v1/scenarios/{scenario_id}/confirm", headers=owner)
    assert confirmed.status_code == 200
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "completed"


def test_a_lost_cancel_is_not_restored(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, _ = paused_analysis(api_client, owner, monkeypatch)
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    real = analyses_service.commit_transition

    def recovery_wins_first(factory: Any, build: Any, **kwargs: Any) -> Any:
        # between cancel's pre-check and its transaction another terminal transition commits
        monkeypatch.setattr(analyses_service, "commit_transition", real)
        assert analyses_service.recover_orphaned_analyses(api_session_factory) == 1
        return real(factory, build, **kwargs)

    monkeypatch.setattr(analyses_service, "commit_transition", recovery_wins_first)
    response = api_client.post(f"/api/v1/analyses/{analysis_id}/cancel", headers=owner)
    assert response.status_code == 409
    assert response.json()["error"]["details"]["status"] == "failed"  # the winner is reported
    assert runner.has_paused(uuid.UUID(analysis_id)) is False  # a lost claim is not put back
    events = all_events(api_client, owner, analysis_id)
    assert types(events)[-1] == "failed" and len(terminal_events(events)) == 1
    assert get(api_client, owner, f"/api/v1/analyses/{analysis_id}")["status"] == "failed"


# --- startup recovery --------------------


def test_recovery_journals_a_recovered_failed_event_once(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, scenario_id = paused_analysis(api_client, owner, monkeypatch)
    before = all_events(api_client, owner, analysis_id)
    runner = api_client.app.state.analysis_runner  # type: ignore[attr-defined]
    runner.discard(uuid.UUID(analysis_id))  # the restart loses the paused graph
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 1
    events = all_events(api_client, owner, analysis_id)
    assert events[: len(before)] == before and len(events) == len(before) + 1
    (terminal,) = terminal_events(events)
    assert terminal["type"] == "failed" and terminal["error"]["code"] == "RUN_STATE_INVALID"
    journal = terminal["journal"]
    assert journal["recovered"] is True and "complete" not in journal  # unknowable after a crash
    assert journal["last_persisted_seq"] == before[-1]["seq"]
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 0  # idempotent
    assert len(all_events(api_client, owner, analysis_id)) == len(events)
    scenarios = get(api_client, owner, f"/api/v1/analyses/{analysis_id}/scenarios")["items"]
    assert [s["status"] for s in scenarios] == ["cancelled"]


def test_recovery_never_touches_a_terminal_analysis_or_a_standalone_scenario(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    use_model(monkeypatch, translator())
    done = analyse(api_client, owner)
    done_events = all_events(api_client, owner, done)
    standalone = api_client.post(
        f"/api/v1/analyses/{done}/scenarios", json=SCENARIO_TEXT, headers=owner
    )
    assert standalone.status_code == 201, standalone.text
    assert analyses_service.recover_orphaned_analyses(api_session_factory) == 0
    assert all_events(api_client, owner, done) == done_events
    assert get(api_client, owner, f"/api/v1/analyses/{done}")["status"] == "completed"
    items = get(api_client, owner, f"/api/v1/analyses/{done}/scenarios")["items"]
    assert [i["status"] for i in items] == ["awaiting_confirmation"]  # the standalone one survives


# --- journal failures --------------------


def test_a_broken_journal_never_changes_the_analysis_results(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel(usage=(10, 5)))
    reference = analyse(api_client, owner)
    ref_risks = get(api_client, owner, f"/api/v1/analyses/{reference}/risks")["composite"]["score"]
    ref_nodes = [
        s["node"] for s in get(api_client, owner, f"/api/v1/analyses/{reference}/trace")["steps"]
    ]

    def broken(*_a: Any, **_k: Any) -> Any:
        raise OperationalError("stmt", {}, Exception("database is down"))

    real = analyses_service.RunProgress
    monkeypatch.setattr(
        analyses_service,
        "RunProgress",
        lambda *a, **k: real(*a, sleep=lambda _s: None, **k),
    )
    monkeypatch.setattr(rp, "append_events", broken)  # every progress flush fails
    analysis_id = analyse(api_client, owner)
    status = get(api_client, owner, f"/api/v1/analyses/{analysis_id}")
    assert status["status"] == "completed" and status["composite_score"] == ref_risks
    trace = get(api_client, owner, f"/api/v1/analyses/{analysis_id}/trace")
    assert [s["node"] for s in trace["steps"]] == ref_nodes  # the trace is unchanged
    events = all_events(api_client, owner, analysis_id)
    assert_ordered(events)
    (terminal,) = terminal_events(events)
    assert terminal["type"] == "completed"
    # the buffered events rode in the terminal transaction, in order, so nothing was lost
    assert [e["node"] for e in events if e["type"] == "node_started"] == ref_nodes
    assert terminal["journal"]["flush_failures"] > 0 and terminal["journal"]["degraded"] is True
    assert terminal["journal"]["unflushed"] == 0 and terminal["journal"]["complete"] is True


# --- /progress --------------------


def test_progress_pages_by_cursor_in_order(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    everything = all_events(api_client, owner, analysis_id)
    first = progress(api_client, owner, analysis_id, limit=5)
    assert [e["seq"] for e in first["events"]] == [0, 1, 2, 3, 4] and first["last_seq"] == 4
    assert first["terminal"] is False and first["status"] == "completed"  # more pages follow
    second = progress(api_client, owner, analysis_id, after=first["last_seq"], limit=5)
    assert [e["seq"] for e in second["events"]] == [5, 6, 7, 8, 9]  # after is a cursor, not offset
    end = progress(api_client, owner, analysis_id, after=everything[-1]["seq"])
    assert end == {
        "events": [],
        "last_seq": everything[-1]["seq"],
        "status": "completed",
        "terminal": True,
    }
    beyond = progress(api_client, owner, analysis_id, after=10_000)
    assert beyond["events"] == [] and beyond["last_seq"] == 10_000 and beyond["terminal"] is True
    last_page = progress(api_client, owner, analysis_id, after=everything[-2]["seq"])
    assert types(last_page["events"]) == ["completed"] and last_page["terminal"] is True


@pytest.mark.parametrize("params", ["after=-2", "limit=0", "limit=201", "after=x", "limit=x"])
def test_progress_validates_its_parameters(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch, params: str
) -> None:
    analysis_id = pending_analysis(api_client, owner, monkeypatch)
    response = api_client.get(f"/api/v1/analyses/{analysis_id}/progress?{params}", headers=owner)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_progress_is_owner_only_and_needs_a_token(
    api_client: TestClient,
    owner: dict[str, str],
    other: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    path = f"/api/v1/analyses/{analysis_id}/progress"
    assert api_client.get(path).status_code == 401
    assert api_client.get(path, headers={"Authorization": "Bearer nonsense"}).status_code == 401
    hidden = api_client.get(path, headers=other)
    assert hidden.status_code == 404 and hidden.json()["error"]["code"] == "NOT_FOUND"
    assert "node" not in hidden.text  # no event payload leaks
    missing = api_client.get(f"/api/v1/analyses/{uuid.uuid4()}/progress", headers=owner)
    assert missing.status_code == 404


def test_progress_is_read_only(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)

    def snapshot() -> tuple[Any, Any]:
        with api_session_factory() as session:
            row = session.get(Analysis, uuid.UUID(analysis_id))
            assert row is not None
            events = [
                (e.seq, e.type, json.dumps(e.payload, sort_keys=True))
                for e in session.scalars(select(RunEvent).order_by(RunEvent.seq))
            ]
            return (row.status, row.updated_at, row.finished_at), events

    before = snapshot()
    for _ in range(3):
        progress(api_client, owner, analysis_id, after=3, limit=7)
        api_client.get(f"/api/v1/analyses/{analysis_id}/events", headers=owner)
    assert snapshot() == before


# --- /events (SSE) --------------------


def read_sse(
    client: TestClient, headers: dict[str, str], analysis_id: str, **extra: str
) -> tuple[int, dict[str, str], list[dict[str, Any]], str]:
    """Consume a finished stream: status, headers, parsed frames, raw text."""
    with client.stream(
        "GET", f"/api/v1/analyses/{analysis_id}/events", headers={**headers, **extra}
    ) as response:
        raw = "".join(response.iter_text())
        status, resp_headers = response.status_code, dict(response.headers)
    frames: list[dict[str, Any]] = []
    for block in raw.split("\n\n"):
        fields: dict[str, Any] = {}
        for line in block.split("\n"):
            if line.startswith(":") or not line.strip():
                continue
            name, _, value = line.partition(": ")
            fields[name] = value
        if "event" in fields:
            frames.append(fields)
    return status, resp_headers, frames, raw


def test_the_stream_replays_the_whole_journal_and_stops_at_the_terminal_event(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    journal = all_events(api_client, owner, analysis_id)
    status, headers, frames, raw = read_sse(api_client, owner, analysis_id)
    assert status == 200 and headers["content-type"].startswith("text/event-stream")
    assert headers["cache-control"] == "no-cache" and headers["x-accel-buffering"] == "no"
    assert raw.startswith("retry: 3000\n\n")
    assert [int(f["id"]) for f in frames] == [e["seq"] for e in journal]  # ids are the seq
    assert [f["event"] for f in frames] == types(journal)
    assert [json.loads(f["data"]) for f in frames] == journal  # same objects as /progress
    assert frames[-1]["event"] == "completed" and types(journal).count("completed") == 1
    assert progress_stream.limiter.count(uuid.uuid4()) == 0


def test_last_event_id_resumes_after_the_last_event_received(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    journal = all_events(api_client, owner, analysis_id)
    _, _, frames, _ = read_sse(api_client, owner, analysis_id, **{"Last-Event-ID": "6"})
    assert [int(f["id"]) for f in frames] == [e["seq"] for e in journal if e["seq"] > 6]
    _, _, none_left, _ = read_sse(
        api_client, owner, analysis_id, **{"Last-Event-ID": str(journal[-1]["seq"])}
    )
    assert none_left == []  # a reconnect after the terminal event gets nothing and ends
    _, _, beyond, _ = read_sse(api_client, owner, analysis_id, **{"Last-Event-ID": "99999"})
    assert beyond == []


@pytest.mark.parametrize("bad", ["abc", "-1", "1.5"])
def test_an_invalid_last_event_id_is_a_validation_error(
    api_client: TestClient, owner: dict[str, str], monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    analysis_id = pending_analysis(api_client, owner, monkeypatch)
    response = api_client.get(
        f"/api/v1/analyses/{analysis_id}/events", headers={**owner, "Last-Event-ID": bad}
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_the_stream_is_authenticated_and_owner_only(
    api_client: TestClient,
    owner: dict[str, str],
    other: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    path = f"/api/v1/analyses/{analysis_id}/events"
    assert api_client.get(path).status_code == 401
    token = owner["Authorization"].split(" ", 1)[1]
    assert api_client.get(f"{path}?access_token={token}").status_code == 401  # no URL tokens
    assert api_client.get(path, headers={"Authorization": "Bearer nonsense"}).status_code == 401
    hidden = api_client.get(path, headers=other)
    assert hidden.status_code == 404 and "node" not in hidden.text


def test_the_open_stream_cap_is_per_user_and_released(
    api_client: TestClient,
    owner: dict[str, str],
    other: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    analysis_id = analyse(api_client, owner)
    with api_session_factory() as session:
        owner_id = session.scalars(select(User).where(User.email == "owner@example.com")).one().id
        other_id = session.scalars(select(User).where(User.email == "other@example.com")).one().id
    for _ in range(progress_stream.MAX_STREAMS_PER_USER):
        assert progress_stream.limiter.acquire(owner_id)
    try:
        response = api_client.get(f"/api/v1/analyses/{analysis_id}/events", headers=owner)
        assert response.status_code == 429 and response.json()["error"]["code"] == "RATE_LIMITED"
        assert progress_stream.limiter.count(other_id) == 0  # another user is unaffected
    finally:
        for _ in range(progress_stream.MAX_STREAMS_PER_USER):
            progress_stream.limiter.release(owner_id)
    status, _, frames, _ = read_sse(api_client, owner, analysis_id)
    assert status == 200 and frames
    assert progress_stream.limiter.count(owner_id) == 0  # released when the stream ended


def test_a_stream_never_outlives_its_token(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    analysis_id, _ = paused_analysis(api_client, owner, monkeypatch)  # still running: stays open
    with api_session_factory() as session:
        user_id = session.scalars(select(User).where(User.email == "owner@example.com")).one().id
    short = {"Authorization": "Bearer " + create_access_token(user_id, timedelta(seconds=3))}
    monkeypatch.setattr(progress_stream, "POLL_INTERVAL_SECONDS", 0.05)
    status, _, frames, raw = read_sse(api_client, short, analysis_id)
    assert status == 200 and frames[-1]["event"] == "auth_expired"
    assert "id" not in frames[-1]  # transient: never stored, never a Last-Event-ID
    assert json.loads(frames[-1]["data"]) == {"reason": "token_expired"}
    assert [f["event"] for f in frames[:-1]][-1] == "paused"  # replay came first
    assert "completed" not in [f["event"] for f in frames]  # never reached a terminal event


def test_the_stream_for_an_analysis_finished_before_the_journal_closes_cleanly(
    api_client: TestClient,
    owner: dict[str, str],
    api_session_factory: sessionmaker[Session],
) -> None:
    with api_session_factory() as session:
        user = session.scalars(select(User)).first()
        assert user is not None
        owned = Company(name="legacy", sector="s", data_origin="manual", user_id=user.id)
        session.add(owned)
        session.flush()
        legacy = Analysis(company_id=owned.id, status="completed", config={})
        session.add(legacy)
        session.commit()
        legacy_id = str(legacy.id)
    page = progress(api_client, owner, legacy_id)
    assert page == {"events": [], "last_seq": -1, "status": "completed", "terminal": True}
    status, _, frames, _ = read_sse(api_client, owner, legacy_id)
    assert status == 200 and len(frames) == 1
    data = json.loads(frames[0]["data"])
    assert frames[0]["event"] == "completed" and "id" not in frames[0]
    assert data["synthetic"] is True and data["status"] == "completed"


# --- company deletion --------------------


def test_deleting_a_company_removes_its_journal_and_only_its_journal(
    api_client: TestClient,
    owner: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    api_session_factory: sessionmaker[Session],
) -> None:
    use_model(monkeypatch, UsageFakeChatModel())
    doomed_company = company(api_client, owner)
    accepted = api_client.post(
        f"/api/v1/companies/{doomed_company}/analyses", json={}, headers=owner
    )
    doomed = accepted.json()["analysis_id"]
    kept = analyse(api_client, owner)
    with api_session_factory() as session:
        assert session.scalar(
            select(func.count())
            .select_from(RunEvent)
            .where(RunEvent.analysis_id == uuid.UUID(doomed))
        )
    kept_events = all_events(api_client, owner, kept)
    response = api_client.delete(f"/api/v1/companies/{doomed_company}", headers=owner)
    assert response.status_code in (200, 204), response.text
    with api_session_factory() as session:
        orphans = session.scalar(
            select(func.count())
            .select_from(RunEvent)
            .where(~RunEvent.analysis_id.in_(select(Analysis.id)))
        )
        assert orphans == 0  # nothing is left behind, with or without enforced foreign keys
        assert (
            session.scalar(
                select(func.count())
                .select_from(RunEvent)
                .where(RunEvent.analysis_id == uuid.UUID(doomed))
            )
            == 0
        )
    assert all_events(api_client, owner, kept) == kept_events  # the other analysis is untouched
