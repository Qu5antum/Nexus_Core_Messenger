from uuid import UUID
import logging
from fastapi.responses import FileResponse
from typing import Callable

from .helper import Helper
from src.exception_handlers.not_found_exception import NotFoundException
from .file_service import FileService
from src.transactions.unit_of_work import UnitOfWork

logger = logging.getLogger("attachment")


class MessageAttachmentService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]):
        self.uow_factory = uow_factory
        self.helper = Helper(self.uow_factory)
        self.file_service = FileService()

    async def get_attachments(self, chat_id: UUID, attachment_id: UUID, current_user_id: UUID) -> FileResponse:
        await self.helper.get_chat_or_404(chat_id)

        await self.helper.get_participant_or_403(current_user_id, chat_id)

        async with self.uow_factory() as uow:
            attachment = await uow.message_attachments.get_attachment(attachment_id=attachment_id)

            if not attachment:
                logger.warning(
                    "Attachment not found",
                    extra={"attachment_id": str(attachment_id)}
                )

                raise NotFoundException("Message attachment not found")

            if attachment.message.chat_id != chat_id:
                logger.warning(
                    "Message attachment not belong to this chat",
                    extra={
                        "attachment_id": str(attachment_id),
                        "chat_id": str(chat_id)
                    }
                )

                raise NotFoundException("Message attachment not found")

            file_path = attachment.file_key

        return FileResponse(
            path=file_path,
            media_type=attachment.mime_type,
            headers={
                "Content-Disposition": (
                    f'inline; filename="{attachment.file_name}"'
                )
            }
        )
