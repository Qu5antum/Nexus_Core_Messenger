from pydantic import BaseModel, ConfigDict, Field
from uuid import UUID
from typing import Optional
from datetime import datetime

from .user_schema import UserOut, PreviewUserOut
from .message_attachment_schema import MessageAttachmentResponse


class MessageRequest(BaseModel):
	text: str | None = None


class ReplyMessagePreview(BaseModel):
	id: UUID
	chat_id: UUID
	sender_id: UUID
	sender: PreviewUserOut
	text: str | None = None
	attachments: Optional[list[MessageAttachmentResponse]] = None

	model_config = ConfigDict(from_attributes=True)


class MessageResponse(BaseModel):
	id: UUID
	chat_id: UUID
	sender_id: UUID
	text: str | None
	forwarded_from_message_id: UUID | None
	reply_to_message_id: Optional[UUID] = None
	reply_to_message: Optional[ReplyMessagePreview] = None
	sent_at: datetime
	edited_at: datetime | None
	sender: UserOut
	attachments: list[MessageAttachmentResponse]

	model_config = ConfigDict(from_attributes=True)


class MessageUpdate(BaseModel):
	text: Optional[str] = None


class ForwardMessageSchema(BaseModel):
    chat_ids: list[UUID]


class MessagesPaginatedRequest(BaseModel):
	limit: int = Field(default=50, ge=1, le=100)
	before_sent_at: datetime | None = None
	before_id: UUID | None = None
