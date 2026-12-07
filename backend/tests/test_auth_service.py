from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.user_schema import UserCreate
from src.database.models import UserRole
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.services.auth_service import AuthService


def make_user_create(
    *,
    username: str = "alice",
    phone_number: str = "+15550000001",
) -> UserCreate:
    return UserCreate(
        username=username,
        phone_number=phone_number,
        is_active=True,
        password=SecretStr("safe-test-password"),
        confirm_password=SecretStr("safe-test-password"),
        role=UserRole.USER,
    )


def make_service() -> tuple[AuthService, MagicMock, MagicMock]:
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    # Returning False ensures exceptions raised inside the UoW are propagated.
    uow.__aexit__ = AsyncMock(return_value=False)

    uow.users = MagicMock()
    uow.users.get_user_with_username = AsyncMock(return_value=None)
    uow.users.create = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = AuthService(uow_factory=uow_factory, jwt_handler=MagicMock())
    return service, uow_factory, uow


@pytest.mark.asyncio
async def test_add_new_user_creates_user_with_hashed_password(monkeypatch: pytest.MonkeyPatch) -> None:
    service, uow_factory, uow = make_service()
    user = make_user_create()
    created_user_id = uuid4()
    
    uow.users.create.return_value = SimpleNamespace(id=created_user_id)
    hash_password = MagicMock(return_value="argon2$test-hash")

    monkeypatch.setattr("src.services.auth_service.hash_password", hash_password)

    result = await service.add_new_user(user)

    assert result == {"detail": "The user has been successfully registered"}

    uow_factory.assert_called_once_with()
    uow.users.get_user_with_username.assert_awaited_once_with(username="alice")

    hash_password.assert_called_once_with(user.password)

    uow.users.create.assert_awaited_once_with(
        username="alice",
        password="argon2$test-hash",
        role=UserRole.USER,
        phone_number="+15550000001",
    )


@pytest.mark.asyncio
async def test_add_new_user_rejects_existing_username(monkeypatch: pytest.MonkeyPatch) -> None:
    service, _, uow = make_service()
    user = make_user_create()

    uow.users.get_user_with_username.return_value = SimpleNamespace(username="alice")
    hash_password = MagicMock(return_value="should-not-be-used")

    monkeypatch.setattr("src.services.auth_service.hash_password", hash_password)

    with pytest.raises(BadRequestException, match="The user already exists"):
        await service.add_new_user(user)

    hash_password.assert_not_called()
    uow.users.create.assert_not_awaited()


@pytest.mark.asyncio
async def test_add_new_user_wraps_database_error() -> None:
    service, _, uow = make_service()

    uow.users.create.side_effect = SQLAlchemyError("insert failed")

    with pytest.raises(DatabaseException, match="Database error") as error:
        await service.add_new_user(make_user_create())

    assert isinstance(error.value.__cause__, SQLAlchemyError)
    uow.__aexit__.assert_awaited_once()
