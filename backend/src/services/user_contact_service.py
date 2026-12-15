from typing import Callable
from uuid import UUID
import logging
from sqlalchemy.exc import SQLAlchemyError, IntegrityError
import json

from src.transactions.unit_of_work import UnitOfWork
from src.redis.redis_service import RedisService
from .helper import Helper
from src.api.schemas.user_contact_schema import UserContactCreate, UserContactUpdate, UserContactResponse
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.access_denied_exception import AccessDeniedException
from src.core.config import settings

logger = logging.getLogger("user_contact")


class UserContactService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], redis_service: RedisService):
        self.uow_factory = uow_factory
        self.helper = Helper(self.uow_factory)
        self.redis = redis_service

    @staticmethod
    def _get_contact_cache_key(current_user_id: UUID) -> str:
        return f"contact:user:{current_user_id}"

    async def create_contact(self, current_user_id: UUID, contact_create: UserContactCreate) -> dict[str, str]:
        try:
            async with self.uow_factory() as uow:
                user = await uow.users.get_user_by_phone_number(contact_create.phone_number)

                if not user:
                    logger.warning("User not found by phone number: %s", contact_create.phone_number)

                    raise NotFoundException("Uset not found by phone number")

                if user.id == current_user_id:
                    logger.warning("User cannot add contact themselfs: %s", current_user_id)

                    raise BadRequestException("User cannot add contact themselfs")

                await uow.user_contacts.create(
                    owner_id=current_user_id,
                    contact_user_id=user.id,
                    alias=contact_create.alias
                )

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Error while creating new contact: {e}",
                exc_info=True,
                extra={"user_id": str(current_user_id)}
            )

            raise DatabaseException("Error while creating new contact") from e

        logger.info("User contacts removed from cache, user id: %s", current_user_id)
        
        await self.redis.delete(self._get_contact_cache_key(current_user_id))

        logger.info(
            "Successful creating new contact, phone_number: %s, current user id: %s", 
            contact_create.phone_number,
            current_user_id
        )

        return {"detail": "Successfuly creating user contact"}

    async def update_contact(self, contact_id: UUID, current_user_id: UUID, contact_update: UserContactUpdate) -> dict[str, str]:
        try:
            async with self.uow_factory() as uow:
                user_contact = await uow.user_contacts.get(contact_id)

                if not user_contact:
                    logger.warning("User contact not found, %s", contact_id)

                    raise NotFoundException("User contact not found")

                if user_contact.owner_id != current_user_id:
                    logger.warning("User does not have this contact, contact id: %s, current user id: %s", contact_id, current_user_id)

                    raise AccessDeniedException("User does not have this contact")

                data = contact_update.model_dump(
                    exclude_unset=True
                )

                await uow.user_contacts.update(user_contact, data)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Error while updating new contact: {e}",
                exc_info=True,
                extra={"user_id": str(current_user_id)}
            )

            raise DatabaseException("Error while updating new contact") from e

        logger.info("User contacts removed from cache, user id: %s", current_user_id)
        
        await self.redis.delete(self._get_contact_cache_key(current_user_id))

        logger.info("User contact successfuly updated: %s", contact_id)

        return {"detail": "User contact successfuly updated"}

    async def delete_contact(self, contact_id: UUID, current_user_id: UUID) -> dict[str, str]:
        try:
            async with self.uow_factory() as uow:
                user_contact = await uow.user_contacts.get(contact_id)

                if not user_contact:
                    logger.warning("User contact not found, %s", contact_id)

                    raise NotFoundException("User contact not found")

                if user_contact.owner_id != current_user_id:
                    logger.warning("User does not have this contact, contact id: %s, current user id: %s", contact_id, current_user_id)

                    raise AccessDeniedException("User does not have this contact")

                await uow.user_contacts.delete(user_contact)

        except (SQLAlchemyError, IntegrityError) as e:
            logger.error(
                f"Error while deleting new contact: {e}",
                exc_info=True,
                extra={"user_id": str(current_user_id)}
            )

            raise DatabaseException("Error while deleting new contact") from e

        logger.info("User contacts removed from cache, user id: %s", current_user_id)

        await self.redis.delete(self._get_contact_cache_key(current_user_id))

        logger.info("User contact successfuly deleted: %s", contact_id)

        return {"detail": "User contact successfuly deleted"}

    async def get_contacts(self, current_user_id: UUID) -> list[UserContactResponse]:
        cache_key = self._get_contact_cache_key(current_user_id)

        cached_data = await self.redis.get(cache_key) 

        if cached_data:
            logger.info("User contacts fetched from redis")

            return [
                UserContactResponse.model_validate(item)
                for item in json.loads(cached_data)
            ]

        async with self.uow_factory() as uow:
            user_contacts = await uow.user_contacts.get_user_contacts(current_user_id)

        serialized = [
            UserContactResponse.model_validate(contact).model_dump(mode="json")
            for contact in user_contacts
        ]

        await self.redis.set(
            cache_key,
            json.dumps(serialized),
            expire_seconds=settings.TTL_SECONDS_5_MINUTE
        )

        logger.info("Successful response of contacts, current user: %s", current_user_id)

        return [
            UserContactResponse.model_validate(contact)
            for contact in user_contacts
        ]

    async def search_contacts(self, contact: str, current_user_id: UUID) -> list[UserContactResponse]:
        async with self.uow_factory() as uow:
            contacts = await uow.user_contacts.search_contact_of_user(contact, current_user_id)

        logger.info("Successful response of contact of user: %s", current_user_id)

        return contacts
    