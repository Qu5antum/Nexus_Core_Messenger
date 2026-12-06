from fastapi import APIRouter, Depends
from uuid import UUID
from typing import Callable

from src.services.message_attachment_service import MessageAttachmentService
from src.database.models import User, UserRole
from src.api.dependencies.require_role_dependency import require_roles
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory

message_attachment_route = APIRouter(
    prefix="/api",
    tags=["Attachment"]
)

async def get_message_attachment_service(uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory)):
    return MessageAttachmentService(uow_factory=uow_factory)


@message_attachment_route.get("/chat/{chat_id}/attachment/{attachment_id}", status_code=200)
async def get_attachment(
    chat_id: UUID, 
    attachment_id: UUID, 
    user: User = Depends(require_roles(UserRole.ADMIN, UserRole.USER)),
    message_attachment_service: MessageAttachmentService = Depends(get_message_attachment_service)
):
    return await message_attachment_service.get_attachments(chat_id=chat_id, attachment_id=attachment_id, current_user_id=user.id)