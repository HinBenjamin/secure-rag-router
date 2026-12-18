"""In-memory sessions and login throttling (one process, lost on restart: users log in again)."""

import secrets
import time
from collections.abc import Callable


class SessionStore:
    def __init__(self, ttl_seconds: int = 8 * 3600, now: Callable[[], float] = time.monotonic) -> None:
        self.ttl, self.now = ttl_seconds, now
        self._sessions: dict[str, tuple[str, float]] = {}

    def create(self, user_id: str) -> str:
        self._purge()
        token = secrets.token_urlsafe(32)
        self._sessions[token] = (user_id, self.now() + self.ttl)
        return token

    def get(self, token: str) -> str | None:
        entry = self._sessions.get(token)
        if entry is None:
            return None
        user_id, expires = entry
        if self.now() > expires:
            del self._sessions[token]
            return None
        self._sessions[token] = (user_id, self.now() + self.ttl)  # idle timeout: activity extends it
        return user_id

    def delete(self, token: str) -> None:
        self._sessions.pop(token, None)

    def _purge(self) -> None:
        now = self.now()
        for token in [t for t, (_, expires) in self._sessions.items() if now > expires]:
            del self._sessions[token]


class LoginThrottle:
    def __init__(self, max_failures: int = 5, lock_seconds: int = 900,
                 now: Callable[[], float] = time.monotonic) -> None:
        self.max_failures, self.lock_seconds, self.now = max_failures, lock_seconds, now
        self._failures: dict[str, tuple[int, float]] = {}  # user_id -> (count, time of last failure)

    def locked(self, user_id: str) -> bool:
        count, last = self._failures.get(user_id, (0, 0.0))
        if count >= self.max_failures and self.now() - last < self.lock_seconds:
            return True
        if count and self.now() - last >= self.lock_seconds:
            del self._failures[user_id]
        return False

    def failed(self, user_id: str) -> None:
        count, _ = self._failures.get(user_id, (0, 0.0))
        self._failures[user_id] = (count + 1, self.now())

    def succeeded(self, user_id: str) -> None:
        self._failures.pop(user_id, None)
