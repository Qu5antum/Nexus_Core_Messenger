import logging
from uuid import UUID
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
import json

from src.database.db import AsyncSession
from src.database.models import User
from src.repositories.chat_repository import ChatRepository
from src.repositories.chat_participant_repository import ChatParticipantRepository
from src.repositories.user_repository import UserRepository
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.api.schemas.chat_schema import ChatParticipantResponse
from .helper import Helper
from .file_service import FileService
from src.redis.redis_service import RedisService
from src.websocket.connectoin_manager import ConnectionManager

logger = logging.getLogger("chat_participant")


class ChatParticipantService:
	def __init__(self, sesison: AsyncSession, redis_service: RedisService, manager: ConnectionManager):
		self.session = sesison
		self.user_repo = UserRepository(session=self.session)
		self.chat_repo = ChatRepository(session=self.session)
		self.chat_participant_repo = ChatParticipantRepository(session=self.session)
		self.helper = Helper(session=self.session)
		self.file_service = FileService()
		self.redis = redis_service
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

	async def add_participant_to_group_chat(self, chat_id: UUID, phone_number: str, current_user_id: UUID) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
		
		if not chat.is_group:
			logger.warning(
				"Chat is private, not group chat",
				extra={"chat_id": str(chat_id)}
			)

			raise BadRequestException("Chat is not group, you can't add participant")

		await self.helper.get_owner_or_403(current_user_id, chat_id)
		
		user = await self.user_repo.get_user_by_phone_number(phone_number=phone_number)

		if not user:
			logger.warning(
				"User not found by id",
				extra={"phone_number": phone_number}
			)

			raise NotFoundException("User not found")

		if user.id == current_user_id:
			logger.warning(
				"User can't add yourself to chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(current_user_id)
				}
			)

			raise AccessDeniedException("User can't add yourself to chat")

		is_participant = await self.chat_participant_repo.check_is_participant_in_chat(user.id, chat_id)

		if is_participant:
			logger.warning(
				"User already participant of the chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(user.id)
				}
			)
			
			raise BadRequestException("User already in the chat, user id: %s", user.id)

		try:
			await self.chat_participant_repo.create(
				chat_id=chat_id,
				user_id=user.id
			)

			await self.session.commit()

			await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

			logger.info(f"Participant removed from redis cache, chat_id: {chat_id}")

			# fix this part, delete cache for all user participants in chat
			#await self.redis.delete(self._get_user_chats_cache_key(user_id))
			#await self.redis.delete(self._get_common_chats_of_user_cache_key(user_id))
			#logger.info(f"User chats removed from redis cache, user_id: {user.id}")

			logger.info(
				"New participant added to the chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(user.id)
				}
			)
	
			return {"detail": "New participant added to the chat"}

		except (SQLAlchemyError, IntegrityError) as e:
			await self.session.rollback()

			logger.error(
				f"Database error, new participant not created: {e}",
				exc_info=True,
				extra={"user_id": str(user.id)}
			)

			raise DatabaseException("Participant not added in chat")

	async def remove_participant_from_chat(self, chat_id: UUID, participant_id: UUID, current_user_id: UUID) -> dict[str, str]:
		chat = await self.helper.get_chat_or_404(chat_id)
	
		if not chat.is_group:
			logger.warning(
				"Chat is private, not group chat",
				extra={"chat_id": str(chat_id)}
			)

			raise BadRequestException("Chat is not group, you can't add participant")
		
		participant = await self.helper.get_participant_or_404(participant_id)

		await self.helper.get_owner_or_403(current_user_id, chat_id)

		try:
			await self.chat_participant_repo.delete(participant)

			await self.redis.delete(self._get_participants_chat_id_cache_key(chat.id))

			logger.info(f"Participant removed from redis cache, chat_id: {chat_id}")

			# fix this part, delete cache for all user participants in chat
			#await self.redis.delete(self._get_user_chats_cache_key(user_id))
			#await self.redis.delete(self._get_common_chats_of_user_cache_key(user_id))
			#logger.info(f"User chats removed from redis cache, user_id: {user_id}")
			
			logger.info(
				"User successfully removed from the chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(current_user_id)
				}
			)

			return {"detail": "User removed from the chat"}

		except (SQLAlchemyError, IntegrityError) as e:
			await self.session.rollback()

			logger.error(
				f"Database error, participant not removed: {e}",
				exc_info=True,
				extra={
					"chat_id": str(chat_id),
					"user_id": str(current_user_id)
				}
			)

			raise DatabaseException("Database error, pariticpant not removed") from e
			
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

		participants = await self.chat_participant_repo.get_participants(chat_id)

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
			expire_seconds=300,
		)

		logger.info(
			"Successful response of participants in chat",
			extra={"chat_id": str(chat_id)},
		)

		return self._attach_live_online_status(validated_participants)

	async def leave_chat(self, chat_id: UUID, current_user_id: UUID) -> dict[str, str]: 
		try:
			chat = await self.helper.get_chat_or_404(chat_id)

			participant = await self.helper.get_participant_or_403(current_user_id, chat_id)

			if chat.owner_id == current_user_id:
				chat_participants = await self.chat_participant_repo.get_participants(chat_id)

				if len(chat_participants) == 1:
					await self.chat_participant_repo.delete(participant)
					
					logger.info(
						"Owner deleted from chat",
						extra={
							"user_id": str(current_user_id),
							"chat_id": str(chat_id)
						}
					)

					if chat.chat_avatar_url:
						await self.file_service.delete_file(file_key=chat.chat_avatar_url)

					await self.chat_repo.delete(chat)

					# fix this part, delete cache for all user participants in chat
					await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))

					logger.info(f"Participant removed from redis cache, chat_id: {chat_id}")

					await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
					await self.redis.delete(self._get_common_chats_of_user_cache_key(current_user_id))

					logger.info(f"User chats removed from redis cache, user_id: {current_user_id}")

					logger.info(
						"Chat group is empty, chat deleted",
						extra={
							"user_id": str(current_user_id),
							"chat_id": str(chat_id)
						}
					)

					return {"detail": "User successfully leaved from chat"}

				logger.warning(
					"Owner can't leave chat if chat has participants",
					extra={
						"user_id": str(current_user_id),
						"chat_id": str(chat_id)
					}
				)

				raise BadRequestException("Owner can't leave chat, if chat has participants, make owner another user or remove every user from chat")

			else:
				await self.chat_participant_repo.delete(id=participant.id)

				logger.info(
					"Successfully removed from chat",
					extra={
						"user_id": str(current_user_id),
						"chat_id": str(chat_id)
					}
				)

				return {"detail": "User successfully leaved from chat"}

		except (SQLAlchemyError, IntegrityError) as e:
			await self.session.rollback()
			
			logger.error(
				f"Database error, participant not removed: {e}",
				exc_info=True,
				extra={
					"chat_id": str(chat_id),
					"user_id": str(current_user_id)
				}
			)

			raise DatabaseException("Database error, pariticpant not removed") from e