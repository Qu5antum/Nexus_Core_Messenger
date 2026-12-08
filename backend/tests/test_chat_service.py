from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.chat_schema import ChatCreate, ChatUpdate
from src.exception_handlers.access_denied_exception import AccessDeniedException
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
    uow.chat_participants.get_user_ids_by_chat_id = AsyncMock()
    uow.chat_participants.create = AsyncMock()
    uow.chats = MagicMock()
    uow.chats.get = AsyncMock()
    uow.chats.create = AsyncMock()
    uow.chats.update = AsyncMock()
    uow.chats.delete = AsyncMock()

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


def make_group_chat(chat_id=None) -> SimpleNamespace:
    return SimpleNamespace(
        id=chat_id or uuid4(),
        is_group=True,
        title="Study group",
        chat_avatar_url=None,
        description="Group for studying",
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


@pytest.mark.asyncio
async def test_create_group_chat_creates_group_adds_owner_and_invalidates_caches() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    chat = make_group_chat()
    chat.owner_id = current_user_id
    chat_create = ChatCreate(title="Study group", description="Group for studying")
    uow.chats.create.return_value = chat

    result = await service.create_group_chat(chat_create, current_user_id)

    assert result.id == chat.id
    assert result.is_group is True
    assert result.title == "Study group"
    assert result.description == "Group for studying"
    uow.chats.create.assert_awaited_once_with(
        is_group=True,
        title="Study group",
        description="Group for studying",
        owner_id=current_user_id,
    )
    uow.chat_participants.create.assert_awaited_once_with(
        chat_id=chat.id,
        user_id=current_user_id,
    )
    assert redis.delete.await_args_list == [
        call(f"chats:{current_user_id}"),
        call(f"common_chats:{current_user_id}"),
    ]


@pytest.mark.asyncio
async def test_create_group_chat_saves_avatar_and_returns_its_key() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    chat = make_group_chat()
    chat.owner_id = current_user_id
    avatar_file = object()
    uow.chats.create.return_value = chat
    service.file_service.save_chat_avatar_file = AsyncMock(
        return_value="chat_avatars/group.png"
    )

    result = await service.create_group_chat(
        ChatCreate(title="Study group"),
        current_user_id,
        file=avatar_file,
    )

    assert result.id == chat.id
    assert result.chat_avatar_url == "chat_avatars/group.png"
    service.file_service.save_chat_avatar_file.assert_awaited_once_with(
        chat_id=chat.id,
        file=avatar_file,
    )
    uow.chat_participants.create.assert_awaited_once_with(
        chat_id=chat.id,
        user_id=current_user_id,
    )
    assert redis.delete.await_args_list == [
        call(f"chats:{current_user_id}"),
        call(f"common_chats:{current_user_id}"),
    ]


@pytest.mark.asyncio
async def test_create_group_chat_deletes_uploaded_avatar_when_database_operation_fails() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    chat = make_group_chat()
    chat.owner_id = current_user_id
    avatar_file = object()
    uow.chats.create.return_value = chat
    uow.chat_participants.create.side_effect = SQLAlchemyError(
        "participant insert failed"
    )
    service.file_service.save_chat_avatar_file = AsyncMock(
        return_value="chat_avatars/temporary.png"
    )
    service.file_service.delete_file = AsyncMock()

    with pytest.raises(
        DatabaseException,
        match="Database error, chat not created",
    ):
        await service.create_group_chat(
            ChatCreate(title="Study group"),
            current_user_id,
            file=avatar_file,
        )

    service.file_service.delete_file.assert_awaited_once_with(
        file_key="chat_avatars/temporary.png"
    )
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_chat_deletes_group_avatar_and_invalidates_participants_caches() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_ids = [uuid4(), uuid4()]
    chat = make_group_chat(chat_id)
    chat.chat_avatar_url = "chat_avatars/group.png"
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chat_participants.get_user_ids_by_chat_id.return_value = participant_ids
    service.file_service.delete_file = AsyncMock()

    result = await service.delete_chat(chat_id, current_user_id)

    assert result == {"detail": "Chat successfully deleted"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.get_user_ids_by_chat_id.assert_awaited_once_with(chat_id)
    uow.chats.delete.assert_awaited_once_with(chat)
    service.file_service.delete_file.assert_awaited_once_with(
        file_key="chat_avatars/group.png"
    )
    assert redis.delete.await_args_list == [
        call(f"chat:{chat_id}:user:{participant_ids[0]}"),
        call(f"chats:{participant_ids[0]}"),
        call(f"common_chats:{participant_ids[0]}"),
        call(f"chat:{chat_id}:user:{participant_ids[1]}"),
        call(f"chats:{participant_ids[1]}"),
        call(f"common_chats:{participant_ids[1]}"),
    ]


@pytest.mark.asyncio
async def test_delete_chat_skips_file_deletion_when_group_has_no_avatar() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    chat = make_group_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chat_participants.get_user_ids_by_chat_id.return_value = [participant_id]
    service.file_service.delete_file = AsyncMock()

    result = await service.delete_chat(chat_id, current_user_id)

    assert result == {"detail": "Chat successfully deleted"}
    service.file_service.delete_file.assert_not_awaited()
    assert redis.delete.await_args_list == [
        call(f"chat:{chat_id}:user:{participant_id}"),
        call(f"chats:{participant_id}"),
        call(f"common_chats:{participant_id}"),
    ]


@pytest.mark.asyncio
async def test_delete_chat_rejects_private_chat() -> None:
    service, redis, _ = make_chat_service()
    chat_id = uuid4()
    private_chat = make_private_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=private_chat)
    service.helper.get_owner_or_403 = AsyncMock()

    with pytest.raises(BadRequestException, match="Chat is private"):
        await service.delete_chat(chat_id, uuid4())

    service.helper.get_owner_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_chat_propagates_owner_permission_error() -> None:
    service, redis, _ = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.delete_chat(chat_id, current_user_id)

    service.helper.get_owner_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_chat_wraps_database_error_without_deleting_avatar_or_cache() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    chat = make_group_chat(chat_id)
    chat.chat_avatar_url = "chat_avatars/group.png"
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chat_participants.get_user_ids_by_chat_id.return_value = [uuid4()]
    uow.chats.delete.side_effect = SQLAlchemyError("delete failed")
    service.file_service.delete_file = AsyncMock()

    with pytest.raises(
        DatabaseException,
        match="Database error, chat not deleted",
    ):
        await service.delete_chat(chat_id, current_user_id)

    uow.chats.delete.assert_awaited_once_with(chat)
    service.file_service.delete_file.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_chat_updates_fields_and_invalidates_each_participants_caches() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_ids = [uuid4(), uuid4()]
    chat = make_group_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chats.get.return_value = chat
    uow.chat_participants.get_user_ids_by_chat_id.return_value = participant_ids

    async def apply_update(chat_obj, data):
        for field, value in data.items():
            setattr(chat_obj, field, value)
        return chat_obj

    uow.chats.update.side_effect = apply_update
    chat_update = ChatUpdate(title="Updated group")

    result = await service.update_chat(chat_id, chat_update, current_user_id)

    assert result.id == chat_id
    assert result.title == "Updated group"
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chats.get.assert_awaited_once_with(chat_id)
    uow.chats.update.assert_awaited_once_with(chat, {"title": "Updated group"})
    uow.chat_participants.get_user_ids_by_chat_id.assert_awaited_once_with(chat_id)
    assert redis.delete.await_args_list == [
        call(f"chat:{chat_id}:user:{participant_ids[0]}"),
        call(f"chats:{participant_ids[0]}"),
        call(f"common_chats:{participant_ids[0]}"),
        call(f"chat:{chat_id}:user:{participant_ids[1]}"),
        call(f"chats:{participant_ids[1]}"),
        call(f"common_chats:{participant_ids[1]}"),
    ]


@pytest.mark.asyncio
async def test_update_chat_rejects_private_chat() -> None:
    service, redis, _ = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    private_chat = make_private_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=private_chat)
    service.helper.get_owner_or_403 = AsyncMock()

    with pytest.raises(BadRequestException, match="This chat is not group"):
        await service.update_chat(chat_id, ChatUpdate(title="Not allowed"), current_user_id)

    service.helper.get_owner_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_chat_replaces_avatar_and_deletes_old_avatar_file() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    chat = make_group_chat(chat_id)
    chat.chat_avatar_url = "chat_avatars/old.png"
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chats.get.return_value = chat
    uow.chats.update.return_value = chat
    uow.chat_participants.get_user_ids_by_chat_id.return_value = []
    service.file_service.save_chat_avatar_file = AsyncMock(
        return_value="chat_avatars/new.png"
    )
    service.file_service.delete_file = AsyncMock()
    avatar_file = object()

    result = await service.update_chat(
        chat_id,
        ChatUpdate(),
        current_user_id,
        file=avatar_file,
    )

    assert result.chat_avatar_url == "chat_avatars/new.png"
    service.file_service.save_chat_avatar_file.assert_awaited_once_with(
        chat_id,
        avatar_file,
    )
    uow.chats.update.assert_awaited_once_with(chat, {})
    service.file_service.delete_file.assert_awaited_once_with(
        file_key="chat_avatars/old.png"
    )
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_chat_raises_not_found_if_chat_disappears_before_update() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chats.get.return_value = None

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.update_chat(chat_id, ChatUpdate(title="Updated"), current_user_id)

    uow.chats.update.assert_not_awaited()
    uow.chat_participants.get_user_ids_by_chat_id.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_chat_cleans_new_avatar_and_wraps_database_error() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    chat = make_group_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_owner_or_403 = AsyncMock()
    uow.chats.get.return_value = chat
    uow.chats.update.side_effect = SQLAlchemyError("update failed")
    service.file_service.save_chat_avatar_file = AsyncMock(
        return_value="chat_avatars/temporary.png"
    )
    service.file_service.delete_file = AsyncMock()

    with pytest.raises(DatabaseException, match="Chat not updated"):
        await service.update_chat(
            chat_id,
            ChatUpdate(title="Updated"),
            current_user_id,
            file=object(),
        )

    service.file_service.delete_file.assert_awaited_once_with(
        file_key="chat_avatars/temporary.png"
    )
    uow.chat_participants.get_user_ids_by_chat_id.assert_not_awaited()
    redis.delete.assert_not_awaited()
