from uuid import UUID
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from typing import Optional
from datetime import datetime

from .base_repository import BaseRepository
from src.database.models import Message, ChatParticipant


class MessageRepository(BaseRepository):
    model = Message

    async def get_all_messages_by_chat_id(self, chat_id: UUID, user_id: UUID) -> list[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(
                selectinload(self.model.sender),
                selectinload(self.model.attachments),
            )
            .join(
                ChatParticipant,
                (ChatParticipant.chat_id == self.model.chat_id)
                & (ChatParticipant.user_id == user_id),
            )
            .where(
                self.model.chat_id == chat_id,
                self.model.sent_at >= ChatParticipant.joined_at,
            )
            .order_by(self.model.sent_at.asc())
        )
        
        return result.scalars().all()

    async def search_message(self, message_text: str, chat_id: UUID) -> list[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(
                selectinload(self.model.attachments),
                selectinload(self.model.sender)
            )
            .where(
                self.model.chat_id == chat_id,
                self.model.text.ilike(f"%{message_text}%")
            )
        )

        return result.scalars().all()

    async def get_message_with_sender(self, message_id: UUID) -> Optional[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(
                selectinload(self.model.sender),
                selectinload(self.model.attachments)
            )
            .where(self.model.id == message_id)
        )

        return result.scalar_one_or_none()

    async def get_message_with_chat_id_sender_id(self, chat_id: UUID, sender_id: UUID, message_id: UUID) -> Optional[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(selectinload(self.model.attachments))
            .where(
                self.model.id==message_id,
                self.model.chat_id==chat_id,
                self.model.sender_id==sender_id
            )
        )

        return result.scalar_one_or_none()

    async def get_unread_messages_count_in_chat_of_user(self, chat_id: UUID, sender_id: UUID, last_read_at: datetime | None = None) -> int:
        query = (
            select(func.count(self.model.id))
            .join(
                ChatParticipant,
                (ChatParticipant.chat_id == self.model.chat_id)
                & (ChatParticipant.user_id == sender_id),
            )
            .where(
                self.model.chat_id == chat_id,
                self.model.sender_id != sender_id,
                self.model.sent_at >= ChatParticipant.joined_at,
            )
        )

        if last_read_at:
            query = query.where(self.model.sent_at > last_read_at)

        result = await self.session.execute(query)

        message_count = result.scalar_one_or_none()

        return message_count or 0

    async def get_message_by_user_id(self, user_id: UUID, message_id: UUID) -> Optional[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(selectinload(self.model.attachments))
            .where(
                self.model.sender_id == user_id,
                self.model.id == message_id
            )
        )

        return result.scalar_one_or_none()