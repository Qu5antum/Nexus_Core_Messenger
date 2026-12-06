from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
import logging
from typing import Callable

from src.auth.jwt_bearer import CurrentUser
from src.auth.jwt_handler import JWTHandler
from src.exception_handlers.user_exceptions import UnauthorizedException
from src.redis.redis_service import RedisService
from src.websocket.connectoin_manager import ConnectionManager
from src.websocket.websocket_service import WebsocketService
from src.services.message_service import MessageService
from src.transactions.unit_of_work import UnitOfWork
from src.api.dependencies.uow import get_uow_factory
from src.api.dependencies.redis import get_redis_service

logger = logging.getLogger("websocket")

jwt_handler = JWTHandler()
current_user = CurrentUser(jwt_handler=jwt_handler)
manager = ConnectionManager()

websocket_route = APIRouter(
    prefix="/api",
    tags=["Websocket"],
)


async def get_message_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
    redis_service: RedisService = Depends(get_redis_service)
):
    return MessageService(uow_factory=uow_factory, redis_service=redis_service)


def get_websocket_service(
    uow_factory: Callable[[], UnitOfWork] = Depends(get_uow_factory),
    redis_service: RedisService = Depends(get_redis_service),
    message_service: MessageService = Depends(get_message_service),
):
    return WebsocketService(
        uow_factory=uow_factory,
        manager=manager,
        message_service=message_service,
        redis=redis_service
    )


@websocket_route.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str,
    websocket_service: WebsocketService = Depends(get_websocket_service),
):
    user_id = None
    try:
        user_id = await current_user.get_current_user_ws(token=token)
        
        await websocket_service.connect(
            websocket=websocket,
            user_id=user_id,
        )

        while True:
            data = await websocket.receive_json()
            event_type = data.get("type")

            if event_type is None:
                await websocket.send_json({
                    "type": "error",
                    "message": "Missing event type",
                })
                continue

            await websocket_service.handle_event(
                websocket=websocket,
                user_id=user_id,
                data=data,
            )

    except UnauthorizedException as e:
        logger.error(f"User unauthorized: {e}")
        try:
            await websocket.close(code=1008)
        except Exception:
            pass

    except WebSocketDisconnect as e:
        logger.info(f"User disconnected: {e}")
        if user_id is not None:
            await websocket_service.disconnect(
                user_id=user_id,
                websocket=websocket,
            )

    except Exception as e:
        logger.exception(f"Unexpected WebSocket error: {e}")
        if user_id is not None:
            try:
                await websocket_service.disconnect(
                    user_id=user_id,
                    websocket=websocket,
                )
            except Exception:
                pass