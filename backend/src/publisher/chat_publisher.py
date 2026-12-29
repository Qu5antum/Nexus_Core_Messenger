import json
import logging
from typing import Any
from uuid import UUID

from src.api.schemas.message_schema import MessageResponse
from src.redis.redis_service import RedisService

logger = logging.getLogger("publisher")


class ChatPublisher:
    def __init__(self, redis: RedisService):
        self.redis = redis

    async def publish_event(self, chat_id: UUID, payload: dict[str, Any]) -> int:
        """Publish an event to the Redis channel for one chat."""
        channel = f"chat:{chat_id}"
        encoded_payload = json.dumps(payload, default=str)
        subscriber_count = await self.redis.publish(channel, encoded_payload)

        logger.info(
            "Chat event published",
            extra={
                "channel": channel,
                "event_type": payload.get("type"),
                "message_id": payload.get("message_id")
                or (payload.get("data") or {}).get("id"),
                "subscribers": subscriber_count,
            },
        )

        return subscriber_count

    async def publish_message_created(self, message: MessageResponse) -> int:
        return await self.publish_event(
            message.chat_id,
            {
                "type": "message_created",
                "chat_id": str(message.chat_id),
                "data": message.model_dump(mode="json"),
            },
        )

    async def publish_message_updated(self, message: MessageResponse) -> int:
        return await self.publish_event(
            message.chat_id,
            {
                "type": "message_updated",
                "chat_id": str(message.chat_id),
                "data": message.model_dump(mode="json"),
            },
        )

    async def publish_message_deleted(
        self,
        chat_id: UUID,
        message_id: UUID,
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "message_deleted",
                "chat_id": str(chat_id),
                "message_id": str(message_id),
            },
        )

    async def publish_chat_read(
        self,
        chat_id: UUID,
        user_id: UUID,
        last_read_at: Any,
    ) -> int:
        timestamp = last_read_at.isoformat() if hasattr(last_read_at, "isoformat") else str(last_read_at)

        return await self.publish_event(
            chat_id,
            {
                "type": "chat.read",
                "chat_id": str(chat_id),
                "user_id": str(user_id),
                "last_read_at": timestamp,
            },
        )

    async def publish_participant_add_to_the_chat(
        self,
        chat_id: UUID,
        user_id: UUID
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "participant.add",
                "chat_id": str(chat_id),
                "user_id": str(user_id),
            }
        )

    async def publish_participant_remove_from_the_chat(
        self,
        chat_id: UUID,
        user_id: UUID
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "participant.remove",
                "chat_id": str(chat_id),
                "user_id": str(user_id),
            }
        )

    async def publish_participant_leave_from_chat(
        self,
        chat_id: UUID,
        user_id: UUID
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "participant.leave",
                "chat_id": str(chat_id),
                "user_id": str(user_id),
            }
        )

    async def publish_chat_update(
        self,
        chat_id: UUID,
        user_ids: list[UUID] | None = None,
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "chat:update",
                "chat_id": str(chat_id),
                "user_ids": [str(user_id) for user_id in (user_ids or [])],
			}
		)

    async def publish_start_typing(
        self,
        chat_id: UUID,
        user_id: UUID,
        ttl_seconds: int = 4
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "typing_start",
                "chat_id": str(chat_id),
                "data": {
                    "user_id": str(user_id),
                    "ttl_seconds": ttl_seconds
                }
            }
        )

    async def publish_stop_typing(
        self,
        chat_id: UUID,
        user_id: UUID,
    ) -> int:
        return await self.publish_event(
            chat_id,
            {
                "type": "typing_stop",
                "chat_id": str(chat_id),
                "data": {
                    "user_id": str(user_id),
                },
            },
        )

    async def publish_message(self, message: MessageResponse) -> int:
        """Backward-compatible alias; new code should call publish_message_created."""
        return await self.publish_message_created(message)
