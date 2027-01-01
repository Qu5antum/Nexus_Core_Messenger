from fastapi import APIRouter, Depends, Request
from uuid import UUID
from typing import Callable

from src.database.models import User, UserRole
from src.api.dependencies.require_role_dependency import require_roles
from src.services.chat_participant_service import ChatParticipantService
from src.api.schemas.chat_schema import ChatParticipantResponse
from src.api.schemas.mute_participant_schema import MuteParticipantRequest
from src.enums.participant_role import SetParticipantRoleRequest
from src.api.schemas.transfer_ownership_schema import TransferOwnershipRequest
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


@chat_participant_route.post("/chat/{chat_id}/contact/{contact_id}", dependencies=[Depends(limit_chat_participant)], status_code=201)
async def add_participant_to_group_chat(
    chat_id: UUID,
    contact_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.add_participant_to_group_chat(
        chat_id,
        contact_id,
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
    query: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.search_participant_in_chats_by_username(
        chat_id=chat_id,
        current_user_id=user.id,
        query=query
    )


@chat_participant_route.delete("/chat/{chat_id}/participant/{participant_id}", dependencies=[Depends(limit_chat_participant)], status_code=200)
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


@chat_participant_route.patch("/chat/{chat_id}/hide", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def hide_chat(
    chat_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.hide_chat(
        chat_id=chat_id,
        current_user_id=user.id
    )


@chat_participant_route.patch("/chat/{chat_id}/restore", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def restore_chat(
    chat_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.restore_chat(
        chat_id=chat_id,
        current_user_id=user.id
    )


@chat_participant_route.patch("/chat/{chat_id}/paticipant/{paricipant_id}/mute", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def mute_participant(
    chat_id: UUID,
    participant_id: UUID,
    payload: MuteParticipantRequest,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.mute_participant_in_chat(
        chat_id=chat_id,
        current_user_id=user.id,
        participant_id=participant_id,
        muted_until=payload.muted_until
    )


@chat_participant_route.patch("/chat/{chat_id}/mutes_members", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def mute_all_members(
    chat_id: UUID,
    payload: MuteParticipantRequest,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.mute_all_members_in_chat(
        chat_id=chat_id,
        muted_until=payload.muted_until,
        current_user_id=user.id
    )


@chat_participant_route.patch("/chat/{chat_id}/participant/{participant_id}/role", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def set_role_in_chat(
    chat_id: UUID,
    participant_id: UUID,
    role_request: SetParticipantRoleRequest,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service)
):
    return await chat_participant_service.set_role_to_participant_in_chat(
        chat_id=chat_id,
        current_user_id=user.id,
        participant_id=participant_id,
        role=role_request.role
    )


@chat_participant_route.post("/chat/{chat_id}/participant/{participant_id}/transfer-ownership", dependencies=[Depends(limit_chat_participant)], status_code=200)
async def transfer_chat_ownership(
    chat_id: UUID,
    participant_id: UUID,
    payload: TransferOwnershipRequest,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    chat_participant_service: ChatParticipantService = Depends(get_chat_participant_service),
):
    return await chat_participant_service.transfer_ownership_to_participant(
        chat_id=chat_id,
        current_user_id=user.id,
        participant_id=participant_id,
        password=payload.password,
    )
