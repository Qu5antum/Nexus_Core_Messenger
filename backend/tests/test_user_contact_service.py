import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.user_contact_schema import (
    UserContactCreate,
    UserContactResponse,
    UserContactUpdate,
)
from src.exception_handlers.access_denied_exception import AccessDeniedException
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
    uow.user_contacts.get = AsyncMock()
    uow.user_contacts.update = AsyncMock()
    uow.user_contacts.delete = AsyncMock()
    uow.user_contacts.get_user_contacts = AsyncMock()
    uow.user_contacts.search_contact_of_user = AsyncMock()

    service = UserContactService(
        uow_factory=MagicMock(return_value=uow),
        redis_service=redis,
    )
    return service, redis, uow


def make_contact(owner_id=None) -> SimpleNamespace:
    timestamp = datetime(2025, 1, 1, tzinfo=timezone.utc)
    contact_user_id = uuid4()
    return SimpleNamespace(
        id=uuid4(),
        owner_id=owner_id or uuid4(),
        contact_user_id=contact_user_id,
        contact_user=SimpleNamespace(
            id=contact_user_id,
            username="bob",
            phone_number="+15550000002",
            is_active=True,
            description=None,
            avatar_url=None,
            last_seen_at=None,
            is_online=False,
            created_at=timestamp,
            updated_at=None,
        ),
        alias="Work",
        created_at=timestamp,
        updated_at=None,
    )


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


@pytest.mark.asyncio
async def test_update_contact_updates_alias_and_invalidates_cache() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=owner_id)
    uow.user_contacts.get.return_value = user_contact
    contact_update = UserContactUpdate(alias=" Work ")

    result = await service.update_contact(contact_id, owner_id, contact_update)

    assert result == {"detail": "User contact successfuly updated"}
    uow.user_contacts.get.assert_awaited_once_with(contact_id)
    uow.user_contacts.update.assert_awaited_once_with(
        user_contact,
        {"alias": "Work"},
    )
    redis.delete.assert_awaited_once_with(f"contact:user:{owner_id}")


@pytest.mark.asyncio
async def test_update_contact_can_clear_alias() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=owner_id, alias="Old name")
    uow.user_contacts.get.return_value = user_contact

    result = await service.update_contact(
        contact_id,
        owner_id,
        UserContactUpdate(alias=None),
    )

    assert result == {"detail": "User contact successfuly updated"}
    uow.user_contacts.update.assert_awaited_once_with(
        user_contact,
        {"alias": None},
    )
    redis.delete.assert_awaited_once_with(f"contact:user:{owner_id}")


@pytest.mark.asyncio
async def test_update_contact_propagates_not_found_without_updating_or_clearing_cache() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    uow.user_contacts.get.side_effect = NotFoundException("User contact not found")

    with pytest.raises(NotFoundException, match="User contact not found"):
        await service.update_contact(
            contact_id,
            owner_id,
            UserContactUpdate(alias="Work"),
        )

    uow.user_contacts.update.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_contact_rejects_contact_owned_by_another_user() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=uuid4())
    uow.user_contacts.get.return_value = user_contact

    with pytest.raises(AccessDeniedException, match="User does not have this contact"):
        await service.update_contact(
            contact_id,
            owner_id,
            UserContactUpdate(alias="Work"),
        )

    uow.user_contacts.update.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_contact_wraps_database_error() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=owner_id)
    uow.user_contacts.get.return_value = user_contact
    uow.user_contacts.update.side_effect = SQLAlchemyError("update failed")

    with pytest.raises(DatabaseException, match="Error while updating new contact"):
        await service.update_contact(
            contact_id,
            owner_id,
            UserContactUpdate(alias="Work"),
        )

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_contact_deletes_contact_and_invalidates_cache() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=owner_id)
    uow.user_contacts.get.return_value = user_contact

    result = await service.delete_contact(contact_id, owner_id)

    assert result == {"detail": "User contact successfuly deleted"}
    uow.user_contacts.get.assert_awaited_once_with(contact_id)
    uow.user_contacts.delete.assert_awaited_once_with(user_contact)
    redis.delete.assert_awaited_once_with(f"contact:user:{owner_id}")


@pytest.mark.asyncio
async def test_delete_contact_propagates_not_found_without_deleting_or_clearing_cache() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    uow.user_contacts.get.side_effect = NotFoundException("User contact not found")

    with pytest.raises(NotFoundException, match="User contact not found"):
        await service.delete_contact(contact_id, owner_id)

    uow.user_contacts.delete.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_contact_rejects_contact_owned_by_another_user() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=uuid4())
    uow.user_contacts.get.return_value = user_contact

    with pytest.raises(AccessDeniedException, match="User does not have this contact"):
        await service.delete_contact(contact_id, owner_id)

    uow.user_contacts.delete.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_delete_contact_wraps_database_error() -> None:
    service, redis, uow = make_service()
    contact_id = uuid4()
    owner_id = uuid4()
    user_contact = SimpleNamespace(owner_id=owner_id)
    uow.user_contacts.get.return_value = user_contact
    uow.user_contacts.delete.side_effect = SQLAlchemyError("delete failed")

    with pytest.raises(DatabaseException, match="Error while deleting new contact"):
        await service.delete_contact(contact_id, owner_id)

    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_contacts_returns_cached_contacts_without_database_lookup() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contact = make_contact(owner_id)
    serialized_contact = UserContactResponse.model_validate(contact).model_dump(
        mode="json"
    )
    redis.get.return_value = json.dumps([serialized_contact])

    result = await service.get_contacts(owner_id)

    assert len(result) == 1
    assert isinstance(result[0], UserContactResponse)
    assert result[0].owner_id == owner_id
    assert result[0].alias == "Work"
    redis.get.assert_awaited_once_with(f"contact:user:{owner_id}")
    uow.user_contacts.get_user_contacts.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_contacts_loads_and_caches_contacts_on_cache_miss() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contact = make_contact(owner_id)
    redis.get.return_value = None
    uow.user_contacts.get_user_contacts = AsyncMock(return_value=[contact])
    expected_serialized = json.dumps(
        [UserContactResponse.model_validate(contact).model_dump(mode="json")]
    )

    result = await service.get_contacts(owner_id)

    assert len(result) == 1
    assert isinstance(result[0], UserContactResponse)
    assert result[0].id == contact.id
    assert result[0].contact_user.username == "bob"
    uow.user_contacts.get_user_contacts.assert_awaited_once_with(owner_id)
    redis.set.assert_awaited_once_with(
        f"contact:user:{owner_id}",
        expected_serialized,
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_contacts_caches_empty_list_on_cache_miss() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    redis.get.return_value = None
    uow.user_contacts.get_user_contacts = AsyncMock(return_value=[])

    result = await service.get_contacts(owner_id)

    assert result == []
    uow.user_contacts.get_user_contacts.assert_awaited_once_with(owner_id)
    redis.set.assert_awaited_once_with(
        f"contact:user:{owner_id}",
        "[]",
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_search_contacts_returns_matching_contacts() -> None:
    service, redis, uow = make_service()
    owner_id = uuid4()
    contacts = [make_contact(owner_id), make_contact(owner_id)]
    uow.user_contacts.search_contact_of_user.return_value = contacts

    result = await service.search_contacts(" bob ", owner_id)

    assert result == contacts
    uow.user_contacts.search_contact_of_user.assert_awaited_once_with(
        " bob ",
        owner_id,
    )
    redis.get.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_search_contacts_returns_empty_list_when_nothing_matches() -> None:
    service, _, uow = make_service()
    owner_id = uuid4()
    uow.user_contacts.search_contact_of_user.return_value = []

    result = await service.search_contacts("unknown", owner_id)

    assert result == []
    uow.user_contacts.search_contact_of_user.assert_awaited_once_with(
        "unknown",
        owner_id,
    )


@pytest.mark.asyncio
async def test_search_contacts_propagates_repository_error() -> None:
    service, _, uow = make_service()
    owner_id = uuid4()
    error = SQLAlchemyError("search failed")
    uow.user_contacts.search_contact_of_user.side_effect = error

    with pytest.raises(SQLAlchemyError, match="search failed"):
        await service.search_contacts("bob", owner_id)

    uow.user_contacts.search_contact_of_user.assert_awaited_once_with(
        "bob",
        owner_id,
    )
