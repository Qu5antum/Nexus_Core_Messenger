from uuid import UUID
from sqlalchemy import select, func, exists
from sqlalchemy.orm import selectinload
from typing import Optional

from .base_repository import BaseRepository
from src.database.models import ChatParticipant, Chat
from src.api.schemas.chat_schema import ChatParticipantResponse


class ChatParticipantRepository(BaseRepository):
	model = ChatParticipant

	async def get_private_chat_of_two_user(self, user_id: UUID, current_user_id: UUID) -> Optional[Chat]:
		participant_subquery = (
			select(self.model.chat_id)
			.where(
				self.model.user_id.in_([
					user_id,
					current_user_id
				])
			)
			.group_by(self.model.chat_id)
			.having(
				func.count(
					func.distinct(self.model.user_id)
				) == 2
			)
			.subquery()
		)

		result = await self.session.execute(
			select(Chat)
			.where(
				Chat.id.in_(
					select(
						participant_subquery.c.chat_id
					)
				),
				Chat.is_group.is_(False)
			)
			.options(selectinload(Chat.chat_participants))
		)

		return result.scalar_one_or_none()

	async def is_participant(self, user_id: UUID, chat_id: UUID) -> Optional[ChatParticipant]:
		result = await self.session.execute(
			select(self.model)
			.where(
				self.model.user_id == user_id,
				self.model.chat_id == chat_id
			)
		)

		return result.scalar_one_or_none()

	async def get_participants(self, chat_id: UUID) -> list[ChatParticipant]:
		result = await self.session.execute(
			select(self.model)
			.options(selectinload(self.model.user))
			.where(self.model.chat_id == chat_id)
		)

		return result.scalars().all()

	async def get_user_participant_in_chats(self, user_id: UUID) -> list[ChatParticipant]:
		result = await self.session.execute(
			select(self.model)
			.where(self.model.user_id == user_id)
		)

		return result.scalars().all()

	async def get_user_ids_by_chat_id(self, chat_id: UUID) -> list[UUID]:
		result = await self.session.execute(
			select(self.model.user_id)
			.where(self.model.chat_id == chat_id)
		)

		return list(result.scalars().all())

	async def check_is_participant_in_chat(self, user_id: UUID, chat_id: UUID) -> Optional[bool]:
		stmt = select(
			exists().where(
				self.model.user_id == user_id,
				self.model.chat_id == chat_id
			)
		)

		return await self.session.scalar(stmt)

	async def search_participants_in_chat(self, chat_id: UUID, username: str) -> list[ChatParticipantResponse]:
		query = username.strip().lower()

		stmt = (
			select(self.model)
			.options(selectinload(self.model.user))
			.join(self.model.user)
			.where(self.model.chat_id == chat_id)
		)

		result = await self.session.execute(stmt)
		participants = result.scalars().all()

		items: list[ChatParticipantResponse] = []

		for participant in participants:
			user_obj = participant.user
			resolved_username = (user_obj.username or "") if user_obj else ""

			if query and query not in resolved_username.lower():
				continue

			items.append(ChatParticipantResponse.model_validate(participant))

		return items
