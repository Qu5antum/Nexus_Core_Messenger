import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.message_schema import (
    MessageRequest,
    MessageResponse,
    MessageUpdate,
    MessagesPaginatedRequest,
)
from src.database.models import ChatRole, MessageType, User
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.forbidden_exception import ForbiddenException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.message_service import MessageService


def make_message_service() -> tuple[MessageService, AsyncMock, MagicMock]:
    redis = AsyncMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)

    uow.messages = MagicMock()
    uow.messages.create = AsyncMock()
    uow.messages.get_message_with_sender_attachments_reply = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply = AsyncMock()
    uow.messages.get_message_with_chat_id_sender_id = AsyncMock()
    uow.messages.get_all_messages_by_chat_id = AsyncMock()
    uow.messages.search_message = AsyncMock()
    uow.messages.get_message_by_user_id = AsyncMock()
    uow.messages.update = AsyncMock()
    uow.messages.delete = AsyncMock()
    uow.message_attachments = MagicMock()
    uow.message_attachments.create = AsyncMock()
    uow.message_attachments.get_attachments_by_message_id = AsyncMock()
    uow.message_attachments.count_attachments_that_has_same_file_key = AsyncMock()
    uow.chats = MagicMock()
    uow.chats.get_chat_with_participants = AsyncMock()
    uow.chats.chats_exists_by_multiple_ids = AsyncMock()
    uow.chat_participants = MagicMock()
    uow.chat_participants.is_participant = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id = AsyncMock()
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden = AsyncMock()
    uow.chat_participants.get_muted_until_by_chat_ids = AsyncMock(
        return_value={}
    )
    uow.session = MagicMock()
    uow.session.add_all = MagicMock()
    uow.session.flush = AsyncMock()
    uow.session.refresh = AsyncMock()
    uow.commit = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = MessageService(uow_factory=uow_factory, redis_service=redis)
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock(
        return_value=SimpleNamespace(muted_until=None)
    )
    service.helper.get_message_or_404 = AsyncMock()
    return service, redis, uow


def make_message_record(
    chat_id=None,
    sender_id=None,
    message_id=None,
    text="hello",
    attachments=None,
    reply_to_message_id=None,
) -> SimpleNamespace:
    chat_id = chat_id or uuid4()
    sender_id = sender_id or uuid4()
    sent_at = datetime(2025, 1, 1, tzinfo=timezone.utc)
    sender = SimpleNamespace(
        id=sender_id,
        username="alice",
        phone_number="+15550000001",
        is_active=True,
        description=None,
        avatar_url=None,
        last_seen_at=None,
        is_online=False,
        created_at=sent_at,
        updated_at=None,
    )
    return SimpleNamespace(
        id=message_id or uuid4(),
        chat_id=chat_id,
        sender_id=sender_id,
        text=text,
        forwarded_from_message_id=None,
        reply_to_message_id=reply_to_message_id,
        sent_at=sent_at,
        edited_at=None,
        sender=sender,
        attachments=attachments or [],
    )


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_deletes_message_files_and_caches() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    current_user_id = uuid4()
    sender_id = uuid4()
    message = make_message_record(chat_id, sender_id, message_id)
    attachment = SimpleNamespace(file_key="files/photo.png")
    chat = SimpleNamespace(
        chat_participants=[
            SimpleNamespace(user_id=current_user_id),
            SimpleNamespace(user_id=sender_id),
        ]
    )
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = message
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = SimpleNamespace(
        role=ChatRole.MEMBER
    )
    uow.message_attachments.get_attachments_by_message_id.return_value = [attachment]
    uow.message_attachments.count_attachments_that_has_same_file_key.return_value = 0
    uow.chats.get_chat_with_participants.return_value = chat
    service.file_service.delete_file = AsyncMock()

    result = await service.delete_message_for_owner_admin_in_chat(
        chat_id,
        message_id,
        current_user_id,
    )

    assert result == {"detail": "Message deleted"}
    uow.messages.delete.assert_awaited_once_with(message)
    uow.commit.assert_awaited_once_with()
    service.file_service.delete_file.assert_awaited_once_with(
        file_key=attachment.file_key
    )
    redis.delete.assert_any_await(
        service._get_messages_by_chat_cache_key(current_user_id, chat_id)
    )
    redis.delete.assert_any_await(
        service._get_messages_by_chat_cache_key(sender_id, chat_id)
    )
    redis.delete.assert_any_await(service._get_message_by_id_cache_key(message_id))


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_rejects_missing_message() -> None:
    service, redis, uow = make_message_service()
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = None

    with pytest.raises(NotFoundException, match="Message not found"):
        await service.delete_message_for_owner_admin_in_chat(
            uuid4(),
            uuid4(),
            uuid4(),
        )

    uow.messages.delete.assert_not_awaited()
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_rejects_message_from_another_chat() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message = make_message_record(chat_id=uuid4())
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = message

    with pytest.raises(BadRequestException, match="does not belong"):
        await service.delete_message_for_owner_admin_in_chat(
            chat_id,
            message.id,
            uuid4(),
        )

    uow.messages.delete.assert_not_awaited()
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_rejects_missing_sender_participant() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message = make_message_record(chat_id=chat_id)
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = message
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = None

    with pytest.raises(NotFoundException, match="Participant not found"):
        await service.delete_message_for_owner_admin_in_chat(
            chat_id,
            message.id,
            uuid4(),
        )

    uow.messages.delete.assert_not_awaited()
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_rejects_owner_message() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message = make_message_record(chat_id=chat_id)
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = message
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = SimpleNamespace(
        role=ChatRole.OWNER
    )

    with pytest.raises(AccessDeniedException, match="delete owner message"):
        await service.delete_message_for_owner_admin_in_chat(
            chat_id,
            message.id,
            uuid4(),
        )

    uow.messages.delete.assert_not_awaited()
    uow.commit.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_for_owner_admin_wraps_database_error() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message = make_message_record(chat_id=chat_id)
    service.helper.get_owner_admin_or_403 = AsyncMock()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = message
    uow.chat_participants.get_participant_by_user_id_chat_id.return_value = SimpleNamespace(
        role=ChatRole.MEMBER
    )
    uow.message_attachments.get_attachments_by_message_id.return_value = []
    uow.commit.side_effect = SQLAlchemyError("commit failed")

    with pytest.raises(DatabaseException, match="Message not deleted"):
        await service.delete_message_for_owner_admin_in_chat(
            chat_id,
            message.id,
            uuid4(),
        )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_creates_text_message_publishes_and_invalidates_chat_caches() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    message_id = uuid4()
    new_message = SimpleNamespace(id=message_id)
    message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
        text="Hello",
    )
    participant_user_ids = [uuid4(), sender_id]
    chat = SimpleNamespace(
        chat_participants=[
            SimpleNamespace(user_id=user_id) for user_id in participant_user_ids
        ]
    )
    uow.messages.create.return_value = new_message
    uow.messages.get_message_with_sender_attachments_reply.return_value = message
    uow.chats.get_chat_with_participants.return_value = chat
    service.helper.get_participant_or_403.return_value = SimpleNamespace(
        muted_until=None
    )
    service.chat_pub.publish_message_created = AsyncMock()
    service.chat_pub.publish_stop_typing = AsyncMock()

    result = await service.send_message(
        chat_id,
        sender_id,
        MessageRequest(text="Hello"),
    )

    assert isinstance(result, MessageResponse)
    assert result.id == message_id
    assert result.text == "Hello"
    uow.messages.create.assert_awaited_once_with(
        text="Hello",
        sender_id=sender_id,
        chat_id=chat_id,
        message_type=MessageType.TEXT,
    )
    uow.messages.get_message_with_sender_attachments_reply.assert_awaited_once_with(message_id)
    uow.message_attachments.create.assert_not_awaited()
    service.chat_pub.publish_message_created.assert_awaited_once_with(
        message=result
    )
    service.chat_pub.publish_stop_typing.assert_awaited_once_with(
        chat_id,
        sender_id,
    )

    expected_delete_calls = [
        call(service._get_typing_cache_key(chat_id, sender_id)),
        *[
            call(service._get_messages_by_chat_cache_key(user_id, chat_id))
            for user_id in participant_user_ids
        ],
    ]
    assert len(redis.delete.await_args_list) == len(expected_delete_calls)
    for expected_call in expected_delete_calls:
        assert expected_call in redis.delete.await_args_list


@pytest.mark.asyncio
async def test_send_message_saves_image_attachment_and_returns_message() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    message_id = uuid4()
    upload = SimpleNamespace(filename="image.png", content_type="image/png")
    file_key = "chat-files/image.png"
    attachment_size = 128
    new_message = SimpleNamespace(id=message_id)
    message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
        text="Photo",
    )
    chat = SimpleNamespace(chat_participants=[])
    uow.messages.create.return_value = new_message
    uow.messages.get_message_with_sender_attachments_reply.return_value = message
    uow.chats.get_chat_with_participants.return_value = chat
    service.file_service.save_message_file = AsyncMock(
        return_value=(file_key, attachment_size)
    )
    service.chat_pub.publish_message_created = AsyncMock()
    service.chat_pub.publish_stop_typing = AsyncMock()

    result = await service.send_message(
        chat_id,
        sender_id,
        MessageRequest(text="Photo"),
        file=upload,
    )

    assert result.id == message_id
    uow.messages.create.assert_awaited_once_with(
        text="Photo",
        sender_id=sender_id,
        chat_id=chat_id,
        message_type=MessageType.IMAGE,
    )
    service.file_service.save_message_file.assert_awaited_once()
    save_kwargs = service.file_service.save_message_file.await_args.kwargs
    assert save_kwargs["chat_id"] == chat_id
    assert save_kwargs["file"] is upload
    assert save_kwargs["message_type"] == MessageType.IMAGE.value
    assert save_kwargs["attachment_id"] == uow.message_attachments.create.await_args.kwargs[
        "id"
    ]
    assert uow.message_attachments.create.await_args.kwargs == {
        "id": save_kwargs["attachment_id"],
        "message_id": message_id,
        "file_name": "image.png",
        "file_key": file_key,
        "mime_type": "image/png",
        "size": attachment_size,
    }
    service.chat_pub.publish_message_created.assert_awaited_once_with(
        message=result
    )
    service.chat_pub.publish_stop_typing.assert_awaited_once_with(
        chat_id,
        sender_id,
    )
    redis.delete.assert_awaited_once_with(
        service._get_typing_cache_key(chat_id, sender_id)
    )


@pytest.mark.asyncio
async def test_send_message_rejects_muted_participant() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    muted_until = datetime(2030, 1, 1, tzinfo=timezone.utc)
    service.helper.get_participant_or_403.return_value = SimpleNamespace(
        muted_until=muted_until
    )

    with pytest.raises(ForbiddenException, match="You are muted in this chat"):
        await service.send_message(
            chat_id,
            sender_id,
            MessageRequest(text="Blocked"),
        )

    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_rejects_when_message_and_file_are_both_missing() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    service.chat_pub.publish_message_created = AsyncMock()

    with pytest.raises(ValueError, match="Message must contain text or file"):
        await service.send_message(chat_id, sender_id, None, file=None)

    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()
    service.chat_pub.publish_message_created.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_checks_chat_membership_before_creating_message() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.send_message(
            chat_id,
            sender_id,
            MessageRequest(text="Hello"),
        )

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        sender_id,
        chat_id,
    )
    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_raises_when_created_message_cannot_be_loaded() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    message_id = uuid4()
    uow.messages.create.return_value = SimpleNamespace(id=message_id)
    uow.messages.get_message_with_sender_attachments_reply.return_value = None
    service.chat_pub.publish_message_created = AsyncMock()

    with pytest.raises(NotFoundException, match="Created message not found"):
        await service.send_message(
            chat_id,
            sender_id,
            MessageRequest(text="Hello"),
        )

    uow.messages.create.assert_awaited_once()
    service.chat_pub.publish_message_created.assert_not_awaited()
    uow.chats.get_chat_with_participants.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_send_message_wraps_database_error_and_removes_saved_file() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    file_key = "chat-files/failed-upload.png"
    upload = SimpleNamespace(filename="failed-upload.png", content_type="image/png")
    uow.messages.create.return_value = SimpleNamespace(id=uuid4())
    service.file_service.save_message_file = AsyncMock(return_value=(file_key, 256))
    uow.message_attachments.create.side_effect = SQLAlchemyError("insert failed")
    service.file_service.delete_file = AsyncMock()

    with pytest.raises(DatabaseException, match="Message not added"):
        await service.send_message(
            chat_id,
            sender_id,
            MessageRequest(text=None),
            file=upload,
        )

    service.file_service.delete_file.assert_awaited_once_with(file_key=file_key)
    redis.delete.assert_not_awaited()
    uow.chats.get_chat_with_participants.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_to_message_creates_linked_message_publishes_and_invalidates_cache() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    reply_id = uuid4()
    chat = SimpleNamespace(id=chat_id)
    parent_message = make_message_record(
        chat_id=chat_id,
        message_id=parent_message_id,
        text="Original message",
    )
    reply = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=reply_id,
        text="My reply",
        reply_to_message_id=parent_message_id,
    )
    participant_user_ids = [sender_id, uuid4()]
    service.helper.get_chat_or_404.return_value = chat
    service.helper.get_message_or_404.return_value = parent_message
    uow.messages.create.return_value = SimpleNamespace(id=reply_id)
    uow.messages.get_message_with_sender_attachments_reply.return_value = reply
    uow.chats.get_chat_with_participants.return_value = SimpleNamespace(
        chat_participants=[
            SimpleNamespace(user_id=user_id)
            for user_id in participant_user_ids
        ]
    )
    service.chat_pub.publish_message_created = AsyncMock()
    service.chat_pub.publish_stop_typing = AsyncMock()

    result = await service.reply_to_message(
        chat_id,
        sender_id,
        parent_message_id,
        MessageRequest(text="My reply"),
    )

    assert result.id == reply_id
    assert result.reply_to_message_id == parent_message_id
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        sender_id,
        chat_id,
    )
    service.helper.get_message_or_404.assert_awaited_once_with(parent_message_id)
    uow.messages.create.assert_awaited_once_with(
        text="My reply",
        sender_id=sender_id,
        chat_id=chat_id,
        message_type=MessageType.TEXT,
        reply_to_message_id=parent_message_id,
    )
    service.chat_pub.publish_message_created.assert_awaited_once_with(
        message=result
    )
    service.chat_pub.publish_stop_typing.assert_awaited_once_with(
        chat_id,
        sender_id,
    )

    expected_delete_calls = [
        call(service._get_typing_cache_key(chat_id, sender_id)),
        *[
            call(service._get_messages_by_chat_cache_key(user_id, chat_id))
            for user_id in participant_user_ids
        ],
    ]
    assert len(redis.delete.await_args_list) == len(expected_delete_calls)
    for expected_call in expected_delete_calls:
        assert expected_call in redis.delete.await_args_list


@pytest.mark.asyncio
async def test_reply_to_message_saves_attachment_and_keeps_reply_reference() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    reply_id = uuid4()
    parent_message = make_message_record(
        chat_id=chat_id,
        message_id=parent_message_id,
    )
    reply = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=reply_id,
        text=None,
        reply_to_message_id=parent_message_id,
    )
    upload = SimpleNamespace(filename="reply.png", content_type="image/png")
    file_key = "chat-files/reply.png"
    service.helper.get_chat_or_404.return_value = SimpleNamespace(id=chat_id)
    service.helper.get_message_or_404.return_value = parent_message
    uow.messages.create.return_value = SimpleNamespace(id=reply_id)
    uow.messages.get_message_with_sender_attachments_reply.return_value = reply
    uow.chats.get_chat_with_participants.return_value = SimpleNamespace(
        chat_participants=[]
    )
    service.file_service.save_message_file = AsyncMock(
        return_value=(file_key, 512)
    )
    service.chat_pub.publish_message_created = AsyncMock()
    service.chat_pub.publish_stop_typing = AsyncMock()

    result = await service.reply_to_message(
        chat_id,
        sender_id,
        parent_message_id,
        MessageRequest(text=None),
        file=upload,
    )

    assert result.reply_to_message_id == parent_message_id
    uow.messages.create.assert_awaited_once_with(
        text=None,
        sender_id=sender_id,
        chat_id=chat_id,
        message_type=MessageType.IMAGE,
        reply_to_message_id=parent_message_id,
    )
    service.file_service.save_message_file.assert_awaited_once()
    save_kwargs = service.file_service.save_message_file.await_args.kwargs
    assert save_kwargs["chat_id"] == chat_id
    assert save_kwargs["file"] is upload
    assert save_kwargs["message_type"] == MessageType.IMAGE.value
    attachment_kwargs = uow.message_attachments.create.await_args.kwargs
    assert attachment_kwargs == {
        "id": save_kwargs["attachment_id"],
        "message_id": reply_id,
        "file_name": "reply.png",
        "file_key": file_key,
        "mime_type": "image/png",
        "size": 512,
    }
    service.chat_pub.publish_message_created.assert_awaited_once_with(
        message=result
    )
    service.chat_pub.publish_stop_typing.assert_awaited_once_with(
        chat_id,
        sender_id,
    )
    redis.delete.assert_awaited_once_with(
        service._get_typing_cache_key(chat_id, sender_id)
    )


@pytest.mark.asyncio
async def test_reply_to_message_rejects_parent_from_another_chat() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    service.helper.get_chat_or_404.return_value = SimpleNamespace(id=chat_id)
    service.helper.get_message_or_404.return_value = make_message_record(
        chat_id=uuid4(),
        message_id=parent_message_id,
    )
    service.chat_pub.publish_message_created = AsyncMock()

    with pytest.raises(BadRequestException, match="Message do not belong to this chat"):
        await service.reply_to_message(
            chat_id,
            sender_id,
            parent_message_id,
            MessageRequest(text="Reply"),
        )

    service.helper.get_participant_or_403.assert_awaited_once_with(
        sender_id,
        chat_id,
    )
    service.helper.get_message_or_404.assert_awaited_once_with(parent_message_id)
    service.uow_factory.assert_not_called()
    uow.messages.create.assert_not_awaited()
    service.chat_pub.publish_message_created.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_to_message_rejects_muted_participant() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    muted_until = datetime(2030, 1, 1, tzinfo=timezone.utc)
    service.helper.get_participant_or_403.return_value = SimpleNamespace(
        muted_until=muted_until
    )

    with pytest.raises(ForbiddenException, match="You are muted in this chat"):
        await service.reply_to_message(
            chat_id,
            parent_message_id,
            sender_id,
            MessageRequest(text="Blocked"),
        )

    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_to_message_propagates_parent_message_not_found() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    service.helper.get_chat_or_404.return_value = SimpleNamespace(id=chat_id)
    service.helper.get_message_or_404.side_effect = NotFoundException(
        "Message not found"
    )

    with pytest.raises(NotFoundException, match="Message not found"):
        await service.reply_to_message(
            chat_id,
            sender_id,
            parent_message_id,
            MessageRequest(text="Reply"),
        )

    service.helper.get_participant_or_403.assert_awaited_once_with(
        sender_id,
        chat_id,
    )
    service.helper.get_message_or_404.assert_awaited_once_with(parent_message_id)
    service.uow_factory.assert_not_called()
    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_to_message_checks_membership_before_loading_parent_message() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    service.helper.get_chat_or_404.return_value = SimpleNamespace(id=chat_id)
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.reply_to_message(
            chat_id,
            sender_id,
            uuid4(),
            MessageRequest(text="Reply"),
        )

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        sender_id,
        chat_id,
    )
    service.helper.get_message_or_404.assert_not_awaited()
    service.uow_factory.assert_not_called()
    uow.messages.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_reply_to_message_wraps_database_error_and_removes_saved_file() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    sender_id = uuid4()
    parent_message_id = uuid4()
    file_key = "chat-files/reply-failed.png"
    upload = SimpleNamespace(
        filename="reply-failed.png",
        content_type="image/png",
    )
    service.helper.get_chat_or_404.return_value = SimpleNamespace(id=chat_id)
    service.helper.get_message_or_404.return_value = make_message_record(
        chat_id=chat_id,
        message_id=parent_message_id,
    )
    uow.messages.create.return_value = SimpleNamespace(id=uuid4())
    uow.message_attachments.create.side_effect = SQLAlchemyError(
        "attachment insert failed"
    )
    service.file_service.save_message_file = AsyncMock(
        return_value=(file_key, 256)
    )
    service.file_service.delete_file = AsyncMock()
    service.chat_pub.publish_message_created = AsyncMock()

    with pytest.raises(DatabaseException, match="Message not replied"):
        await service.reply_to_message(
            chat_id,
            sender_id,
            parent_message_id,
            MessageRequest(text=None),
            file=upload,
        )

    service.file_service.delete_file.assert_awaited_once_with(file_key=file_key)
    service.chat_pub.publish_message_created.assert_not_awaited()
    uow.chats.get_chat_with_participants.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_message_updates_message_publishes_event_and_invalidates_caches() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    participant_user_ids = [uuid4(), sender_id]
    original_message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
        text="Old text",
    )
    updated_message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
        text="Updated text",
    )
    uow.messages.get_message_with_chat_id_sender_id.return_value = original_message
    uow.messages.get_message_with_sender_attachments_reply.return_value = updated_message
    uow.chats.get_chat_with_participants.return_value = SimpleNamespace(
        chat_participants=[
            SimpleNamespace(user_id=user_id) for user_id in participant_user_ids
        ]
    )
    service.chat_pub.publish_message_updated = AsyncMock()

    result = await service.edit_message(
        chat_id,
        message_id,
        sender_id,
        MessageUpdate(text="Updated text"),
    )

    assert result.id == message_id
    assert result.text == "Updated text"
    assert original_message.edited_at is not None
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(sender_id, chat_id)
    uow.messages.get_message_with_chat_id_sender_id.assert_awaited_once_with(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.messages.update.assert_awaited_once_with(
        original_message,
        {"text": "Updated text"},
    )
    uow.messages.get_message_with_sender_attachments_reply.assert_awaited_once_with(message_id)
    service.chat_pub.publish_message_updated.assert_awaited_once_with(message=result)
    assert redis.delete.await_args_list == [
        *[
            call(service._get_messages_by_chat_cache_key(user_id, chat_id))
            for user_id in participant_user_ids
        ],
        call(f"message:{message_id}"),
    ]


@pytest.mark.asyncio
async def test_edit_message_raises_when_message_does_not_exist() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    uow.messages.get_message_with_chat_id_sender_id.return_value = None
    service.chat_pub.publish_message_updated = AsyncMock()

    with pytest.raises(NotFoundException, match="Message not found"):
        await service.edit_message(
            chat_id,
            message_id,
            sender_id,
            MessageUpdate(text="Updated text"),
        )

    uow.messages.update.assert_not_awaited()
    uow.messages.get_message_with_sender_attachments_reply.assert_not_awaited()
    service.chat_pub.publish_message_updated.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_message_raises_when_updated_message_cannot_be_loaded() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    original_message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.messages.get_message_with_chat_id_sender_id.return_value = original_message
    uow.messages.get_message_with_sender_attachments_reply.return_value = None
    service.chat_pub.publish_message_updated = AsyncMock()

    with pytest.raises(NotFoundException, match="Updated message not found"):
        await service.edit_message(
            chat_id,
            message_id,
            sender_id,
            MessageUpdate(text="Updated text"),
        )

    uow.messages.update.assert_awaited_once_with(
        original_message,
        {"text": "Updated text"},
    )
    service.chat_pub.publish_message_updated.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_message_checks_chat_membership_before_database_access() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.edit_message(
            chat_id,
            message_id,
            sender_id,
            MessageUpdate(text="Updated text"),
        )

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(sender_id, chat_id)
    uow.messages.get_message_with_chat_id_sender_id.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_edit_message_wraps_database_error() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    original_message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.messages.get_message_with_chat_id_sender_id.return_value = original_message
    uow.messages.update.side_effect = SQLAlchemyError("update failed")
    service.chat_pub.publish_message_updated = AsyncMock()

    with pytest.raises(DatabaseException, match="Message not updated"):
        await service.edit_message(
            chat_id,
            message_id,
            sender_id,
            MessageUpdate(text="Updated text"),
        )

    service.chat_pub.publish_message_updated.assert_not_awaited()
    uow.chats.get_chat_with_participants.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_deletes_message_file_publishes_event_and_invalidates_caches() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    file_key = "chat-files/attachment.png"
    message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    participant_user_ids = [uuid4(), sender_id]
    uow.messages.get_message_with_chat_id_sender_id.return_value = message
    uow.message_attachments.get_attachments_by_message_id.return_value = [
        SimpleNamespace(file_key=file_key),
        SimpleNamespace(file_key=None),
    ]
    uow.message_attachments.count_attachments_that_has_same_file_key.return_value = 0
    uow.chats.get_chat_with_participants.return_value = SimpleNamespace(
        chat_participants=[
            SimpleNamespace(user_id=user_id) for user_id in participant_user_ids
        ]
    )
    service.chat_pub.publish_message_deleted = AsyncMock()
    service.file_service.delete_file = AsyncMock()

    result = await service.delete_message(chat_id, message_id, sender_id)

    assert result == {"detail": "Message deleted"}
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(sender_id, chat_id)
    uow.messages.get_message_with_chat_id_sender_id.assert_awaited_once_with(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.message_attachments.get_attachments_by_message_id.assert_awaited_once_with(
        message_id=message_id
    )
    uow.messages.delete.assert_awaited_once_with(message)
    service.chat_pub.publish_message_deleted.assert_awaited_once_with(
        chat_id=chat_id,
        message_id=message_id,
    )
    uow.message_attachments.count_attachments_that_has_same_file_key.assert_awaited_once_with(
        file_key
    )
    service.file_service.delete_file.assert_awaited_once_with(file_key=file_key)
    assert redis.delete.await_args_list == [
        *[
            call(service._get_messages_by_chat_cache_key(user_id, chat_id))
            for user_id in participant_user_ids
        ],
        call(f"message:{message_id}"),
    ]


@pytest.mark.asyncio
async def test_delete_message_keeps_file_when_other_attachments_still_reference_it() -> None:
    service, _, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    file_key = "chat-files/shared.png"
    uow.messages.get_message_with_chat_id_sender_id.return_value = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.message_attachments.get_attachments_by_message_id.return_value = [
        SimpleNamespace(file_key=file_key)
    ]
    uow.message_attachments.count_attachments_that_has_same_file_key.return_value = 1
    uow.chats.get_chat_with_participants.return_value = None
    service.chat_pub.publish_message_deleted = AsyncMock()
    service.file_service.delete_file = AsyncMock()

    result = await service.delete_message(chat_id, message_id, sender_id)

    assert result == {"detail": "Message deleted"}
    service.file_service.delete_file.assert_not_awaited()
    uow.message_attachments.count_attachments_that_has_same_file_key.assert_awaited_once_with(
        file_key
    )


@pytest.mark.asyncio
async def test_delete_message_raises_when_message_does_not_exist() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    uow.messages.get_message_with_chat_id_sender_id.return_value = None
    service.chat_pub.publish_message_deleted = AsyncMock()

    with pytest.raises(NotFoundException, match="Message not found"):
        await service.delete_message(chat_id, message_id, sender_id)

    uow.messages.delete.assert_not_awaited()
    uow.message_attachments.get_attachments_by_message_id.assert_not_awaited()
    service.chat_pub.publish_message_deleted.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_checks_chat_membership_before_database_access() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.delete_message(chat_id, message_id, sender_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(sender_id, chat_id)
    uow.messages.get_message_with_chat_id_sender_id.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_message_wraps_database_error_without_invalidating_caches() -> None:
    service, redis, uow = make_message_service()
    chat_id = uuid4()
    message_id = uuid4()
    sender_id = uuid4()
    message = make_message_record(
        chat_id=chat_id,
        sender_id=sender_id,
        message_id=message_id,
    )
    uow.messages.get_message_with_chat_id_sender_id.return_value = message
    uow.message_attachments.get_attachments_by_message_id.return_value = []
    uow.messages.delete.side_effect = SQLAlchemyError("delete failed")
    service.chat_pub.publish_message_deleted = AsyncMock()

    with pytest.raises(DatabaseException, match="Database error, message not deleted"):
        await service.delete_message(chat_id, message_id, sender_id)

    service.chat_pub.publish_message_deleted.assert_not_awaited()
    uow.chats.get_chat_with_participants.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_messages_in_chat_returns_cached_cursor_page_without_database_access() -> None:
    service, redis, _ = make_message_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    before_sent_at = datetime(2025, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    before_id = uuid4()
    request = MessagesPaginatedRequest(
        limit=25,
        before_sent_at=before_sent_at,
        before_id=before_id,
    )
    message = make_message_record(
        chat_id=chat_id,
        sender_id=uuid4(),
        text="Cached older message",
    )
    cached_item = MessageResponse.model_validate(message).model_dump(mode="json")
    cache_key = (
        f"chat:{chat_id}:user:{current_user_id}:messages:limit:25:"
        f"before_ts:{before_sent_at.isoformat()}:before_id:{before_id}"
    )
    redis.get.return_value = json.dumps([cached_item])

    result = await service.get_messages_in_chat(current_user_id, chat_id, request)

    assert len(result) == 1
    assert result[0].id == message.id
    assert result[0].text == "Cached older message"
    redis.get.assert_awaited_once_with(cache_key)
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    service.uow_factory.assert_not_called()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_messages_in_chat_passes_cursor_to_repository_and_caches_page() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    before_sent_at = datetime(2025, 2, 3, 4, 5, 6, tzinfo=timezone.utc)
    before_id = uuid4()
    request = MessagesPaginatedRequest(
        limit=17,
        before_sent_at=before_sent_at,
        before_id=before_id,
    )
    messages = [
        make_message_record(chat_id=chat_id, text="Older page first"),
        make_message_record(chat_id=chat_id, text="Older page second"),
    ]
    cache_key = (
        f"chat:{chat_id}:user:{current_user_id}:messages:limit:17:"
        f"before_ts:{before_sent_at.isoformat()}:before_id:{before_id}"
    )
    redis.get.return_value = None
    uow.messages.get_all_messages_by_chat_id.return_value = messages
    expected_cache = json.dumps(
        [
            MessageResponse.model_validate(message).model_dump(mode="json")
            for message in messages
        ]
    )

    result = await service.get_messages_in_chat(current_user_id, chat_id, request)

    redis.get.assert_awaited_once_with(cache_key)
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.messages.get_all_messages_by_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
        17,
        before_sent_at,
        before_id,
    )
    redis.set.assert_awaited_once_with(
        cache_key,
        expected_cache,
        expire_seconds=300,
    )
    assert [item.id for item in result] == [item.id for item in messages]
    assert [item.text for item in result] == [
        "Older page first",
        "Older page second",
    ]


@pytest.mark.asyncio
async def test_get_messages_in_chat_uses_latest_page_defaults_and_caches_empty_list() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    request = MessagesPaginatedRequest()
    cache_key = (
        f"chat:{chat_id}:user:{current_user_id}:messages:limit:50:"
        "before_ts:latest:before_id:none"
    )
    redis.get.return_value = None
    uow.messages.get_all_messages_by_chat_id.return_value = []

    result = await service.get_messages_in_chat(current_user_id, chat_id, request)

    assert result == []
    uow.messages.get_all_messages_by_chat_id.assert_awaited_once_with(
        chat_id,
        current_user_id,
        50,
        None,
        None,
    )
    redis.set.assert_awaited_once_with(
        cache_key,
        "[]",
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_messages_in_chat_rejects_user_without_chat_membership() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    request = MessagesPaginatedRequest(limit=10, before_sent_at=datetime.now(timezone.utc))
    redis.get.return_value = None
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_messages_in_chat(current_user_id, chat_id, request)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.messages.get_all_messages_by_chat_id.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_messages_in_chat_stops_when_chat_does_not_exist() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    chat_id = uuid4()
    request = MessagesPaginatedRequest(limit=20)
    redis.get.return_value = None
    service.helper.get_chat_or_404.side_effect = NotFoundException("Chat not found")

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.get_messages_in_chat(current_user_id, chat_id, request)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_not_awaited()
    uow.messages.get_all_messages_by_chat_id.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_messages_returns_repository_results_after_access_checks() -> None:
    service, redis, uow = make_message_service()
    message_text = "needle"
    chat_id = uuid4()
    current_user_id = uuid4()
    messages = [
        make_message_record(chat_id=chat_id, text="needle in first message"),
        make_message_record(chat_id=chat_id, text="second needle result"),
    ]
    uow.messages.search_message.return_value = messages

    result = await service.search_messages(message_text, chat_id, current_user_id)

    assert result is messages
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.messages.search_message.assert_awaited_once_with(message_text, chat_id)
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_messages_returns_empty_list_when_no_matches_exist() -> None:
    service, _, uow = make_message_service()
    message_text = "no matching text"
    chat_id = uuid4()
    current_user_id = uuid4()
    uow.messages.search_message.return_value = []

    result = await service.search_messages(message_text, chat_id, current_user_id)

    assert result == []
    uow.messages.search_message.assert_awaited_once_with(message_text, chat_id)


@pytest.mark.asyncio
async def test_search_messages_rejects_user_without_chat_membership() -> None:
    service, redis, uow = make_message_service()
    message_text = "needle"
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.search_messages(message_text, chat_id, current_user_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.messages.search_message.assert_not_awaited()
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_messages_stops_when_chat_does_not_exist() -> None:
    service, _, uow = make_message_service()
    message_text = "needle"
    chat_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404.side_effect = NotFoundException("Chat not found")

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.search_messages(message_text, chat_id, current_user_id)

    service.helper.get_participant_or_403.assert_not_awaited()
    uow.messages.search_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_copies_message_publishes_and_invalidates_target_caches() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    source_chat_id = uuid4()
    target_chat_ids = [uuid4(), uuid4()]
    attachment = SimpleNamespace(
        file_name="photo.png",
        file_key="files/photo.png",
        mime_type="image/png",
        size=512,
        duration=None,
    )
    source_message = make_message_record(
        chat_id=source_chat_id,
        message_id=message_id,
        text="Forward this photo",
        attachments=[attachment],
    )
    source_message.message_type = MessageType.IMAGE
    target_chats = [
        SimpleNamespace(
            id=chat_id,
            chat_participants=[
                SimpleNamespace(user_id=current_user_id),
                SimpleNamespace(user_id=uuid4()),
            ],
        )
        for chat_id in target_chat_ids
    ]
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = SimpleNamespace()
    uow.chats.chats_exists_by_multiple_ids.return_value = target_chats
    service.chat_pub.publish_message_created = AsyncMock()

    async def refresh_forwarded(message, attribute_names):
        message.id = uuid4()
        message.sent_at = source_message.sent_at
        message.edited_at = None
        for attachment in message.attachments:
            attachment.id = uuid4()
            attachment.message_id = message.id
        message.sender = User(
            id=source_message.sender.id,
            username=source_message.sender.username,
            phone_number=source_message.sender.phone_number,
            is_active=source_message.sender.is_active,
            description=source_message.sender.description,
            avatar_url=source_message.sender.avatar_url,
            last_seen_at=source_message.sender.last_seen_at,
            password="test-password",
            created_at=source_message.sender.created_at,
            updated_at=source_message.sender.updated_at,
        )
        message.reply_to_message = None

    uow.session.refresh.side_effect = refresh_forwarded

    result = await service.forward_message(
        source_chat_id,
        current_user_id,
        target_chat_ids,
        message_id,
    )

    assert result == {
        "detail": "Message successfully forwarded to chats",
        "forwarded_count": 2,
        "skipped_muted_chats": [],
    }
    uow.messages.get_message_with_attachments_with_sender_and_reply.assert_awaited_once_with(message_id)
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.assert_awaited_once_with(
        current_user_id,
        source_chat_id,
    )
    lookup_kwargs = uow.chats.chats_exists_by_multiple_ids.await_args.kwargs
    assert set(lookup_kwargs["chat_ids"]) == set(target_chat_ids)
    assert lookup_kwargs["user_id"] == current_user_id
    uow.session.add_all.assert_called_once()
    forwarded_messages = uow.session.add_all.call_args.args[0]
    assert len(forwarded_messages) == 2
    assert {message.chat_id for message in forwarded_messages} == set(target_chat_ids)
    for forwarded in forwarded_messages:
        assert forwarded.sender_id == current_user_id
        assert forwarded.text == source_message.text
        assert forwarded.message_type == MessageType.IMAGE
        assert forwarded.forwarded_from_message_id == message_id
        assert forwarded.attachments[0] is not attachment
        assert forwarded.attachments[0].file_key == attachment.file_key
    assert uow.session.flush.await_count == 1
    assert uow.session.refresh.await_count == 2
    assert service.chat_pub.publish_message_created.await_count == 2
    expected_cache_deletions = [
        call(service._get_messages_by_chat_cache_key(participant.user_id, chat.id))
        for chat in target_chats
        for participant in chat.chat_participants
    ]
    assert redis.delete.await_args_list == [
        *expected_cache_deletions,
        call(service._get_message_by_id_cache_key(message_id)),
    ]


@pytest.mark.asyncio
async def test_forward_message_raises_when_source_message_is_missing() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = None

    with pytest.raises(NotFoundException, match="Message not found"):
        await service.forward_message(uuid4(), current_user_id, [uuid4()], message_id)

    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.assert_not_awaited()
    uow.chats.chats_exists_by_multiple_ids.assert_not_awaited()
    uow.session.add_all.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_rejects_user_who_is_not_source_chat_participant() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    source_message = make_message_record(chat_id=uuid4(), message_id=message_id)
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = None

    with pytest.raises(AccessDeniedException, match="not possible to forward"):
        await service.forward_message(
            source_message.chat_id,
            current_user_id,
            [uuid4()],
            message_id,
        )

    uow.chats.chats_exists_by_multiple_ids.assert_not_awaited()
    uow.session.add_all.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_raises_when_any_target_chat_is_unavailable() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    source_message = make_message_record(chat_id=uuid4(), message_id=message_id, text="Forward me")
    target_chat_ids = [uuid4(), uuid4()]
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = SimpleNamespace()
    uow.chats.chats_exists_by_multiple_ids.return_value = [
        SimpleNamespace(id=target_chat_ids[0], chat_participants=[])
    ]

    with pytest.raises(NotFoundException, match="Some chats does not exists"):
        await service.forward_message(
            source_message.chat_id,
            current_user_id,
            target_chat_ids,
            message_id,
        )

    uow.session.add_all.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_skips_source_chat_when_it_is_the_only_target() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    source_chat_id = uuid4()
    source_message = make_message_record(
        chat_id=source_chat_id, message_id=message_id, text="Do not duplicate"
    )
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = SimpleNamespace()
    uow.chats.chats_exists_by_multiple_ids.return_value = [
        SimpleNamespace(id=source_chat_id, chat_participants=[])
    ]

    result = await service.forward_message(
        source_chat_id,
        current_user_id,
        [source_chat_id],
        message_id,
    )

    assert result == {
        "detail": "No messages forwarded (all target chats muted or same chat)",
        "forwarded_count": 0,
        "skipped_muted_chats": [],
    }
    uow.session.add_all.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_skips_muted_target_chat() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    target_chat_id = uuid4()
    source_message = make_message_record(
        chat_id=uuid4(),
        message_id=message_id,
        text="Forward me",
    )
    target_chat = SimpleNamespace(
        id=target_chat_id,
        chat_participants=[],
    )
    muted_until = datetime(2030, 1, 1, tzinfo=timezone.utc)
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = SimpleNamespace()
    uow.chats.chats_exists_by_multiple_ids.return_value = [target_chat]
    uow.chat_participants.get_muted_until_by_chat_ids.return_value = {
        target_chat_id: muted_until
    }

    result = await service.forward_message(
        source_message.chat_id,
        current_user_id,
        [target_chat_id],
        message_id,
    )

    assert result["forwarded_count"] == 0
    assert result["skipped_muted_chats"][0]["chat_id"] == str(target_chat_id)
    uow.session.add_all.assert_not_called()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_forward_message_wraps_database_error_without_cache_invalidation() -> None:
    service, redis, uow = make_message_service()
    current_user_id = uuid4()
    message_id = uuid4()
    source_message = make_message_record(chat_id=uuid4(), message_id=message_id, text="Forward me")
    source_message.message_type = MessageType.TEXT
    uow.messages.get_message_with_attachments_with_sender_and_reply.return_value = source_message
    uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden.return_value = SimpleNamespace()
    uow.chats.chats_exists_by_multiple_ids.return_value = [
        SimpleNamespace(id=uuid4(), chat_participants=[])
    ]
    uow.session.flush.side_effect = SQLAlchemyError("insert failed")

    with pytest.raises(DatabaseException, match="Database error, message not forwarded"):
        await service.forward_message(
            source_message.chat_id,
            current_user_id,
            [uuid4()],
            message_id,
        )

    redis.delete.assert_not_awaited()
