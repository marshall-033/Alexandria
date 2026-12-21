"""Простой in-memory rate limit + account lockout (на процесс)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_calls: int, window_sec: float):
        self.max_calls = max_calls
        self.window = window_sec
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.max_calls:
                return False
            q.append(now)
            return True


class AccountLockout:
    """Блокировка логина после серии неудачных попыток."""

    def __init__(self, max_failures: int = 10, lock_sec: float = 900):
        self.max_failures = max_failures
        self.lock_sec = lock_sec
        self._fails: dict[str, int] = defaultdict(int)
        self._until: dict[str, float] = {}
        self._lock = threading.Lock()

    def is_locked(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            until = self._until.get(key)
            if until and now < until:
                return True
            if until and now >= until:
                self._until.pop(key, None)
                self._fails.pop(key, None)
            return False

    def remaining_sec(self, key: str) -> int:
        now = time.monotonic()
        with self._lock:
            until = self._until.get(key, 0)
            return max(0, int(until - now))

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._fails[key] += 1
            if self._fails[key] >= self.max_failures:
                self._until[key] = now + self.lock_sec
                self._fails[key] = 0

    def clear(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
            self._until.pop(key, None)


# Per username+IP: 8 / min; per IP (stuffing): 30 / min
login_limiter = RateLimiter(max_calls=8, window_sec=60)
login_ip_limiter = RateLimiter(max_calls=30, window_sec=60)
login_lockout = AccountLockout(max_failures=10, lock_sec=900)
activate_limiter = RateLimiter(max_calls=5, window_sec=60)
feedback_limiter = RateLimiter(max_calls=3, window_sec=300)
admin_login_limiter = RateLimiter(max_calls=5, window_sec=60)
qr_login_limiter = RateLimiter(max_calls=10, window_sec=60)
qr_login_ip_limiter = RateLimiter(max_calls=20, window_sec=60)
