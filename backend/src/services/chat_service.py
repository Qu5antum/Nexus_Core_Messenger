import logging
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from uuid import UUID
from fastapi import UploadFile
from fastapi.responses import FileResponse
from pathlib import Path
import json
from datetime import datetime, timezone
from typing import Callable

from src.api.schemas.chat_schema import ChatCreate, ChatResponse, ChatUpdate, CommonChatResponse
from src.database.models import ChatRole
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.file_exception import FileNotFoundException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.forbidden_exception import ForbiddenException
from .helper import Helper
from .file_service import FileService
from src.redis.redis_service import RedisService
from src.publisher.chat_publisher import ChatPublisher
from src.transactions.unit_of_work import UnitOfWork
from src.core.config import settings

logger = logging.getLogger("chat")


class ChatService:
	def __init__(self, uow_factory: Callable[[], UnitOfWork], redis_service: RedisService):
		self.uow_factory = uow_factory
		self.helper = Helper(self.uow_factory)
		self.file_service = FileService()
		self.redis = redis_service
		self.chat_publisher = ChatPublisher(redis=self.redis)

	@staticmethod
	def _get_user_chats_cache_key(user_id: UUID) -> str:
		return f"chats:{user_id}"

	@staticmethod
	def _get_user_chat_by_id_cach_key(chat_id: UUID, user_id: UUID) -> str:
		return f"chat:{chat_id}:user:{user_id}"

	@staticmethod
	def _get_common_chats_of_user_cache_key(user_id: UUID) -> str:
		return f"common_chats:{user_id}"

	async def _get_chat_participant_or_403(
		self,
		user_id: UUID,
		chat_id: UUID,
	):
		async with self.uow_factory() as uow:
			participant = await uow.chat_participants.get_participant_by_user_id_chat_id(
				chat_id,
				user_id,
			)

		if not participant:
			logger.warning(
				"User not participant in chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(user_id),
				},
			)
			raise AccessDeniedException("User not participant in chat")

		if participant.left_at:
			logger.warning(
				"User is no longer an active participant of the chat",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(user_id),
					"left_at": participant.left_at.isoformat(),
				},
			)
			raise ForbiddenException("You have left or been removed from this chat")

		if participant.is_hidden:
			logger.warning(
				"Chat is hidden for user",
				extra={
					"chat_id": str(chat_id),
					"user_id": str(user_id),
				},
			)
			raise ForbiddenException("Chat is hidden")

		return participant

	async def create_private_chat(self, contact_id: UUID, current_user_id: UUID) -> ChatResponse:
		user_id: UUID | None = None
		try:
			async with self.uow_factory() as uow:
				user_id = await uow.user_contacts.get_user_id_by_contact_id(contact_id, current_user_id)

				if not user_id:
					logger.warning(
						"Contact not found for user, contact_id=%s, owner_id=%s",
						contact_id,
						current_user_id,
					)

					raise NotFoundException("Contact not found")
				
				if user_id == current_user_id:
					logger.warning(
						"User can't create private chat for yourself",
						extra={"user_id": str(current_user_id)},
					)

					raise BadRequestException("User can't create private chat for yourself")

				chat = await uow.chat_participants.get_private_chat_of_two_user(
					user_id=user_id,
					current_user_id=current_user_id,
				)

				if chat and not chat.is_group:
					chat = await uow.chats.get(id=chat.id)

					participant = await uow.chat_participants.get_participant_by_user_id_chat_id(
						chat.id,
						current_user_id,
					)

					if not participant:
						raise AccessDeniedException("User is not a participant of this chat")

					if participant.left_at is not None or participant.is_hidden:
						now = datetime.now(timezone.utc)
						participant.left_at = None
						participant.is_hidden = False
						participant.updated_at = now
						await uow.flush()
						await uow.commit()

						await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
						await self.redis.delete(self._get_common_chats_of_user_cache_key(current_user_id))

						logger.info(
							"Private chat restored for user",
							extra={"chat_id": str(chat.id), "user_id": str(current_user_id)},
						)

					return ChatResponse.model_validate(chat)

				new_private_chat = await uow.chats.create()

				await uow.chat_participants.create(
					chat_id=new_private_chat.id,
					user_id=current_user_id,
				)

				await uow.chat_participants.create(
					chat_id=new_private_chat.id,
					user_id=user_id,
				)

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
					f"Database Error: {e}",
					exc_info=True,
					extra={
						"to_user": str(user_id) if user_id else None,
						"current_user": str(current_user_id),
				},
			)
			
			raise DatabaseException("Database Error") from e

		for uid in (user_id, current_user_id):
			await self.redis.delete(self._get_user_chats_cache_key(uid))
			await self.redis.delete(self._get_common_chats_of_user_cache_key(uid))

			logger.info("Chats removed from redis cahce, user id: %s", uid)

		logger.info(
			"New chat created, and chat participants added",
			extra={
				"to_user": str(user_id),
				"current_user": str(current_user_id),
			},
		)

		return ChatResponse.model_validate(new_private_chat)

	async def create_group_chat(self, chat: ChatCreate, current_user_id: UUID, file: UploadFile | None = None) -> ChatResponse:
		file_key: str | None = None

		try:
			async with self.uow_factory() as uow:
				new_group_chat = await uow.chats.create(
					is_group=True,
					title=chat.title,
					description=chat.description,
				)

				if file:
					file_key = (
						await self.file_service.save_chat_avatar_file(
							chat_id=new_group_chat.id,
							file=file
						)
					)

					new_group_chat.chat_avatar_url = file_key

				await uow.chat_participants.create(
					chat_id=new_group_chat.id,
					user_id=current_user_id,
					role=ChatRole.OWNER
				)

				logger.info(
					"New participant added to chat",
					extra={"user_id": str(current_user_id)}
				)

				response = ChatResponse.model_validate(new_group_chat)

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
				f"Database error, chat not created: {e}",
				exc_info=True,
				extra={"user_id": str(current_user_id)}
			)

			if file_key:
				await self.file_service.delete_file(file_key=file_key)

			raise DatabaseException("Database error, chat not created") from e

		await self.redis.delete(self._get_user_chats_cache_key(current_user_id))
		await self.redis.delete(self._get_common_chats_of_user_cache_key(current_user_id))

		logger.info(f"User chats deleted from redis cache, user_id: {current_user_id}")

		logger.info(
			"New group chat created",
			extra={"user_id": str(current_user_id)}
		)

		return response

	async def update_chat(self, chat_id: UUID, chat_update: ChatUpdate, current_user_id: UUID,file: UploadFile | None = None) -> ChatResponse:
		chat = await self.helper.get_chat_or_404(chat_id)

		if not chat.is_group:
			logger.warning(
				"This chat is not group you can't edit it",
				extra={"chat_id": str(chat_id)},
			)
			raise BadRequestException("This chat is not group you can't edit it")

		await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

		old_avatar_url: str | None = None
		file_key: str | None = None

		try:
			async with self.uow_factory() as uow:
				chat_to_update = await uow.chats.get(chat_id)

				if not chat_to_update:
					logger.warning("Chat not found, chat id: %s", chat_id)
					
					raise NotFoundException("Chat not found")

				data = chat_update.model_dump(exclude_unset=True, exclude_none=True)

				if file:
					file_key = await self.file_service.save_chat_avatar_file(
						chat_id,
						file,
					)
					old_avatar_url = chat_to_update.chat_avatar_url
					chat_to_update.chat_avatar_url = file_key

				updated_chat = await uow.chats.update(
					chat_to_update,
					data,
				)

				user_ids = await uow.chat_participants.get_user_ids_by_chat_id(chat_id)
				response = ChatResponse.model_validate(updated_chat)

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
				f"Database error, chat not updated {e}",
				exc_info=True,
				extra={
					"chat_id": str(chat_id),
					"user_id": str(current_user_id),
				},
			)
			if file_key:
				await self.file_service.delete_file(file_key=file_key)

			raise DatabaseException("Chat not updated") from e

		if old_avatar_url and file_key and old_avatar_url != file_key:
			await self.file_service.delete_file(file_key=old_avatar_url)

		for user_id in user_ids:
			await self.redis.delete(self._get_user_chat_by_id_cach_key(chat_id, user_id))
			await self.redis.delete(self._get_user_chats_cache_key(user_id))
			await self.redis.delete(self._get_common_chats_of_user_cache_key(user_id))

			logger.info(
				"User chats deleted from redis cache, chat_id: %s, user_id: %s",
				chat_id,
					user_id,
				)

			await self.chat_publisher.publish_chat_update(chat_id, user_ids)

		logger.info("Chat update event pulished: %s", chat_id)

		logger.info(
			"Chat successfully updated",
			extra={
				"chat_id": str(chat_id),
				"user_id": str(current_user_id),
			},
		)

		return response

	# a temporary method for admins to delete chats; this will change later
	async def delete_chat_for_admin(self, chat_id: UUID) -> dict[str, str]:
		try:
			async with self.uow_factory() as uow:
				chat = await uow.chats.get(chat_id)
				if not chat:
					raise NotFoundException("Chat not found")

				user_ids = await uow.chat_participants.get_user_ids_by_chat_id(chat_id)
				avatar_url = chat.chat_avatar_url
				await uow.chats.delete(chat)

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
				"Database error, chat not deleted: %s",
				e,
				extra={"chat_id": str(chat_id)},
				exc_info=True,
			)
			raise DatabaseException("Chat not deleted") from e

		for user_id in user_ids:
			await self.redis.delete(self._get_user_chat_by_id_cach_key(chat_id, user_id))
			await self.redis.delete(self._get_user_chats_cache_key(user_id))
			await self.redis.delete(self._get_common_chats_of_user_cache_key(user_id))

		if avatar_url:
			await self.file_service.delete_file(file_key=avatar_url)

		logger.info("Chat deleted by admin: %s", chat_id)
		return {"detail": "Chat deleted"}

	async def get_chat_by_id(self, chat_id: UUID, current_user_id: UUID) -> ChatResponse:
		await self.helper.get_chat_or_404(chat_id)

		await self._get_chat_participant_or_403(current_user_id, chat_id)

		cache_key = self._get_user_chat_by_id_cach_key(chat_id, current_user_id)

		cached_data = await self.redis.get(cache_key)
		
		if cached_data:
			logger.info("Chat fetched from redis cache")
			
			return ChatResponse.model_validate(json.loads(cached_data))

		async with self.uow_factory() as uow:
			chat = await uow.chats.get_chat_if_private_title_as_username(
				chat_id,
				current_user_id
			)

			if not chat:
				logger.warning(
					"Chat not found",
					extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
				)

				raise NotFoundException("Chat not found")

			response = ChatResponse.model_validate(chat)

		await self.redis.set(
			cache_key,
			response.model_dump_json(),
			expire_seconds=settings.TTL_SECONDS_5_MINUTE,
		)

		logger.info(
			"Successful response",
			extra={"chat_id": str(chat_id)},
		)

		return response

	async def get_user_chats(self, current_user_id: UUID) -> list[ChatResponse]:
		cache_key = self._get_user_chats_cache_key(current_user_id)

		cached_data = await self.redis.get(cache_key)

		if cached_data:
			logger.info("Chats fetched from redis cache")

			return [
				ChatResponse.model_validate(item)
				for item in json.loads(cached_data)
			]

		async with self.uow_factory() as uow:
			chat_ids = await uow.chat_participants.get_user_participant_in_chats(current_user_id)

			chats = await uow.chats.get_chats_by_ids(chat_ids, current_user_id)

		serialized = [
			ChatResponse.model_validate(chat).model_dump(mode="json")
			for chat in chats
		]

		await self.redis.set(
			cache_key,
			json.dumps(serialized),
			expire_seconds=settings.TTL_SECONDS_5_MINUTE
		)

		logger.info(
			"Successful chat responses",
			extra={"user_id": str(current_user_id)}
		)

		return [
			ChatResponse.model_validate(chat)
			for chat in chats
		]

	async def get_chat_avatar_image(self, chat_id: UUID, user_id: UUID) -> FileResponse:
		chat = await self.helper.get_chat_or_404(chat_id)
		await self._get_chat_participant_or_403(user_id, chat_id)

		avatar_url = chat.chat_avatar_url

		if not chat.is_group:
			async with self.uow_factory() as uow:
				resolved_chat = await uow.chats.change_private_chat_avatar(
					chat_id=chat.id,
					current_user_id=user_id,
				)

				if resolved_chat:
					avatar_url = resolved_chat.chat_avatar_url

		if not avatar_url:
			logger.warning("Avatar file not found")
			raise FileNotFoundException("Avatar file not found")

		file_path = Path(avatar_url)

		if not file_path.is_file():
			logger.warning("Avatar file not found")
			raise FileNotFoundException("Avatar file not found")

		return FileResponse(
			path=file_path,
			media_type="image/*",
			headers={"Cache-Control": "no-store"},
		)

	async def get_users_common_groups(self, user_id: UUID, current_user_id: UUID) -> list[CommonChatResponse]:
		if user_id == current_user_id:
			logger.warning(
				"User can't get own common groups",
				extra={"user_id": str(current_user_id)}
			)

			raise BadRequestException("User can't get own common groups")

		cache_key = self._get_common_chats_of_user_cache_key(current_user_id)

		cached_data = await self.redis.get(cache_key)

		if cached_data:
			logger.info("Common chats fetched from Redis cache")

			return [
				CommonChatResponse.model_validate(item)
				for item in json.loads(cached_data)
			]

		async with self.uow_factory() as uow:
			chats = await uow.chats.get_users_common_chat_by_user_ids(user_id=user_id, current_user_id=current_user_id)

			serialized = [
				CommonChatResponse.model_validate(chat).model_dump(mode="json")
				for chat in chats
			]

		await self.redis.set(
			cache_key,
			json.dumps(serialized),
			expire_seconds=settings.TTL_SECONDS_5_MINUTE
		)

		logger.info("Successful response of common chat of users")

		return [
			CommonChatResponse.model_validate(chat)
			for chat in chats
		]

	async def mark_chat_as_read(self, chat_id: UUID, current_user_id: UUID) -> None:
		await self.helper.get_chat_or_404(chat_id)

		try:
			async with self.uow_factory() as uow:
				participant = await uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden(
					current_user_id,
					chat_id
				)
	
				if not participant:
					logger.warning(
						"User not participant in chat",
						extra={
							"chat_id": str(chat_id),
							"user_id": str(current_user_id)
						}
					)
	
					raise AccessDeniedException("User not participant in chat")
				
				participant.last_read_at = datetime.now(timezone.utc)

				await uow.session.flush()

		except (SQLAlchemyError, IntegrityError) as e:
			logger.error(
				f"Database error, chat not marked as read: {e}",
				exc_info=True,
				extra={"chat_id": str(chat_id), "user_id": str(current_user_id)},
			)

			raise DatabaseException("Database error, chat not marked as read") from e

		await self.chat_publisher.publish_chat_read(
			chat_id=chat_id,
			user_id=current_user_id,
			last_read_at=participant.last_read_at,
		)

		logger.info("Message published for mark message as read, chat id: %s", chat_id)

	async def get_unread_messages_count(self, chat_id: UUID, current_user_id: UUID) -> int:
		await self.helper.get_chat_or_404(chat_id)

		particpant = await self.helper.get_participant_or_403(current_user_id, chat_id)

		async with self.uow_factory() as uow:
			if not particpant.last_read_at:
				messages_count = await uow.messages.get_unread_messages_count_in_chat_of_user(
					chat_id=chat_id,
					sender_id=current_user_id
				)

				logger.info("Successful response of messages count, chat id: %s, user id: %s", chat_id, current_user_id)

				return messages_count

			messages_count = await uow.messages.get_unread_messages_count_in_chat_of_user(
				chat_id=chat_id, 
				sender_id=current_user_id, 
				last_read_at=particpant.last_read_at
			)

		logger.info("Successful response of messages count, chat id: %s, user id: %s", chat_id, current_user_id)

		return messages_count

	async def search_chat_by_title(self, chat_title: str, current_user_id: UUID) -> list[ChatResponse]:
		async with self.uow_factory() as uow:
			chats = await uow.chats.search_chats(chat_title, current_user_id)

		logger.info("Successful response of searching chat, user id: %s", current_user_id)

		return chats
