import asyncio

from fastapi import APIRouter, HTTPException, Request

from tripmate.api.rate_limit import (
    check_limit,
    client_ip,
    login_email_limiter,
    login_ip_limiter,
    register_ip_limiter,
)
from tripmate.api.schemas import (
    AuthResponse,
    LoginRequest,
    UserCreateRequest,
    UserResponse,
)
from tripmate.api.security import (
    create_access_token,
    hash_password,
    verify_password,
)
from tripmate.database.user_service import (
    get_user_for_login,
    register_user,
)

router = APIRouter(
    prefix="/auth",
    tags=["Auth"],
)


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=201,
)
async def register(
    request: UserCreateRequest,
    http_request: Request,
) -> AuthResponse:

    check_limit(
        register_ip_limiter,
        client_ip(http_request),
        "Too many accounts were created from this connection.",
    )

    # hashing is slow on purpose, so run it off the event loop
    password_hash = await asyncio.to_thread(
        hash_password,
        request.password,
    )

    try:
        user = await register_user(
            name=request.name,
            email=request.email,
            password_hash=password_hash,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Failed to create account.",
        ) from exc

    return AuthResponse(
        access_token=create_access_token(user["id"]),
        user=UserResponse(**user),
    )


@router.post(
    "/login",
    response_model=AuthResponse,
)
async def login(
    request: LoginRequest,
    http_request: Request,
) -> AuthResponse:

    # Loose limit for the whole API (against guessing across many emails)
    check_limit(
        login_ip_limiter,
        client_ip(http_request),
        "Too many login attempts.",
    )

    # Strict limit per account. The attempt is counted BEFORE the
    # password check, so 50 parallel guesses cannot all slip through.
    # Unknown emails are limited the same way, so this reveals nothing
    # about which emails exist.
    check_limit(
        login_email_limiter,
        request.email,
        "Too many login attempts for this account.",
    )

    try:
        record = await get_user_for_login(
            email=request.email
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail="Login failed. Please try again.",
        ) from exc

    stored_hash = (
        record["password_hash"]
        if record
        else None
    )

    # runs even when the user does not exist (same timing)
    password_ok = await asyncio.to_thread(
        verify_password,
        request.password,
        stored_hash,
    )

    if record is None or not password_ok:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # a correct password clears the failed-attempt counter
    login_email_limiter.reset(request.email)

    user = {
        key: value
        for key, value in record.items()
        if key != "password_hash"
    }

    return AuthResponse(
        access_token=create_access_token(user["id"]),
        user=UserResponse(**user),
    )