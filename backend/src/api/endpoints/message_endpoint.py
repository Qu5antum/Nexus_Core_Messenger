from fastapi import APIRouter, Depends, UploadFile, File, Form, Request
from uuid import UUID
from typing import Callable

from src.database.models import User, UserRole
from src.services.message_service import MessageService
from src.api.schemas.message_schema import MessageResponse, MessageRequest, MessageUpdate, ForwardMessageSchema, MessagesPaginatedRequest
from src.api.dependencies.require_role_dependency import require_roles
from src.redis.redis_service import RedisService
from src.redis.rate_limiter import RateLimiter
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory
from src.api.dependencies.redis import get_redis_service

message_route = APIRouter(
    prefix="/api",
    tags=["Message"]
)

async def limit_message(request: Request) -> None:
    limiter: RateLimiter = request.app.state.message_limiter
    await limiter.check(request)

async def get_message_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory), 
    redis_service: RedisService = Depends(get_redis_service)
):
    return MessageService(uow_factory=uow_factory, redis_service=redis_service)


@message_route.post("/chat/{chat_id}", dependencies=[Depends(limit_message)],  response_model=MessageResponse, status_code=201)
async def send_message(
    chat_id: UUID,
    message: str | None = Form(None),
    file: UploadFile | None = File(None),
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    message = MessageRequest(
        text=message
    )

    return await message_service.send_message(
        chat_id=chat_id, 
        sender_id=user.id, 
        message_create=message,
        file=file
    )

@message_route.put("/chat/{chat_id}/message/{message_id}", dependencies=[Depends(limit_message)], response_model=MessageResponse, status_code=200)
async def edit_message(
    chat_id: UUID,
    message_id: UUID,
    message_update: MessageUpdate,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.edit_message(
        chat_id=chat_id,
        message_id=message_id,
        sender_id=user.id,
        message_update=message_update
    )


@message_route.delete("/chat/{chat_id}/message/{message_id}", dependencies=[Depends(limit_message)], status_code=200)
async def delete_message(
    chat_id: UUID,
    message_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.delete_message(
        chat_id=chat_id,
        message_id=message_id,
        sender_id=user.id
    )


@message_route.get("/chat/{chat_id}/messages", response_model=list[MessageResponse], status_code=200)
async def get_messages_in_chat(
    chat_id: UUID,
    messages_request: MessagesPaginatedRequest = Depends(),
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.get_messages_in_chat(
        user.id,
        chat_id,
        messages_request
    )


@message_route.get("/message/{message_id}", response_model=MessageResponse, status_code=200)
async def get_message_by_id(
    message_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.get_message_by_id(
        message_id,
        user.id
    )


@message_route.get("/chat/{chat_id}/message/search_message", dependencies=[Depends(limit_message)], response_model=list[MessageResponse], status_code=200)
async def search_message(
    chat_id: UUID,
    message_text: str,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.search_messages(
        message_text,
        chat_id,
        user.id
    )

@message_route.post("/chat/{chat_id}/message/{message_id}/forward_message", dependencies=[Depends(limit_message)], status_code=201)
async def forward_message(
    chat_id: UUID,
    message_id: UUID,
    body: ForwardMessageSchema,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.forward_message(
        chat_id=chat_id,
        current_user_id=user.id,
        chat_ids=body.chat_ids,
        message_id=message_id
    )

@message_route.post(
    "/chat/{chat_id}/message/{message_id}/reply", 
    dependencies=[Depends(limit_message)], 
    response_model=MessageResponse,
    status_code=201
)
async def reply_to_message(
    chat_id: UUID,
    message_id: UUID,
    message: str | None = Form(None),
    file: UploadFile | None = File(None),
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    message = MessageRequest(
        text=message
    )

    return await message_service.reply_to_message(
        chat_id=chat_id,
        sender_id=user.id,
        message_id=message_id,
        message_create=message,
        file=file
    )


@message_route.delete(
    "/chat/{chat}/message/{message_id}/delete_moderator",
    dependencies=[Depends(limit_message)], 
    status_code=201
)
async def delete_message_for_moderator(
    chat_id: UUID,
    message_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_service: MessageService = Depends(get_message_service)
):
    return await message_service.delete_message_for_owner_admin_in_chat(
        chat_id=chat_id,
        message_id=message_id,
        current_user_id=user.id
    )
