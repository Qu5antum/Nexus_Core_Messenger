from uuid import UUID
from sqlalchemy import select, func, and_, or_
from sqlalchemy.orm import selectinload
from typing import Optional
from datetime import datetime

from .base_repository import BaseRepository
from src.database.models import Message, ChatParticipant


class MessageRepository(BaseRepository):
    model = Message

    async def get_all_messages_by_chat_id(
        self,
        chat_id: UUID,
        user_id: UUID,
        limit: int = 50,
        before_sent_at: datetime | None = None,
        before_id: UUID | None = None,
    ) -> list[Message]:
        conditions = [
            self.model.chat_id == chat_id,
            self.model.sent_at >= ChatParticipant.joined_at,
        ]

        if before_sent_at is not None:
            if before_id is not None:
                conditions.append(
                    or_(
                        self.model.sent_at < before_sent_at,
                        and_(
                            self.model.sent_at == before_sent_at,
                            self.model.id < before_id,
                        ),
                    )
                )
            else:
                conditions.append(self.model.sent_at < before_sent_at)

        stmt = (
            select(self.model)
            .options(
                selectinload(self.model.sender),
                selectinload(self.model.attachments),
                selectinload(self.model.reply_to_message).selectinload(self.model.sender)
            )
            .join(
                ChatParticipant,
                and_(
                    ChatParticipant.chat_id == self.model.chat_id,
                    ChatParticipant.user_id == user_id,
                ),
            )
            .where(*conditions)
            .order_by(self.model.sent_at.desc(), self.model.id.desc())
            .limit(limit)
        )

        result = await self.session.execute(stmt)
        rows = list(result.scalars().all())
        rows.reverse()  
        return rows

    async def search_message(self, message_text: str, chat_id: UUID) -> list[Message]:
        result = await self.session.execute(
            select(self.model)
            .options(
                selectinload(self.model.attachments),
                selectinload(self.model.sender),
                selectinload(self.model.reply_to_message).selectinload(self.model.sender),
                selectinload(self.model.reply_to_message).selectinload(self.model.attachments)
            )
            .where(
                self.model.chat_id == chat_id,
                self.model.text.ilike(f"%{message_text}%")
            )
        )

        return result.scalars().all()

    async def get_message_with_sender_attachments_reply(self, message_id: UUID) -> Optional[Message]:
        result = await self.session.execute(
            select(self.model)
            .execution_options(populate_existing=True)
            .options(
                selectinload(self.model.sender),
                selectinload(self.model.attachments),
                selectinload(self.model.reply_to_message).selectinload(self.model.sender),
                selectinload(self.model.reply_to_message).selectinload(self.model.attachments),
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
                ChatParticipant.left_at == None,
                ChatParticipant.is_hidden.is_(False),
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

    async def get_message_with_attachments_with_sender_and_reply(self, message_id: UUID) -> Optional[Message]:
        result = await self.session.execute(
            select(self.model)
            .execution_options(populate_existing=True)
            .options(
                selectinload(self.model.attachments),
                selectinload(self.model.sender),
                selectinload(self.model.reply_to_message)
            )
            .where(self.model.id == message_id)
        )
        
        return result.scalar_one_or_none()  
