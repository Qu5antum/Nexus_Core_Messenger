from fastapi import APIRouter, Depends, Request
from uuid import UUID
from typing import Callable

from src.database.models import User, UserRole
from src.api.dependencies.require_role_dependency import require_roles
from src.services.chat_participant_service import ChatParticipantService
from src.api.schemas.chat_schema import ChatParticipantResponse
from src.redis.redis_service import RedisService
from .websocket_endpoint import manager
from src.redis.rate_limiter import RateLimiter
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory
from src.api.dependencies.redis import get_redis_service

chat_participant_route = APIRouter(
    prefix="/api",
    tags=["Chat_Participant"]
)

async def limit_chat_participant(request: Request) -> None:
    limiter: RateLimiter = request.app.state.chat_participant_limiter
    await limiter.check(request)

async def get_chat_participant_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
    redis_service: RedisService = Depends(get_redis_service)
):
    return ChatParticipantService(uow_factory=uow_factory, redis_service=redis_service, manager=manager)


@chat_participant_route.post("/chat/{chat_id}/add_participant", dependencies=[Depends(limit_chat_participant)], status_code=201)
async def add_participant_to_group_chat(
    chat_id: UUID,
    phone_number: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.add_participant_to_group_chat(
        chat_id,
        phone_number,
        user.id
    )


@chat_participant_route.get(
    "/chat/{chat_id}/participant/search", 
    dependencies=[Depends(limit_chat_participant)], 
    response_model=list[ChatParticipantResponse],
    status_code=200
)
async def search_participants_in_chat(
    chat_id: UUID,
    username: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.search_participant_in_chats_by_username(
        chat_id=chat_id,
        current_user_id=user.id,
        username=username
    )


@chat_participant_route.delete("/chat/{chat_id}/participant/{participant_id}/remove_participant", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def remove_participant(
    chat_id: UUID,
    participant_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.remove_participant_from_chat(
        chat_id, 
        participant_id, 
        user.id
    )


@chat_participant_route.get("/chat/{chat_id}/participants", response_model=list[ChatParticipantResponse], status_code=200)
async def get_participants(
    chat_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.get_participants_chat(
        chat_id,
        user.id
    )


@chat_participant_route.delete("/chat/{chat_id}/leave", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def leave_chat(
    chat_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.leave_chat(
        chat_id,
        user.id
    )
