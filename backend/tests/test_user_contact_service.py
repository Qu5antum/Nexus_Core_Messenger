from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.user_contact_schema import UserContactCreate
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.user_contact_service import UserContactService


def make_service() -> tuple[UserContactService, AsyncMock, MagicMock]:
    redis = AsyncMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)
    uow.users = MagicMock()
    uow.users.get_user_by_phone_number = AsyncMock()
    uow.user_contacts = MagicMock()
    uow.user_contacts.create = AsyncMock()

    service = UserContactService(
        uow_factory=MagicMock(return_value=uow),
        redis_service=redis,
    )
    return service, redis, uow


@pytest.mark.asyncio
async def test_create_contact_creates_contact_and_invalidates_cache() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contact_user = SimpleNamespace(id=uuid4())
    uow.users.get_user_by_phone_number.return_value = contact_user
    contact_create = UserContactCreate(
        phone_number=" +15550000002 ",
        alias="Work",
    )

    result = await service.create_contact(owner_id, contact_create)

    assert result == {"detail": "Successfuly creating user contact"}
    uow.users.get_user_by_phone_number.assert_awaited_once_with("+15550000002")
    uow.user_contacts.create.assert_awaited_once_with(
        owner_id=owner_id,
        contact_user_id=contact_user.id,
        alias="Work",
    )
    redis.delete.assert_awaited_once_with(f"contact:user:{owner_id}")


@pytest.mark.asyncio
async def test_create_contact_raises_not_found_when_phone_number_is_unknown() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contact_create = UserContactCreate(phone_number="+15550000002")
    uow.users.get_user_by_phone_number.return_value = None

    with pytest.raises(NotFoundException, match="Uset not found by phone number"):
        await service.create_contact(owner_id, contact_create)

    uow.user_contacts.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_contact_rejects_adding_current_user() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    uow.users.get_user_by_phone_number.return_value = SimpleNamespace(id=owner_id)
    contact_create = UserContactCreate(phone_number="+15550000001")

    with pytest.raises(BadRequestException, match="User cannot add contact themselfs"):
        await service.create_contact(owner_id, contact_create)

    uow.user_contacts.create.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_contact_wraps_database_error() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contact_user = SimpleNamespace(id=uuid4())
    uow.users.get_user_by_phone_number.return_value = contact_user
    uow.user_contacts.create.side_effect = SQLAlchemyError("insert failed")
    contact_create = UserContactCreate(phone_number="+15550000002")

    with pytest.raises(DatabaseException, match="Error while creating new contact"):
        await service.create_contact(owner_id, contact_create)

    redis.delete.assert_not_awaited()
