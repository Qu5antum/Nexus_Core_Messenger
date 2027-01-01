from uuid import UUID
import logging
from typing import Optional, Callable
from datetime import datetime, timezone

from src.database.models import Chat, ChatParticipant, Message, User, UserContact
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.transactions.unit_of_work import UnitOfWork

logger = logging.getLogger("helper")


class Helper:
	def __init__(self, uow_factory: Callable[[], UnitOfWork]):
		self.uow_factory = uow_factory

	@staticmethod
	def check_is_muted(muted_until: datetime | None) -> bool:
		if muted_until is None:
			return False

		if muted_until.tzinfo is None:
			muted_until = muted_until.replace(tzinfo=timezone.utc)

		return muted_until > datetime.now(timezone.utc)

	async def get_chat_or_404(self, chat_id: UUID) -> Optional[Chat]:
		async with self.uow_factory() as uow:
			chat = await uow.chats.get(chat_id)

			if not chat:
				logger.warning(
					"Chat not found",
					extra={"chat_id": str(chat_id)}
				)

				raise NotFoundException("Chat not found")

			return chat

	async def get_owner_admin_or_403(self, current_user_id: UUID, chat_id: UUID) -> Optional[ChatParticipant]:
		async with self.uow_factory() as uow:
			is_owner = await uow.chat_participants.get_chat_participant_id_owner_or_admin_by_user_id_chat_id(chat_id, current_user_id)
			
			if not is_owner:
				logger.warning(
					"Permision denied for this group chat",
					extra={
						"chat_id": str(chat_id),
						"user_id": str(current_user_id)
					}
				)

				raise AccessDeniedException("Permision denied for this group chat")

			return is_owner

	async def get_owner_or_403(self, current_user_id: UUID, chat_id: UUID) -> Optional[ChatParticipant]:
		async with self.uow_factory() as uow:
			owner = await uow.chat_participants.get_chat_pariticipant_owner_by_chat_user_id(chat_id, current_user_id)

			if not owner:
				logger.warning(
					"Permission denied for this group chat, chat id: %s, user id: %s",
					chat_id,
					current_user_id
				)

				raise AccessDeniedException("Permision denied for this group chat")

		return owner

	async def get_participant_or_403(self, user_id: UUID, chat_id: UUID) -> Optional[ChatParticipant]:
		async with self.uow_factory() as uow:
			participant = await uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_None_and_not_hidden(
				user_id,
				chat_id
			)

			if not participant:
				logger.warning(
					"User not participant in chat",
					extra={
						"chat_id": str(chat_id),
						"user_id": str(user_id)
					}
				)

				raise AccessDeniedException("User not participant in chat")

			return participant

	async def get_participant_or_404(self, participant_id: UUID) -> Optional[ChatParticipant]:
		async with self.uow_factory() as uow:
			participant = await uow.chat_participants.get(participant_id)

			if not participant:
				logger.warning(
					"Participant not found",
					extra={"participant_id": str(participant_id)}
				)

				raise NotFoundException("Participant not found")

			return participant

	async def get_message_or_404(self, message_id: UUID) -> Optional[Message]:
		async with self.uow_factory() as uow:
			message = await uow.messages.get(message_id)

			if not message:
				logger.warning(
					"Message not found",
					extra={"message_id": str(message_id)}
				)

				raise NotFoundException("Message not found")

			return message

	async def get_user_obj_or_404(self, user_id: UUID) -> Optional[User]:
		async with self.uow_factory() as uow:
			user = await uow.users.get_obj(id=user_id)

			if not user:
				logger.warning(
					"User not found",
					extra={"user_id": str(user_id)}
				)

				raise NotFoundException("User not found")

			return user

	async def get_user_contact_or_404(self, contact_id: UUID) -> Optional[UserContact]:
		async with self.uow_factory() as uow:
			user_contact = await uow.user_contacts.get(contact_id)

			if not user_contact:
				logger.warning("User contact not found: %s", contact_id)

				raise NotFoundException("User contact not found")

		return user_contact
	