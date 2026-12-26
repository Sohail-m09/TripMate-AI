"""Security tests for TripMate: login, tokens, and who can see what.

Rule of thumb for this file:
  - tests that need "a logged-in user" use the `login_as` fixture
  - tests about the token itself use REAL tokens (no override)
"""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
import pytest_asyncio
from httpx import (
    ASGITransport,
    AsyncClient,
)

import tripmate.api.routes.auth as auth_routes
import tripmate.api.routes.trips as trips_routes
from tripmate.api import security
from tripmate.api.main import app
from tripmate.api.security import (
    JWT_ALGORITHM,
    JWT_SECRET_KEY,
    create_access_token,
    hash_password,
    verify_password,
)

# -------------------------------------------------
# Helpers
# -------------------------------------------------

@pytest_asyncio.fixture
async def client():

    transport = ASGITransport(
        app=app
    )

    async with AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as test_client:

        yield test_client


class FakeTravelGraph:
    """Records the state it receives so tests can check it."""

    def __init__(self, error=None):
        self.error = error
        self.received_state = None

    async def ainvoke(self, state):
        self.received_state = state

        if self.error is not None:
            raise self.error

        return {}


def make_token(
    user_id=1,
    *,
    secret=JWT_SECRET_KEY,
    algorithm=JWT_ALGORITHM,
    expires_in=timedelta(minutes=5),
    include_exp=True,
):

    now = datetime.now(UTC)

    payload = {
        "sub": str(user_id),
        "iat": now,
    }

    if include_exp:
        payload["exp"] = now + expires_in

    return jwt.encode(
        payload,
        secret,
        algorithm=algorithm,
    )


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def patch_existing_user(monkeypatch, exists=True):
    """Make the token check find (or not find) the user in the DB."""

    async def fake_get_user(user_id):

        if not exists:
            return None

        return {
            "id": user_id,
            "name": f"User {user_id}",
            "email": f"user{user_id}@example.com",
            "created_at": None,
        }

    monkeypatch.setattr(
        security,
        "get_user",
        fake_get_user,
    )


# =================================================
# 1. Every protected route needs a login
# =================================================

PROTECTED_ROUTES = [
    ("POST", "/trips/plan", {"user_query": "Plan a Goa trip."}),
    ("GET", "/trips/history", None),
    ("GET", "/trips/1", None),
    ("GET", "/users/me", None),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method, path, body",
    PROTECTED_ROUTES,
)
async def test_protected_route_without_token_returns_401(
    client,
    method,
    path,
    body,
):

    response = await client.request(
        method,
        path,
        json=body,
    )

    assert response.status_code == 401

    assert response.json() == {
        "detail": "Not authenticated."
    }


@pytest.mark.asyncio
async def test_plan_trip_without_token_never_runs_the_agents(
    client,
    monkeypatch,
):
    # An anonymous request must not trigger paid LLM / SerpApi calls.

    fake_graph = FakeTravelGraph()

    monkeypatch.setattr(
        trips_routes,
        "travel_graph",
        fake_graph,
    )

    response = await client.post(
        "/trips/plan",
        json={"user_query": "Plan a Goa trip."},
    )

    assert response.status_code == 401

    assert fake_graph.received_state is None


# =================================================
# 2. Bad tokens are rejected
# =================================================

@pytest.mark.asyncio
async def test_valid_token_is_accepted(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch)

    response = await client.get(
        "/users/me",
        headers=bearer(make_token(user_id=3)),
    )

    assert response.status_code == 200

    assert response.json()["id"] == 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "header_value",
    [
        "Bearer not-a-real-token",
        "Bearer ",
        "Basic abc123",
        "Token abc123",
    ],
)
async def test_garbage_or_wrong_scheme_is_rejected(
    client,
    monkeypatch,
    header_value,
):

    patch_existing_user(monkeypatch)

    response = await client.get(
        "/users/me",
        headers={"Authorization": header_value},
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_expired_token_is_rejected(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch)

    token = make_token(
        expires_in=timedelta(minutes=-1),
    )

    response = await client.get(
        "/users/me",
        headers=bearer(token),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_token_signed_with_wrong_secret_is_rejected(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch)

    token = make_token(
        secret="a-completely-different-secret-key-123456789",
    )

    response = await client.get(
        "/users/me",
        headers=bearer(token),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_token_with_algorithm_none_is_rejected(
    client,
    monkeypatch,
):
    # Classic JWT attack: an unsigned token claiming "alg: none".

    patch_existing_user(monkeypatch)

    now = datetime.now(UTC)

    token = jwt.encode(
        {
            "sub": "1",
            "exp": now + timedelta(minutes=5),
        },
        key=None,
        algorithm="none",
    )

    response = await client.get(
        "/users/me",
        headers=bearer(token),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_token_without_expiry_is_rejected(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch)

    response = await client.get(
        "/users/me",
        headers=bearer(make_token(include_exp=False)),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_token_with_non_numeric_subject_is_rejected(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch)

    now = datetime.now(UTC)

    token = jwt.encode(
        {
            "sub": "not-a-number",
            "exp": now + timedelta(minutes=5),
        },
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )

    response = await client.get(
        "/users/me",
        headers=bearer(token),
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_valid_token_for_deleted_user_is_rejected(
    client,
    monkeypatch,
):

    patch_existing_user(monkeypatch, exists=False)

    response = await client.get(
        "/users/me",
        headers=bearer(make_token(user_id=99)),
    )

    assert response.status_code == 401


# =================================================
# 3. Ownership: you only see and use your own data
# =================================================

@pytest.mark.asyncio
async def test_plan_trip_uses_user_from_token_not_from_request(
    client,
    monkeypatch,
    login_as,
):
    # Attacker is user 7 but sends user_id=1 in the body.

    login_as(7)

    fake_graph = FakeTravelGraph()

    monkeypatch.setattr(
        trips_routes,
        "travel_graph",
        fake_graph,
    )

    response = await client.post(
        "/trips/plan",
        json={
            "user_id": 1,
            "user_query": "Plan a Goa trip.",
        },
    )

    assert response.status_code == 200

    assert fake_graph.received_state["user_id"] == 7


@pytest.mark.asyncio
async def test_history_only_asks_for_the_logged_in_users_trips(
    client,
    monkeypatch,
    login_as,
):

    login_as(2)

    asked_for = []

    async def fake_get_trip_history(user_id):
        asked_for.append(user_id)
        return []

    monkeypatch.setattr(
        trips_routes,
        "get_trip_history",
        fake_get_trip_history,
    )

    response = await client.get(
        "/trips/history"
    )

    assert response.status_code == 200

    assert asked_for == [2]

    assert response.json()["user_id"] == 2


@pytest.mark.asyncio
async def test_user_cannot_read_another_users_trip(
    client,
    monkeypatch,
    login_as,
):
    # Trip 10 belongs to user 1. The database layer only returns it
    # when the owner id matches, like the real SQL query does.

    async def fake_get_saved_trip(trip_id, user_id):

        if trip_id == 10 and user_id == 1:
            return {
                "id": 10,
                "user_id": 1,
                "origin": "Mumbai",
                "destination": "Goa",
                "start_date": "2027-01-10",
                "end_date": "2027-01-13",
                "budget": 40000.0,
                "adults": 2,
                "children": 0,
                "user_query": "Plan Goa trip.",
                "itinerary": "Goa itinerary.",
                "final_response": "Goa response.",
            }

        return None

    monkeypatch.setattr(
        trips_routes,
        "get_saved_trip",
        fake_get_saved_trip,
    )

    # the owner can read it
    login_as(1)

    owner_response = await client.get("/trips/10")

    assert owner_response.status_code == 200

    # another user gets "not found", same as a trip that never existed
    login_as(2)

    other_response = await client.get("/trips/10")

    missing_response = await client.get("/trips/9999")

    assert other_response.status_code == 404

    assert other_response.json() == {
        "detail": "Trip not found."
    }

    assert other_response.json() == missing_response.json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/trips/history/1"),
        ("GET", "/users/1"),
        ("GET", "/users/by-email?email=a@b.com"),
        ("POST", "/users"),
    ],
)
async def test_old_open_routes_are_gone(
    client,
    login_as,
    method,
    path,
):
    # Even when logged in, these old routes must not exist any more.

    login_as(1)

    response = await client.request(
        method,
        path,
        json={"name": "X", "email": "x@example.com"}
        if method == "POST"
        else None,
    )

    assert response.status_code in (404, 405)


# =================================================
# 4. Register
# =================================================

@pytest.mark.asyncio
async def test_register_success_hashes_the_password(
    client,
    monkeypatch,
):

    received = {}

    async def fake_register_user(
        name,
        email,
        password_hash=None,
    ):
        received["name"] = name
        received["email"] = email
        received["password_hash"] = password_hash

        return {
            "id": 10,
            "name": name,
            "email": email,
            "created_at": None,
        }

    monkeypatch.setattr(
        auth_routes,
        "register_user",
        fake_register_user,
    )

    response = await client.post(
        "/auth/register",
        json={
            "name": "User A",
            "email": "usera@test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 201

    data = response.json()

    # the plain password is never stored, only an Argon2 hash
    assert received["password_hash"] != "passwordA123"

    assert received["password_hash"].startswith("$argon2")

    assert verify_password(
        "passwordA123",
        received["password_hash"],
    )

    # the response never contains a password or a hash
    assert "password" not in data
    assert "password_hash" not in data
    assert "password" not in data["user"]
    assert "password_hash" not in data["user"]

    # the returned token belongs to the new user
    decoded = jwt.decode(
        data["access_token"],
        JWT_SECRET_KEY,
        algorithms=[JWT_ALGORITHM],
    )

    assert decoded["sub"] == "10"

    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_register_lowercases_email(
    client,
    monkeypatch,
):

    received = {}

    async def fake_register_user(
        name,
        email,
        password_hash=None,
    ):
        received["email"] = email

        return {
            "id": 1,
            "name": name,
            "email": email,
            "created_at": None,
        }

    monkeypatch.setattr(
        auth_routes,
        "register_user",
        fake_register_user,
    )

    response = await client.post(
        "/auth/register",
        json={
            "name": "User A",
            "email": "  USERA@Test.com ",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 201

    assert received["email"] == "usera@test.com"


@pytest.mark.asyncio
async def test_register_duplicate_email_returns_409(
    client,
    monkeypatch,
):

    async def fake_register_user(
        name,
        email,
        password_hash=None,
    ):
        raise ValueError(
            "A user with this email already exists."
        )

    monkeypatch.setattr(
        auth_routes,
        "register_user",
        fake_register_user,
    )

    response = await client.post(
        "/auth/register",
        json={
            "name": "User A",
            "email": "usera@test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "payload",
    [
        {"name": "User A", "email": "usera@test.com", "password": "short"},
        {"name": "User A", "email": "usera@test.com", "password": "x" * 129},
        {"name": "User A", "email": "not-an-email", "password": "passwordA123"},
        {"name": "A", "email": "usera@test.com", "password": "passwordA123"},
        {"name": "User A", "email": "usera@test.com"},
        {"name": "User A", "password": "passwordA123"},
    ],
    ids=[
        "password-too-short",
        "password-too-long",
        "email-invalid",
        "name-too-short",
        "password-missing",
        "email-missing",
    ],
)
async def test_register_rejects_invalid_input(
    client,
    monkeypatch,
    payload,
):

    called = []

    async def fake_register_user(*args, **kwargs):
        called.append(True)

    monkeypatch.setattr(
        auth_routes,
        "register_user",
        fake_register_user,
    )

    response = await client.post(
        "/auth/register",
        json=payload,
    )

    assert response.status_code == 422

    # bad input must never reach the database
    assert called == []


@pytest.mark.asyncio
async def test_register_failure_does_not_leak_internal_error(
    client,
    monkeypatch,
):

    async def fake_register_user(
        name,
        email,
        password_hash=None,
    ):
        raise RuntimeError(
            "password authentication failed for user tripmate_db"
        )

    monkeypatch.setattr(
        auth_routes,
        "register_user",
        fake_register_user,
    )

    response = await client.post(
        "/auth/register",
        json={
            "name": "User A",
            "email": "usera@test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 500

    assert "tripmate_db" not in response.text

    assert response.json() == {
        "detail": "Failed to create account."
    }


# =================================================
# 5. Login
# =================================================

def patch_login_user(monkeypatch, password="passwordA123", hashed=True):

    password_hash = hash_password(password) if hashed else None

    async def fake_get_user_for_login(email):

        if email != "usera@test.com":
            return None

        return {
            "id": 5,
            "name": "User A",
            "email": "usera@test.com",
            "created_at": None,
            "password_hash": password_hash,
        }

    monkeypatch.setattr(
        auth_routes,
        "get_user_for_login",
        fake_get_user_for_login,
    )


@pytest.mark.asyncio
async def test_login_success_returns_working_token(
    client,
    monkeypatch,
):

    patch_login_user(monkeypatch)

    response = await client.post(
        "/auth/login",
        json={
            "email": "usera@test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["user"]["email"] == "usera@test.com"

    assert "password_hash" not in data["user"]

    assert "password_hash" not in response.text

    decoded = jwt.decode(
        data["access_token"],
        JWT_SECRET_KEY,
        algorithms=[JWT_ALGORITHM],
    )

    assert decoded["sub"] == "5"


@pytest.mark.asyncio
async def test_login_email_is_case_insensitive(
    client,
    monkeypatch,
):

    patch_login_user(monkeypatch)

    response = await client.post(
        "/auth/login",
        json={
            "email": "USERA@Test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_login_wrong_password_and_unknown_email_look_the_same(
    client,
    monkeypatch,
):
    # An attacker must not be able to tell which emails are registered.

    patch_login_user(monkeypatch)

    wrong_password = await client.post(
        "/auth/login",
        json={
            "email": "usera@test.com",
            "password": "wrong-password",
        },
    )

    unknown_email = await client.post(
        "/auth/login",
        json={
            "email": "nobody@test.com",
            "password": "passwordA123",
        },
    )

    assert wrong_password.status_code == 401

    assert unknown_email.status_code == 401

    assert wrong_password.json() == unknown_email.json()

    assert wrong_password.json() == {
        "detail": "Invalid email or password."
    }


@pytest.mark.asyncio
async def test_login_blocked_for_account_without_password(
    client,
    monkeypatch,
):
    # Old accounts created before passwords existed have no hash.

    patch_login_user(monkeypatch, hashed=False)

    response = await client.post(
        "/auth/login",
        json={
            "email": "usera@test.com",
            "password": "anything-at-all",
        },
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_login_rejects_oversized_password_before_hashing(
    client,
    monkeypatch,
):
    # Stops someone from making the server hash a huge string.

    patch_login_user(monkeypatch)

    response = await client.post(
        "/auth/login",
        json={
            "email": "usera@test.com",
            "password": "x" * 5000,
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_database_failure_does_not_leak(
    client,
    monkeypatch,
):

    async def fake_get_user_for_login(email):
        raise RuntimeError("connection to server at 10.0.0.5 failed")

    monkeypatch.setattr(
        auth_routes,
        "get_user_for_login",
        fake_get_user_for_login,
    )

    response = await client.post(
        "/auth/login",
        json={
            "email": "usera@test.com",
            "password": "passwordA123",
        },
    )

    assert response.status_code == 500

    assert "10.0.0.5" not in response.text


# =================================================
# 6. Error messages do not leak internals
# =================================================

@pytest.mark.asyncio
async def test_plan_trip_error_does_not_leak_internal_details(
    client,
    monkeypatch,
    login_as,
):

    login_as(1)

    monkeypatch.setattr(
        trips_routes,
        "travel_graph",
        FakeTravelGraph(
            error=RuntimeError(
                "SERPAPI_API_KEY=abc123 rejected by provider"
            )
        ),
    )

    response = await client.post(
        "/trips/plan",
        json={"user_query": "Plan a Goa trip."},
    )

    assert response.status_code == 500

    assert "abc123" not in response.text

    assert "SERPAPI" not in response.text


# =================================================
# 7. security.py building blocks
# =================================================

def test_same_password_gives_different_hashes():
    # Each hash has its own random salt.

    first = hash_password("passwordA123")

    second = hash_password("passwordA123")

    assert first != second

    assert verify_password("passwordA123", first)

    assert verify_password("passwordA123", second)


def test_verify_password_rejects_wrong_password():

    stored = hash_password("passwordA123")

    assert verify_password("passwordA124", stored) is False

    assert verify_password("", stored) is False


def test_verify_password_with_no_hash_is_always_false():

    assert verify_password("anything", None) is False

    # even the internal dummy password must not log anyone in
    assert verify_password("dummy-password-for-timing", None) is False


def test_verify_password_with_broken_hash_is_false():

    assert verify_password("passwordA123", "not-a-real-hash") is False


def test_access_token_contains_expected_fields():

    token = create_access_token(42)

    decoded = jwt.decode(
        token,
        JWT_SECRET_KEY,
        algorithms=[JWT_ALGORITHM],
    )

    assert decoded["sub"] == "42"

    assert "exp" in decoded

    assert "iat" in decoded

    # the token holds the user id and times only, nothing private
    assert set(decoded) == {"sub", "iat", "exp"}


def test_access_token_expires_within_configured_time():

    token = create_access_token(1)

    decoded = jwt.decode(
        token,
        JWT_SECRET_KEY,
        algorithms=[JWT_ALGORITHM],
    )

    lifetime = decoded["exp"] - decoded["iat"]

    assert lifetime == security.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def test_jwt_secret_is_long_enough():

    assert len(JWT_SECRET_KEY) >= 32
