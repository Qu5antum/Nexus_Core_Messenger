from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.chat_participant_service import ChatParticipantService


def make_chat_participant_service() -> tuple[
    ChatParticipantService,
    AsyncMock,
    MagicMock,
    MagicMock,
]:
    redis = AsyncMock()
    manager = MagicMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    uow.users = MagicMock()
    uow.users.get_user_by_phone_number = AsyncMock()
    uow.chat_participants = MagicMock()
    uow.chat_participants.check_is_participant_in_chat = AsyncMock()
    uow.chat_participants.create = AsyncMock()
    uow.chat_participants.delete = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = ChatParticipantService(
        uow_factory=uow_factory,
        redis_service=redis,
        manager=manager,
    )
    return service, redis, uow, manager


def make_group_chat(chat_id=None) -> SimpleNamespace:
    return SimpleNamespace(
        id=chat_id or uuid4(),
        is_group=True,
    )


def make_user(user_id=None) -> SimpleNamespace:
    return SimpleNamespace(id=user_id or uuid4())


@pytest.mark.asyncio
async def test_remove_participant_from_chat_deletes_member_invalidates_caches_and_publishes_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    removed_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(id=participant_id, user_id=removed_user_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_or_403 = AsyncMock()
    service.helper.get_participant_or_404 = AsyncMock(return_value=participant)
    service.helper.get_participant_or_403 = AsyncMock()
    service.chat_pub.publish_participant_remove_from_the_chat = AsyncMock()

    result = await service.remove_participant_from_chat(
        chat_id,
        participant_id,
        current_user_id,
    )

    assert result == {"detail": "User removed from the chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    service.helper.get_participant_or_404.assert_awaited_once_with(participant_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        removed_user_id,
        chat_id,
    )
    uow.chat_participants.delete.assert_awaited_once_with(participant)
    assert redis.delete.await_args_list == [
        call(f"participants:{chat_id}"),
        call(f"chats:{removed_user_id}"),
        call(f"common_chats:{removed_user_id}"),
    ]
    service.chat_pub.publish_participant_remove_from_the_chat.assert_awaited_once_with(
        chat_id,
        removed_user_id,
    )


@pytest.mark.asyncio
async def test_remove_participant_from_chat_rejects_private_chat() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )
    service.helper.get_owner_or_403 = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't add participant",
    ):
        await service.remove_participant_from_chat(chat_id, uuid4(), uuid4())

    service.helper.get_owner_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_requires_owner_permission() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )
    service.helper.get_participant_or_404 = AsyncMock()

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.remove_participant_from_chat(chat_id, uuid4(), current_user_id)

    service.helper.get_participant_or_404.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_raises_when_participant_does_not_exist() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    service.helper.get_participant_or_404 = AsyncMock(
        side_effect=NotFoundException("Participant not found")
    )
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(NotFoundException, match="Participant not found"):
        await service.remove_participant_from_chat(
            chat_id,
            participant_id,
            current_user_id,
        )

    service.helper.get_participant_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_rejects_target_not_in_this_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(id=participant_id, user_id=uuid4())
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    service.helper.get_participant_or_404 = AsyncMock(return_value=participant)
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.remove_participant_from_chat(
            chat_id,
            participant_id,
            current_user_id,
        )

    uow.chat_participants.delete.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_wraps_database_error_without_cache_or_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    removed_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(id=participant_id, user_id=removed_user_id)
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    service.helper.get_participant_or_404 = AsyncMock(return_value=participant)
    service.helper.get_participant_or_403 = AsyncMock()
    uow.chat_participants.delete.side_effect = SQLAlchemyError("delete failed")
    service.chat_pub.publish_participant_remove_from_the_chat = AsyncMock()

    with pytest.raises(
        DatabaseException,
        match="Database error, participant not removed",
    ):
        await service.remove_participant_from_chat(
            chat_id,
            participant_id,
            current_user_id,
        )

    redis.delete.assert_not_awaited()
    service.chat_pub.publish_participant_remove_from_the_chat.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_succeeds_if_event_publishing_fails() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    removed_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(id=participant_id, user_id=removed_user_id)
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    service.helper.get_participant_or_404 = AsyncMock(return_value=participant)
    service.helper.get_participant_or_403 = AsyncMock()
    service.chat_pub.publish_participant_remove_from_the_chat = AsyncMock(
        side_effect=RuntimeError("Redis unavailable")
    )

    result = await service.remove_participant_from_chat(
        chat_id,
        participant_id,
        current_user_id,
    )

    assert result == {"detail": "User removed from the chat"}
    uow.chat_participants.delete.assert_awaited_once_with(participant)
    service.chat_pub.publish_participant_remove_from_the_chat.assert_awaited_once_with(
        chat_id,
        removed_user_id,
    )
    assert redis.delete.await_count == 3


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_adds_user_invalidates_caches_and_publishes_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    phone_number = "+15550000002"
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = user
    uow.chat_participants.check_is_participant_in_chat.return_value = False
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock()

    result = await service.add_participant_to_group_chat(
        chat_id,
        phone_number,
        current_user_id,
    )

    assert result == {"detail": "New participant added to the chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.users.get_user_by_phone_number.assert_awaited_once_with(
        phone_number=phone_number
    )
    uow.chat_participants.check_is_participant_in_chat.assert_awaited_once_with(
        user.id,
        chat_id,
    )
    uow.chat_participants.create.assert_awaited_once_with(
        chat_id=chat_id,
        user_id=user.id,
    )
    assert redis.delete.await_args_list == [
        call(f"participants:{chat_id}"),
        call(f"chats:{user.id}"),
        call(f"common_chats:{user.id}"),
    ]
    service.chat_pub.publish_participant_add_to_the_chat.assert_awaited_once_with(
        chat_id,
        user.id,
    )


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_rejects_private_chat() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    private_chat = SimpleNamespace(id=chat_id, is_group=False)
    service.helper.get_chat_or_404 = AsyncMock(return_value=private_chat)
    service.helper.get_owner_or_403 = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't add participant",
    ):
        await service.add_participant_to_group_chat(
            chat_id,
            "+15550000002",
            current_user_id,
        )

    service.helper.get_owner_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_requires_owner_permission() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.add_participant_to_group_chat(
            chat_id,
            "+15550000002",
            current_user_id,
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_raises_when_phone_number_is_unknown() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    phone_number = "+15550000009"
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = None

    with pytest.raises(NotFoundException, match="User not found"):
        await service.add_participant_to_group_chat(
            chat_id,
            phone_number,
            current_user_id,
        )

    uow.users.get_user_by_phone_number.assert_awaited_once_with(
        phone_number=phone_number
    )
    uow.chat_participants.check_is_participant_in_chat.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_rejects_adding_current_user() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = make_user(current_user_id)

    with pytest.raises(
        AccessDeniedException,
        match="User can't add yourself to chat",
    ):
        await service.add_participant_to_group_chat(
            chat_id,
            "+15550000001",
            current_user_id,
        )

    uow.chat_participants.check_is_participant_in_chat.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_rejects_existing_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = user
    uow.chat_participants.check_is_participant_in_chat.return_value = True

    with pytest.raises(BadRequestException, match="User already in the chat"):
        await service.add_participant_to_group_chat(
            chat_id,
            "+15550000002",
            current_user_id,
        )

    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_wraps_database_error() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = user
    uow.chat_participants.check_is_participant_in_chat.return_value = False
    uow.chat_participants.create.side_effect = SQLAlchemyError("insert failed")
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock()

    with pytest.raises(DatabaseException, match="Participant not added in chat"):
        await service.add_participant_to_group_chat(
            chat_id,
            "+15550000002",
            current_user_id,
        )

    redis.delete.assert_not_awaited()
    service.chat_pub.publish_participant_add_to_the_chat.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_succeeds_if_event_publishing_fails() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_or_403 = AsyncMock()
    uow.users.get_user_by_phone_number.return_value = user
    uow.chat_participants.check_is_participant_in_chat.return_value = False
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock(
        side_effect=RuntimeError("Redis unavailable")
    )

    result = await service.add_participant_to_group_chat(
        chat_id,
        "+15550000002",
        current_user_id,
    )

    assert result == {"detail": "New participant added to the chat"}
    uow.chat_participants.create.assert_awaited_once_with(
        chat_id=chat_id,
        user_id=user.id,
    )
    service.chat_pub.publish_participant_add_to_the_chat.assert_awaited_once_with(
        chat_id,
        user.id,
    )
    assert redis.delete.await_count == 3
