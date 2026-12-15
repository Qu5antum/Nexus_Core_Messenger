from fastapi import APIRouter, Depends, Request
from typing import Callable
from uuid import UUID

from src.api.dependencies.require_role_dependency import require_roles
from src.api.dependencies.redis import get_redis_service
from src.api.dependencies.uow import get_uow_factory
from src.api.schemas.user_contact_schema import (
    UserContactCreate,
    UserContactResponse,
    UserContactUpdate,
)
from src.database.models import User, UserRole
from src.redis.rate_limiter import RateLimiter
from src.redis.redis_service import RedisService
from src.services.user_contact_service import UserContactService
from src.transactions.unit_of_work import UnitOfWork

user_contact_route = APIRouter(
    prefix="/api",
    tags=["User_Contact"],
)


async def limit_user_contact(request: Request) -> None:
    limiter: RateLimiter = request.app.state.user_contact_limiter
    await limiter.check(request)


async def get_user_contact_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
    redis_service: RedisService = Depends(get_redis_service),
):
    return UserContactService(
        uow_factory=uow_factory,
        redis_service=redis_service,
    )


@user_contact_route.post(
    "/user/contact",
    dependencies=[Depends(limit_user_contact)],
    status_code=201,
)
async def create_contact(
    contact_create: UserContactCreate,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_contact_service: UserContactService = Depends(get_user_contact_service),
):
    return await user_contact_service.create_contact(
        current_user_id=user.id,
        contact_create=contact_create,
    )


@user_contact_route.get(
    "/user/contact/all",
    response_model=list[UserContactResponse],
    status_code=200,
)
async def get_contacts(
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_contact_service: UserContactService = Depends(get_user_contact_service),
):
    return await user_contact_service.get_contacts(current_user_id=user.id)


@user_contact_route.patch(
    "/user/contact/{contact_id}",
    dependencies=[Depends(limit_user_contact)],
    status_code=200,
)
async def update_contact(
    contact_id: UUID,
    contact_update: UserContactUpdate,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_contact_service: UserContactService = Depends(get_user_contact_service),
):
    return await user_contact_service.update_contact(
        contact_id=contact_id,
        current_user_id=user.id,
        contact_update=contact_update,
    )


@user_contact_route.delete(
    "/user/contact/{contact_id}",
    dependencies=[Depends(limit_user_contact)],
    status_code=200,
)
async def delete_contact(
    contact_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_contact_service: UserContactService = Depends(get_user_contact_service),
):
    return await user_contact_service.delete_contact(
        contact_id=contact_id,
        current_user_id=user.id,
    )


@user_contact_route.get("/user/contact/search", status_code=200)
async def search_contact(
    contact: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    user_contact_service: UserContactService = Depends(get_user_contact_service),
):
    return await user_contact_service.search_contacts(contact, user.id)
