"""Stage 4C-1: event vocabulary, retry classification and the buffering sink (no database).

The sink is driven with a scripted ``append_events`` and a fake clock/sleep, so every retry,
degradation and accounting rule is checked deterministically and nothing sleeps.
"""

from __future__ import annotations

import math
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy.exc import (
    DataError,
    IntegrityError,
    InterfaceError,
    OperationalError,
    ProgrammingError,
)

from backend.observability import run_progress as rp
from backend.observability.run_progress import (
    AppendResult,
    InvalidEvent,
    RunProgress,
    is_retryable,
    make_draft,
)


def _db_error(kind: type[Exception]) -> Exception:
    return kind("statement", {}, Exception("boom"))


# --- vocabulary and validation --------------------


def test_a_valid_event_becomes_a_normalised_copy() -> None:
    source = {"node": "supervisor", "agent": None, "nested": {"n": 1}}
    draft = make_draft("node_started", source, "run:1")
    assert draft.payload == source and draft.payload is not source
    assert draft.payload["nested"] is not source["nested"]
    assert draft.source_key == "run:1"


@pytest.mark.parametrize(
    ("event_type", "payload"),
    [
        ("not_a_type", {}),
        ("node_started", {}),  # node is required
        ("node_completed", {"node": "x", "status": "degraded"}),  # only ok|error
        ("guardrail_event", {"rule": "r"}),
        ("llm_call", {"purpose": "p"}),  # status is required
        ("progress_gap", {}),
        ("completed", {"status": "failed"}),
        ("failed", {"error": "boom"}),
        ("failed", {"error": {"code": "X"}}),
        ("node_started", {"node": {1, 2}}),  # not JSON-serialisable
        ("node_started", {"node": math.nan}),  # NaN is not valid JSON
        ("node_started", {"node": "x" * 40_000}),  # over the payload cap
    ],
)
def test_invalid_events_are_rejected(event_type: str, payload: Any) -> None:
    with pytest.raises(InvalidEvent):
        make_draft(event_type, payload)


def test_a_non_mapping_payload_is_rejected() -> None:
    with pytest.raises(InvalidEvent):
        make_draft("node_started", ["node"])  # type: ignore[arg-type]


def test_terminal_events_always_use_the_reserved_key() -> None:
    assert make_draft("cancelled", {}).source_key == rp.TERMINAL_SOURCE_KEY
    assert make_draft("completed", {"status": "needs_review"}).source_key == "terminal"
    with pytest.raises(InvalidEvent):
        make_draft("cancelled", {}, "other")
    with pytest.raises(InvalidEvent):
        make_draft("node_started", {"node": "x"}, rp.TERMINAL_SOURCE_KEY)


def test_the_vocabulary_matches_the_approved_plan() -> None:
    assert rp.TERMINAL_TYPES == {"completed", "failed", "cancelled"}
    assert rp.TERMINAL_STATUSES == {"completed", "needs_review", "failed", "cancelled"}
    assert {"node_interrupted", "paused", "resumed", "progress_gap"} <= rp.PROGRESS_TYPES
    assert "run_started" in rp.EVENT_TYPES and "auth_expired" not in rp.EVENT_TYPES


# --- retry classification --------------------


@pytest.mark.parametrize("kind", [OperationalError, IntegrityError, InterfaceError])
def test_transient_database_errors_are_retryable(kind: type[Exception]) -> None:
    assert is_retryable(_db_error(kind))


@pytest.mark.parametrize("error", [_db_error(DataError), _db_error(ProgrammingError), ValueError()])
def test_other_errors_are_not_retryable(error: Exception) -> None:
    assert not is_retryable(error)


# --- the sink --------------------


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0

    def __enter__(self) -> FakeSession:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        return None


class Harness:
    """A sink wired to a scripted ``append_events``."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, **options: Any) -> None:
        self.calls: list[list[rp.EventDraft]] = []
        self.script: list[Any] = []  # exceptions or "closed"; empty means success
        self.sleeps: list[float] = []
        self.now = 0.0
        self.next_seq = 0

        def fake_append(session: Any, analysis_id: Any, drafts: Any) -> AppendResult:
            self.calls.append(list(drafts))
            action = self.script.pop(0) if self.script else "ok"
            if isinstance(action, Exception):
                raise action
            if action == "closed":
                return AppendResult((), 0, closed=True)
            seqs = tuple(range(self.next_seq, self.next_seq + len(drafts)))
            self.next_seq += len(drafts)
            return AppendResult(seqs, 0, closed=False)

        monkeypatch.setattr(rp, "append_events", fake_append)
        self.sink = RunProgress(
            lambda: FakeSession(),  # type: ignore[arg-type,return-value]
            uuid4(),
            uuid4(),
            clock=lambda: self.now,
            sleep=self.sleeps.append,
            **options,
        )

    def emit(self, count: int = 1, kind: str = "node_started") -> None:
        for i in range(count):
            self.sink.emit(kind, {"node": f"n{i}"})


@pytest.fixture()
def harness(monkeypatch: pytest.MonkeyPatch) -> Harness:
    return Harness(monkeypatch)


def test_emit_buffers_with_a_run_scoped_source_key(harness: Harness) -> None:
    harness.emit(3)
    drafts = harness.sink.pending_drafts()
    run = harness.sink.run_id
    assert [d.source_key for d in drafts] == [f"{run}:1", f"{run}:2", f"{run}:3"]
    assert harness.calls == []  # nothing is written until a flush


def test_emit_never_raises_and_counts_what_it_cannot_buffer(harness: Harness) -> None:
    harness.sink.emit("not_a_type", {})
    harness.sink.emit("node_started", {"node": {1}})  # not serialisable
    harness.sink.emit("completed", {"status": "completed"})  # terminal: not emittable here
    harness.sink.emit("progress_gap", {"dropped": 1})  # the sink's own marker: not emittable
    stats = harness.sink.stats()
    assert stats["dropped"] == {"invalid": 4} and stats["buffered"] == 0


def test_a_successful_flush_commits_one_batch_and_clears_the_buffer(harness: Harness) -> None:
    harness.emit(5)
    assert harness.sink.flush() is True
    assert len(harness.calls) == 1 and len(harness.calls[0]) == 5
    assert harness.sink.stats()["buffered"] == 0
    assert harness.sink.stats()["max_seq"] == 4


def test_flushing_an_empty_buffer_does_nothing(harness: Harness) -> None:
    assert harness.sink.flush() is True and harness.calls == []


def test_three_attempts_apply_per_batch_not_per_event(harness: Harness) -> None:
    harness.emit(10)
    harness.script = [_db_error(OperationalError)] * 3
    assert harness.sink.flush() is False
    assert len(harness.calls) == 3  # 3 attempts for the whole batch (not 30)
    assert all(len(batch) == 10 for batch in harness.calls)
    assert harness.sleeps == [0.05, 0.2]  # backoff only between attempts
    stats = harness.sink.stats()
    assert stats["buffered"] == 10  # nothing discarded
    assert stats["consecutive_failures"] == 1 and stats["flush_failures"] == 1


def test_a_transient_failure_is_retried_within_the_same_flush(harness: Harness) -> None:
    harness.emit(2)
    harness.script = [_db_error(OperationalError), _db_error(IntegrityError)]
    assert harness.sink.flush() is True
    assert len(harness.calls) == 3 and harness.sink.stats()["buffered"] == 0
    assert harness.sink.stats()["consecutive_failures"] == 0


def test_five_consecutive_failed_flush_calls_degrade_the_sink(harness: Harness) -> None:
    harness.emit(1)
    for expected in range(1, 5):
        harness.script = [_db_error(OperationalError)] * 3
        assert harness.sink.flush() is False
        assert harness.sink.stats()["consecutive_failures"] == expected
        assert harness.sink.degraded is False
    harness.script = [_db_error(OperationalError)] * 3
    assert harness.sink.flush() is False
    assert harness.sink.degraded is True and harness.sink.stats()["ever_degraded"] is True
    assert len(harness.calls) == 15  # five flush calls x three attempts


def test_a_success_resets_the_consecutive_failures(harness: Harness) -> None:
    harness.emit(1)
    for _ in range(4):
        harness.script = [_db_error(OperationalError)] * 3
        harness.sink.flush()
    assert harness.sink.stats()["consecutive_failures"] == 4
    assert harness.sink.flush() is True  # the database recovered
    stats = harness.sink.stats()
    assert stats["consecutive_failures"] == 0 and stats["flush_failures"] == 4  # total is kept
    harness.emit(1)
    harness.script = [_db_error(OperationalError)] * 3
    harness.sink.flush()
    assert harness.sink.stats()["consecutive_failures"] == 1  # counting starts again from zero
    assert harness.sink.degraded is False


def test_a_degraded_sink_only_probes_and_recovers_on_success(harness: Harness) -> None:
    harness.emit(1)
    for _ in range(5):
        harness.script = [_db_error(OperationalError)] * 3
        harness.sink.flush()
    assert harness.sink.degraded
    before = len(harness.calls)
    harness.now += 5.0  # inside the 10 s probe interval
    assert harness.sink.flush() is False and len(harness.calls) == before  # no database attempt
    harness.now += 10.0  # probe due
    assert harness.sink.flush() is True
    assert harness.sink.degraded is False and harness.sink.stats()["consecutive_failures"] == 0
    assert harness.sink.stats()["ever_degraded"] is True  # remembered for the terminal metadata


def test_a_forced_flush_ignores_the_degraded_gate(harness: Harness) -> None:
    harness.emit(1)
    for _ in range(5):
        harness.script = [_db_error(OperationalError)] * 3
        harness.sink.flush()
    assert harness.sink.flush(force=True) is True


def test_cap_overflow_is_counted_and_reported_as_a_gap_marker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = Harness(monkeypatch, buffer_cap=2000)
    h.emit(2005)
    stats = h.sink.stats()
    assert stats["buffered"] == 2000 and stats["dropped"] == {"cap": 5}
    drafts = h.sink.pending_drafts()
    gap = drafts[0]
    assert gap.type == "progress_gap" and gap.payload["dropped"] == 5
    assert gap.payload["reasons"] == {"cap": 5}
    assert gap.payload["first_emit_no"] == 1 and gap.payload["last_emit_no"] == 5
    assert len(drafts) == 2001  # the marker + the surviving 2000 (oldest five were discarded)
    assert drafts[1].source_key.endswith(":6")  # type: ignore[union-attr]
    assert h.sink.flush() is True
    assert h.calls[0][0].type == "progress_gap"  # reported ahead of the surviving events
    # reported once: nothing is left to report after the successful flush
    h.emit(1)
    assert all(d.type != "progress_gap" for d in h.sink.pending_drafts())


def test_a_gap_marker_is_not_lost_when_its_flush_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch, buffer_cap=3)
    h.emit(5)
    h.script = [_db_error(OperationalError)] * 3
    assert h.sink.flush() is False
    first_key = h.sink.pending_drafts()[0].source_key
    assert h.sink.flush() is True  # the same marker (same key) rides the next attempt
    assert h.calls[-1][0].source_key == first_key and h.calls[-1][0].type == "progress_gap"


def test_a_rejected_event_does_not_block_the_valid_ones(harness: Harness) -> None:
    harness.emit(4)
    # the whole batch is rejected, then events are written one by one; the 3rd is the bad one
    harness.script = [_db_error(DataError), "ok", "ok", _db_error(DataError), "ok"]
    assert harness.sink.flush() is True
    assert [len(batch) for batch in harness.calls] == [4, 1, 1, 1, 1]
    stats = harness.sink.stats()
    assert stats["dropped"] == {"rejected": 1} and stats["buffered"] == 0
    # the rejection is reported as a gap marker on the next flush
    harness.emit(1)
    assert harness.sink.pending_drafts()[0].type == "progress_gap"


def test_a_transient_failure_during_the_one_by_one_pass_keeps_the_rest(
    harness: Harness,
) -> None:
    harness.emit(3)
    harness.script = [_db_error(DataError), "ok", _db_error(OperationalError)]
    assert harness.sink.flush() is False
    stats = harness.sink.stats()
    assert stats["buffered"] == 2 and stats["dropped"] == {}  # nothing discarded
    assert stats["consecutive_failures"] == 1


def test_a_terminal_analysis_closes_the_journal(harness: Harness) -> None:
    harness.emit(3)
    harness.script = ["closed"]
    assert harness.sink.flush() is True
    stats = harness.sink.stats()
    assert stats["closed"] is True and stats["buffered"] == 0 and stats["dropped"] == {"closed": 3}
    harness.emit(2)  # after the terminal event nothing more is accepted
    assert harness.sink.stats()["dropped"] == {"closed": 5}


def test_flush_never_raises_even_for_an_unexpected_error(harness: Harness) -> None:
    harness.emit(2)
    harness.script = [RuntimeError("unexpected"), RuntimeError("again"), RuntimeError("again")]
    assert harness.sink.flush() in (True, False)  # no exception either way


def test_the_journal_metadata_reports_known_losses(monkeypatch: pytest.MonkeyPatch) -> None:
    h = Harness(monkeypatch, buffer_cap=2)
    h.emit(4)
    meta = h.sink.journal(included=True)
    assert meta == {
        "recovered": False,
        "complete": False,
        "dropped": 2,
        "unflushed": 0,
        "flush_failures": 0,
        "degraded": False,
        "last_persisted_seq": None,
    }
    assert h.sink.journal(included=False)["unflushed"] == 2


def test_a_clean_run_reports_a_complete_journal(harness: Harness) -> None:
    harness.emit(3)
    harness.sink.flush()
    meta = harness.sink.journal(included=True)
    assert meta["complete"] is True and meta["dropped"] == 0 and meta["last_persisted_seq"] == 2


def test_close_makes_later_events_counted_not_buffered(harness: Harness) -> None:
    harness.sink.close()
    harness.emit(2)
    assert (
        harness.sink.stats()["dropped"] == {"closed": 2} and harness.sink.stats()["buffered"] == 0
    )
