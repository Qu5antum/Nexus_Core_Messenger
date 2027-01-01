import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.api.schemas.chat_schema import ChatParticipantResponse
from src.database.models import ChatRole
from src.enums.participant_role import ParticipantEnum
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
    uow.users.get = AsyncMock()
    uow.users.get_user_by_phone_number = AsyncMock()
    uow.user_contacts = MagicMock()
    uow.user_contacts.get_user_id_by_contact_id = AsyncMock()
    uow.chat_participants = MagicMock()
    uow.chat_participants.get_participant_by_user_id_chat_id = AsyncMock()
    uow.chat_participants.get_participant_by_id_chat_id = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none = AsyncMock()
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id = AsyncMock()
    uow.chat_participants.get_all_members_in_chat = AsyncMock()
    uow.chat_participants.has_other_owner = AsyncMock()
    uow.chat_participants.get_participants = AsyncMock()
    uow.chat_participants.search_participants_in_chat = AsyncMock()
    uow.chat_participants.create = AsyncMock()
    uow.chat_participants.delete = AsyncMock()
    uow.session = MagicMock()
    uow.session.flush = AsyncMock()
    uow.flush = AsyncMock()
    uow.commit = AsyncMock()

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


def make_participant_record(chat_id=None, user_id=None) -> SimpleNamespace:
    chat_id = chat_id or uuid4()
    user_id = user_id or uuid4()
    created_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    user = SimpleNamespace(
        id=user_id,
        username="alice",
        phone_number="+15550000001",
        is_active=True,
        description=None,
        avatar_url=None,
        last_seen_at=None,
        is_online=False,
        created_at=created_at,
        updated_at=None,
    )
    return SimpleNamespace(
        id=uuid4(),
        chat_id=chat_id,
        user_id=user_id,
        joined_at=created_at,
        last_read_at=None,
        alias=None,
        role=ChatRole.MEMBER,
        muted_until=None,
        left_at=None,
        is_hidden=False,
        user=user,
    )


@pytest.mark.asyncio
async def test_transfer_ownership_changes_roles_commits_and_invalidates_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    target = make_participant_record(chat_id=chat_id)
    current_owner = make_participant_record(
        chat_id=chat_id,
        user_id=current_user_id,
    )
    current_owner.role = ChatRole.OWNER
    user = SimpleNamespace(id=current_user_id, password="hashed-password")
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = current_owner
    uow.users.get.return_value = user
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = target

    with patch(
        "src.services.chat_participant_service.verify_password",
        return_value=True,
    ) as verify:
        result = await service.transfer_ownership_to_participant(
            chat_id,
            current_user_id,
            target.id,
            "password",
        )

    assert result == {"detail": "Successfully seted role owner for participant in chat"}
    assert current_owner.role == ChatRole.ADMIN
    assert target.role == ChatRole.OWNER
    verify.assert_called_once_with("password", user.password)
    uow.commit.assert_awaited_once_with()
    redis.delete.assert_awaited_once_with(f"participants:{chat_id}")


@pytest.mark.asyncio
async def test_transfer_ownership_rejects_private_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )

    with pytest.raises(BadRequestException, match="Chat is not group"):
        await service.transfer_ownership_to_participant(
            chat_id,
            uuid4(),
            uuid4(),
            "password",
        )

    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_ownership_rejects_user_who_is_not_owner() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = None

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.transfer_ownership_to_participant(
            chat_id,
            uuid4(),
            uuid4(),
            "password",
        )

    uow.users.get.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_ownership_rejects_invalid_password() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    current_owner = make_participant_record(
        chat_id=chat_id,
        user_id=current_user_id,
    )
    current_owner.role = ChatRole.OWNER
    user = SimpleNamespace(id=current_user_id, password="hashed-password")
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = current_owner
    uow.users.get.return_value = user

    with patch(
        "src.services.chat_participant_service.verify_password",
        return_value=False,
    ):
        with pytest.raises(AccessDeniedException, match="Invalid password"):
            await service.transfer_ownership_to_participant(
                chat_id,
                current_user_id,
                uuid4(),
                "wrong-password",
            )

    uow.chat_participants.get_participant_by_id_with_left_at_none.assert_not_awaited()
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_ownership_rejects_missing_target_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    current_owner = make_participant_record(
        chat_id=chat_id,
        user_id=current_user_id,
    )
    current_owner.role = ChatRole.OWNER
    user = SimpleNamespace(id=current_user_id, password="hashed-password")
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = current_owner
    uow.users.get.return_value = user
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = None

    with patch(
        "src.services.chat_participant_service.verify_password",
        return_value=True,
    ):
        with pytest.raises(NotFoundException, match="User not participant"):
            await service.transfer_ownership_to_participant(
                chat_id,
                current_user_id,
                uuid4(),
                "password",
            )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_ownership_rejects_transferring_to_self() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    current_owner = make_participant_record(
        chat_id=chat_id,
        user_id=current_user_id,
    )
    current_owner.role = ChatRole.OWNER
    user = SimpleNamespace(id=current_user_id, password="hashed-password")
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = current_owner
    uow.users.get.return_value = user
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = current_owner

    with patch(
        "src.services.chat_participant_service.verify_password",
        return_value=True,
    ):
        with pytest.raises(BadRequestException, match="can't set role himself"):
            await service.transfer_ownership_to_participant(
                chat_id,
                current_user_id,
                current_owner.id,
                "password",
            )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_transfer_ownership_wraps_database_error() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    target = make_participant_record(chat_id=chat_id)
    current_owner = make_participant_record(
        chat_id=chat_id,
        user_id=current_user_id,
    )
    current_owner.role = ChatRole.OWNER
    user = SimpleNamespace(id=current_user_id, password="hashed-password")
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_chat_participant_owner_by_chat_user_id.return_value = current_owner
    uow.users.get.return_value = user
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = target
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with patch(
        "src.services.chat_participant_service.verify_password",
        return_value=True,
    ):
        with pytest.raises(DatabaseException, match="Database error, while seting role"):
            await service.transfer_ownership_to_participant(
                chat_id,
                current_user_id,
                target.id,
                "password",
            )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_updates_role_commits_and_invalidates_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    result = await service.set_role_to_participant_in_chat(
        chat_id,
        current_user_id,
        participant.id,
        ParticipantEnum.ADMIN,
    )

    assert result == {"detail": "Successfully seted role for participant in chat"}
    assert participant.role == ChatRole.ADMIN
    uow.chat_participants.get_participant_by_id_with_left_at_none.assert_awaited_once_with(
        participant.id,
        chat_id,
    )
    uow.commit.assert_awaited_once_with()
    redis.delete.assert_awaited_once_with(f"participants:{chat_id}")


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_private_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )

    with pytest.raises(BadRequestException, match="Chat is not group"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            ParticipantEnum.ADMIN,
        )

    uow.chat_participants.get_participant_by_id_with_left_at_none.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_owner_role() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    role = MagicMock()
    role.to_chat_role.return_value = ChatRole.OWNER
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()

    with pytest.raises(BadRequestException, match="Cannot assign Owner role"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            role,
        )

    uow.chat_participants.get_participant_by_id_with_left_at_none.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_missing_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = None

    with pytest.raises(NotFoundException, match="User not participant"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            ParticipantEnum.ADMIN,
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_changing_self() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = make_participant_record(chat_id=chat_id, user_id=current_user_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    with pytest.raises(BadRequestException, match="can't set role himself"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            current_user_id,
            participant.id,
            ParticipantEnum.ADMIN,
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_changing_owner() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    participant.role = ChatRole.OWNER
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    with pytest.raises(AccessDeniedException, match="Owner role can't be changed"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            participant.id,
            ParticipantEnum.ADMIN,
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_rejects_existing_role() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    participant.role = ChatRole.ADMIN
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    with pytest.raises(BadRequestException, match="already has this role"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            participant.id,
            ParticipantEnum.ADMIN,
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_set_role_to_participant_wraps_database_error() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(DatabaseException, match="Database error, while seting role"):
        await service.set_role_to_participant_in_chat(
            chat_id,
            uuid4(),
            participant.id,
            ParticipantEnum.ADMIN,
        )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_leave_chat_deletes_participant_invalidates_caches_and_publishes_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        id=uuid4(),
        user_id=current_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
        is_hidden=False,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    service.chat_pub.publish_participant_leave_from_chat = AsyncMock()

    result = await service.leave_chat(chat_id, current_user_id)

    assert result == {"detail": "User successfully left the chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    uow.chat_participants.get_participant_by_user_id_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    assert participant.left_at is not None
    assert participant.is_hidden is True
    assert participant.role == ChatRole.MEMBER
    assert redis.delete.await_args_list == [
        call(f"participants:{chat_id}"),
        call(f"chats:{current_user_id}"),
        call(f"common_chats:{current_user_id}"),
    ]
    service.chat_pub.publish_participant_leave_from_chat.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )


@pytest.mark.asyncio
async def test_leave_chat_rejects_chat_owner() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        id=uuid4(),
        user_id=current_user_id,
        role=ChatRole.OWNER,
        left_at=None,
        is_hidden=False,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    uow.chat_participants.has_other_owner.return_value = False
    service.chat_pub.publish_participant_leave_from_chat = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Owner can't leave chat",
    ):
        await service.leave_chat(chat_id, current_user_id)

    uow.chat_participants.has_other_owner.assert_awaited_once_with(
        chat_id=chat_id,
        exclude_user_id=current_user_id,
    )
    redis.delete.assert_not_awaited()
    service.chat_pub.publish_participant_leave_from_chat.assert_not_awaited()


@pytest.mark.asyncio
async def test_leave_chat_rejects_user_who_is_not_a_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None

    with pytest.raises(NotFoundException, match="Participant not found"):
        await service.leave_chat(chat_id, current_user_id)

    uow.chat_participants.get_participant_by_user_id_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_leave_chat_wraps_database_error_without_invalidating_caches_or_publishing() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        id=uuid4(),
        user_id=current_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
        is_hidden=False,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    uow.flush.side_effect = SQLAlchemyError("flush failed")
    service.chat_pub.publish_participant_leave_from_chat = AsyncMock()

    with pytest.raises(DatabaseException, match="Database error, participant not removed"):
        await service.leave_chat(chat_id, current_user_id)

    redis.delete.assert_not_awaited()
    service.chat_pub.publish_participant_leave_from_chat.assert_not_awaited()


@pytest.mark.asyncio
async def test_leave_chat_succeeds_when_event_publishing_fails() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        id=uuid4(),
        user_id=current_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
        is_hidden=False,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    service.chat_pub.publish_participant_leave_from_chat = AsyncMock(
        side_effect=RuntimeError("Redis unavailable")
    )

    result = await service.leave_chat(chat_id, current_user_id)

    assert result == {"detail": "User successfully left the chat"}
    assert participant.left_at is not None
    assert redis.delete.await_count == 3
    service.chat_pub.publish_participant_leave_from_chat.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )


@pytest.mark.asyncio
async def test_get_participants_chat_uses_cache_and_attaches_live_online_status() -> None:
    service, redis, _, manager = make_chat_participant_service()
    chat_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    cached_item = ChatParticipantResponse.model_validate(participant).model_dump(
        mode="json"
    )
    redis.get.return_value = json.dumps([cached_item])
    manager.is_online.return_value = True
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()

    result = await service.get_participants_chat(chat_id, uuid4())

    assert len(result) == 1
    assert result[0].chat_id == chat_id
    assert result[0].user.id == participant.user_id
    assert result[0].user.is_online is True
    redis.get.assert_awaited_once_with(f"participants:{chat_id}")
    service.helper.get_chat_or_404.assert_not_awaited()
    service.helper.get_participant_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.set.assert_not_awaited()
    manager.is_online.assert_called_once_with(participant.user_id)


@pytest.mark.asyncio
async def test_get_participants_chat_loads_authorized_participants_and_caches_them() -> None:
    service, redis, uow, manager = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = make_participant_record(chat_id=chat_id)
    redis.get.return_value = None
    uow.chat_participants.get_participants.return_value = [participant]
    manager.is_online.return_value = False
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()
    expected_cached_data = json.dumps(
        [
            ChatParticipantResponse.model_validate(
                participant,
                from_attributes=True,
            ).model_dump(mode="json")
        ]
    )

    result = await service.get_participants_chat(chat_id, current_user_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.get_participants.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    redis.set.assert_awaited_once_with(
        f"participants:{chat_id}",
        expected_cached_data,
        expire_seconds=300,
    )
    assert len(result) == 1
    assert result[0].user.id == participant.user_id
    assert result[0].user.is_online is False
    manager.is_online.assert_called_once_with(participant.user_id)


@pytest.mark.asyncio
async def test_get_participants_chat_rejects_user_without_chat_membership() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    redis.get.return_value = None
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_participants_chat(chat_id, current_user_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    service.uow_factory.assert_not_called()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_participants_chat_returns_and_caches_empty_list() -> None:
    service, redis, uow, manager = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    redis.get.return_value = None
    uow.chat_participants.get_participants.return_value = []
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()

    result = await service.get_participants_chat(chat_id, current_user_id)

    assert result == []
    uow.chat_participants.get_participants.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    redis.set.assert_awaited_once_with(
        f"participants:{chat_id}",
        "[]",
        expire_seconds=300,
    )
    manager.is_online.assert_not_called()


@pytest.mark.asyncio
async def test_hide_chat_hides_participant_commits_and_invalidates_caches() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(is_hidden=False, updated_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant

    result = await service.hide_chat(chat_id, current_user_id)

    assert result == {"detail": "Chat successfully hided"}
    assert participant.is_hidden is True
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    uow.chat_participants.get_participant_by_user_id_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    uow.commit.assert_awaited_once_with()
    assert redis.delete.await_args_list == [
        call(f"chats:{current_user_id}"),
        call(f"chat:{chat_id}:user:{current_user_id}"),
    ]


@pytest.mark.asyncio
async def test_hide_chat_does_nothing_when_chat_is_already_hidden() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(is_hidden=True, updated_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant

    result = await service.hide_chat(chat_id, current_user_id)

    assert result == {"detail": "Chat successfully hided"}
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()
    assert participant.updated_at is None


@pytest.mark.asyncio
async def test_hide_chat_rejects_user_without_chat_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None

    with pytest.raises(
        AccessDeniedException,
        match="User not participant in chat or chat is hidden",
    ):
        await service.hide_chat(chat_id, current_user_id)

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_hide_chat_wraps_database_error_without_invalidating_caches() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(is_hidden=False, updated_at=None)
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(DatabaseException, match="Database error, while hidding chat"):
        await service.hide_chat(chat_id, current_user_id)

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_restore_chat_restores_participant_commits_and_invalidates_caches() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        is_hidden=True,
        left_at=None,
        updated_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant

    result = await service.restore_chat(chat_id, current_user_id)

    assert result == {"detail": "Chat successfully restored"}
    assert participant.is_hidden is False
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    uow.chat_participants.get_participant_by_user_id_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
    )
    uow.commit.assert_awaited_once_with()
    assert redis.delete.await_args_list == [
        call(f"chats:{current_user_id}"),
        call(f"chat:{chat_id}:user:{current_user_id}"),
    ]


@pytest.mark.asyncio
async def test_restore_chat_rejects_user_without_chat_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.restore_chat(chat_id, current_user_id)

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_restore_chat_rejects_participant_who_left_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        is_hidden=True,
        left_at=datetime.now(timezone.utc),
    )
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.restore_chat(chat_id, current_user_id)

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_restore_chat_rejects_chat_that_is_already_restored() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        is_hidden=False,
        left_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant

    with pytest.raises(BadRequestException, match="Chat already restored"):
        await service.restore_chat(chat_id, current_user_id)

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_restore_chat_wraps_database_error_without_invalidating_caches() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        is_hidden=True,
        left_at=None,
        updated_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = participant
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(DatabaseException, match="Database error, while restoring chat"):
        await service.restore_chat(chat_id, current_user_id)

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_participant_in_chat_mutes_member_commits_and_invalidates_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(
        user_id=uuid4(),
        role=ChatRole.MEMBER,
        muted_until=None,
        updated_at=None,
    )
    muted_until = datetime.now(timezone.utc) + timedelta(days=1)
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    result = await service.mute_participant_in_chat(
        chat_id,
        current_user_id,
        participant_id,
        muted_until,
    )

    assert result == {"detail": "Successfully muted participant in chat"}
    assert participant.muted_until == muted_until
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_admin_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.get_participant_by_id_with_left_at_none.assert_awaited_once_with(
        participant_id,
        chat_id,
    )
    uow.commit.assert_awaited_once_with()
    redis.delete.assert_awaited_once_with(f"participants:{chat_id}")


@pytest.mark.asyncio
async def test_mute_participant_in_chat_rejects_private_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't mute participants",
    ):
        await service.mute_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_participant_in_chat_requires_owner_permission() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.mute_participant_in_chat(
            chat_id,
            current_user_id,
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_participant_in_chat_rejects_missing_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = None

    with pytest.raises(NotFoundException, match="User not participant in chat"):
        await service.mute_participant_in_chat(
            chat_id,
            current_user_id,
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_participant_in_chat_rejects_muting_self() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant = SimpleNamespace(
        user_id=current_user_id,
        role=ChatRole.MEMBER,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    with pytest.raises(BadRequestException, match="User can't mute himself in chat"):
        await service.mute_participant_in_chat(
            chat_id,
            current_user_id,
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("role", [ChatRole.ADMIN, ChatRole.OWNER])
async def test_mute_participant_in_chat_rejects_admin_or_owner(role: ChatRole) -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participant = SimpleNamespace(
        user_id=uuid4(),
        role=role,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant

    with pytest.raises(
        AccessDeniedException,
        match="Participant can't mute Admin or Owner of the chat",
    ):
        await service.mute_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_participant_in_chat_wraps_database_error_without_invalidating_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participant = SimpleNamespace(
        user_id=uuid4(),
        role=ChatRole.MEMBER,
        muted_until=None,
        updated_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_with_left_at_none.return_value = participant
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(DatabaseException, match="Database error, while muting participant"):
        await service.mute_participant_in_chat(
            chat_id,
            uuid4(),
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_all_members_in_chat_mutes_members_commits_and_invalidates_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    muted_until = datetime.now(timezone.utc) + timedelta(days=1)
    participants = [
        SimpleNamespace(muted_until=None, updated_at=None),
        SimpleNamespace(muted_until=None, updated_at=None),
    ]
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_all_members_in_chat.return_value = participants

    result = await service.mute_all_members_in_chat(
        chat_id,
        current_user_id,
        muted_until,
    )

    assert result == {"detail": "Successfully muted participant in chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_admin_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.get_all_members_in_chat.assert_awaited_once_with(chat_id)
    uow.commit.assert_awaited_once_with()
    redis.delete.assert_awaited_once_with(f"participants:{chat_id}")
    for participant in participants:
        assert participant.muted_until == muted_until


@pytest.mark.asyncio
async def test_mute_all_members_in_chat_rejects_private_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't mute participants",
    ):
        await service.mute_all_members_in_chat(
            chat_id,
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_all_members_in_chat_requires_owner_permission() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.mute_all_members_in_chat(
            chat_id,
            current_user_id,
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_mute_all_members_in_chat_wraps_database_error_without_invalidating_cache() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    participants = [SimpleNamespace(muted_until=None, updated_at=None)]
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_all_members_in_chat.return_value = participants
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(
        DatabaseException,
        match="Database error, while muting all member participants",
    ):
        await service.mute_all_members_in_chat(
            chat_id,
            uuid4(),
            datetime.now(timezone.utc) + timedelta(days=1),
        )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_deletes_member_invalidates_caches_and_publishes_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    removed_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(
        id=participant_id,
        user_id=removed_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock(
        return_value=SimpleNamespace(id=uuid4())
    )
    uow.chat_participants.get_participant_by_id_chat_id.return_value = participant
    service.chat_pub.publish_participant_remove_from_the_chat = AsyncMock()

    result = await service.remove_participant_from_chat(
        chat_id,
        participant_id,
        current_user_id,
    )

    assert result == {"detail": "User removed from the chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_admin_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.get_participant_by_id_chat_id.assert_awaited_once_with(
        chat_id,
        participant_id,
    )
    assert participant.left_at is not None
    assert participant.role == ChatRole.MEMBER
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
    service.helper.get_owner_admin_or_403 = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't remove participant",
    ):
        await service.remove_participant_from_chat(chat_id, uuid4(), uuid4())

    service.helper.get_owner_admin_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_requires_owner_permission() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )
    uow.chat_participants.get_participant_by_id_chat_id = AsyncMock()

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.remove_participant_from_chat(chat_id, uuid4(), current_user_id)

    uow.chat_participants.get_participant_by_id_chat_id.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_raises_when_participant_does_not_exist() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_chat_id = AsyncMock()
    uow.chat_participants.get_participant_by_id_chat_id.return_value = None

    with pytest.raises(NotFoundException, match="Participant not found"):
        await service.remove_participant_from_chat(
            chat_id,
            participant_id,
            current_user_id,
        )

    uow.chat_participants.get_participant_by_id_chat_id.assert_awaited_once_with(
        chat_id,
        participant_id,
    )
    service.uow_factory.assert_called_once_with()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_rejects_target_not_in_this_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    participant_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock(
        return_value=SimpleNamespace(id=uuid4())
    )
    uow.chat_participants.get_participant_by_id_chat_id.return_value = None

    with pytest.raises(NotFoundException, match="Participant not found"):
        await service.remove_participant_from_chat(
            chat_id,
            participant_id,
            current_user_id,
        )

    uow.chat_participants.get_participant_by_id_chat_id.assert_awaited_once_with(
        chat_id,
        participant_id,
    )
    uow.flush.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_remove_participant_from_chat_wraps_database_error_without_cache_or_event() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    removed_user_id = uuid4()
    participant_id = uuid4()
    participant = SimpleNamespace(
        id=participant_id,
        user_id=removed_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_chat_id.return_value = participant
    uow.flush.side_effect = SQLAlchemyError("flush failed")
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
    participant = SimpleNamespace(
        id=participant_id,
        user_id=removed_user_id,
        role=ChatRole.MEMBER,
        left_at=None,
    )
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.chat_participants.get_participant_by_id_chat_id.return_value = participant
    service.chat_pub.publish_participant_remove_from_the_chat = AsyncMock(
        side_effect=RuntimeError("Redis unavailable")
    )

    result = await service.remove_participant_from_chat(
        chat_id,
        participant_id,
        current_user_id,
    )

    assert result == {"detail": "User removed from the chat"}
    assert participant.left_at is not None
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
    contact_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(return_value=make_group_chat(chat_id))
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = user.id
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock()

    result = await service.add_participant_to_group_chat(
        chat_id,
        contact_id,
        current_user_id,
    )

    assert result == {"detail": "New participant added to the chat"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_owner_admin_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.user_contacts.get_user_id_by_contact_id.assert_awaited_once_with(
        contact_id,
        current_user_id,
    )
    uow.chat_participants.get_participant_by_user_id_chat_id.assert_awaited_once_with(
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
    contact_id = uuid4()
    private_chat = SimpleNamespace(id=chat_id, is_group=False)
    service.helper.get_chat_or_404 = AsyncMock(return_value=private_chat)
    service.helper.get_owner_admin_or_403 = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, you can't add participant",
    ):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    service.helper.get_owner_admin_or_403.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_requires_owner_permission() -> None:
    service, redis, _, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock(
        side_effect=AccessDeniedException("Permission denied")
    )

    with pytest.raises(AccessDeniedException, match="Permission denied"):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    service.uow_factory.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_raises_when_contact_is_unknown() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = None

    with pytest.raises(NotFoundException, match="Contact not found"):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    uow.user_contacts.get_user_id_by_contact_id.assert_awaited_once_with(
        contact_id,
        current_user_id,
    )
    uow.chat_participants.get_participant_by_user_id_chat_id.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_rejects_adding_current_user() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = current_user_id

    with pytest.raises(
        AccessDeniedException,
        match="User can't add yourself to chat",
    ):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    uow.chat_participants.get_participant_by_user_id_chat_id.assert_not_awaited()
    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_rejects_existing_participant() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = user.id
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = SimpleNamespace(
        left_at=None,
        is_hidden=False,
    )

    with pytest.raises(BadRequestException, match="User already in the chat"):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    uow.chat_participants.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_wraps_database_error() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = user.id
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None
    uow.chat_participants.create.side_effect = SQLAlchemyError("insert failed")
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock()

    with pytest.raises(DatabaseException, match="Participant not added in chat"):
        await service.add_participant_to_group_chat(
            chat_id,
            contact_id,
            current_user_id,
        )

    redis.delete.assert_not_awaited()
    service.chat_pub.publish_participant_add_to_the_chat.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_participant_to_group_chat_succeeds_if_event_publishing_fails() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    contact_id = uuid4()
    user = make_user()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.user_contacts.get_user_id_by_contact_id.return_value = user.id
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None
    service.chat_pub.publish_participant_add_to_the_chat = AsyncMock(
        side_effect=RuntimeError("Redis unavailable")
    )

    result = await service.add_participant_to_group_chat(
        chat_id,
        contact_id,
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


@pytest.mark.asyncio
async def test_search_participant_in_chats_by_username_returns_matching_participants() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    username = "alice"
    participants = [make_participant_record(chat_id=chat_id)]
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_participant_or_403 = AsyncMock()
    uow.chat_participants.search_participants_in_chat.return_value = participants

    result = await service.search_participant_in_chats_by_username(
        chat_id,
        current_user_id,
        username,
    )

    assert result == participants
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.chat_participants.search_participants_in_chat.assert_awaited_once_with(
        chat_id,
        username,
        current_user_id,
    )
    service.uow_factory.assert_called_once_with()
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_participant_in_chats_by_username_rejects_private_chat() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=SimpleNamespace(id=chat_id, is_group=False)
    )
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(
        BadRequestException,
        match="Chat is not group, cannot search participants",
    ):
        await service.search_participant_in_chats_by_username(
            chat_id,
            current_user_id,
            "alice",
        )

    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    service.uow_factory.assert_not_called()
    uow.chat_participants.search_participants_in_chat.assert_not_awaited()
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_participant_in_chats_by_username_requires_chat_membership() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        return_value=make_group_chat(chat_id)
    )
    service.helper.get_participant_or_403 = AsyncMock(
        side_effect=AccessDeniedException("User not participant in chat")
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.search_participant_in_chats_by_username(
            chat_id,
            current_user_id,
            "alice",
        )

    uow.chat_participants.search_participants_in_chat.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_participant_in_chats_by_username_propagates_chat_not_found() -> None:
    service, redis, uow, _ = make_chat_participant_service()
    chat_id = uuid4()
    service.helper.get_chat_or_404 = AsyncMock(
        side_effect=NotFoundException("Chat not found")
    )
    service.helper.get_participant_or_403 = AsyncMock()

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.search_participant_in_chats_by_username(
            chat_id,
            uuid4(),
            "alice",
        )

    service.helper.get_participant_or_403.assert_not_awaited()
    uow.chat_participants.search_participants_in_chat.assert_not_awaited()
    service.uow_factory.assert_not_called()
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()
