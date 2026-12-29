import asyncio
import json
import logging
from uuid import UUID

from redis.asyncio.client import PubSub

from src.redis.redis_service import RedisService
from src.websocket.connectoin_manager import ConnectionManager
from src.repositories.chat_participant_repository import ChatParticipantRepository

logger = logging.getLogger("subscriber")


class ChatSubscriber:
    def __init__(
        self,
        redis: RedisService,
        manager: ConnectionManager,
        participant_repo: ChatParticipantRepository,
    ):
        self.redis = redis
        self.manager = manager
        self.participant_repo = participant_repo
        self.pubsub: PubSub | None = None
        self.running = False

    async def start(self) -> None:
        """Subscribe to chat channels and continuously forward events."""
        if self.running:
            logger.warning("ChatSubscriber.start called while already running")
            return

        self.running = True

        while self.running:
            try:
                self.pubsub = await self.redis.pubsub()

                await self.pubsub.psubscribe("chat:*")

                logger.info("ChatSubscriber connected; subscribed to chat:*")

                await self.listen()

            except asyncio.CancelledError:
                raise

            except Exception:
                logger.exception("ChatSubscriber failed; retrying Redis subscription")

                if self.running:
                    await asyncio.sleep(2)

            finally:
                if self.pubsub is not None:
                    try:
                        await self.pubsub.aclose()

                    except Exception:
                        logger.exception("Error while closing Redis PubSub connection")

                    self.pubsub = None

    async def stop(self) -> None:
        """Stop the listening loop and close the Redis PubSub connection."""
        self.running = False

        if self.pubsub is not None:
            try:
                await self.pubsub.aclose()

            except Exception:
                logger.exception("Error while stopping Redis PubSub connection")
            self.pubsub = None

        logger.info("ChatSubscriber stopped")

    async def listen(self) -> None:
        """Read Redis Pub/Sub messages until stopped."""
        while self.running and self.pubsub is not None:
            try:
                redis_message = await self.pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )

                if redis_message is None:
                    await asyncio.sleep(0.05)
                    continue

                await self.handle_message(redis_message)

            except asyncio.CancelledError:
                raise

            except Exception:
                logger.exception("Error while listening to Redis")
                await asyncio.sleep(1)

    async def handle_message(self, redis_message: dict) -> None:
        """Decode a Redis payload and deliver supported chat events."""
        try:
            raw_data = redis_message.get("data")

            if isinstance(raw_data, bytes):
                raw_data = raw_data.decode("utf-8")

            payload = json.loads(raw_data)

            event_type = payload.get("type")

            if event_type in {
                "message_created",
                "message_updated",
                "message_deleted",
                "chat.read",
                "participant.add",
				"participant.remove",
				"participant.leave",
				"chat:update",
                "typing_start",
                "typing_stop",
            }:
                await self.broadcast_chat_event(payload, redis_message.get("channel"))

            elif event_type == "typing":
                # Typing events are not currently forwarded by this subscriber.
                return

            else:
                logger.warning("Unknown chat event type: %s", event_type)

        except (TypeError, ValueError, KeyError):
            logger.exception("Unable to decode Redis chat event")

        except Exception:
            logger.exception("Unable to process Redis chat event")

    async def broadcast_chat_event(self, payload: dict, channel: str | bytes | None = None) -> None:
        """Send a chat event to every participant in its chat."""
        chat_id_value = payload.get("chat_id")
        event_type = payload.get("type")

        if not chat_id_value:
            # Older payloads may encode the chat id only in the channel name.
            redis_channel = channel.decode("utf-8") if isinstance(channel, bytes) else channel

            if isinstance(redis_channel, str) and redis_channel.startswith("chat:"):
                chat_id_value = redis_channel.removeprefix("chat:")

        if not chat_id_value:
            logger.warning("Chat event has no chat_id: %s", event_type)
            return

        chat_id = UUID(str(chat_id_value))
        user_ids = []

        if event_type == "chat:update" and payload.get("user_ids"):
            user_ids = [UUID(str(user_id)) for user_id in payload["user_ids"]]
            if user_ids:
                await self.manager.send_to_users(user_ids, payload)
            recipient_count = len(user_ids)

            logger.info(
                "Chat event delivered to explicit participants",
                extra={
                    "chat_id": str(chat_id),
                    "event_type": event_type,
                    "recipient_count": recipient_count,
                },
            )
            return

        # a temporary solution to warn the user about the deletion of a chat (Will change)
        elif event_type in {"participant.remove", "participant.leave"} and payload.get("user_id"):
            target_user_id = UUID(str(payload["user_id"]))
            user_ids = []

            try:
                participants = await self.participant_repo.get_participants(chat_id)
                user_ids = [participant.user_id for participant in participants]
                if user_ids:
                    await self.manager.send_to_users(user_ids, payload)

            except Exception:
                logger.exception(
                    "Failed to notify remaining chat participants about participant event",
                    extra={"chat_id": str(chat_id), "user_id": str(target_user_id)},
                )

            if event_type == "participant.remove":
                target_payload = {
                    "type": "participant.removed",
                    "chat_id": str(chat_id),
                    "user_id": str(target_user_id),
                    "message": "Вы были удалены из группы",
                }
            else:
                target_payload = payload

            await self.manager.send_to_user(target_user_id, target_payload)
            recipient_count = len(user_ids) + 1

        else:
            participants = await self.participant_repo.get_participants(chat_id)
            user_ids = [participant.user_id for participant in participants]

            if event_type in {"typing_start", "typing_stop"}:
                raw_typing_user_id = (payload.get("data") or {}).get("user_id")
                if raw_typing_user_id:
                    try:
                        typing_user_id = UUID(str(raw_typing_user_id))
                        user_ids = [uid for uid in user_ids if uid != typing_user_id]
                    except ValueError:
                        logger.warning(
                            "Invalid typing user_id in payload: %s",
                            raw_typing_user_id,
                        )

            if user_ids:
                await self.manager.send_to_users(user_ids, payload)
            recipient_count = len(user_ids)

        log_extra = {
            "chat_id": str(chat_id),
            "event_type": event_type,
            "recipient_count": recipient_count,
        }
        
        if event_type not in {"typing_start", "typing_stop"}:
            log_extra["message_id"] = (
                payload.get("message_id") or (payload.get("data") or {}).get("id")
            )

        logger.info("Chat event delivered to participants", extra=log_extra)
    