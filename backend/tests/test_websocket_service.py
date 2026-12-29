from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
import pytest

from src.websocket.websocket_service import WebsocketService


def make_service() -> WebsocketService:
    return WebsocketService(
        uow_factory=MagicMock(),
        manager=MagicMock(),
        message_service=MagicMock(),
        redis=AsyncMock(),
    )


@pytest.mark.parametrize(
    ("event_type", "method_name"),
    [
        ("typing_start", "handle_typing"),
        ("typing_stop", "stop_typing"),
    ],
)
async def test_handle_event_routes_typing_events(
    event_type: str,
    method_name: str,
) -> None:
    service = make_service()
    typing_method = AsyncMock()
    setattr(service, method_name, typing_method)
    websocket = MagicMock()
    websocket.send_json = AsyncMock()
    chat_id = uuid4()
    user_id = uuid4()

    await service.handle_event(
        websocket=websocket,
        user_id=user_id,
        data={"type": event_type, "chat_id": str(chat_id)},
    )

    typing_method.assert_awaited_once_with(
        chat_id=chat_id,
        user_id=user_id,
    )
    websocket.send_json.assert_not_awaited()


async def test_handle_event_rejects_invalid_typing_chat_id() -> None:
    service = make_service()
    service.handle_typing = AsyncMock()
    websocket = MagicMock()
    websocket.send_json = AsyncMock()

    await service.handle_event(
        websocket=websocket,
        user_id=uuid4(),
        data={"type": "typing_start", "chat_id": "not-a-uuid"},
    )

    service.handle_typing.assert_not_awaited()
    websocket.send_json.assert_awaited_once_with({
        "type": "error",
        "message": "Invalid chat_id",
    })


async def test_handle_typing_calls_redis_with_supported_arguments() -> None:
    service = make_service()
    service.redis.set = AsyncMock(return_value=True)
    service.chat_pub.publish_start_typing = AsyncMock()
    chat_id = uuid4()
    user_id = uuid4()

    await service.handle_typing(chat_id=chat_id, user_id=user_id)

    service.redis.set.assert_awaited_once_with(
        service._get_typing_cache_key(chat_id, user_id),
        "1",
        expire_seconds=4,
        nx=True,
    )
    service.chat_pub.publish_start_typing.assert_awaited_once_with(
        chat_id,
        user_id,
        4,
    )


async def test_handle_event_keeps_ping_routing() -> None:
    service = make_service()
    websocket = MagicMock()
    websocket.send_json = AsyncMock()

    await service.handle_event(
        websocket=websocket,
        user_id=uuid4(),
        data={"type": "ping"},
    )

    websocket.send_json.assert_awaited_once_with({"type": "pong"})


async def test_handle_event_keeps_send_message_routing() -> None:
    service = make_service()
    service.message_service.send_message = AsyncMock()
    websocket = MagicMock()
    websocket.send_json = AsyncMock()
    chat_id = uuid4()
    user_id = uuid4()
    payload = {"text": "hello"}

    await service.handle_event(
        websocket=websocket,
        user_id=user_id,
        data={
            "type": "send_message",
            "chat_id": str(chat_id),
            "payload": payload,
        },
    )

    service.message_service.send_message.assert_awaited_once()
    call_kwargs = service.message_service.send_message.await_args.kwargs
    assert call_kwargs["chat_id"] == chat_id
    assert call_kwargs["sender_id"] == user_id
    assert call_kwargs["message_create"].text == "hello"
    websocket.send_json.assert_not_awaited()


async def test_handle_event_keeps_unknown_event_error() -> None:
    service = make_service()
    websocket = MagicMock()
    websocket.send_json = AsyncMock()

    await service.handle_event(
        websocket=websocket,
        user_id=uuid4(),
        data={"type": "unknown"},
    )

    websocket.send_json.assert_awaited_once_with({
        "type": "error",
        "message": "Unknown event",
    })
