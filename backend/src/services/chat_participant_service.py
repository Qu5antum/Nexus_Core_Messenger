import logging
from uuid import UUID
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
import json
from typing import Callable
from datetime import datetime, timezone

from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.api.schemas.chat_schema import ChatParticipantResponse
from src.database.models import ChatRole
from src.enums.participant_role import ParticipantEnum
from .helper import Helper
from .file_service import FileService
from src.redis.redis_service import RedisService
from src.websocket.connectoin_manager import ConnectionManager
from src.transactions.unit_of_work import UnitOfWork
from src.publisher.chat_publisher import ChatPublisher
from src.core.config import settings
from src.auth.utils import verify_password

logger = logging.getLogger("chat_participant")


class ChatParticipantService:
	def __init__(self, uow_factory: Callable[[], UnitOfWork], redis_service: RedisService, manager: ConnectionManager):
		self.uow_factory = uow_factory
		self.helper = Helper(self.uow_factory)
		self.file_service = FileService()
		self.redis = redis_service
		self.chat_pub = ChatPublisher(redis=self.redis)
		self.manager = manager

	@staticmethod
	def _get_participants_chat_id_cache_key(chat_id: UUID) -> str:
		return f"participants:{chat_id}"

	@staticmethod
	def _get_user_chats_cache_key(user_id: UUID) -> str:
		return f"chats:{user_id}"

	@staticmethod
	def _get_common_chats_of_user_cache_key(user_id: UUID) -> str:
		return f"common_chats:{user_id}"

	@staticmethod
	def _get_user_chat_by_id_cache_key(chat_id: UUID, user_id: UUID) -> str:
		return f"chat:{chat_id}:user:{user_id}"

	@staticmethod
	def serialize_participant(participant, is_online: bool) -> dict:
		user = participant.user

		return {
			"id": str(participant.id),
			"chat_id": str(participant.chat_id),
			"user_id": str(user.id),
			"joined_at": participant.joined_at,
			"last_read_at": participant.last_read_at,
			"user": {
				"id": str(user.id),
				"username": user.username,
				"phone_number": user.phone_number,
				"avatar": getattr(user, "avatar", None),
				"last_seen_at": user.last_seen_at,
				"is_online": is_online,
			},
		}

	def _attach_live_online_status(
		self,
		items: list[ChatParticipantResponse],
	) -> list[ChatParticipantResponse]:
		for item in items:
			target_user = getattr(item, "user", None)

			target_id = getattr(target_user, "id", None) or getattr(item, "user_id", None)

			if target_user is not None and target_id is not None:
				target_user.is_online = self.manager.is_online(target_id)
				
		return items

	async def add_participant_to_group_chat(self, chat_id: UUID, contact_id: UUID, current_user_id: UUID) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)

		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})
			raise BadRequestException("Chat is not group, you can't add participant")

		await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		try:
			async with self.uow_factory() as uow:
				user_id = await uow.user_contacts.get_user_id_by_contact_id(contact_id, current_user_id)

				if not user_id:
					logger.warning("Contact not found, contact id: %s", contact_id)

					raise NotFoundException("Contact not found")

				if user_id == current_user_id:
					logger.warning(
						"User can't add yourself to chat",
						extra={"chat_id": str(chat_id), "user_id": str(current_user_id)}
					)

					raise AccessDeniedException("User can't add yourself to chat")

				participant = await uow.chat_participants.get_participant_by_user_id_chat_id(user_id, chat_id)

				if participant:
					if participant.left_at is None and not participant.is_hidden:
						logger.warning(
							"User already participant of the chat",
							extra={"chat_id": str(chat_id), "user_id": str(user_id)}
						)

						raise BadRequestException("User already in the chat")

					participant.left_at = None
					participant.is_hidden = False
					await uow.flush()

				else:
					await uow.chat_participants.create(chat_id=chat_id, user_id=user_id)

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
				f"Database error, new participant not created: {e}",
				exc_info=True,
				extra={"user_id": str(user_id)}
			)

			raise DatabaseException("Participant not added in chat") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

		logger.info(f"Participants removed from redis cache, chat id: {chat_id}")

		await self.redis.delete(self._get_user_chats_cache_key(user_id))
		await self.redis.delete(self._get_common_chats_of_user_cache_key(user_id))

		logger.info(f"User chats removed from redis cahce, user id: {user_id}")

		try:
			logger.info(
				"participant.add event published",
				extra={"chat_id": str(chat_id), "user_id": str(user_id)},
			)
			
			await self.chat_pub.publish_participant_add_to_the_chat(chat_id, user_id)
			
		except Exception:
			logger.exception(
				"Participant was added, but participant.add event could not be published",
				extra={"chat_id": str(chat_id), "user_id": str(user_id)},
			)

		logger.info(
			"New participant added to the chat",
			extra={"chat_id": str(chat_id), "user_id": str(user_id)}
		)

		return {"detail": "New participant added to the chat"}

	async def remove_participant_from_chat(
		self,
		chat_id: UUID,
		participant_id: UUID,
		current_user_id: UUID,
	) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)

		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})
			raise BadRequestException("Chat is not group, you can't remove participant")

		admin_participant = await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		if getattr(admin_participant, "id", None) == participant_id:
			logger.warning(
				"Participant can't remove himself from chat, chat id: %s, user id: %s",
				chat_id,
				current_user_id,
			)

			raise BadRequestException("Participant can't remove himself from chat")

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_id_chat_id(
					chat_id,
					participant_id,
				)

				if not participant:
					logger.warning(
						"Participant not found, chat id: %s, participant id: %s",
						chat_id,
						participant_id,
					)

					raise NotFoundException("Participant not found")

				if participant.user_id == current_user_id:
					raise BadRequestException("Participant can't remove himself from chat")

				if participant.role == ChatRole.OWNER:
					logger.warning(
						"Not possible to delete owner from chat, chat id: %s, user id: %s, participant id: %s",
						chat_id,
						current_user_id,
						participant_id,
					)

					raise AccessDeniedException("Not possible to delete owner from chat")

				if participant.left_at is not None:
					return {"detail": "User already removed from the chat"}

				removed_user_id = participant.user_id

				participant.left_at = datetime.now(timezone.utc)
				participant.role = ChatRole.MEMBER
				#participant.is_hidden = True

				await uow.flush()
				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				f"Database error, participant not removed: {e}",
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)
			raise DatabaseException("Database error, participant not removed") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))
		await self.redis.delete(self._get_user_chats_cache_key(removed_user_id))
		await self.redis.delete(self._get_common_chats_of_user_cache_key(removed_user_id))

		try:
			logger.info(
				"participant.remove event published",
				extra={"chat_id": str(chat_id), "user_id": str(removed_user_id)},
			)
			await self.chat_pub.publish_participant_remove_from_the_chat(chat_id, removed_user_id)
		except Exception:
			logger.exception(
				"Participant was removed, but participant.remove event could not be published",
				extra={"chat_id": str(chat_id), "user_id": str(removed_user_id)},
			)

		logger.info(
			"User successfully removed from the chat",
			extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
		)

		return {"detail": "User removed from the chat"}

	async def get_participants_chat(self, chat_id: UUID, current_user_id: UUID) -> list[ChatParticipantResponse]:
		cache_key = self._get_participants_chat_id_cache_key(chat_id)

		cached_data = await self.redis.get(cache_key)

		if cached_data:
			logger.info("Participants fetched from Redis cache")

			items = [
				ChatParticipantResponse.model_validate(item)
				for item in json.loads(cached_data)
			]

			return self._attach_live_online_status(items)

		await self.helper.get_chat_or_404(chat_id)
		await self.helper.get_participant_or_403(current_user_id, chat_id)

		async with self.uow_factory() as uow:
			participants = await uow.chat_participants.get_participants(chat_id, current_user_id)

		validated_participants = [
			ChatParticipantResponse.model_validate(participant, from_attributes=True)
			for participant in participants
		]

		serialized = [
			item.model_dump(mode="json") for item in validated_participants
		]
		await self.redis.set(
			cache_key,
			json.dumps(serialized),
			expire_seconds=settings.TTL_SECONDS_5_MINUTE,
		)

		logger.info(
			"Successful response of participants in chat",
			extra={"chat_id": str(chat_id)},
		)

		return self._attach_live_online_status(validated_participants)

	async def leave_chat(self, chat_id: UUID, current_user_id: UUID) -> dict[str, str]:
		try:
			async with self.uow_factory() as uow:
				await self.helper.get_chat_or_404(chat_id)

				participant = await uow.chat_participants.get_participant_by_user_id_chat_id(
					chat_id,
					current_user_id,
				)

				if not participant:
					raise NotFoundException("Participant not found")

				if participant.left_at is not None:
					return {"detail": "User already left the chat"}

				if participant.role == ChatRole.OWNER:
					has_another_owner = await uow.chat_participants.has_other_owner(
						chat_id=chat_id,
						exclude_user_id=current_user_id,
					)

					if not has_another_owner:
						logger.warning(
							"Owner can't leave chat without another owner, chat_id=%s, user_id=%s",
							chat_id,
							current_user_id,
						)

						raise BadRequestException("Owner can't leave chat, make another user owner or delete chat")

				participant.left_at = datetime.now(timezone.utc)
				participant.is_hidden = True
				participant.role = ChatRole.MEMBER

				await uow.flush()
				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, participant not removed: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, participant not removed") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))
		await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
		await self.redis.delete(self._get_common_chats_of_user_cache_key(current_user_id))

		try:
			logger.info(
				"participant.leave event published",
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			await self.chat_pub.publish_participant_leave_from_chat(chat_id, current_user_id)

		except Exception:
			logger.exception(
				"Participant left, but participant.leave event could not be published",
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

		logger.info(
			"User successfully left the chat",
			extra={"user_id": str(current_user_id), "chat_id": str(chat_id)},
		)

		return {"detail": "User successfully left the chat"}

	async def search_participant_in_chats_by_username(self, chat_id: UUID, current_user_id: UUID, query: str) -> list[ChatParticipantResponse]:
		chat = await self.helper.get_chat_or_404(chat_id)
		await self.helper.get_participant_or_403(current_user_id, chat_id)

		if not chat.is_group:
			logger.warning("Chat is not group, cannot search participants, chat id: %s", chat_id)

			raise BadRequestException("Chat is not group, cannot search participants")

		async with self.uow_factory() as uow:
			participants = await uow.chat_participants.search_participants_in_chat(chat_id, query, current_user_id)

		logger.info("Successful response of participants in chat, chat id: %s", chat_id)

		return participants

	async def hide_chat(self, chat_id: UUID, current_user_id: UUID) -> dict[str, str]:
		await self.helper.get_chat_or_404(chat_id)

		change: bool = False

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_user_id_chat_id(chat_id, current_user_id)

				if not participant:
					logger.warning(
						"User not participant in chat or chat is hidden, chat id: %s, user id: %s",
						chat_id,
						current_user_id
					)

					raise AccessDeniedException("User not participant in chat or chat is hidden")

				if not participant.is_hidden:
					participant.is_hidden = True
					await uow.commit()
					change = True

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while hidding chat: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while hidding chat") from e
		
		if change:
			await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
			await self.redis.delete(self._get_user_chat_by_id_cache_key(chat_id, current_user_id))

		logger.info("Chat removed from redis cache key, chat id: %s, user id: %s", chat_id, current_user_id)

		logger.info(
			"Chat successfully hided, chat id: %s, user id: %s",
			chat_id,
			current_user_id
		)

		return {"detail": "Chat successfully hided"}

	async def restore_chat(self, chat_id: UUID, current_user_id: UUID) -> dict[str, str]:
		await self.helper.get_chat_or_404(chat_id)

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_user_id_chat_id(chat_id, current_user_id)

				if not participant or participant.left_at is not None:
					logger.warning(
						"User not participant in chat, chat id: %s, user id: %s",
						chat_id,
						current_user_id
					)

					raise AccessDeniedException("User not participant in chat")

				if not participant.is_hidden:
					logger.warning(
						"Chat already restored, chat id: %s, user id: %s",
						chat_id,
						current_user_id
					)

					raise BadRequestException("Chat already restored")

				participant.is_hidden = False

				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while restoring chat: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while restoring chat") from e

		await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
		await self.redis.delete(self._get_user_chat_by_id_cache_key(chat_id, current_user_id))

		logger.info("Chat removed from redis cache key, chat id: %s, user id: %s", chat_id, current_user_id)

		logger.info(
			"Chat successfully restored, chat id: %s, user id: %s",
			chat_id,
			current_user_id
		)

		return {"detail": "Chat successfully restored"}

	async def mute_participant_in_chat(self, chat_id: UUID, current_user_id: UUID, participant_id: UUID, muted_until: datetime) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
				
		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})

			raise BadRequestException("Chat is not group, you can't mute participants")

		await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_id_with_left_at_none(participant_id, chat_id)

				if not participant:
					logger.warning(
						"User not participant in chat, chat id: %s, participant id: %s",
						chat_id,
						participant_id
					)

					raise NotFoundException("User not participant in chat")

				if participant.user_id == current_user_id:
					raise BadRequestException("User can't mute himself in chat")

				if participant.role in (ChatRole.ADMIN, ChatRole.OWNER):
					logger.warning(
						"Participant can't mute Admin or Owner of the chat, chat id: %s, participant id: %s",
						chat_id,
						participant_id
					)

					raise AccessDeniedException("Participant can't mute Admin or Owner of the chat")
				
				participant.muted_until = muted_until
				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while muting participant: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while muting participant") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

		logger.info(
			"Chat participant cache key removed from redis cache, chat id: %s",
			chat_id
		)

		logger.info(
			"Participant successfully muted in chat, chat id: %s, user id: %s, participant id: %s, muted until: %s",
			chat_id,
			current_user_id,
			participant_id,
			muted_until.isoformat()
		)

		return {"detail": "Successfully muted participant in chat"}

	async def mute_all_members_in_chat(self, chat_id: UUID, current_user_id: UUID, muted_until: datetime) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
				
		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})

			raise BadRequestException("Chat is not group, you can't mute participants")

		await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		try:
			async with self.uow_factory() as uow:
				participants = await uow.chat_participants.get_all_members_in_chat(chat_id)

				for participant in participants:
					participant.muted_until = muted_until

				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while muting all member participants: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while muting all member participants") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))
		
		logger.info(
			"Chat participant cache key removed from redis cache, chat id: %s",
			chat_id
		)

		logger.info(
			"All member participant successfully muted in chat, chat id: %s, user id: %s, muted until: %s",
			chat_id,
			current_user_id,
			muted_until.isoformat()
		)

		return {"detail": "Successfully muted participant in chat"}

	async def set_role_to_participant_in_chat(self, chat_id: UUID, current_user_id: UUID, participant_id: UUID, role: ParticipantEnum) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
						
		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})

			raise BadRequestException("Chat is not group, you can't set role")

		await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		target_role = role.to_chat_role()

		if target_role == ChatRole.OWNER:
			raise BadRequestException("Cannot assign Owner role via set_role")

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_id_with_left_at_none(participant_id, chat_id)
				
				if not participant:
					logger.warning(
						"User not participant in chat, chat id: %s, participant id: %s",
						chat_id,
						participant_id
					)

					raise NotFoundException("User not participant in chat")

				if participant.user_id == current_user_id:
					raise BadRequestException("User can't set role himself in chat")

				if participant.role == ChatRole.OWNER:
					logger.warning(
						"Participant with Owner role can't be changed, chat id: %s, participant id: %s",
						chat_id,
						participant_id
					)

					raise AccessDeniedException("Participant with Owner role can't be changed")

				if participant.role == target_role:
					logger.warning(
						"Participant already has this role, chat id: %s, participant id: %s",
						chat_id, 
						participant_id
					)

					raise BadRequestException("Participant already has this role")

				participant.role = target_role

				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while seting role to pariticipant: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while seting role to pariticipant") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

		logger.info(
			"Chat participant cache key removed from redis cache, chat id: %s",
			chat_id
		)

		logger.info(
			"Participant role seted successfully in chat, chat id: %s, user id: %s",
			chat_id,
			current_user_id,
		)

		return {"detail": "Successfully seted role for participant in chat"}

	async def transfer_ownership_to_participant(self, chat_id: UUID, current_user_id: UUID, participant_id: UUID, password: str) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
								
		if not chat.is_group:
			logger.warning("Chat is private, not group chat", extra={"chat_id": str(chat_id)})

			raise BadRequestException("Chat is not group, you can't set role")

		try:
			async with self.uow_factory() as uow:
				current_owner = await uow.chat_participants.get_chat_participant_owner_by_chat_user_id(chat_id, current_user_id)

				if not current_owner or current_owner.left_at is not None:
					logger.warning(
						"Access denied owner not found, chat id: %s, user id: %s",
						chat_id,
						current_user_id
					)

					raise AccessDeniedException("Permission denied")

				user = await uow.users.get(current_user_id)

				if not user or not verify_password(password, user.password):
					logger.warning(
						"Invalid password during ownership transfer, chat_id=%s, user_id=%s",
						chat_id,
						current_user_id
					)

					raise AccessDeniedException("Invalid password")


				target_participant = await uow.chat_participants.get_participant_by_id_with_left_at_none(participant_id, chat_id)

				if not target_participant:
					logger.warning(
						"User not participant in chat, chat id: %s, participant id: %s",
						chat_id,
						participant_id
					)

					raise NotFoundException("User not participant in chat")

				if target_participant.user_id == current_user_id:
					raise BadRequestException("User can't set role himself in chat")

				current_owner.role = ChatRole.ADMIN
				target_participant.role = ChatRole.OWNER

				await uow.commit()

		except (IntegrityError, SQLAlchemyError) as e:
			logger.error(
				"Database error, while seting role to pariticipant: %s",
				e,
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, while seting role to pariticipant") from e

		await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

		logger.info(
			"Chat participant cache key removed from redis cache, chat id: %s",
			chat_id
		)

		logger.info(
			"Participant role owner seted successfully in chat, chat id: %s, user id: %s",
			chat_id,
			current_user_id,
		)

		return {"detail": "Successfully seted role owner for participant in chat"}
	