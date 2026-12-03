"""Stage 4C-2: the SSE stream loop, framing and per-user cap (no database, no real time).

The loop is driven with scripted pages and a fake clock: ``sleep`` advances the clock, so the
15 s heartbeat and the token deadline are exercised without waiting.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from typing import Any
from uuid import uuid4

from backend.app import progress_stream as ps
from backend.app.progress_stream import Page, StreamLimiter, frame, stream_events

ANALYSIS = uuid4()


def event(seq: int, kind: str = "node_started", **extra: Any) -> dict[str, Any]:
    return {"analysis_id": str(ANALYSIS), "seq": seq, "type": kind, "ts": "t", "node": "n", **extra}


def page(*events: dict[str, Any], terminal: bool = False, legacy: bool = False) -> Page:
    return Page("running", list(events), terminal, legacy)


class World:
    """Scripted reader + fake clocks."""

    def __init__(self, pages: list[Page], *, disconnect_after: int | None = None) -> None:
        self.pages = pages
        self.cursors: list[int] = []
        self.sleeps: list[float] = []
        self.clock = 1000.0
        self.checks = 0
        self.disconnect_after = disconnect_after

    def read(self, cursor: int) -> Page:
        self.cursors.append(cursor)
        return self.pages.pop(0) if self.pages else page()

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.clock += seconds

    async def disconnected(self) -> bool:
        self.checks += 1
        return self.disconnect_after is not None and self.checks > self.disconnect_after

    async def call(self, fn: Callable[..., Any], *args: Any) -> Any:
        return fn(*args)

    def run(self, *, after: int = -1, expires_in: float = 3600.0) -> list[str]:
        async def collect() -> list[str]:
            chunks: list[str] = []
            gen: AsyncIterator[str] = stream_events(
                self.read,
                analysis_id=ANALYSIS,
                after=after,
                is_disconnected=self.disconnected,
                expires_at=self.clock + expires_in,
                now=lambda: self.clock,
                monotonic=lambda: self.clock,
                sleep=self.sleep,
                call=self.call,
            )
            async for chunk in gen:
                chunks.append(chunk)
            return chunks

        return asyncio.run(collect())


def test_frames_carry_the_seq_as_id_and_the_type_as_event() -> None:
    text = frame(event(7, "llm_call", status="ok"))
    lines = text.split("\n")
    assert lines[0] == "id: 7" and lines[1] == "event: llm_call"
    assert json.loads(lines[2][len("data: ") :])["status"] == "ok"
    assert text.endswith("\n\n")


def test_the_stream_replays_in_order_and_stops_after_the_terminal_event() -> None:
    world = World(
        [
            page(event(0, "run_started"), event(1), event(2)),
            page(event(3, "completed", status="completed"), terminal=True),
        ]
    )
    chunks = world.run()
    assert chunks[0] == "retry: 3000\n\n"
    assert [c.split("\n")[0] for c in chunks[1:]] == ["id: 0", "id: 1", "id: 2", "id: 3"]
    assert world.cursors == [-1, 2]  # each read continues from the last delivered seq
    assert world.sleeps == []  # a page with events is followed by an immediate read: no wait
    assert world.pages == []  # nothing was read after the terminal page


def test_a_reconnect_resumes_after_last_event_id() -> None:
    world = World([page(event(5), event(6, "completed", status="completed"), terminal=True)])
    chunks = world.run(after=4)
    assert world.cursors == [4]
    assert [c.split("\n")[0] for c in chunks[1:]] == ["id: 5", "id: 6"]


def test_an_idle_stream_waits_between_polls_and_sends_a_heartbeat_every_15_seconds() -> None:
    quiet = [page() for _ in range(70)]  # 70 polls x 0.5 s = 35 s of silence
    world = World([*quiet, page(event(0, "completed", status="completed"), terminal=True)])
    chunks = world.run()
    pings = [c for c in chunks if c.startswith(":")]
    assert pings == [": ping\n\n", ": ping\n\n"]  # at 15 s and at 30 s, nothing in between
    assert set(world.sleeps) == {0.5}  # never busy-polls; always waits the poll interval
    assert len(world.sleeps) == 70
    assert "data" not in pings[0] and len(pings[0]) < 16  # carries no information


def test_no_heartbeat_before_the_interval_and_events_reset_the_timer() -> None:
    pages = [page() for _ in range(20)]  # 10 s of silence
    pages.append(page(event(0)))  # an event resets the silence timer
    pages.extend(page() for _ in range(20))  # another 10 s
    pages.append(page(event(1, "failed", error={"code": "X", "message": "m"}), terminal=True))
    chunks = World(pages).run()
    assert not [c for c in chunks if c.startswith(":")]  # never 15 s of silence


def test_the_stream_ends_with_auth_expired_when_the_token_expires() -> None:
    world = World([])  # a run that never ends
    chunks = world.run(expires_in=3.0)
    assert chunks[-1].startswith("event: auth_expired\n")
    assert "id:" not in chunks[-1]  # transient: it never becomes a Last-Event-ID
    assert json.loads(chunks[-1].split("data: ", 1)[1]) == {"reason": "token_expired"}
    assert world.clock >= 1003.0 and len(world.sleeps) <= 7  # it stopped at the deadline


def test_events_already_stored_are_delivered_before_the_expiry_check_ends_the_stream() -> None:
    world = World([page(event(0), event(1))])
    chunks = world.run(expires_in=0.2)  # expires during the first wait
    assert [c.split("\n")[0] for c in chunks[1:3]] == ["id: 0", "id: 1"]
    assert chunks[-1].startswith("event: auth_expired")


def test_a_disconnected_client_ends_the_stream_without_further_reads() -> None:
    world = World([page(event(0))], disconnect_after=2)
    chunks = world.run()
    assert chunks[-1].startswith("id: 0") or chunks[-1].startswith("retry")
    assert len(world.cursors) <= 2


def test_a_legacy_terminal_analysis_gets_one_synthetic_terminal_frame() -> None:
    world = World([Page("failed", [], True, True)])
    chunks = world.run()
    assert len(chunks) == 2 and chunks[1].startswith("event: failed\n")
    data = json.loads(chunks[1].split("data: ", 1)[1])
    assert data["synthetic"] is True and data["status"] == "failed" and data["ts"] is None
    cancelled = World([Page("cancelled", [], True, True)]).run()
    assert cancelled[1].startswith("event: cancelled\n")
    needs = World([Page("needs_review", [], True, True)]).run()
    assert needs[1].startswith("event: completed\n")


def test_two_readers_receive_the_same_stream_independently() -> None:
    def script() -> list[Page]:
        return [
            page(event(0), event(1)),
            page(event(2, "completed", status="completed"), terminal=True),
        ]

    async def one(world: World) -> list[str]:
        chunks: list[str] = []
        async for chunk in stream_events(
            world.read,
            analysis_id=ANALYSIS,
            after=-1,
            is_disconnected=world.disconnected,
            expires_at=world.clock + 100,
            now=lambda: world.clock,
            monotonic=lambda: world.clock,
            sleep=world.sleep,
            call=world.call,
        ):
            chunks.append(chunk)
        return chunks

    async def both() -> list[list[str]]:
        return list(await asyncio.gather(one(World(script())), one(World(script()))))

    first, second = asyncio.run(both())
    assert first == second and len(first) == 4  # retry + three events


def test_the_stream_limiter_caps_per_user_and_releases() -> None:
    limiter = StreamLimiter(2)
    a, b = uuid4(), uuid4()
    assert limiter.acquire(a) and limiter.acquire(a)
    assert not limiter.acquire(a)  # the third open stream of the same user is refused
    assert limiter.acquire(b)  # another user is unaffected
    limiter.release(a)
    assert limiter.count(a) == 1 and limiter.acquire(a)
    limiter.release(a)
    limiter.release(a)
    limiter.release(a)  # releasing more than was taken never goes negative
    assert limiter.count(a) == 0 and limiter.count(b) == 1


def test_the_defaults_are_the_approved_values() -> None:
    assert ps.HEARTBEAT_SECONDS == 15.0 and ps.POLL_INTERVAL_SECONDS == 0.5
    assert ps.MAX_STREAMS_PER_USER == 5 and ps.PAGE_SIZE == 200
