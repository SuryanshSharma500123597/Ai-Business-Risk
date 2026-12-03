"""Live progress delivery (Stage 4C-2): SSE framing, the per-user stream cap and the stream loop.

The stream is a *reader of the journal* (``run_events``), never of the graph: every poll opens its
own short database session and closes it before the next wait, so a stream holds no connection
while idle and works regardless of which process wrote the events. Delivery is at-least-once in
``seq`` order; the client de-duplicates by ``seq``. The SSE ``id:`` of a frame is its per-analysis
``seq``, so ``Last-Event-ID`` resumes exactly after the last event the client processed.

Limits (see ``docs/01_architecture/api.md``): heartbeat comment every 15 s, database polling every
0.5 s, at most ``MAX_STREAMS_PER_USER`` open streams per user *per process* (the counter is in
memory), and a stream never outlives the bearer token it was opened with (``auth_expired``).
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar
from uuid import UUID

from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.database.models import RunEvent
from backend.observability.run_progress import event_as_dict, read_progress

T = TypeVar("T")

HEARTBEAT_SECONDS = 15.0
POLL_INTERVAL_SECONDS = 0.5
PAGE_SIZE = 200
RETRY_MS = 3000
MAX_STREAMS_PER_USER = 5

SessionFactory = Callable[[], Session]


def envelope(analysis_id: UUID | str, row: RunEvent) -> dict[str, Any]:
    """One stored event as the wire object (SSE ``data`` and ``/progress`` items are identical).

    The envelope fields (``analysis_id``, ``seq``, ``type``, ``ts``) win over a payload key of
    the same name; payloads hold names, counts and statuses only.
    """
    data = event_as_dict(row)
    wire: dict[str, Any] = dict(data["payload"])
    wire.update(
        {
            "analysis_id": str(analysis_id),
            "seq": data["seq"],
            "type": data["type"],
            "ts": data["ts"],
        }
    )
    return wire


def frame(event: dict[str, Any]) -> str:
    """An SSE frame; ``id`` is the per-analysis ``seq``."""
    return f"id: {event['seq']}\nevent: {event['type']}\ndata: {json.dumps(event)}\n\n"


def transient_frame(event_type: str, data: dict[str, Any]) -> str:
    """A frame with no ``id`` (never stored, never moves ``Last-Event-ID``)."""
    return f"event: {event_type}\ndata: {json.dumps(data)}\n\n"


@dataclass(frozen=True)
class Page:
    status: str | None
    events: list[dict[str, Any]]
    terminal: bool
    legacy_terminal: bool


def read_page(factory: SessionFactory, analysis_id: UUID, after: int, limit: int) -> Page:
    """One short read: status first, events second (see ``run_progress.read_progress``)."""
    with factory() as session:
        page = read_progress(session, analysis_id, after, limit)
        events = [envelope(analysis_id, row) for row in page.events]
        return Page(page.status, events, page.terminal, page.legacy_terminal)


def synthetic_terminal(analysis_id: UUID, status: str | None) -> tuple[str, dict[str, Any]]:
    """A terminal frame for an analysis that finished before the journal existed."""
    kind = {"failed": "failed", "cancelled": "cancelled"}.get(status or "", "completed")
    return kind, {
        "analysis_id": str(analysis_id),
        "type": kind,
        "ts": None,
        "status": status,
        "synthetic": True,
    }


class StreamLimiter:
    """At most ``limit`` concurrently open streams per user, in this process."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._open: dict[UUID, int] = defaultdict(int)
        self._lock = threading.Lock()

    def acquire(self, user_id: UUID) -> bool:
        with self._lock:
            if self._open[user_id] >= self.limit:
                return False
            self._open[user_id] += 1
            return True

    def release(self, user_id: UUID) -> None:
        with self._lock:
            if self._open[user_id] > 0:
                self._open[user_id] -= 1
            if self._open[user_id] == 0:
                self._open.pop(user_id, None)

    def count(self, user_id: UUID) -> int:
        with self._lock:
            return self._open.get(user_id, 0)


limiter = StreamLimiter(MAX_STREAMS_PER_USER)


async def stream_events(
    read: Callable[[int], Page],
    *,
    analysis_id: UUID,
    after: int,
    is_disconnected: Callable[[], Awaitable[bool]],
    expires_at: float,
    now: Callable[[], float] = time.time,
    monotonic: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    call: Callable[..., Awaitable[Any]] = run_in_threadpool,
    heartbeat_seconds: float | None = None,
    poll_seconds: float | None = None,
) -> AsyncIterator[str]:
    """Yield SSE text: replay from ``after``, then live events, until the terminal event.

    Ends when the terminal event has been delivered, the client disconnects, or the token expires
    (after an ``auth_expired`` notification). Never busy-polls: it waits ``poll_seconds`` whenever
    a read returned nothing, and emits a ``: ping`` comment every ``heartbeat_seconds`` of
    silence. No database session is held across a wait.
    """
    beat = HEARTBEAT_SECONDS if heartbeat_seconds is None else heartbeat_seconds
    interval = POLL_INTERVAL_SECONDS if poll_seconds is None else poll_seconds
    yield f"retry: {RETRY_MS}\n\n"
    cursor = after
    last_sent = monotonic()
    while True:
        if await is_disconnected():
            return
        if now() >= expires_at:
            yield transient_frame("auth_expired", {"reason": "token_expired"})
            return
        page: Page = await call(read, cursor)
        for event in page.events:
            yield frame(event)
            cursor = int(event["seq"])
            last_sent = monotonic()
        if page.terminal:
            if page.legacy_terminal:
                kind, data = synthetic_terminal(analysis_id, page.status)
                yield transient_frame(kind, data)
            return
        if page.events:
            continue  # a full page may be followed by more: read again without waiting
        if monotonic() - last_sent >= beat:
            yield ": ping\n\n"
            last_sent = monotonic()
        await sleep(interval)
