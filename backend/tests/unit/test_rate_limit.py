"""Unit tests for the in-process throttles (Phase B review fixes)."""

from __future__ import annotations

import threading
import time

import pytest

from backend.app.rate_limit import LoginThrottle, SlidingWindowCounter
from backend.core.config import get_settings

WINDOW = 100.0


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_acquire_allows_up_to_the_limit_then_reports_wait_time() -> None:
    clock = FakeClock()
    counter = SlidingWindowCounter(clock)
    assert [counter.acquire("k", WINDOW, 3) for _ in range(3)] == [0, 0, 0]
    clock.now += 10
    retry = counter.acquire("k", WINDOW, 3)
    assert retry == 90  # oldest attempt (t=1000) leaves the window at t=1100
    assert counter.count("k", WINDOW) == 3  # the refused attempt was not recorded


def test_window_expiry_frees_the_key() -> None:
    clock = FakeClock()
    counter = SlidingWindowCounter(clock)
    for _ in range(2):
        counter.acquire("k", WINDOW, 2)
    assert counter.acquire("k", WINDOW, 2) > 0
    clock.now += WINDOW + 1
    assert counter.acquire("k", WINDOW, 2) == 0
    assert len(counter) == 1


def test_release_refunds_the_most_recent_attempt() -> None:
    counter = SlidingWindowCounter(FakeClock())
    counter.acquire("k", WINDOW, 2)
    counter.acquire("k", WINDOW, 2)
    counter.release("k")
    assert counter.acquire("k", WINDOW, 2) == 0
    counter.release("missing")  # releasing an unknown key is a no-op


def test_limit_zero_disables_the_limit_and_records_nothing() -> None:
    counter = SlidingWindowCounter(FakeClock())
    assert all(counter.acquire("k", WINDOW, 0) == 0 for _ in range(100))
    assert len(counter) == 0


def test_parallel_attempts_cannot_exceed_the_limit() -> None:
    """The check and the count are one atomic step, so a burst cannot all slip through."""
    counter = SlidingWindowCounter()
    limit, workers = 5, 64
    barrier = threading.Barrier(workers)
    allowed: list[int] = []

    def attempt() -> None:
        barrier.wait()
        if counter.acquire("victim", 60.0, limit) == 0:
            allowed.append(1)

    threads = [threading.Thread(target=attempt) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(allowed) == limit


def test_tracked_keys_are_bounded_and_eviction_is_fast() -> None:
    counter = SlidingWindowCounter(max_keys=1000)
    started = time.perf_counter()
    for i in range(30_000):
        counter.acquire(f"source-{i}", WINDOW, 5)
    elapsed = time.perf_counter() - started
    assert len(counter) <= 1000
    assert elapsed < 5.0  # was ~57s with the old O(n^2) full-scan eviction


def test_eviction_prefers_expired_keys_over_live_ones() -> None:
    clock = FakeClock()
    counter = SlidingWindowCounter(clock, max_keys=3)
    counter.acquire("old-1", WINDOW, 5)
    counter.acquire("old-2", WINDOW, 5)
    clock.now += WINDOW + 1  # both are now expired
    counter.acquire("live", WINDOW, 5)
    counter.acquire("new-1", WINDOW, 5)  # table is full of stale keys: they go first
    counter.acquire("new-2", WINDOW, 5)
    assert counter.count("live", WINDOW) == 1
    assert counter.count("new-1", WINDOW) == 1
    assert counter.count("new-2", WINDOW) == 1


def test_a_flood_of_sources_cannot_unblock_an_active_attacker_key_quickly() -> None:
    """Documented trade-off: only the least recently active key is forgotten when full."""
    counter = SlidingWindowCounter(max_keys=100)
    for _ in range(5):
        counter.acquire("attacker", WINDOW, 5)
    assert counter.acquire("attacker", WINDOW, 5) > 0
    for i in range(50):
        counter.acquire(f"noise-{i}", WINDOW, 5)  # fewer than max_keys: nothing evicted
    assert counter.acquire("attacker", WINDOW, 5) > 0


class TestLoginThrottle:
    def test_pair_limit_then_block(self) -> None:
        throttle = LoginThrottle(FakeClock())
        limit = get_settings().login_max_attempts
        assert [throttle.acquire("a@x.com", "1.1.1.1") for _ in range(limit)] == [0] * limit
        assert throttle.acquire("a@x.com", "1.1.1.1") > 0
        assert throttle.acquire("A@X.com ", "1.1.1.1") > 0  # same account, normalised
        assert throttle.acquire("b@x.com", "1.1.1.1") == 0  # other account unaffected

    def test_success_clears_pair_and_refunds_ip_slot(self) -> None:
        throttle = LoginThrottle(FakeClock())
        limit = get_settings().login_max_attempts
        for _ in range(limit - 1):
            throttle.acquire("a@x.com", "1.1.1.1")
        throttle.acquire("a@x.com", "1.1.1.1")
        throttle.succeed("a@x.com", "1.1.1.1")
        assert throttle.acquire("a@x.com", "1.1.1.1") == 0
        assert throttle._counter.count("pair|1.1.1.1|a@x.com", 900.0) == 1

    def test_ip_limit_blocks_spraying_and_refunds_the_pair_slot(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("LOGIN_IP_MAX_ATTEMPTS", "2")
        get_settings.cache_clear()
        throttle = LoginThrottle(FakeClock())
        assert throttle.acquire("a@x.com", "9.9.9.9") == 0
        assert throttle.acquire("b@x.com", "9.9.9.9") == 0
        assert throttle.acquire("c@x.com", "9.9.9.9") > 0
        # The refused attempt must not have consumed c@x.com's own budget.
        assert throttle._counter.count("pair|9.9.9.9|c@x.com", 900.0) == 0
        assert throttle.acquire("c@x.com", "8.8.8.8") == 0  # a different client is fine

    def test_abort_refunds_both_slots(self) -> None:
        throttle = LoginThrottle(FakeClock())
        throttle.acquire("a@x.com", "1.1.1.1")
        throttle.abort("a@x.com", "1.1.1.1")
        assert throttle._counter.count("pair|1.1.1.1|a@x.com", 900.0) == 0
        assert throttle._counter.count("ip|1.1.1.1", 900.0) == 0

    def test_parallel_guesses_against_one_account_are_capped(self) -> None:
        throttle = LoginThrottle()
        limit = get_settings().login_max_attempts
        workers = 48
        barrier = threading.Barrier(workers)
        allowed: list[int] = []

        def guess() -> None:
            barrier.wait()
            if throttle.acquire("victim@x.com", "2.2.2.2") == 0:
                allowed.append(1)

        threads = [threading.Thread(target=guess) for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(allowed) == limit
