from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.chat_service import ChatService


def make_chat_service() -> tuple[ChatService, AsyncMock, MagicMock]:
    redis = AsyncMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    uow.users = MagicMock()
    uow.users.get_user_id_by_phone_number = AsyncMock()
    uow.chat_participants = MagicMock()
    uow.chat_participants.get_private_chat_of_two_user = AsyncMock()
    uow.chat_participants.create = AsyncMock()
    uow.chats = MagicMock()
    uow.chats.get = AsyncMock()
    uow.chats.create = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = ChatService(uow_factory=uow_factory, redis_service=redis)
    return service, redis, uow


def make_private_chat(chat_id=None) -> SimpleNamespace:
    return SimpleNamespace(
        id=chat_id or uuid4(),
        is_group=False,
        title=None,
        chat_avatar_url=None,
        description=None,
        owner_id=None,
    )


@pytest.mark.asyncio
async def test_create_private_chat_creates_chat_and_adds_both_participants() -> None:
    service, redis, uow = make_chat_service()
    phone_number = "+15550000002"
    target_user_id = uuid4()
    current_user_id = uuid4()
    chat = make_private_chat()
    uow.users.get_user_id_by_phone_number.return_value = target_user_id
    uow.chat_participants.get_private_chat_of_two_user.return_value = None
    uow.chats.create.return_value = chat

    result = await service.create_private_chat(phone_number, current_user_id)

    assert result.id == chat.id
    assert result.is_group is False
    uow.users.get_user_id_by_phone_number.assert_awaited_once_with(
        phone_number=phone_number
    )
    uow.chat_participants.get_private_chat_of_two_user.assert_awaited_once_with(
        user_id=target_user_id,
        current_user_id=current_user_id,
    )
    uow.chats.create.assert_awaited_once_with()
    assert uow.chat_participants.create.await_args_list == [
        call(chat_id=chat.id, user_id=current_user_id),
        call(chat_id=chat.id, user_id=target_user_id),
    ]
    assert redis.delete.await_args_list == [
        call(f"chats:{target_user_id}"),
        call(f"common_chats:{target_user_id}"),
        call(f"chats:{current_user_id}"),
        call(f"common_chats:{current_user_id}"),
    ]


@pytest.mark.asyncio
async def test_create_private_chat_raises_not_found_for_unknown_phone_number() -> None:
    service, redis, uow = make_chat_service()
    phone_number = "+15550000009"
    current_user_id = uuid4()
    uow.users.get_user_id_by_phone_number.return_value = None

    with pytest.raises(NotFoundException, match="User not found"):
        await service.create_private_chat(phone_number, current_user_id)

    uow.users.get_user_id_by_phone_number.assert_awaited_once_with(
        phone_number=phone_number
    )
    uow.chat_participants.get_private_chat_of_two_user.assert_not_awaited()
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_rejects_current_user_as_recipient() -> None:
    service, redis, uow = make_chat_service()
    phone_number = "+15550000001"
    current_user_id = uuid4()
    uow.users.get_user_id_by_phone_number.return_value = current_user_id

    with pytest.raises(
        BadRequestException,
        match="User can't create private chat for yourself",
    ):
        await service.create_private_chat(phone_number, current_user_id)

    uow.chat_participants.get_private_chat_of_two_user.assert_not_awaited()
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_returns_existing_private_chat_without_creating_another() -> None:
    service, redis, uow = make_chat_service()
    phone_number = "+15550000002"
    target_user_id = uuid4()
    current_user_id = uuid4()
    chat_id = uuid4()
    existing_chat = make_private_chat(chat_id)
    uow.users.get_user_id_by_phone_number.return_value = target_user_id
    uow.chat_participants.get_private_chat_of_two_user.return_value = SimpleNamespace(
        id=chat_id,
        is_group=False,
    )
    uow.chats.get.return_value = existing_chat

    result = await service.create_private_chat(phone_number, current_user_id)

    assert result.id == chat_id
    assert result.is_group is False
    uow.chats.get.assert_awaited_once_with(id=chat_id)
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_wraps_database_error() -> None:
    service, redis, uow = make_chat_service()
    phone_number = "+15550000002"
    current_user_id = uuid4()
    uow.users.get_user_id_by_phone_number.side_effect = SQLAlchemyError(
        "database unavailable"
    )

    with pytest.raises(DatabaseException, match="Database Error"):
        await service.create_private_chat(phone_number, current_user_id)

    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()
