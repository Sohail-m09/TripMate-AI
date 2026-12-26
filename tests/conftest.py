import os

# Must run before any test imports tripmate.api.* because
# api/security.py reads JWT_SECRET_KEY at import time.
os.environ.setdefault(
    "JWT_SECRET_KEY",
    "test-only-secret-key-do-not-use-in-production-123456",
)

import pytest


@pytest.fixture
def login_as():
    """Pretend a user is logged in, skipping the real token check.

    Usage inside a test:  login_as(1)   or   login_as(user_id=7)
    The override is removed automatically after each test.
    """
    from tripmate.api.main import app
    from tripmate.api.security import get_current_user

    def _login(user_id: int = 1) -> dict:
        user = {
            "id": user_id,
            "name": f"User {user_id}",
            "email": f"user{user_id}@example.com",
            "created_at": None,
        }
        app.dependency_overrides[get_current_user] = lambda: user
        return user

    yield _login

    app.dependency_overrides.pop(get_current_user, None)



@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Every test starts with fresh rate-limit counters."""
    from tripmate.api import rate_limit

    rate_limit.reset_all()

    yield

    rate_limit.reset_all()