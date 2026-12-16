from fastapi import APIRouter, Depends, UploadFile, Form, File, Request
from uuid import UUID
from typing import Callable
from pydantic import EmailStr

from src.services.user_service import UserService
from src.api.schemas.user_schema import UserUpdate, CurrentUserOut
from src.api.schemas.user_profile_schema import UserProfileResponse
from src.database.models import User, UserRole
from src.api.dependencies.require_role_dependency import require_roles
from src.redis.redis_service import RedisService
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory
from src.api.dependencies.redis import get_redis_service
from src.redis.rate_limiter import RateLimiter

user_route = APIRouter(
    prefix="/api",
    tags=["User"]
)

async def limit_user(request: Request) -> None:
    limiter: RateLimiter = request.app.state.user_limiter
    await limiter.check(request)

async def get_user_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
    redis_service: RedisService = Depends(get_redis_service)
):
    return UserService(uow_factory=uow_factory, redis_service=redis_service)


@user_route.get("/user/profile", response_model=CurrentUserOut, status_code=200)
async def get_current_user_profile(
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_service: UserService = Depends(get_user_service)
):
    return await user_service.get_current_user_profile(user.id)


@user_route.patch("/user/update/profile", dependencies=[Depends(limit_user)], status_code=200)
async def update_profile(
    username: str | None = Form(None),
    phone_number: str | None = Form(None),
    email: EmailStr | None = Form(None),
    description: str | None = Form(None),
    avatar_upload_file: UploadFile | None = File(None),
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_service: UserService = Depends(get_user_service)
):
    user_update = UserUpdate(
        username=username,
        phone_number=phone_number,
        email=email,
        description=description,
    )

    return await user_service.update_profile(
        current_user_id=user.id,
        user_update=user_update,
        avatar_file=avatar_upload_file,
    )


@user_route.get("/user/avatar", status_code=200)
async def get_current_user_avatar_image(
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_service: UserService = Depends(get_user_service)
):
    return await user_service.get_user_avatar_profile(user_id=user.id)


@user_route.get("/user/{user_id}/profile", response_model=UserProfileResponse, status_code=200)
async def get_user_profile(
    user_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_service: UserService = Depends(get_user_service)
):
    return await user_service.get_user_profile_by_id(user_id, user.id)


@user_route.get("/user/{user_id}/avatar", status_code=200)
async def get_user_avatar_image(
    user_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_service: UserService = Depends(get_user_service)
):
    return await user_service.get_user_avatar_profile(user_id=user_id)
