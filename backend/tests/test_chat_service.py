import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.chat_schema import (
    ChatCreate,
    ChatResponse,
    ChatUpdate,
    CommonChatResponse,
)
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.file_exception import FileNotFoundException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.chat_service import ChatService


def make_chat_service() -> tuple[ChatService, AsyncMock, MagicMock]:
    redis = AsyncMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    uow.users = MagicMock()
    uow.users.get_user_id_by_phone_number = AsyncMock()
    uow.user_contacts = MagicMock()
    uow.user_contacts.get_user_id_by_contact_id = AsyncMock()
    uow.chat_participants = MagicMock()
    uow.chat_participants.get_private_chat_of_two_user = AsyncMock()
    uow.chat_participants.get_user_ids_by_chat_id = AsyncMock()
    uow.chat_participants.get_user_participant_in_chats = AsyncMock()
    uow.chat_participants.is_participant = AsyncMock()
    uow.chat_participants.create = AsyncMock()
    uow.session = MagicMock()
    uow.session.flush = AsyncMock()
    uow.chats = MagicMock()
    uow.chats.get = AsyncMock()
    uow.chats.create = AsyncMock()
    uow.chats.get_chat_if_private_title_as_username = AsyncMock()
    uow.chats.change_private_chat_avatar = AsyncMock()
    uow.chats.get_chats_by_ids = AsyncMock()
    uow.chats.search_chats = AsyncMock()
    uow.chats.get_users_common_chat_by_user_ids = AsyncMock()
    uow.chats.update = AsyncMock()
    uow.chats.delete = AsyncMock()
    uow.messages = MagicMock()
    uow.messages.get_unread_messages_count_in_chat_of_user = AsyncMock()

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
async def test_get_chat_avatar_image_returns_existing_group_avatar(tmp_path) -> None:
    service, _, _ = make_chat_service()
    chat_id = uuid4()
    user_id = uuid4()
    avatar_path = tmp_path / "group.png"
    avatar_path.write_bytes(b"image bytes")
    chat = make_group_chat(chat_id)
    chat.chat_avatar_url = str(avatar_path)
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_participant_or_403 = AsyncMock()

    result = await service.get_chat_avatar_image(chat_id, user_id)

    assert result.path == avatar_path
    assert result.media_type == "image/*"
    assert result.headers["cache-control"] == "no-store"
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(user_id, chat_id)
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_chat_avatar_image_resolves_private_chat_avatar_for_user(tmp_path) -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    user_id = uuid4()
    avatar_path = tmp_path / "private-chat.png"
    avatar_path.write_bytes(b"image bytes")
    chat = make_private_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_participant_or_403 = AsyncMock()
    uow.chats.change_private_chat_avatar.return_value = SimpleNamespace(
        chat_avatar_url=str(avatar_path)
    )

    result = await service.get_chat_avatar_image(chat_id, user_id)

    assert result.path == avatar_path
    uow.chats.change_private_chat_avatar.assert_awaited_once_with(
        chat_id=chat_id,
        current_user_id=user_id,
    )
    service.helper.get_participant_or_403.assert_awaited_once_with(user_id, chat_id)


@pytest.mark.asyncio
async def test_get_chat_avatar_image_raises_when_avatar_is_not_set() -> None:
    service, _, _ = make_chat_service()
    chat_id = uuid4()
    user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(FileNotFoundException, match="Avatar file not found"):
        await service.get_chat_avatar_image(chat_id, user_id)

    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_chat_avatar_image_raises_when_avatar_file_is_missing(tmp_path) -> None:
    service, _, _ = make_chat_service()
    chat_id = uuid4()
    user_id = uuid4()
    chat = make_group_chat(chat_id)
    chat.chat_avatar_url = str(tmp_path / "missing.png")
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(FileNotFoundException, match="Avatar file not found"):
        await service.get_chat_avatar_image(chat_id, user_id)


@pytest.mark.asyncio
async def test_get_chat_avatar_image_checks_membership_before_resolving_avatar() -> None:
    service, _, _ = make_chat_service()
    chat_id = uuid4()
    user_id = uuid4()
    chat = make_private_chat(chat_id)
    chat.chat_avatar_url = "private-avatar.png"
    service.helper.get_chat_or_404 = AsyncMock(return_value=chat)
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_chat_avatar_image(chat_id, user_id)

    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_chat_by_id_returns_cached_chat_after_access_checks() -> None:
    service, redis, _ = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    cache_key = f"chat:{chat_id}:user:{current_user_id}"
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()
    redis.get.return_value = json.dumps(
        {
            "id": str(chat_id),
            "is_group": True,
            "title": "Study group",
            "description": "Group for studying",
        }
    )

    result = await service.get_chat_by_id(chat_id, current_user_id)

    assert result.id == chat_id
    assert result.is_group is True
    assert result.title == "Study group"
    assert result.description == "Group for studying"
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    redis.get.assert_awaited_once_with(cache_key)
    redis.set.assert_not_awaited()
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_chat_by_id_loads_and_caches_chat_on_cache_miss() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    cache_key = f"chat:{chat_id}:user:{current_user_id}"
    chat = make_group_chat(chat_id)
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()
    redis.get.return_value = None
    uow.chats.get_chat_if_private_title_as_username.return_value = chat

    result = await service.get_chat_by_id(chat_id, current_user_id)

    assert result.id == chat_id
    assert result.is_group is True
    assert result.title == chat.title
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chats.get_chat_if_private_title_as_username.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    redis.set.assert_awaited_once_with(
        cache_key,
        result.model_dump_json(),
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_chat_by_id_raises_not_found_when_repository_returns_no_chat() -> None:
    service, redis, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()
    redis.get.return_value = None
    uow.chats.get_chat_if_private_title_as_username.return_value = None

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.get_chat_by_id(chat_id, current_user_id)

    uow.chats.get_chat_if_private_title_as_username.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_chat_by_id_propagates_participant_access_denial_before_cache_lookup() -> None:
    service, redis, _ = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_chat_by_id(chat_id, current_user_id)

    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_user_chats_returns_cached_chats_without_opening_uow() -> None:
    service, redis, _ = make_chat_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    cache_key = f"chats:{current_user_id}"
    redis.get.return_value = json.dumps(
        [
            {
                "id": str(chat_id),
                "is_group": True,
                "title": "Study group",
                "description": "Group for studying",
            }
        ]
    )

    result = await service.get_user_chats(current_user_id)

    assert len(result) == 1
    assert result[0].id == chat_id
    assert result[0].title == "Study group"
    redis.get.assert_awaited_once_with(cache_key)
    redis.set.assert_not_awaited()
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_user_chats_loads_repository_results_and_caches_serialized_chats() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    cache_key = f"chats:{current_user_id}"
    chat = make_group_chat(chat_id)
    redis.get.return_value = None
    uow.chat_participants.get_user_participant_in_chats.return_value = [
        SimpleNamespace(chat_id=chat_id)
    ]
    uow.chats.get_chats_by_ids.return_value = [chat]

    result = await service.get_user_chats(current_user_id)

    assert len(result) == 1
    assert result[0].id == chat_id
    assert result[0].title == chat.title
    uow.chat_participants.get_user_participant_in_chats.assert_awaited_once_with(
        current_user_id
    )
    uow.chats.get_chats_by_ids.assert_awaited_once_with(
        [chat_id],
        current_user_id,
    )
    expected_serialized = json.dumps(
        [ChatResponse.model_validate(chat).model_dump(mode="json")]
    )
    redis.set.assert_awaited_once_with(
        cache_key,
        expected_serialized,
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_user_chats_returns_and_caches_empty_list_when_user_has_no_chats() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    cache_key = f"chats:{current_user_id}"
    redis.get.return_value = None
    uow.chat_participants.get_user_participant_in_chats.return_value = []
    uow.chats.get_chats_by_ids.return_value = []

    result = await service.get_user_chats(current_user_id)

    assert result == []
    uow.chat_participants.get_user_participant_in_chats.assert_awaited_once_with(
        current_user_id
    )
    uow.chats.get_chats_by_ids.assert_awaited_once_with([], current_user_id)
    redis.set.assert_awaited_once_with(
        cache_key,
        "[]",
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_users_common_groups_returns_cached_groups() -> None:
    service, redis, _ = make_chat_service()
    user_id = uuid4()
    current_user_id = uuid4()
    cache_key = f"common_chats:{current_user_id}"
    chat_id = uuid4()
    redis.get.return_value = json.dumps(
        [
            {
                "id": str(chat_id),
                "title": "Shared group",
                "chat_participants": [
                    {"user": {"username": "alice"}},
                    {"user": {"username": "bob"}},
                ],
            }
        ]
    )

    result = await service.get_users_common_groups(user_id, current_user_id)

    assert len(result) == 1
    assert result[0].id == chat_id
    assert result[0].title == "Shared group"
    assert [item.user.username for item in result[0].chat_participants] == [
        "alice",
        "bob",
    ]
    redis.get.assert_awaited_once_with(cache_key)
    redis.set.assert_not_awaited()
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_get_users_common_groups_loads_repository_results_and_caches_them() -> None:
    service, redis, uow = make_chat_service()
    user_id = uuid4()
    current_user_id = uuid4()
    cache_key = f"common_chats:{current_user_id}"
    chat_id = uuid4()
    chat = SimpleNamespace(
        id=chat_id,
        title="Shared group",
        chat_participants=[
            SimpleNamespace(user=SimpleNamespace(username="alice")),
            SimpleNamespace(user=SimpleNamespace(username="bob")),
        ],
    )
    redis.get.return_value = None
    uow.chats.get_users_common_chat_by_user_ids.return_value = [chat]

    result = await service.get_users_common_groups(user_id, current_user_id)

    assert len(result) == 1
    assert result[0].id == chat_id
    assert result[0].title == "Shared group"
    assert [item.user.username for item in result[0].chat_participants] == [
        "alice",
        "bob",
    ]
    uow.chats.get_users_common_chat_by_user_ids.assert_awaited_once_with(
        user_id=user_id,
        current_user_id=current_user_id,
    )
    expected_serialized = json.dumps(
        [CommonChatResponse.model_validate(chat).model_dump(mode="json")]
    )
    redis.set.assert_awaited_once_with(
        cache_key,
        expected_serialized,
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_users_common_groups_returns_and_caches_empty_list() -> None:
    service, redis, uow = make_chat_service()
    user_id = uuid4()
    current_user_id = uuid4()
    cache_key = f"common_chats:{current_user_id}"
    redis.get.return_value = None
    uow.chats.get_users_common_chat_by_user_ids.return_value = []

    result = await service.get_users_common_groups(user_id, current_user_id)

    assert result == []
    redis.set.assert_awaited_once_with(
        cache_key,
        "[]",
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_users_common_groups_rejects_request_for_current_user() -> None:
    service, redis, _ = make_chat_service()
    current_user_id = uuid4()

    with pytest.raises(BadRequestException, match="User can't get own common groups"):
        await service.get_users_common_groups(current_user_id, current_user_id)

    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()
    service.uow_factory.assert_not_called()


@pytest.mark.asyncio
async def test_mark_chat_as_read_updates_timestamp_flushes_and_publishes_event() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(last_read_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.is_participant.return_value = participant
    service.chat_publisher.publish_chat_read = AsyncMock()

    result = await service.mark_chat_as_read(chat_id, current_user_id)

    assert result is None
    assert participant.last_read_at is not None
    assert participant.last_read_at.tzinfo is not None
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    uow.chat_participants.is_participant.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.session.flush.assert_awaited_once_with()
    service.chat_publisher.publish_chat_read.assert_awaited_once_with(
        chat_id=chat_id,
        user_id=current_user_id,
        last_read_at=participant.last_read_at,
    )


@pytest.mark.asyncio
async def test_mark_chat_as_read_rejects_non_participant_without_publishing() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.is_participant.return_value = None
    service.chat_publisher.publish_chat_read = AsyncMock()

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.mark_chat_as_read(chat_id, current_user_id)

    uow.session.flush.assert_not_awaited()
    service.chat_publisher.publish_chat_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_mark_chat_as_read_propagates_missing_chat_without_opening_uow() -> None:
    service, _, _ = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        side_effect=NotFoundException("Chat not found")
    )
    service.chat_publisher.publish_chat_read = AsyncMock()

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.mark_chat_as_read(chat_id, current_user_id)

    service.uow_factory.assert_not_called()
    service.chat_publisher.publish_chat_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_mark_chat_as_read_wraps_database_error_and_does_not_publish() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(last_read_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.is_participant.return_value = participant
    uow.session.flush.side_effect = SQLAlchemyError("flush failed")
    service.chat_publisher.publish_chat_read = AsyncMock()

    with pytest.raises(
        DatabaseException,
        match="Database error, chat not marked as read",
    ):
        await service.mark_chat_as_read(chat_id, current_user_id)

    service.chat_publisher.publish_chat_read.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_unread_messages_count_without_last_read_at() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(last_read_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(return_value=participant)
    uow.messages.get_unread_messages_count_in_chat_of_user.return_value = 4

    result = await service.get_unread_messages_count(chat_id, current_user_id)

    assert result == 4
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.messages.get_unread_messages_count_in_chat_of_user.assert_awaited_once_with(
        chat_id=chat_id,
        sender_id=current_user_id,
    )


@pytest.mark.asyncio
async def test_get_unread_messages_count_passes_last_read_at_to_repository() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    last_read_at = datetime(2025, 2, 3, 12, 30, tzinfo=timezone.utc)
    participant = SimpleNamespace(last_read_at=last_read_at)
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(return_value=participant)
    uow.messages.get_unread_messages_count_in_chat_of_user.return_value = 2

    result = await service.get_unread_messages_count(chat_id, current_user_id)

    assert result == 2
    uow.messages.get_unread_messages_count_in_chat_of_user.assert_awaited_once_with(
        chat_id=chat_id,
        sender_id=current_user_id,
        last_read_at=last_read_at,
    )


@pytest.mark.asyncio
async def test_get_unread_messages_count_propagates_access_denial() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_unread_messages_count(chat_id, current_user_id)

    uow.messages.get_unread_messages_count_in_chat_of_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_unread_messages_count_propagates_missing_chat() -> None:
    service, _, uow = make_chat_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        side_effect=NotFoundException("Chat not found")
    )
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.get_unread_messages_count(chat_id, current_user_id)

    service.helper.get_participant_or_403.assert_not_awaited()
    uow.messages.get_unread_messages_count_in_chat_of_user.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_creates_chat_and_adds_both_participants() -> None:
    service, redis, uow = make_chat_service()
    contact_id = uuid4()
    target_user_id = uuid4()
    current_user_id = uuid4()
    chat = make_private_chat()
    uow.user_contacts.get_user_id_by_contact_id.return_value = target_user_id
    uow.chat_participants.get_private_chat_of_two_user.return_value = None
    uow.chats.create.return_value = chat

    result = await service.create_private_chat(contact_id, current_user_id)

    assert result.id == chat.id
    assert result.is_group is False
    uow.user_contacts.get_user_id_by_contact_id.assert_awaited_once_with(
        contact_id,
        current_user_id,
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
async def test_create_private_chat_raises_not_found_for_unknown_contact() -> None:
    service, redis, uow = make_chat_service()
    contact_id = uuid4()
    current_user_id = uuid4()
    uow.user_contacts.get_user_id_by_contact_id.return_value = None

    with pytest.raises(NotFoundException, match="Contact not found"):
        await service.create_private_chat(contact_id, current_user_id)

    uow.user_contacts.get_user_id_by_contact_id.assert_awaited_once_with(
        contact_id,
        current_user_id,
    )
    uow.chat_participants.get_private_chat_of_two_user.assert_not_awaited()
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_rejects_current_user_as_recipient() -> None:
    service, redis, uow = make_chat_service()
    contact_id = uuid4()
    current_user_id = uuid4()
    uow.user_contacts.get_user_id_by_contact_id.return_value = current_user_id

    with pytest.raises(
        BadRequestException,
        match="User can't create private chat for yourself",
    ):
        await service.create_private_chat(contact_id, current_user_id)

    uow.user_contacts.get_user_id_by_contact_id.assert_awaited_once_with(
        contact_id,
        current_user_id,
    )
    uow.chat_participants.get_private_chat_of_two_user.assert_not_awaited()
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_returns_existing_private_chat_without_creating_another() -> None:
    service, redis, uow = make_chat_service()
    contact_id = uuid4()
    target_user_id = uuid4()
    current_user_id = uuid4()
    chat_id = uuid4()
    existing_chat = make_private_chat(chat_id)
    uow.user_contacts.get_user_id_by_contact_id.return_value = target_user_id
    uow.chat_participants.get_private_chat_of_two_user.return_value = SimpleNamespace(
        id=chat_id,
        is_group=False,
    )
    uow.chats.get.return_value = existing_chat

    result = await service.create_private_chat(contact_id, current_user_id)

    assert result.id == chat_id
    assert result.is_group is False
    uow.chats.get.assert_awaited_once_with(id=chat_id)
    uow.chats.create.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_private_chat_wraps_database_error() -> None:
    service, redis, uow = make_chat_service()
    contact_id = uuid4()
    current_user_id = uuid4()
    uow.user_contacts.get_user_id_by_contact_id.side_effect = SQLAlchemyError(
        "database unavailable"
    )

    with pytest.raises(DatabaseException, match="Database Error"):
        await service.create_private_chat(contact_id, current_user_id)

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


@pytest.mark.asyncio
async def test_search_chat_by_title_returns_private_chat_matched_by_peer_username() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    private_chat = ChatResponse(
        id=uuid4(),
        is_group=False,
        title="Alice Johnson",
    )
    uow.chats.search_chats.return_value = [private_chat]

    result = await service.search_chat_by_title("Alice", current_user_id)

    assert result == [private_chat]
    assert result[0].title == "Alice Johnson"
    uow.chats.search_chats.assert_awaited_once_with("Alice", current_user_id)
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_chat_by_title_returns_empty_list_when_no_chat_matches() -> None:
    service, redis, uow = make_chat_service()
    current_user_id = uuid4()
    uow.chats.search_chats.return_value = []

    result = await service.search_chat_by_title("Missing user", current_user_id)

    assert result == []
    uow.chats.search_chats.assert_awaited_once_with(
        "Missing user",
        current_user_id,
    )
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()
