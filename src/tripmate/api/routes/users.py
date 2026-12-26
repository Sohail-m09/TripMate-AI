from fastapi import APIRouter, Depends

from tripmate.api.schemas import UserResponse
from tripmate.api.security import get_current_user

router = APIRouter(
    prefix="/users",
    tags=["Users"],
)


@router.get(
    "/me",
    response_model=UserResponse,
)
async def read_current_user(
    current_user: dict = Depends(get_current_user),
) -> UserResponse:

    return UserResponse(**current_user)