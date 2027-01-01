from uuid import UUID
import uuid
import logging
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from fastapi import UploadFile
from datetime import datetime, timezone
import json
from typing import Callable

from src.database.models import MessageType, Message, MessageAttachment, ChatRole
from src.api.schemas.message_schema import MessageRequest, MessageResponse, MessageUpdate, MessagesPaginatedRequest
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.exception_handlers.forbidden_exception import ForbiddenException
from .helper import Helper
from src.publisher.chat_publisher import ChatPublisher
from src.redis.redis_service import RedisService
from .file_service import FileService
from .message_attachment_service import MessageAttachmentService
from src.transactions.unit_of_work import UnitOfWork
from src.core.config import settings

logger = logging.getLogger("message")


class MessageService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], redis_service: RedisService):
        self.uow_factory = uow_factory
        self.helper = Helper(self.uow_factory)
        self.redis = redis_service
        self.chat_pub = ChatPublisher(redis=self.redis)
        self.file_service = FileService()
        self.attachment_service = MessageAttachmentService(self.uow_factory)

    @staticmethod
    def _get_messages_by_chat_cache_key(
        user_id: UUID,
        chat_id: UUID,
        limit: int = 50,
        before_sent_at: datetime | None = None,
        before_id: UUID | None = None,
    ) -> str:
        before_ts = before_sent_at.isoformat() if before_sent_at else "latest"
        before_uid = str(before_id) if before_id else "none"

        return (
            f"chat:{chat_id}:user:{user_id}:messages:"
            f"limit:{limit}:before_ts:{before_ts}:before_id:{before_uid}"
        )

    @staticmethod
    def _get_message_by_id_cache_key(message_id: UUID) -> str:
        return f"message:{message_id}"

    @staticmethod 
    def _get_typing_cache_key(chat_id: UUID, user_id: UUID) -> str:
        return f"typing:{chat_id}:{user_id}"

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

        participant = await self.helper.get_participant_or_403(
            sender_id,
            chat_id
        )

        is_muted = self.helper.check_is_muted(participant.muted_until)

        if is_muted:
            muted_until_iso = (
                participant.muted_until.isoformat()
                if participant.muted_until
                else None
            )

            logger.warning(
                "User is muted in chat",
                extra={
                    "chat_id": str(chat_id),
                    "user_id": str(sender_id),
                    "muted_until": muted_until_iso,
                },
            )

            raise ForbiddenException(
                detail=(
                    f"You are muted in this chat until {muted_until_iso}"
                    if muted_until_iso
                    else "You are muted in this chat"
                ),
                code="muted",
            )

        if not message_create and not file:
            raise ValueError("Message must contain text or file")

        message_type = MessageType.TEXT

        file_key: str | None = None

        if file:
            message_type = self._get_message_type(file.content_type)

        participant_user_ids: list[UUID] = []

        try:
            async with self.uow_factory() as uow:
                new_message = await uow.messages.create(
                    text=message_create.text if message_create else None,
                    sender_id=sender_id,
                    chat_id=chat_id,
                    message_type=message_type,
                )

                if file:
                    attachment_id = uuid.uuid4()

                    file_key, size = await self.file_service.save_message_file(
                        chat_id=chat_id,
                        attachment_id=attachment_id,
                        file=file,
                        message_type=message_type.value,
                    )

                    await uow.message_attachments.create(
                        id=attachment_id,
                        message_id=new_message.id,
                        file_name=file.filename,
                        file_key=file_key,
                        mime_type=file.content_type,
                        size=size,
                    )

                await uow.session.flush()

                message = await uow.messages.get_message_with_sender_attachments_reply(new_message.id)

                if not message:
                    logger.error(
                        "Created message not found after commit",
                        extra={
                            "message_id": str(new_message.id),
                            "chat_id": str(chat_id),
                        },
                    )
                    raise NotFoundException("Created message not found")

                logger.debug(
                    "Loaded message before validate",
                    extra={
                        "message_id": str(message.id),
                        "sender_id": str(message.sender_id),
                        "sender_loaded": message.sender is not None,
                    },
                )

                message_response = MessageResponse.model_validate(message)

                chat = await uow.chats.get_chat_with_participants(chat_id)
                
                if chat:
                    participant_user_ids = [
                        participant.user_id for participant in chat.chat_participants
                    ]

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Message not added, database error: {e}",
                exc_info=True,
                extra={
                    "chat_id": str(chat_id),
                    "sender_id": str(sender_id),
                },
            )

            if file_key:
                await self.file_service.delete_file(file_key=file_key)

            raise DatabaseException("Message not added") from e

        await self.chat_pub.publish_message_created(message=message_response)

        logger.info(
            "Message published to redis",
            extra={
                "chat_id": str(chat_id),
                "message_id": str(message_response.id),
            },
        )

        await self.redis.delete(self._get_typing_cache_key(chat_id, sender_id))
        await self.chat_pub.publish_stop_typing(chat_id, sender_id)

        logger.info(
            "Event stop typing published, and typing cache key removed, user id: %s, chat id: %s",
            sender_id,
            chat_id,
        )

        for user_id in participant_user_ids:
            await self.redis.delete(self._get_messages_by_chat_cache_key(user_id, chat_id))

            logger.info(
                "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                chat_id,
                user_id,
            )

        return message_response


    async def edit_message(self, chat_id: UUID, message_id: UUID, sender_id: UUID, message_update: MessageUpdate) -> MessageResponse:
        await self.helper.get_chat_or_404(chat_id)
        participant = await self.helper.get_participant_or_403(sender_id, chat_id)

        is_muted = self.helper.check_is_muted(participant.muted_until)
        
        if is_muted:
            muted_until_iso = (
                participant.muted_until.isoformat()
                if participant.muted_until
                else None
            )

            logger.warning(
                "User is muted in chat",
                extra={
                    "chat_id": str(chat_id),
                    "user_id": str(sender_id),
                    "muted_until": muted_until_iso,
                },
            )

            raise ForbiddenException(
                detail=(
                    f"You are muted in this chat until {muted_until_iso}"
                    if muted_until_iso
                    else "You are muted in this chat"
                ),
                code="muted",
            )

        try:
            async with self.uow_factory() as uow:
                message = await uow.messages.get_message_with_chat_id_sender_id(chat_id=chat_id, sender_id=sender_id, message_id=message_id)

                if not message:
                    logger.warning(
                        "Message not found",
                        extra={
                            "message_id": str(message_id),
                            "chat_id": str(chat_id),
                        }
                    )

                    raise NotFoundException("Message not found")

                data = message_update.model_dump(exclude_unset=True)

                if data:
                    message.edited_at = datetime.now(timezone.utc)

                await uow.messages.update(
                    message,
                    data
                )

                updated_message = await uow.messages.get_message_with_sender_attachments_reply(message_id)
                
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
                
                chat = await uow.chats.get_chat_with_participants(chat_id)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Message not updated, Database error: {e}",
                exc_info=True,
                extra={
                    "message_id": str(message_id),
                    "user_id": str(sender_id)
                }
            )

            raise DatabaseException("Message not updated") from e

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

    async def delete_message(self, chat_id: UUID, message_id: UUID, sender_id: UUID) -> dict[str, str]:
        await self.helper.get_chat_or_404(chat_id)
        participant = await self.helper.get_participant_or_403(sender_id, chat_id)

        is_muted = self.helper.check_is_muted(participant.muted_until)
        
        if is_muted:
            muted_until_iso = (
                participant.muted_until.isoformat()
                if participant.muted_until
                else None
            )

            logger.warning(
                "User is muted in chat",
                extra={
                    "chat_id": str(chat_id),
                    "user_id": str(sender_id),
                    "muted_until": muted_until_iso,
                },
            )

            raise ForbiddenException(
                detail=(
                    f"You are muted in this chat until {muted_until_iso}"
                    if muted_until_iso
                    else "You are muted in this chat"
                ),
                code="muted",
            )

        try:
            async with self.uow_factory() as uow:
                message = await uow.messages.get_message_with_chat_id_sender_id(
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

                attachments = await uow.message_attachments.get_attachments_by_message_id(message_id=message_id)
                file_keys = {att.file_key for att in attachments if att.file_key}

                await uow.messages.delete(message)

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
        
                chat = await uow.chats.get_chat_with_participants(chat_id)

        except (SQLAlchemyError, IntegrityError) as e:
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

        if file_keys:
            async with self.uow_factory() as uow:
                for file_key in file_keys:
                    remaining_count = await uow.message_attachments.count_attachments_that_has_same_file_key(
                        file_key
                    )
                    
                    if remaining_count == 0:
                        try:
                            await self.file_service.delete_file(file_key=file_key)
                            logger.info("File in attachment deleted, file key: %s", file_key)
                        except Exception as e:
                            logger.warning(
                                "Failed to delete file from storage, file_key=%s: %s",
                                file_key,
                                e,
                            )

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

    async def get_messages_in_chat(self, current_user_id: UUID, chat_id: UUID, messages_request: MessagesPaginatedRequest) -> list[MessageResponse]:
        await self.helper.get_chat_or_404(chat_id)
        await self.helper.get_participant_or_403(current_user_id, chat_id)
        
        cache_key = self._get_messages_by_chat_cache_key(
            current_user_id, 
            chat_id,
            messages_request.limit,
            messages_request.before_sent_at,
            messages_request.before_id
        )

        cached_data = await self.redis.get(cache_key)

        if cached_data:
            logger.info("Messages fetched from Redis cache")

            return [
                MessageResponse.model_validate(item)
                for item in json.loads(cached_data)
            ]

        async with self.uow_factory() as uow:
            messages = await uow.messages.get_all_messages_by_chat_id(
                chat_id, 
                current_user_id,
                messages_request.limit,
                messages_request.before_sent_at,
                messages_request.before_id
            )

        serialized = [
            MessageResponse.model_validate(message).model_dump(mode="json")
            for message in messages
        ]

        await self.redis.set(
            cache_key,
            json.dumps(serialized),
            expire_seconds=settings.TTL_SECONDS_5_MINUTE
        )

        logger.info(
            "Successfull response messages",
            extra={"chat_id": str(chat_id)}
        )

        return [
            MessageResponse.model_validate(message)
            for message in messages
        ]

    # temporary method
    async def get_message_by_id(self, message_id: UUID, current_user_id: UUID) -> MessageResponse:
        cache_key = self._get_message_by_id_cache_key(message_id)

        cached_data = await self.redis.get(cache_key)

        async with self.uow_factory() as uow:
            if cached_data:
                logger.info("Message fetched from redis cache, message_id: %s", message_id)

                validated_data = MessageResponse.model_validate_json(cached_data)

                await self.helper.get_participant_or_403(
                    current_user_id,
                    validated_data.chat_id,
                )

                logger.info(
                    "Successful response of message",
                    extra={
                        "message_id": str(message_id),
                        "user_id": str(current_user_id),
                    },
                )

                return validated_data

            message = await uow.messages.get_message_with_sender_attachments_reply(message_id)

            if not message:
                logger.warning(
                    "Message not found, message id: %s",
                    message_id
                )

                raise NotFoundException("Message not found")

            await self.helper.get_participant_or_403(
                current_user_id,
                message.chat_id
            )

            response = MessageResponse.model_validate(message)

        await self.redis.set(
            cache_key,
            response.model_dump_json(),
            expire_seconds=settings.TTL_SECONDS_5_MINUTE
        )

        logger.info(
            "Successfull response of message",
            extra={
                "message_id": str(message_id),
                "user_id": str(message_id)
            }
        )

        return response

    async def search_messages(self, message_text: str, chat_id: UUID, current_user_id: UUID) -> list[MessageResponse]:
        await self.helper.get_chat_or_404(chat_id)

        await self.helper.get_participant_or_403(
            current_user_id,
            chat_id
        )

        async with self.uow_factory() as uow:
            messages = await uow.messages.search_message(message_text, chat_id)

        logger.info(
            "Messages response",
            extra={"chat_id": str(chat_id)}
        )

        return messages

    async def forward_message(
        self,
        chat_id: UUID,
        current_user_id: UUID,
        chat_ids: list[UUID],
        message_id: UUID,
    ) -> dict:
        await self.helper.get_chat_or_404(chat_id)

        unique_chat_ids = list(set(chat_ids))

        if not unique_chat_ids:
            return {
                "detail": "No messages forwarded (all target chats muted or same chat)",
                "forwarded_count": 0,
                "skipped_muted_chats": [],
            }

        chats_to_invalidate: list = []
        messages_to_publish: list[MessageResponse] = []
        muted_chats: list[dict[str, str]] = []

        try:
            async with self.uow_factory() as uow:
                message = await uow.messages.get_message_with_attachments_with_sender_and_reply(message_id)

                if not message:
                    logger.warning(
                        "Message not found",
                        extra={
                            "user_id": str(current_user_id),
                            "message_id": str(message_id),
                        },
                    )

                    raise NotFoundException("Message not found")

                if message.chat_id != chat_id:
                    logger.warning(
                        "Message not belong to this chat, chat id: %s, message id: %s",
                        chat_id,
                        message_id
                    )

                    raise BadRequestException("Message not belong to this chat")

                participant = await uow.chat_participants.get_participant_by_user_id_chat_id_with_left_at_none_and_not_hidden(
                    current_user_id,
                    message.chat_id
                )

                if not participant:
                    logger.warning(
                        "User not participant in chat, not possible to forward message, chat id: %s, current user id: %s",
                        message.chat_id,
                        current_user_id
                    )

                    raise AccessDeniedException("User not participant in chat, not possible to forward message")

                existing_chats = await uow.chats.chats_exists_by_multiple_ids(
                    chat_ids=unique_chat_ids,
                    user_id=current_user_id,
                )

                if len(existing_chats) != len(unique_chat_ids):
                    logger.warning(
                        "Some chats does not exists",
                        extra={
                            "user_id": str(current_user_id),
                            "message_id": str(message_id),
                        },
                    )

                    raise NotFoundException("Some chats does not exists")

                muted_map = await uow.chat_participants.get_muted_until_by_chat_ids(
                    user_id=current_user_id,
                    chat_ids=[chat.id for chat in existing_chats],
                )

                muted_chat_ids: set[UUID] = set()

                for chat_id in unique_chat_ids:
                    if chat_id == message.chat_id:
                        continue

                    muted_until = muted_map.get(chat_id)

                    if muted_until is None:
                        continue

                    if muted_until.tzinfo is None:
                        muted_until = muted_until.replace(tzinfo=timezone.utc)

                    if muted_until > datetime.now(timezone.utc):
                        muted_chat_ids.add(chat_id)
                        muted_chats.append(
                            {
                                "chat_id": str(chat_id),
                                "muted_until": muted_until.isoformat(),
                            }
                        )

                if muted_chats:
                    logger.warning(
                        "Skipping muted target chats during forward",
                        extra={
                            "user_id": str(current_user_id),
                            "message_id": str(message_id),
                            "muted_chats": muted_chats,
                        },
                    )

                source_attachments = getattr(message, "attachments", None) or []

                new_messages: list[Message] = []
                target_chat_ids: set[UUID] = set()

                for chat_id in unique_chat_ids:
                    if chat_id == message.chat_id or chat_id in muted_chat_ids:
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
                    target_chat_ids.add(chat_id)

                if not new_messages:
                    logger.info(
                        "No target chats to forward message",
                        extra={"message_id": str(message_id)},
                    )

                    return {
                        "detail": "No messages forwarded (all target chats muted or same chat)",
                        "forwarded_count": 0,
                        "skipped_muted_chats": muted_chats,
                    }

                uow.session.add_all(new_messages)
                await uow.session.flush()

                for new_msg in new_messages:
                    await uow.session.refresh(
                        new_msg,
                        attribute_names=["sender", "attachments", "reply_to_message"],
                    )

                    messages_to_publish.append(MessageResponse.model_validate(new_msg))

                chats_to_invalidate = [
                    chat for chat in existing_chats if chat.id in target_chat_ids
                ]

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Database error, message not forwarded: {e}",
                exc_info=True,
                extra={
                    "user_id": str(current_user_id),
                    "message_id": str(message_id),
                },
            )
            raise DatabaseException("Database error, message not forwarded") from e

        for msg_response in messages_to_publish:
            await self.chat_pub.publish_message_created(message=msg_response)

            logger.info(
                "Message published to redis",
                extra={
                    "chat_id": str(msg_response.chat_id),
                    "message_id": str(msg_response.id),
                },
            )

        for chat in chats_to_invalidate:
            for participant in getattr(chat, "chat_participants", None) or []:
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
        logger.info("Message removed from redis cache, message_id: %s", message_id)

        logger.info(
            "Message successfully forwarded to chats",
            extra={"message_id": str(message_id)},
        )

        detail = (
            "Message forwarded with skipped muted chats"
            if muted_chats
            else "Message successfully forwarded to chats"
        )

        return {
            "detail": detail,
            "forwarded_count": len(messages_to_publish),
            "skipped_muted_chats": muted_chats,
        }

    async def reply_to_message(
        self, 
        chat_id: UUID, 
        sender_id: UUID,
        message_id: UUID, 
        message_create: MessageRequest, 
        file: UploadFile | None = None
    ) -> MessageResponse:
        await self.helper.get_chat_or_404(chat_id)

        participant = await self.helper.get_participant_or_403(
            sender_id,
            chat_id
        )

        is_muted = self.helper.check_is_muted(participant.muted_until)
        
        if is_muted:
            muted_until_iso = (
                participant.muted_until.isoformat()
                if participant.muted_until
                else None
            )

            logger.warning(
                "User is muted in chat",
                extra={
                    "chat_id": str(chat_id),
                    "user_id": str(sender_id),
                    "muted_until": muted_until_iso,
                },
            )

            raise ForbiddenException(
                detail=(
                    f"You are muted in this chat until {muted_until_iso}"
                    if muted_until_iso
                    else "You are muted in this chat"
                ),
                code="muted",
            )

        message = await self.helper.get_message_or_404(message_id)

        if chat_id != message.chat_id:
            logger.warning("Message do not belong to this chat, chat id: %s, message id: %s", chat_id, message_id)

            raise BadRequestException("Message do not belong to this chat")

        if not message_create and not file:
            raise ValueError("Message must contain text or file")

        message_type = MessageType.TEXT

        file_key: str | None = None

        if file:
            message_type = self._get_message_type(file.content_type)

        try:
            async with self.uow_factory() as uow:
                new_message = await uow.messages.create(
                    text=message_create.text if message_create else None,
                    sender_id=sender_id,
                    chat_id=chat_id,
                    message_type=message_type,
                    reply_to_message_id=message_id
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

                    await uow.message_attachments.create(
                        id=attachment_id,
                        message_id=new_message.id,
                        file_name=file.filename,
                        file_key=file_key,
                        mime_type=file.content_type,
                        size=size,
                    )

                message = await uow.messages.get_message_with_sender_attachments_reply(new_message.id)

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

            await self.redis.delete(self._get_typing_cache_key(chat_id, sender_id))
            await self.chat_pub.publish_stop_typing(chat_id, sender_id)

            logger.info("Event stop typing published, and typing cache key removed, user id: %s, chat id: %s", sender_id, chat_id)

            chat = await uow.chats.get_chat_with_participants(chat_id)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Message not replied, database error: {e}",
                exc_info=True,
                extra={
                    "chat_id": str(chat_id),
                    "sender_id": str(sender_id)
                }
            )

            if file_key:
                await self.file_service.delete_file(file_key=file_key)

            raise DatabaseException("Message not replied") from e

        if chat:
            for participant in chat.chat_participants:
                await self.redis.delete(self._get_messages_by_chat_cache_key(participant.user_id, chat_id))

                logger.info(
                    "Messages in chat removed from redis cache, chat id: %s, user id: %s",
                    chat_id,
                    participant.user_id,
                )

        logger.info(
            "Message replied in database, Message successful response",
            extra={
                "chat_id": str(chat_id),
                "sender_id": str(sender_id)
            }
        )

        return message_response

    async def delete_message_for_owner_admin_in_chat(self, chat_id: UUID, message_id: UUID, current_user_id: UUID) -> dict[str, str]:
        await self.helper.get_chat_or_404(chat_id)
        await self.helper.get_owner_admin_or_403(current_user_id, chat_id)

        file_keys: set[str] = set()

        try:
            async with self.uow_factory() as uow:
                message = await uow.messages.get_message_with_attachments_with_sender_and_reply(message_id)

                if not message:
                    logger.warning(
                        "Message not found, message id: %s",
                        message_id
                    )

                    raise NotFoundException("Message not found")

                if chat_id != message.chat_id:
                    logger.warning(
                        "Message does not belong to this chat, chat id: %s, message id: %s",
                        chat_id,
                        message_id
                    )

                    raise BadRequestException("Message does not belong to this chat")

                participant = await uow.chat_participants.get_participant_by_user_id_chat_id(chat_id, message.sender_id)

                if not participant:
                    logger.warning(
                        "Participant not found, chat id: %s, user id: %s",
                        chat_id, 
                        message.sender_id
                    )

                    raise NotFoundException("Participant not found")

                if participant.role == ChatRole.OWNER:
                    logger.warning(
                        "Not possible to delete owner message, chat id: %s, message id: %s, user id: %s",
                        chat_id,
                        message_id,
                        current_user_id
                    )

                    raise AccessDeniedException("Not possible to delete owner message")

                attachments = await uow.message_attachments.get_attachments_by_message_id(message_id=message_id)
                file_keys = {att.file_key for att in attachments if att.file_key}

                await uow.messages.delete(message)

                await uow.commit()

                chat = await uow.chats.get_chat_with_participants(chat_id)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Message not deleted, database error: {e}",
                exc_info=True,
                extra={
                    "chat_id": str(chat_id),
                    "message_id": str(message_id),
                    "user_id": str(current_user_id)
                }
            )

            raise DatabaseException("Message not deleted") from e

        if file_keys:
            async with self.uow_factory() as uow:
                for file_key in file_keys:
                    remaining_count = await uow.message_attachments.count_attachments_that_has_same_file_key(
                        file_key
                    )

                    if remaining_count == 0:
                        try:
                            await self.file_service.delete_file(file_key=file_key)
                            logger.info("File in attachment deleted, file key: %s", file_key)
                        except Exception as e:
                            logger.warning(
                                "Failed to delete file from storage, file_key=%s: %s",
                                file_key,
                                e,
                            )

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
            "Message successfully deleted, chat id: %s, message id: %s, user id: %s",
            chat_id,
            message_id,
            current_user_id
        )

        return {"detail": "Message deleted"}
