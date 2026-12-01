"""In-process throttling for login and registration.

``SlidingWindowCounter.acquire`` checks the limit and records the attempt in one atomic step
(under a lock), so a burst of parallel requests cannot all slip past the check before any of
them is counted. Login reserves its slot *before* verifying the password and refunds it on
success.

Login keys: (client IP, email) and client IP alone, so one account cannot be hammered from one
address while a victim is not locked out by an attacker elsewhere (keying by email alone would
allow that). Registration is limited per client IP.

Limitations (documented in docs/SECURITY_AND_DATABASE_NOTES.md):
* State lives in process memory: it resets on restart and is not shared between workers or
  containers. A multi-instance deployment needs a shared store (e.g. Redis) or a gateway limit.
* The client address is ``request.client.host``. Behind Docker NAT or a reverse proxy this may
  be the proxy/gateway address for *every* client, which makes the per-IP limits global. Either
  configure the proxy so uvicorn sees the real address (``--proxy-headers`` with a *specific*
  ``--forwarded-allow-ips`` list, never ``*`` unless the proxy strips client-supplied
  ``X-Forwarded-For``), or set ``LOGIN_IP_MAX_ATTEMPTS=0`` / ``REGISTER_IP_MAX_ATTEMPTS=0`` to
  disable the per-IP limits.
* A limit of 0 disables that limit.
* The tracker is bounded (``max_keys``). When full it drops expired keys first, then the least
  recently active key, so a flood of distinct sources cannot exhaust memory, at the cost of
  forgetting the oldest tracked source.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

from backend.core.config import get_settings

DEFAULT_MAX_KEYS = 10_000


class SlidingWindowCounter:
    """Thread-safe, bounded sliding-window event counter."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        max_keys: int = DEFAULT_MAX_KEYS,
    ) -> None:
        self._clock = clock
        self._max_keys = max_keys
        # Ordered by recent activity: the first item is the least recently active key.
        self._events: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    # -- internals (call with the lock held) ---------------------------------------------

    def _prune(self, key: str, window: float, now: float) -> deque[float] | None:
        events = self._events.get(key)
        if events is None:
            return None
        while events and now - events[0] >= window:
            events.popleft()
        if not events:
            del self._events[key]
            return None
        return events

    def _make_room(self, window: float, now: float) -> None:
        # Expired keys sit at the front (least recently active); drop them first.
        while self._events:
            oldest_key = next(iter(self._events))
            if now - self._events[oldest_key][-1] >= window:
                del self._events[oldest_key]
            else:
                break
        while len(self._events) >= self._max_keys:
            self._events.popitem(last=False)

    # -- public API ----------------------------------------------------------------------

    def acquire(self, key: str, window: float, limit: int) -> int:
        """Record an attempt unless the key is at its limit.

        Returns 0 when the attempt was recorded (or the limit is disabled), otherwise the
        number of seconds until the key may try again (the attempt is *not* recorded).
        """
        if limit <= 0:
            return 0
        with self._lock:
            now = self._clock()
            events = self._prune(key, window, now)
            if events is not None and len(events) >= limit:
                oldest_relevant = events[len(events) - limit]
                return max(1, math.ceil(window - (now - oldest_relevant)))
            if events is None:
                if len(self._events) >= self._max_keys:
                    self._make_room(window, now)
                events = self._events.setdefault(key, deque())
            events.append(now)
            self._events.move_to_end(key)
            return 0

    def release(self, key: str) -> None:
        """Forget the most recent attempt for ``key`` (refund a reserved slot)."""
        with self._lock:
            events = self._events.get(key)
            if events:
                events.pop()
                if not events:
                    del self._events[key]

    def count(self, key: str, window: float) -> int:
        with self._lock:
            events = self._prune(key, window, self._clock())
            return 0 if events is None else len(events)

    def clear(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._events.clear()
            else:
                self._events.pop(key, None)

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)


class LoginThrottle:
    """Attempt limiter used by the ``/login`` route."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._counter = SlidingWindowCounter(clock)

    @staticmethod
    def _pair_key(email: str, ip: str) -> str:
        return f"pair|{ip}|{email.strip().lower()}"

    @staticmethod
    def _ip_key(ip: str) -> str:
        return f"ip|{ip}"

    def acquire(self, email: str, ip: str) -> int:
        """Reserve a login attempt. Returns 0 if allowed, else seconds to wait."""
        s = get_settings()
        window = float(s.login_window_seconds)
        retry = self._counter.acquire(self._pair_key(email, ip), window, s.login_max_attempts)
        if retry:
            return retry
        retry = self._counter.acquire(self._ip_key(ip), window, s.login_ip_max_attempts)
        if retry:
            self._counter.release(self._pair_key(email, ip))
        return retry

    def succeed(self, email: str, ip: str) -> None:
        """Successful login: clear the account/address counter and refund the IP slot."""
        self._counter.clear(self._pair_key(email, ip))
        self._counter.release(self._ip_key(ip))

    def abort(self, email: str, ip: str) -> None:
        """The attempt ended for a reason other than a bad credential (server error)."""
        self._counter.release(self._pair_key(email, ip))
        self._counter.release(self._ip_key(ip))

    def reset(self) -> None:
        self._counter.clear()


class RegisterThrottle:
    """Per-client-IP limiter for registration attempts (every attempt counts)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._counter = SlidingWindowCounter(clock)

    def acquire(self, ip: str) -> int:
        s = get_settings()
        return self._counter.acquire(
            f"register|{ip}", float(s.login_window_seconds), s.register_ip_max_attempts
        )

    def reset(self) -> None:
        self._counter.clear()


login_throttle = LoginThrottle()
register_throttle = RegisterThrottle()
