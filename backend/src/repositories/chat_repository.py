from uuid import UUID
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from typing import Optional

from src.database.db import AsyncSession
from .base_repository import BaseRepository
from src.repositories.user_repository import UserRepository
from src.database.models import Chat, ChatParticipant, UserContact, User
from src.api.schemas.chat_schema import ChatResponse


class ChatRepository(BaseRepository):
	model = Chat

	def __init__(
        self,
        session: AsyncSession,
    ):
		super().__init__(session)
		self.user_repo = UserRepository(session=session)

	async def get_chat_by_owner_id(self, owner_id: UUID, chat_id: UUID) -> Optional[Chat]:
		result = await self.session.execute(
			select(self.model)
			.where(
				self.model.owner_id == owner_id,
				self.model.id == chat_id
			)
		)

		return result.scalar_one_or_none()

	async def get_chat_if_private_title_as_username(
		self,
		chat_id: UUID,
		current_user_id: UUID,
	) -> Optional[Chat]:
		result = await self.session.execute(
			select(self.model)
			.options(
				selectinload(self.model.chat_participants).selectinload(ChatParticipant.user)
			)
			.where(self.model.id == chat_id)
		)

		chat = result.scalar_one_or_none()
		
		if chat is None:
			return None

		if not chat.is_group:
			other_participant = next(
				(p for p in chat.chat_participants if p.user_id != current_user_id),
				None,
			)

			if other_participant is not None:
				contact_result = await self.session.execute(
					select(UserContact.alias).where(
						UserContact.owner_id == current_user_id,
						UserContact.contact_user_id == other_participant.user_id,
						UserContact.alias.is_not(None),
					)
				)

				alias = contact_result.scalar_one_or_none()
				cleaned_alias = alias.strip() if alias else ""

				username = (
					other_participant.user.username
					if other_participant.user and other_participant.user.username
					else None
				)

				if username is None and other_participant.user is None:
					username = await self.user_repo.get_username_by_user_id(
						other_participant.user_id
					)

				chat.title = cleaned_alias or username

		return chat

	async def get_chats_by_ids(self, chat_ids: list[UUID], current_user_id: UUID) -> list[Chat]:
		if not chat_ids:
			return []

		result = await self.session.execute(
			select(self.model)
			.options(
				selectinload(self.model.chat_participants).selectinload(ChatParticipant.user)
			)
			.where(self.model.id.in_(chat_ids))
		)

		chats = list(result.scalars().all())

		other_user_ids: set[UUID] = set()
		private_other_by_chat_id: dict[UUID, User] = {}

		for chat in chats:
			if not chat.is_group:
				other_participant = next(
					(p for p in chat.chat_participants if p.user_id != current_user_id),
					None,
				)

				if other_participant and other_participant.user:
					other_user_ids.add(other_participant.user_id)
					private_other_by_chat_id[chat.id] = other_participant.user

		alias_by_contact_user_id: dict[UUID, str] = {}

		if other_user_ids:
			contacts_result = await self.session.execute(
				select(UserContact.contact_user_id, UserContact.alias)
				.where(
					UserContact.owner_id == current_user_id,
					UserContact.contact_user_id.in_(other_user_ids),
					UserContact.alias.is_not(None),
				)
			)

			for contact_user_id, alias in contacts_result.all():
				if alias and alias.strip():
					alias_by_contact_user_id[contact_user_id] = alias.strip()

		for chat in chats:
			if not chat.is_group:
				other_user = private_other_by_chat_id.get(chat.id)
				if other_user:
					chat.title = alias_by_contact_user_id.get(other_user.id) or other_user.username

		return chats

	async def change_private_chat_avatar(self, chat_id: UUID, current_user_id: UUID) -> Optional[Chat]:
		result = await self.session.execute(
			select(self.model)
			.options(selectinload(self.model.chat_participants))
			.where(self.model.id==chat_id)
		)

		chat = result.scalar_one_or_none()

		if not chat.is_group:
			other_participant = next(
				p for p in chat.chat_participants
				if p.user_id != current_user_id
			)

			user_avatar_url = await self.user_repo.get_user_avatar_url_by_id(
				other_participant.user_id
			)

			chat.chat_avatar_url = user_avatar_url

		return chat

	async def get_users_common_chat_by_user_ids(self, user_id: UUID, current_user_id: UUID) -> list[Chat]:
		result = await self.session.execute(
			select(self.model)
			.join(self.model.chat_participants)
			.where(
				ChatParticipant.user_id.in_([user_id, current_user_id]),
				self.model.is_group.is_(True)
			)
			.having(
				func.count(func.distinct(ChatParticipant.user_id)) == 2
			)
			.group_by(self.model.id)
			.options(selectinload(self.model.chat_participants).options(selectinload(ChatParticipant.user)))
		)

		return result.scalars().all()

	async def chats_exists_by_multiple_ids(self, chat_ids: list[UUID], user_id: UUID) -> list[Chat]:
		stmt = (
			select(self.model)
			.options(
				selectinload(self.model.chat_participants).selectinload(ChatParticipant.user)
			)
			.join(self.model.chat_participants)
			.where(
				self.model.id.in_(chat_ids),
				ChatParticipant.user_id == user_id,
			)
			.distinct()
		)
		
		result = await self.session.execute(stmt)

		return result.scalars().all()

	async def get_chat_ids_by_user_id(self, user_id: UUID) -> list[UUID]:
		result = await self.session.execute(
			select(self.model.id)
			.join(self.model.chat_participants)
			.where(ChatParticipant.user_id == user_id)
		)

		return result.scalars().all()

	async def get_chat_with_participants(self, chat_id: UUID) -> Optional[Chat]:
		result = await self.session.execute(
			select(self.model)
			.options(selectinload(self.model.chat_participants))
			.where(self.model.id == chat_id)
		)
		
		return result.scalar_one_or_none()

	async def search_chats(self, chat_title: str, current_user_id: UUID) -> list[ChatResponse]:
		query = chat_title.strip().lower()

		stmt = (
			select(self.model)
			.options(
				selectinload(self.model.chat_participants).selectinload(ChatParticipant.user)
			)
			.join(self.model.chat_participants)
			.where(ChatParticipant.user_id == current_user_id)
			.distinct()
		)

		result = await self.session.execute(stmt)
		chats = list(result.scalars().all())

		other_user_ids: set[UUID] = set()
		private_other_by_chat_id: dict[UUID, User] = {}

		for chat in chats:
			if not chat.is_group:
				other = next(
					(p for p in chat.chat_participants if p.user_id != current_user_id),
					None,
				)

				if other and other.user:
					other_user_ids.add(other.user_id)
					private_other_by_chat_id[chat.id] = other.user

		alias_by_contact_user_id: dict[UUID, str] = {}

		if other_user_ids:
			contacts_result = await self.session.execute(
				select(UserContact.contact_user_id, UserContact.alias)
				.where(
					UserContact.owner_id == current_user_id,
					UserContact.contact_user_id.in_(other_user_ids),
					UserContact.alias.is_not(None),
				)
			)
			
			for contact_user_id, alias in contacts_result.all():
				if alias and alias.strip():
					alias_by_contact_user_id[contact_user_id] = alias.strip()

		items: list[ChatResponse] = []

		for chat in chats:
			if chat.is_group:
				resolved_title = chat.title or ""

				if query and query not in resolved_title.lower():
					continue

			else:
				other_user = private_other_by_chat_id.get(chat.id)

				if not other_user:
					continue

				alias = alias_by_contact_user_id.get(other_user.id)
				username = other_user.username or ""
				resolved_title = alias or username

				matches_alias = bool(alias and query in alias.lower())
				matches_username = bool(query in username.lower())

				if query and not (matches_alias or matches_username):
					continue

			items.append(
				ChatResponse.model_validate(chat).model_copy(
					update={"title": resolved_title}
				)
			)

		return items