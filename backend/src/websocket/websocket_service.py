import logging
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from fastapi import WebSocket
from uuid import UUID
from typing import Callable

from src.websocket.connectoin_manager import ConnectionManager
from src.services.message_service import MessageService
from src.api.schemas.message_schema import MessageRequest
from .helper import WebsocketHelper
from src.redis.redis_service import RedisService
from src.transactions.unit_of_work import UnitOfWork
from src.publisher.chat_publisher import ChatPublisher

logger = logging.getLogger("websocket_service")

TYPING_TTL_SECONDS = 4


class WebsocketService:
    def __init__(
            self, 
            uow_factory: Callable[[], UnitOfWork], 
            manager: ConnectionManager, 
            message_service: MessageService, 
            redis: RedisService,
        ):
        self.uow_factory = uow_factory
        self.manager = manager
        self.message_service = message_service
        self.helper = WebsocketHelper(self.uow_factory)
        self.redis = redis
        self.chat_pub = ChatPublisher(self.redis)

    @staticmethod
    def _get_participants_chat_id_cache_key(chat_id: UUID) -> str:
        return f"participants:{chat_id}"

    @staticmethod 
    def _get_typing_cache_key(chat_id: UUID, user_id: UUID) -> str:
        return f"typing:{chat_id}:{user_id}"
        
    async def connect(self, websocket: WebSocket, user_id: UUID) -> None:
        was_online = not self.manager.is_online(user_id=user_id)

        await self.manager.connect(
            websocket=websocket,
            user_id=user_id,
        )

        if was_online:
            await self.notify_user_online(user_id=user_id)

    async def disconnect(self, user_id: UUID, websocket: WebSocket) -> None:
        became_offline = self.manager.disconnect(
            user_id=user_id,
            websocket=websocket,
        )

        if not became_offline:
            return

        chat_ids: list[UUID] = []

        try:
            async with self.uow_factory() as uow:
                chat_ids = await uow.chats.get_chat_ids_by_user_id(user_id)
                await uow.users.update_user_last_seen(user_id=user_id)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Database error on user disconnect: {e}",
                exc_info=True,
                extra={"user_id": str(user_id)},
            )
            return

        for chat_id in chat_ids:
            await self.redis.delete(self._get_participants_chat_id_cache_key(chat_id))
            logger.info("Chat participants removing from redis cache by chat id: %s", chat_id)

        try:
            await self.notify_user_offline(user_id=user_id)

        except Exception as e:
            logger.error(
                f"Failed to notify user offline: {e}",
                exc_info=True,
                extra={"user_id": str(user_id)},
            )

    async def handle_event(self, websocket: WebSocket, user_id: UUID, data: dict) -> None:
        match data["type"]:
            case "send_message":
                try:
                    chat_id = UUID(data["chat_id"])
                except ValueError:
                    await websocket.send_json({
                        "type": "error",
                        "message": "Invalid chat_id"
                    })
                    return
                
                message = MessageRequest.model_validate(data["payload"])

                await self.message_service.send_message(
                    chat_id=chat_id,
                    sender_id=user_id,
                    message_create=message,
                )

            case "ping":
                await websocket.send_json(
                    {
                        "type": "pong"
                    }
                )

            case "typing_start" | "typing_stop":
                try:
                    chat_id = UUID(data["chat_id"])
                except (KeyError, TypeError, ValueError):
                    await websocket.send_json({
                        "type": "error",
                        "message": "Invalid chat_id"
                    })
                    
                    return

                if data["type"] == "typing_start":
                    await self.handle_typing(chat_id=chat_id, user_id=user_id)
                else:
                    await self.stop_typing(chat_id=chat_id, user_id=user_id)

            case _:
                await websocket.send_json(
                    {
                        "type": "error",
                        "message": "Unknown event"
                    }
                )

    async def notify_user_online(self, user_id: UUID) -> None:
        user_ids = await self.helper.get_related_user_ids(user_id=user_id)

        logger.info(
            "Notifying related users about online status. user_id=%s, related_users=%s",
            user_id,
            user_ids,
        )

        await self.manager.send_to_users(
            list(user_ids),
            {
                "type": "user.online",
                "user_id": str(user_id)
            }
        )

    async def notify_user_offline(self, user_id: UUID) -> None:
        user_ids = await self.helper.get_related_user_ids(user_id=user_id)
        
        await self.manager.send_to_users(
            list(user_ids),
            {
                "type": "user.offline",
                "user_id": str(user_id)
            }
        )

    async def handle_typing(self, chat_id: UUID, user_id: UUID) -> None:
        key = self._get_typing_cache_key(chat_id, user_id)

        is_new_typing = await self.redis.set(
            key, 
            "1",
            expire_seconds=TYPING_TTL_SECONDS,
            nx=True
        )

        if is_new_typing:
            await self.chat_pub.publish_start_typing(
                chat_id,
                user_id,
                TYPING_TTL_SECONDS
            )

        else:
            await self.redis.expire(key, TYPING_TTL_SECONDS)

    async def stop_typing(self, chat_id: UUID, user_id: UUID) -> None:
        key = self._get_typing_cache_key(chat_id, user_id)

        deleted = await self.redis.delete(key)

        if deleted:
            await self.chat_pub.publish_stop_typing(
                chat_id, 
                user_id
            )
