"""Simple in-memory rate limiting for the TripMate API.

Why this exists:
  - /auth/login    -> stops password guessing
  - /auth/register -> stops account spam (password hashing is CPU heavy)
  - /trips/plan    -> every call makes many paid Gemini + SerpApi calls

Limits live in memory, so they reset when the API restarts and are not
shared between several API containers. That is fine for one container.
(For several containers, move the counters to Redis.)

All limits can be changed with environment variables.
"""

import math
import os
import time
from collections import defaultdict, deque
from collections.abc import Callable
from contextlib import contextmanager

from dotenv import load_dotenv
from fastapi import HTTPException, Request

load_dotenv()


def _int_env(name: str, default: int) -> int:

    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default

    return value if value > 0 else default


# -------------------------------------------------
# The limiter
# -------------------------------------------------

class SlidingWindowLimiter:
    """Allow at most `max_requests` per `window_seconds` for each key."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: int,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._calls = 0

    def acquire(self, key: str) -> int | None:
        """Record one request for `key`.

        Returns None when allowed, or the number of seconds to wait
        when the limit is reached. There is no `await` in here, so two
        requests can never slip through at the same moment.
        """

        now = self._clock()

        self._purge_sometimes(now)

        hits = self._hits[key]

        cutoff = now - self.window_seconds

        while hits and hits[0] <= cutoff:
            hits.popleft()

        if len(hits) >= self.max_requests:
            return max(
                1,
                math.ceil(hits[0] + self.window_seconds - now),
            )

        hits.append(now)

        return None

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)

    def clear(self) -> None:
        self._hits.clear()

    def _purge_sometimes(self, now: float) -> None:
        # Every 1000 calls, forget keys whose requests are all expired
        # so memory does not grow forever.

        self._calls += 1

        if self._calls % 1000:
            return

        cutoff = now - self.window_seconds

        stale = [
            key
            for key, hits in self._hits.items()
            if not hits or hits[-1] <= cutoff
        ]

        for key in stale:
            del self._hits[key]


# -------------------------------------------------
# The limits (change with environment variables)
# -------------------------------------------------

# Login: counted PER ACCOUNT. The Streamlit server calls the API for
# every user, so all users share one IP address; a strict per-IP limit
# would let one attacker block everybody.
login_email_limiter = SlidingWindowLimiter(
    _int_env("LOGIN_MAX_ATTEMPTS_PER_EMAIL", 5),
    _int_env("LOGIN_LOCK_MINUTES", 15) * 60,
)

# Loose cap for the whole API, against guessing across many emails.
login_ip_limiter = SlidingWindowLimiter(
    _int_env("LOGIN_MAX_PER_IP_PER_MINUTE", 30),
    60,
)

register_ip_limiter = SlidingWindowLimiter(
    _int_env("REGISTER_MAX_PER_IP_PER_HOUR", 10),
    3600,
)

plan_minute_limiter = SlidingWindowLimiter(
    _int_env("PLAN_MAX_PER_MINUTE", 3),
    60,
)

plan_day_limiter = SlidingWindowLimiter(
    _int_env("PLAN_MAX_PER_DAY", 20),
    86400,
)

MAX_CONCURRENT_PLANS = _int_env("MAX_CONCURRENT_PLANS", 5)

PLAN_TIMEOUT_SECONDS = _int_env("PLAN_TIMEOUT_SECONDS", 150)

_active_plans: set[int] = set()

ALL_LIMITERS = (
    login_email_limiter,
    login_ip_limiter,
    register_ip_limiter,
    plan_minute_limiter,
    plan_day_limiter,
)


# -------------------------------------------------
# Helpers used by the routes
# -------------------------------------------------

def _human(seconds: int) -> str:

    if seconds < 60:
        return f"{seconds} second{'s' if seconds != 1 else ''}"

    if seconds < 3600:
        minutes = math.ceil(seconds / 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''}"

    hours = math.ceil(seconds / 3600)

    return f"{hours} hour{'s' if hours != 1 else ''}"


def client_ip(request: Request) -> str:
    # request.client is the direct connection. X-Forwarded-For is NOT
    # trusted because anyone can fake that header.

    return request.client.host if request.client else "unknown"


def check_limit(
    limiter: SlidingWindowLimiter,
    key: str,
    message: str,
) -> None:

    retry_after = limiter.acquire(key)

    if retry_after is not None:

        raise HTTPException(
            status_code=429,
            detail=(
                f"{message} Try again in {_human(retry_after)}."
            ),
            headers={"Retry-After": str(retry_after)},
        )


@contextmanager
def plan_slot(user_id: int):
    """Guard one trip-planning run.

    Use:  with plan_slot(user_id):  ...run the agents...

    Rejects the request when the user already has a plan running,
    the server is full, or the user planned too many trips. The slot
    is always released afterwards, even if the run fails.
    """

    if user_id in _active_plans:

        raise HTTPException(
            status_code=429,
            detail=(
                "A trip is already being planned for your account. "
                "Please wait for it to finish."
            ),
            headers={"Retry-After": "30"},
        )

    if len(_active_plans) >= MAX_CONCURRENT_PLANS:

        raise HTTPException(
            status_code=503,
            detail=(
                "TripMate is busy right now. "
                "Please try again in a minute."
            ),
            headers={"Retry-After": "60"},
        )

    check_limit(
        plan_minute_limiter,
        str(user_id),
        "You are planning trips too quickly.",
    )

    check_limit(
        plan_day_limiter,
        str(user_id),
        "Daily trip limit reached.",
    )

    _active_plans.add(user_id)

    try:
        yield

    finally:
        _active_plans.discard(user_id)


def reset_all() -> None:
    """Forget every counter. Used by tests."""

    for limiter in ALL_LIMITERS:
        limiter.clear()

    _active_plans.clear()