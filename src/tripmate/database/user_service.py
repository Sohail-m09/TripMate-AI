from sqlalchemy.exc import IntegrityError

from tripmate.database.connection import (
    AsyncSessionLocal,
)
from tripmate.database.repositories import (
    create_user,
    get_user_by_email,
    get_user_by_id,
)


async def register_user(
    name: str,
    email: str,
    password_hash: str | None = None,
) -> dict:

    async with AsyncSessionLocal() as session:

        existing_user = await get_user_by_email(
            session=session,
            email=email,
        )

        if existing_user is not None:
            raise ValueError(
                "A user with this email already exists."
            )

        try:
            user = await create_user(
                session=session,
                name=name,
                email=email,
                password_hash=password_hash,
            )
        except IntegrityError:
            # two sign-ups with the same email at the same moment
            await session.rollback()
            raise ValueError(
                "A user with this email already exists."
            ) from None

        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "created_at": (
                user.created_at.isoformat()
                if user.created_at
                else None
            ),
        }


async def get_user_for_login(
    email: str,
) -> dict | None:
    # Only the login route may use this. It includes the password hash,
    # so never return this dict from an API response.

    async with AsyncSessionLocal() as session:

        user = await get_user_by_email(
            session=session,
            email=email,
        )

        if user is None:
            return None

        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "created_at": (
                user.created_at.isoformat()
                if user.created_at
                else None
            ),
            "password_hash": user.password_hash,
        }


async def get_user(
    user_id: int,
) -> dict | None:

    async with AsyncSessionLocal() as session:

        user = await get_user_by_id(
            session=session,
            user_id=user_id,
        )

        if user is None:
            return None

        return {
            "id": user.id,
            "name": user.name,
            "email": user.email,
            "created_at": (
                user.created_at.isoformat()
                if user.created_at
                else None
            ),
        }

