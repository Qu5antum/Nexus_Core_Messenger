from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4
import pytest
from jose import JWTError
from pydantic import SecretStr
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.user_schema import UserCreate
from src.database.models import UserRole
from src.exception_handlers.bad_request_exception import BadRequestException
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.not_found_exception import NotFoundException
from src.exception_handlers.user_exceptions import UnauthorizedException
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
    uow.users.get = AsyncMock()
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


@pytest.mark.asyncio
async def test_auth_user_returns_tokens_for_valid_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, uow = make_service()
    user_id = uuid4()

    stored_user = SimpleNamespace(
        id=user_id,
        username="alice",
        password="stored-password-hash",
        is_active=True,
        role=UserRole.USER,
    )

    uow.users.get_user_with_username.return_value = stored_user
    verify_password = MagicMock(return_value=True)

    monkeypatch.setattr("src.services.auth_service.verify_password", verify_password)

    service.jwt_handler.create_access_token.return_value = "access-token"
    service.jwt_handler.create_refresh_token.return_value = "refresh-token"
    credentials = SimpleNamespace(username="alice", password="correct-password")

    result = await service.auth_user(credentials)

    assert result == {
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "token_type": "bearer",
        "role": UserRole.USER,
    }

    uow.users.get_user_with_username.assert_awaited_once_with(username="alice")
    verify_password.assert_called_once_with("correct-password", "stored-password-hash")

    service.jwt_handler.create_access_token.assert_called_once()
    access_token_kwargs = service.jwt_handler.create_access_token.call_args.kwargs

    assert access_token_kwargs["subject"] == str(user_id)
    assert access_token_kwargs["role"] == UserRole.USER
    assert isinstance(access_token_kwargs["expires_delta"], timedelta)

    service.jwt_handler.create_refresh_token.assert_called_once_with(
        subject=str(user_id)
    )


@pytest.mark.asyncio
async def test_auth_user_rejects_unknown_username() -> None:
    service, _, uow = make_service()
    credentials = SimpleNamespace(username="missing-user", password="password")

    with pytest.raises(NotFoundException, match="User not found"):
        await service.auth_user(credentials)

    uow.users.get_user_with_username.assert_awaited_once_with(
        username="missing-user"
    )

    service.jwt_handler.create_access_token.assert_not_called()
    service.jwt_handler.create_refresh_token.assert_not_called()


@pytest.mark.asyncio
async def test_auth_user_rejects_invalid_password(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, uow = make_service()

    stored_user = SimpleNamespace(
        id=uuid4(),
        username="alice",
        password="stored-password-hash",
        is_active=True,
        role=UserRole.USER,
    )
    uow.users.get_user_with_username.return_value = stored_user
    verify_password = MagicMock(return_value=False)

    monkeypatch.setattr("src.services.auth_service.verify_password", verify_password)
    credentials = SimpleNamespace(username="alice", password="wrong-password")

    with pytest.raises(UnauthorizedException, match="Invalid credentials"):
        await service.auth_user(credentials)

    verify_password.assert_called_once_with("wrong-password", "stored-password-hash")
    service.jwt_handler.create_access_token.assert_not_called()
    service.jwt_handler.create_refresh_token.assert_not_called()


@pytest.mark.asyncio
async def test_auth_user_rejects_inactive_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, _, uow = make_service()

    stored_user = SimpleNamespace(
        id=uuid4(),
        username="alice",
        password="stored-password-hash",
        is_active=False,
        role=UserRole.USER,
    )

    uow.users.get_user_with_username.return_value = stored_user
    verify_password = MagicMock(return_value=True)

    monkeypatch.setattr("src.services.auth_service.verify_password", verify_password)
    credentials = SimpleNamespace(username="alice", password="correct-password")

    with pytest.raises(UnauthorizedException, match="User is inactive"):
        await service.auth_user(credentials)

    verify_password.assert_called_once_with("correct-password", "stored-password-hash")
    service.jwt_handler.create_access_token.assert_not_called()
    service.jwt_handler.create_refresh_token.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_token_returns_new_access_token_for_active_user() -> None:
    service, _, uow = make_service()
    user_id = uuid4()
    active_user = SimpleNamespace(id=user_id, role=UserRole.USER, is_active=True)
    service.jwt_handler.decode_token.return_value = {
        "token_type": "refresh",
        "sub": str(user_id),
    }
    service.jwt_handler.create_access_token.return_value = "new-access-token"
    uow.users.get.return_value = active_user

    result = await service.refresh_token("valid-refresh-token")

    assert result == {
        "access_token": "new-access-token",
        "token_type": "bearer",
    }
    service.jwt_handler.decode_token.assert_called_once_with("valid-refresh-token")
    uow.users.get.assert_awaited_once_with(user_id)
    service.jwt_handler.create_access_token.assert_called_once()
    access_token_kwargs = service.jwt_handler.create_access_token.call_args.kwargs
    assert access_token_kwargs["subject"] == str(user_id)
    assert access_token_kwargs["role"] == UserRole.USER
    assert isinstance(access_token_kwargs["expires_delta"], timedelta)
    service.jwt_handler.create_refresh_token.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_token_rejects_invalid_or_expired_token() -> None:
    service, uow_factory, _ = make_service()
    service.jwt_handler.decode_token.side_effect = JWTError("invalid token")

    with pytest.raises(UnauthorizedException, match="Token expired"):
        await service.refresh_token("invalid-refresh-token")

    uow_factory.assert_not_called()
    service.jwt_handler.create_access_token.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_token_rejects_access_token_type() -> None:
    service, uow_factory, _ = make_service()
    service.jwt_handler.decode_token.return_value = {
        "token_type": "access",
        "sub": str(uuid4()),
    }

    with pytest.raises(UnauthorizedException, match="Invalid token type"):
        await service.refresh_token("access-token")

    uow_factory.assert_not_called()
    service.jwt_handler.create_access_token.assert_not_called()


@pytest.mark.parametrize(
    "payload",
    [
        {"token_type": "refresh"},
        {"token_type": "refresh", "sub": "not-a-uuid"},
    ],
)
@pytest.mark.asyncio
async def test_refresh_token_rejects_missing_or_invalid_subject(
    payload: dict[str, str],
) -> None:
    service, uow_factory, _ = make_service()
    service.jwt_handler.decode_token.return_value = payload

    with pytest.raises(UnauthorizedException, match="Invalid token payload"):
        await service.refresh_token("refresh-token-with-invalid-subject")

    uow_factory.assert_not_called()
    service.jwt_handler.create_access_token.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_token_rejects_token_for_missing_user() -> None:
    service, _, uow = make_service()
    user_id = uuid4()
    service.jwt_handler.decode_token.return_value = {
        "token_type": "refresh",
        "sub": str(user_id),
    }
    uow.users.get.return_value = None

    with pytest.raises(NotFoundException, match="User not found"):
        await service.refresh_token("refresh-token-for-missing-user")

    uow.users.get.assert_awaited_once_with(user_id)
    service.jwt_handler.create_access_token.assert_not_called()


@pytest.mark.asyncio
async def test_refresh_token_rejects_inactive_user() -> None:
    service, _, uow = make_service()
    user_id = uuid4()
    inactive_user = SimpleNamespace(id=user_id, role=UserRole.USER, is_active=False)
    service.jwt_handler.decode_token.return_value = {
        "token_type": "refresh",
        "sub": str(user_id),
    }
    uow.users.get.return_value = inactive_user

    with pytest.raises(UnauthorizedException, match="User is inactive"):
        await service.refresh_token("refresh-token-for-inactive-user")

    uow.users.get.assert_awaited_once_with(user_id)
    service.jwt_handler.create_access_token.assert_not_called()
