from uuid import UUID
import uuid
import logging
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from fastapi import UploadFile
from datetime import datetime, timezone
import json

from src.database.db import AsyncSession
from src.database.models import MessageType, Message, MessageAttachment
from src.repositories.message_repository import MessageRepository
from src.api.schemas.message_schema import MessageRequest, MessageResponse, MessageUpdate
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from .helper import Helper
from src.publisher.chat_publisher import ChatPublisher
from src.redis.redis_service import RedisService
from src.repositories.message_attachment_repository import MessageAttachmentRepository
from .file_service import FileService
from .message_attachment_service import MessageAttachmentService
from src.repositories.chat_repository import ChatRepository
from src.repositories.chat_participant_repository import ChatParticipantRepository

logger = logging.getLogger("message")


class MessageService:
    def __init__(self, session: AsyncSession, redis_service: RedisService):
        self.session = session
        self.message_repo = MessageRepository(session=self.session)
        self.helper = Helper(session=self.session)
        self.redis = redis_service
        self.chat_pub = ChatPublisher(redis=self.redis)
        self.attachment_repo = MessageAttachmentRepository(session=self.session)
        self.file_service = FileService()
        self.attachment_service = MessageAttachmentService(session=self.session)
        self.chat_repo = ChatRepository(session=self.session)
        self.participant_repo = ChatParticipantRepository(session=self.session)

    @staticmethod
    def _get_messages_by_chat_cache_key(user_id: UUID, chat_id: UUID) -> str:
        return f"chat:{chat_id}:user:{user_id}:messages"

    @staticmethod
    def _get_message_by_id_cache_key(message_id: UUID) -> str:
        return f"message:{message_id}"

    @staticmethod
    def _get_message_type(content_type: str | None) -> MessageType:
        if not content_type:
            return MessageType.FILE

        if content_type.startswith("image/"):
            return MessageType.IMAGE

        if content_type.startswith("video/"):
            return MessageType.VIDEO

        if content_type.startswith("audio/"):
            return MessageType.VOICE

        return MessageType.FILE

    async def send_message(self, chat_id: UUID, sender_id: UUID, message_create: MessageRequest, file: UploadFile | None = None) -> MessageResponse:
        await self.helper.get_chat_or_404(chat_id)

        await self.helper.get_participant_or_403(
            sender_id,
            chat_id
        )

        if not message_create and not file:
            raise ValueError(
                "Message must contain text or file"
            )

        message_type = MessageType.TEXT

        file_key: str | None = None

        if file:
            message_type = self._get_message_type(
                file.content_type
            )

        try:
            new_message = await self.message_repo.create(
                text=message_create.text if message_create else None,
                sender_id=sender_id,
                chat_id=chat_id,
                message_type=message_type
            )

            if file:
                attachment_id = uuid.uuid4()

                file_key, size = (
                    await self.file_service.save_message_file(
                        chat_id=chat_id,
                        attachment_id=attachment_id,
                        file=file,
                        message_type=message_type.value
                    )
                )

                await self.attachment_repo.create(
                    id=attachment_id,
                    message_id=new_message.id,
                    file_name=file.filename,
                    file_key=file_key,
                    mime_type=file.content_type,
                    size=size,
                )

            await self.session.commit()
            
            message = await self.message_repo.get_message_with_sender(new_message.id)

            if not message:
                logger.error(
                    "Created message not found after commit",
                    extra={
                        "message_id": str(new_message.id),
                        "chat_id": str(chat_id),
                    },
                )

                raise NotFoundException("Created message not found")

            message_response = MessageResponse.model_validate(message)
            await self.chat_pub.publish_message_created(message=message_response)

            logger.info(
                "Message published to redis",
                extra={
                    "chat_id": str(chat_id),
                    "message_id": str(new_message.id)
                }
            )

            chat = await self.chat_repo.get_chat_with_participants(chat_id)
                    
            if chat:
                for participant in chat.chat_participants:
                    await self.redis.delete(self._get_messages_by_chat_cache_key(participant.user_id, chat_id))

                    logger.info(
                        "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                        chat_id,
                        participant.user_id,
                    )

            logger.info(
                "Message added to database, Message successful response",
                extra={
                    "chat_id": str(chat_id),
                    "sender_id": str(sender_id)
                }
            )

            return message_response

        except (SQLAlchemyError, IntegrityError) as e:
            await self.session.rollback()

            logger.error(
                f"Message not added, database error: {e}",
                exc_info=True,
                extra={
                    "chat_id": str(chat_id),
                    "sender_id": str(sender_id)
                }
            )

            if file_key:
                await self.file_service.delete_file(file_key=file_key)

            raise DatabaseException("Message not added") from e


    async def edit_message(self, chat_id: UUID, message_id: UUID, sender_id: UUID, message_update: MessageUpdate) -> MessageResponse:
        await self.helper.get_chat_or_404(chat_id)
        await self.helper.get_participant_or_403(sender_id, chat_id)

        message = await self.message_repo.get_message_with_chat_id_sender_id(chat_id=chat_id, sender_id=sender_id, message_id=message_id)

        if not message:
            logger.warning(
                "Message not found",
                extra={
                    "message_id": str(message_id),
                    "chat_id": str(chat_id),
                }
            )

            raise NotFoundException("Message not found")

        try:
            data = message_update.model_dump(exclude_unset=True)

            if data:
                message.edited_at = datetime.now(timezone.utc)

            await self.message_repo.update(
                message,
                data
            )

            updated_message = await self.message_repo.get_message_with_sender(message_id)
            
            if not updated_message:
                raise NotFoundException("Updated message not found")

            message_response = MessageResponse.model_validate(updated_message)
            await self.chat_pub.publish_message_updated(message=message_response)

            logger.info(
                "Message published to redis",
                extra={
                    "chat_id": str(chat_id),
                    "message_id": str(updated_message.id)
                }
            )
            
            chat = await self.chat_repo.get_chat_with_participants(chat_id)
                    
            if chat:
                for participant in chat.chat_participants:
                    await self.redis.delete(self._get_messages_by_chat_cache_key(participant.user_id, chat_id))
    
                    logger.info(
                        "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                        chat_id,
                        participant.user_id,
                    )

            await self.redis.delete(self._get_message_by_id_cache_key(message_id))

            logger.info(f"Message removed from redis cache, message_id: {message_id}")

            logger.info(
                "Message updated",
                extra={
                    "message_id": str(message_id),
                    "user_id": str(sender_id)
                }
            )
    
            return message_response

        except (SQLAlchemyError, IntegrityError) as e:
            await self.session.rollback()

            logger.error(
                f"Message not updated, Database error: {e}",
                exc_info=True,
                extra={
                    "message_id": str(message_id),
                    "user_id": str(sender_id)
                }
            )

            raise DatabaseException("Message not updated") from e

    async def delete_message(self, chat_id: UUID, message_id: UUID, sender_id: UUID) -> dict[str, str]:
        await self.helper.get_chat_or_404(chat_id)
        await self.helper.get_participant_or_403(sender_id, chat_id)

        message = await self.message_repo.get_message_with_chat_id_sender_id(
            chat_id=chat_id,
            sender_id=sender_id,
            message_id=message_id,
        )

        if not message:
            logger.warning(
                "Message not found",
                extra={
                    "chat_id": str(chat_id),
                    "message_id": str(message_id),
                    "sender_id": str(sender_id),
                },
            )

            raise NotFoundException("Message not found")

        attachments = await self.attachment_repo.get_attachments_by_message_id(message_id=message_id)
        file_keys = {att.file_key for att in attachments if att.file_key}

        try:
            await self.message_repo.delete(message)

            await self.chat_pub.publish_message_deleted(
                chat_id=chat_id,
                message_id=message_id,
            )

            logger.info(
                "Message published to redis",
                extra={
                    "chat_id": str(chat_id),
                    "message_id": str(message.id)
                }
            )

        except (SQLAlchemyError, IntegrityError) as e:
            await self.session.rollback()

            logger.error(
                f"Database error, message not deleted: {e}",
                exc_info=True,
                extra={
                    "chat_id": str(chat_id),
                    "sender_id": str(sender_id),
                    "message_id": str(message_id),
                },
            )

            raise DatabaseException("Database error, message not deleted") from e

        for file_key in file_keys:
            remaining_count = await self.attachment_repo.count_attachments_that_has_same_file_key(file_key)

            if remaining_count == 0:
                try:
                    await self.file_service.delete_file(file_key=file_key)
                    logger.info(f"File in attachment deleted, file key: {file_key}")

                except Exception as e:
                    logger.warning(f"Failed to delete file from storage, file_key={file_key}: {e}")

        chat = await self.chat_repo.get_chat_with_participants(chat_id)

        if chat:
            for participant in chat.chat_participants:
                await self.redis.delete(self._get_messages_by_chat_cache_key(participant.user_id, chat_id))

                logger.info(
                    "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                    chat_id,
                    participant.user_id,
                )

        await self.redis.delete(self._get_message_by_id_cache_key(message_id))
        logger.info(f"Message removed from redis cache, message_id: {message_id}")

        logger.info(
            "Message successfully deleted",
            extra={
                "message_id": str(message_id),
                "user_id": str(sender_id),
            },
        )

        return {"detail": "Message deleted"}

    async def get_messages_in_chat(self, current_user_id: UUID, chat_id: UUID) -> list[MessageResponse]:
        cache_key = self._get_messages_by_chat_cache_key(current_user_id, chat_id)

        cached_data = await self.redis.get(cache_key)

        if cached_data:
            logger.info("Messages fetched from Redis cache")

            return [
                MessageResponse.model_validate(item)
                for item in json.loads(cached_data)
            ]

        await self.helper.get_chat_or_404(chat_id)

        await self.helper.get_participant_or_403(current_user_id, chat_id)

        messages = await self.message_repo.get_all_messages_by_chat_id(chat_id, current_user_id)

        logger.info(
            "Successfull response messages",
            extra={"chat_id": str(chat_id)}
        )

        serialized = [
            MessageResponse.model_validate(message).model_dump(mode="json")
            for message in messages
        ]

        await self.redis.set(
            cache_key,
            json.dumps(serialized),
            expire_seconds=300
        )

        return [
            MessageResponse.model_validate(message)
            for message in messages
        ]

    async def get_message_by_id(self, message_id: UUID, current_user_id: UUID) -> MessageResponse:
        cache_key = self._get_message_by_id_cache_key(message_id)

        cached_data = await self.redis.get(cache_key)

        if not cached_data:
            logger.info(f"Message fetched from redis cache, message_id: {message_id}")

            validated_data = MessageResponse.model_validate(cached_data)

            message = await self.helper.get_message_or_404(validated_data.id)

            await self.helper.get_participant_or_403(
                current_user_id,
                validated_data.id
            )

            return message

        message = await self.helper.get_message_or_404(message_id)

        await self.helper.get_participant_or_403(
            current_user_id,
            message.chat_id
        )

        response = MessageResponse.model_validate(message)

        await self.redis.set(
            cache_key,
            response.model_dump_json(),
            expire_seconds=300
        )

        logger.info(
            "Successfull response of message",
            extra={
                "message_id": str(message_id),
                "user_id": str(message_id)
            }
        )

        return message

    async def search_messages(self, message_text: str, chat_id: UUID, current_user_id: UUID) -> list[MessageResponse]:
        await self.helper.get_chat_or_404(chat_id)

        await self.helper.get_participant_or_403(
            current_user_id,
            chat_id
        )

        messages = await self.message_repo.search_message(message_text, chat_id)

        logger.info(
            "Messages response",
            extra={"chat_id": str(chat_id)}
        )

        return messages

    async def forward_message(self, current_user_id: UUID, chat_ids: list[UUID], message_id: UUID) -> str:
        unique_chat_ids = list(set(chat_ids))

        message = await self.message_repo.get_message_by_user_id(
            user_id=current_user_id, 
            message_id=message_id
        )

        if not message:
            logger.warning(
                "Message not found",
                extra={
                    "user_id": str(current_user_id),
                    "message_id": str(message_id)
                }
            )

            raise NotFoundException("Message not found")

        existing_chats = await self.chat_repo.chats_exists_by_multiple_ids(
            chat_ids=unique_chat_ids, 
            user_id=current_user_id
        )   

        if len(existing_chats) != len(chat_ids):
            logger.warning(
                "Some chats does not exists",
                extra={
                    "user_id": str(current_user_id),
                    "message_id": str(message_id)
                }
            )

            raise NotFoundException("Some chats does not exists")

        source_attachments = getattr(message, "attachments", None) or []

        try:
            new_messages: list[Message] = []
            target_chat_ids: list[UUID] = []

            for chat_id in unique_chat_ids:
                if message.chat_id == chat_id:
                    continue

                new_attachments = [
                    MessageAttachment(
                        file_name=att.file_name,
                        file_key=att.file_key,
                        mime_type=att.mime_type,
                        size=att.size,
                        duration=att.duration,
                    )
                    for att in source_attachments
                ]

                new_message = Message(
                    chat_id=chat_id,
                    sender_id=current_user_id,
                    text=message.text,
                    message_type=message.message_type,
                    forwarded_from_message_id=message.id,
                    attachments=new_attachments,
                )

                new_messages.append(new_message)
                target_chat_ids.append(chat_id)

            if not new_messages:
                logger.info(
                    "Message successfully forwarded to chats",
                    extra={"message_id": str(message_id)}
                )
                
                return "Message successfully forwarded to chats"

            self.session.add_all(new_messages)
            await self.session.commit()

            for chat in existing_chats:
                for participant in chat.chat_participants:
                    cache_key = self._get_messages_by_chat_cache_key(
                        chat_id=chat.id,
                        user_id=participant.user_id,
                    )
                    
                    await self.redis.delete(cache_key)

                    logger.info(
                        "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                        chat.id,
                        participant.user_id,
                    )

            await self.redis.delete(self._get_message_by_id_cache_key(message_id))

            logger.info(f"Message removed from redis cache, message_id: {message_id}")

            logger.info(
                "Message successfully forwarded to chats",
                extra={"message_id": str(message_id)}
            )

            return "Message successfully forwarded to chats"

        except (SQLAlchemyError, IntegrityError) as e:
            await self.session.rollback()

            logger.error(
                f"Database error, message not forwarded: {e}",
                extra={
                    "user_id": str(current_user_id),
                    "message_id": str(message_id)
                }
            )

            raise DatabaseException("Database error, message not forwarded") from e