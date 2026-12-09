from fastapi import APIRouter, Depends, UploadFile, Form, Request
from uuid import UUID
from typing import Callable

from src.database.models import User, UserRole
from src.services.chat_service import ChatService
from src.api.schemas.chat_schema import ChatResponse, ChatCreate, ChatUpdate, CommonChatResponse
from src.api.dependencies.require_role_dependency import require_roles
from src.redis.redis_service import RedisService
from src.redis.rate_limiter import RateLimiter
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory
from src.api.dependencies.redis import get_redis_service


chat_route = APIRouter(
	prefix="/api",
	tags=["Chat"]
)

async def limit_chat(request: Request) -> None:
    limiter: RateLimiter = request.app.state.chat_limiter
    await limiter.check(request)

async def get_chat_service(
	uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
	redis_service: RedisService = Depends(get_redis_service)
):
	return ChatService(uow_factory=uow_factory, redis_service=redis_service)


@chat_route.post("/chat/private_chat/create", dependencies=[Depends(limit_chat)], response_model=ChatResponse, status_code=201)
async def create_private_chat(
	phone_number: str,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.create_private_chat(phone_number, user.id)


@chat_route.post("/chat/group_chat/create", dependencies=[Depends(limit_chat)], response_model=ChatResponse, status_code=201)
async def create_group_chat(
	title: str | None = Form(None),
	description: str | None = Form(None),
	file: UploadFile | None = None,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	chat_create = ChatCreate(
		title=title,
		description=description,
	)

	return await chat_service.create_group_chat(chat_create, user.id, file)


@chat_route.get("/chat/search", dependencies=[Depends(limit_chat)], status_code=200)
async def search_chats(
	chat_title: str,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.search_chat_by_title(
		chat_title=chat_title,
		current_user_id=user.id
	)


@chat_route.patch("/chat/{chat_id}/chat_update", dependencies=[Depends(limit_chat)], response_model=ChatResponse, status_code=200)
async def update_chat(
	chat_id: UUID,
	title: str | None = Form(None),
	description: str | None = Form(None),
	owner_id: UUID | None = Form(None),
	file: UploadFile | None = None,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	chat_update = ChatUpdate(
		title=title,
		description=description,
		owner_id=owner_id
	)

	return await chat_service.update_chat(chat_id, chat_update, user.id, file)


@chat_route.get("/chat/{chat_id}/avatar", status_code=200)
async def get_chat_avatar(
	chat_id: UUID,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.get_chat_avatar_image(chat_id=chat_id, user_id=user.id)


@chat_route.delete("/chat/{chat_id}/delete", dependencies=[Depends(limit_chat)], status_code=200)
async def delete_chat(
	chat_id: UUID,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.delete_chat(chat_id, user.id)


@chat_route.get("/chat/all", response_model=list[ChatResponse], status_code=200)
async def get_chats(
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.get_user_chats(user.id)


@chat_route.get("/chat/{chat_id}", response_model=ChatResponse, status_code=200)
async def get_chat(
	chat_id: UUID,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.get_chat_by_id(chat_id, user.id)


@chat_route.get("/user/{user_id}/chat/all", response_model=list[CommonChatResponse], status_code=200)
async def get_users_common_chats(
	user_id: UUID,
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.get_users_common_groups(user_id=user_id, current_user_id=user.id)


@chat_route.put("/chat/{chat_id}/read", status_code=200)
async def mark_chat_as_read(
    chat_id: UUID,
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
    return await chat_service.mark_chat_as_read(chat_id=chat_id, current_user_id=user.id)


@chat_route.get("/chat/{chat_id}/unread_messages", status_code=200)
async def get_unread_messages_count(
	chat_id: UUID, 
	user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
	chat_service: ChatService = Depends(get_chat_service)
):
	return await chat_service.get_unread_messages_count(chat_id=chat_id, current_user_id=user.id)
