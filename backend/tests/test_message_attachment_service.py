from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.message_attachment_service import MessageAttachmentService


def make_message_attachment_service() -> tuple[
    MessageAttachmentService,
    MagicMock,
    MagicMock,
]:
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)
    uow.message_attachments = MagicMock()
    uow.message_attachments.get_attachment = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = MessageAttachmentService(uow_factory=uow_factory)
    service.helper.get_chat_or_404 = AsyncMock()
    service.helper.get_participant_or_403 = AsyncMock()
    return service, uow_factory, uow


def make_attachment(chat_id, file_path="uploads/photo.png") -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        message_id=uuid4(),
        file_name="photo.png",
        file_key=file_path,
        mime_type="image/png",
        size=1024,
        message=SimpleNamespace(chat_id=chat_id),
    )


@pytest.mark.asyncio
async def test_get_attachments_returns_inline_file_response_for_chat_participant() -> None:
    service, _, uow = make_message_attachment_service()
    chat_id = uuid4()
    attachment_id = uuid4()
    current_user_id = uuid4()
    attachment = make_attachment(chat_id, file_path="uploads/photo.png")
    uow.message_attachments.get_attachment.return_value = attachment

    result = await service.get_attachments(chat_id, attachment_id, current_user_id)

    assert str(result.path) == attachment.file_key
    assert result.media_type == "image/png"
    assert result.headers["content-disposition"] == (
        'inline; filename="photo.png"; filename*=UTF-8\'\'photo.png'
    )
    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.message_attachments.get_attachment.assert_awaited_once_with(
        attachment_id=attachment_id
    )


@pytest.mark.asyncio
async def test_get_attachments_raises_when_attachment_does_not_exist() -> None:
    service, _, uow = make_message_attachment_service()
    chat_id = uuid4()
    attachment_id = uuid4()
    current_user_id = uuid4()
    uow.message_attachments.get_attachment.return_value = None

    with pytest.raises(NotFoundException, match="Message attachment not found"):
        await service.get_attachments(chat_id, attachment_id, current_user_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow.message_attachments.get_attachment.assert_awaited_once_with(
        attachment_id=attachment_id
    )


@pytest.mark.asyncio
async def test_get_attachments_hides_attachment_from_another_chat() -> None:
    service, _, uow = make_message_attachment_service()
    requested_chat_id = uuid4()
    attachment_id = uuid4()
    current_user_id = uuid4()
    attachment = make_attachment(chat_id=uuid4())
    uow.message_attachments.get_attachment.return_value = attachment

    with pytest.raises(NotFoundException, match="Message attachment not found"):
        await service.get_attachments(
            requested_chat_id,
            attachment_id,
            current_user_id,
        )

    uow.message_attachments.get_attachment.assert_awaited_once_with(
        attachment_id=attachment_id
    )


@pytest.mark.asyncio
async def test_get_attachments_rejects_user_without_chat_membership() -> None:
    service, uow_factory, uow = make_message_attachment_service()
    chat_id = uuid4()
    attachment_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_participant_or_403.side_effect = AccessDeniedException(
        "User not participant in chat"
    )

    with pytest.raises(AccessDeniedException, match="User not participant in chat"):
        await service.get_attachments(chat_id, attachment_id, current_user_id)

    service.helper.get_chat_or_404.assert_awaited_once_with(chat_id)
    service.helper.get_participant_or_403.assert_awaited_once_with(
        current_user_id,
        chat_id,
    )
    uow_factory.assert_not_called()
    uow.message_attachments.get_attachment.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_attachments_stops_when_chat_does_not_exist() -> None:
    service, uow_factory, uow = make_message_attachment_service()
    chat_id = uuid4()
    attachment_id = uuid4()
    current_user_id = uuid4()
    service.helper.get_chat_or_404.side_effect = NotFoundException("Chat not found")

    with pytest.raises(NotFoundException, match="Chat not found"):
        await service.get_attachments(chat_id, attachment_id, current_user_id)

    service.helper.get_participant_or_403.assert_not_awaited()
    uow_factory.assert_not_called()
    uow.message_attachments.get_attachment.assert_not_awaited()
