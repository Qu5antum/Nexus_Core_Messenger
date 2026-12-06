import logging
from uuid import UUID
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from fastapi import UploadFile
from fastapi.responses import FileResponse
from pathlib import Path
import json
from typing import Callable

from src.api.schemas.user_schema import UserOut, UserUpdate
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.file_service import FileService
from .helper import Helper
from src.exception_handlers.file_exception import FileNotFoundException
from src.redis.redis_service import RedisService
from src.transactions.unit_of_work import UnitOfWork

logger = logging.getLogger("user")


class UserService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], redis_service: RedisService):
        self.uow_factory = uow_factory
        self.file_service = FileService()
        self.helper = Helper(self.uow_factory)
        self.redis = redis_service

    @staticmethod
    def _get_user_by_id_cache_key(user_id: UUID) -> str:
        return f"user:{user_id}"

    @staticmethod
    def _get_user_profile_by_id_cache_key(current_user_id: UUID) -> str:
        return f"user:profile:{current_user_id}"

    async def get_user_by_phone_number(self, phone_number: str) -> UserOut:
        async with self.uow_factory() as uow:
            user = await uow.users.get_user_by_phone_number(phone_number=phone_number)

            if not user: 
                logger.warning(
                    "User not found by this number",
                    extra={"phone_number": phone_number}
                )

                return NotFoundException("User not found")

            logger.info("Successful response of user")

        return user

    async def get_user_profile_by_id(self, user_id: UUID) -> UserOut:
        cache_key = self._get_user_by_id_cache_key(user_id)

        cached_data = await self.redis.get(cache_key)

        if cached_data:
            logger.info("User fetched from Redis cached")

            return UserOut.model_validate(json.loads(cached_data))

        user = await self.helper.get_user_obj_or_404(user_id=user_id)

        response = UserOut.model_validate(user)

        await self.redis.set(
            cache_key,
            response.model_dump_json(),
            expire_seconds=300
        )

        logger.info(f"Successful response of user by id, user_id: {user_id}")

        return response

    async def get_current_user_profile(self, current_user_id: UUID) -> UserOut:
        cache_key = self._get_user_profile_by_id_cache_key(current_user_id)

        cached_data = await self.redis.get(cache_key)

        if cached_data:
            logger.info(f"User fetched from redis: {current_user_id}")

            return UserOut.model_validate(json.loads(cached_data))

        user = await self.helper.get_user_obj_or_404(current_user_id)

        response = UserOut.model_validate(user)

        await self.redis.set(
            cache_key,
            response.model_dump_json(),
            expire_seconds=300
        )

        logger.info(f"Successful response of user by id, user_id: {current_user_id}")

        return response

    async def update_profile(self, current_user_id: UUID, user_update: UserUpdate, avatar_file: UploadFile | None = None) -> dict[str, str]:
        new_file_key: str | None = None
        old_avatar_key: str | None = None

        if avatar_file:
            new_file_key = await self.file_service.save_avatar_file(
                user_id=current_user_id,
                file=avatar_file,
            )

        try:
            async with self.uow_factory() as uow:
                user = await uow.users.get(current_user_id)

                if not user:
                    logger.info("User not found, user id: %s", current_user_id)

                    raise NotFoundException("User not found")

                data = user_update.model_dump(
                    exclude_unset=True,
                    exclude_none=True
                )

                if new_file_key:
                    old_avatar_key = user.avatar_url
                    data["avatar_url"] = new_file_key

                await uow.users.update(user, data)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Error, profile not updated: {e}",
                extra={"user_id": str(current_user_id)},
            )

            if new_file_key:
                await self.file_service.delete_file(file_key=new_file_key)

            raise DatabaseException("Database error, while update user profile") from e

        if old_avatar_key and new_file_key and old_avatar_key != new_file_key:
            await self.file_service.delete_file(file_key=old_avatar_key)

        await self.redis.delete(self._get_user_by_id_cache_key(current_user_id))
        await self.redis.delete(self._get_user_profile_by_id_cache_key(current_user_id))

        logger.info(f"User removed from redis cache key, user_id: {current_user_id}")
        logger.info("User profile successfully updated")

        return {"detail": "User profile updated"}

    async def get_user_avatar_profile(self, user_id: UUID) -> FileResponse:
        user = await self.helper.get_user_obj_or_404(user_id=user_id)

        if not user.avatar_url:
            logger.warning("Avatar file not found")

            raise FileNotFoundException("Avatar file not found")

        file_path = Path(user.avatar_url)

        if not file_path.is_file():
            logger.warning("Avatar file not found")

            raise FileNotFoundException("Avatar file not found")

        return FileResponse(
            path=file_path,
            media_type="image/*",
            headers={"Cache-Control": "no-store"},
        )
