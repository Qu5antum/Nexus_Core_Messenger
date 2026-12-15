from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from src.api.schemas.user_schema import CurrentUserOut, UserOut, UserUpdate
from src.exception_handlers.db_exception import DatabaseException
from src.exception_handlers.file_exception import FileNotFoundException
from src.exception_handlers.not_found_exception import NotFoundException
from src.services.user_service import UserService


def make_user_service() -> tuple[UserService, AsyncMock]:
    redis = AsyncMock()
    service = UserService(
        uow_factory=MagicMock(),
        redis_service=redis,
    )
    return service, redis


def make_user(user_id=None) -> SimpleNamespace:
    return SimpleNamespace(
        id=user_id or uuid4(),
        username="alice",
        phone_number="+15550000001",
        is_active=True,
        description="Test profile",
        avatar_url=None,
        last_seen_at=None,
        is_online=False,
        created_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
        updated_at=None,
    )


def make_update_profile_service() -> tuple[UserService, AsyncMock, MagicMock]:
    redis = AsyncMock()
    uow = MagicMock()
    uow.__aenter__ = AsyncMock(return_value=uow)
    uow.__aexit__ = AsyncMock(return_value=False)
    uow.users = MagicMock()
    uow.users.get = AsyncMock()
    uow.users.update = AsyncMock()

    uow_factory = MagicMock(return_value=uow)
    service = UserService(
        uow_factory=uow_factory,
        redis_service=redis,
    )
    return service, redis, uow


@pytest.mark.asyncio
async def test_get_user_profile_by_id_returns_cached_profile() -> None:
    service, redis = make_user_service()
    user = make_user()
    cached_profile = UserOut.model_validate(user).model_dump_json()
    redis.get.return_value = cached_profile
    service.helper.get_user_obj_or_404 = AsyncMock()

    result = await service.get_user_profile_by_id(user.id)

    assert isinstance(result, UserOut)
    assert result.id == user.id
    assert result.username == "alice"
    assert result.phone_number == "+15550000001"
    assert result.description == "Test profile"
    redis.get.assert_awaited_once_with(f"user:{user.id}")
    service.helper.get_user_obj_or_404.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_user_profile_by_id_loads_and_caches_on_cache_miss() -> None:
    service, redis = make_user_service()
    user = make_user()
    redis.get.return_value = None
    service.helper.get_user_obj_or_404 = AsyncMock(return_value=user)

    result = await service.get_user_profile_by_id(user.id)

    assert isinstance(result, UserOut)
    assert result.id == user.id
    assert result.username == user.username
    assert result.phone_number == user.phone_number
    assert result.description == user.description
    redis.get.assert_awaited_once_with(f"user:{user.id}")
    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user.id)
    redis.set.assert_awaited_once_with(
        f"user:{user.id}",
        result.model_dump_json(),
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_user_profile_by_id_propagates_not_found_and_does_not_cache() -> None:
    service, redis = make_user_service()
    user_id = uuid4()
    redis.get.return_value = None
    service.helper.get_user_obj_or_404 = AsyncMock(
        side_effect=NotFoundException("User not found")
    )

    with pytest.raises(NotFoundException, match="User not found"):
        await service.get_user_profile_by_id(user_id)

    redis.get.assert_awaited_once_with(f"user:{user_id}")
    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user_id)
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_profile_returns_cached_profile() -> None:
    service, redis = make_user_service()
    user = make_user()
    cache_key = f"user:profile:{user.id}"
    redis.get.return_value = CurrentUserOut.model_validate(user).model_dump_json()
    service.helper.get_user_obj_or_404 = AsyncMock()

    result = await service.get_current_user_profile(user.id)

    assert isinstance(result, CurrentUserOut)
    assert result.id == user.id
    assert result.username == user.username
    assert result.phone_number == user.phone_number
    assert result.description == user.description
    redis.get.assert_awaited_once_with(cache_key)
    service.helper.get_user_obj_or_404.assert_not_awaited()
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_current_user_profile_loads_and_caches_on_cache_miss() -> None:
    service, redis = make_user_service()
    user = make_user()
    cache_key = f"user:profile:{user.id}"
    redis.get.return_value = None
    service.helper.get_user_obj_or_404 = AsyncMock(return_value=user)

    result = await service.get_current_user_profile(user.id)

    assert isinstance(result, CurrentUserOut)
    assert result.id == user.id
    assert result.username == user.username
    assert result.phone_number == user.phone_number
    assert result.description == user.description
    redis.get.assert_awaited_once_with(cache_key)
    service.helper.get_user_obj_or_404.assert_awaited_once_with(user.id)
    redis.set.assert_awaited_once_with(
        cache_key,
        result.model_dump_json(),
        expire_seconds=300,
    )


@pytest.mark.asyncio
async def test_get_current_user_profile_propagates_not_found_without_caching() -> None:
    service, redis = make_user_service()
    user_id = uuid4()
    cache_key = f"user:profile:{user_id}"
    redis.get.return_value = None
    service.helper.get_user_obj_or_404 = AsyncMock(
        side_effect=NotFoundException("User not found")
    )

    with pytest.raises(NotFoundException, match="User not found"):
        await service.get_current_user_profile(user_id)

    redis.get.assert_awaited_once_with(cache_key)
    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id)
    redis.set.assert_not_awaited()


@pytest.mark.asyncio
async def test_get_user_avatar_profile_returns_file_response_for_existing_avatar(
    tmp_path,
) -> None:
    service, _ = make_user_service()
    user = make_user()
    avatar_path = tmp_path / "avatar.png"
    avatar_path.write_bytes(b"fake image bytes")
    user.avatar_url = str(avatar_path)
    service.helper.get_user_obj_or_404 = AsyncMock(return_value=user)

    result = await service.get_user_avatar_profile(user.id)

    assert result.path == avatar_path
    assert result.media_type == "image/*"
    assert result.headers["cache-control"] == "no-store"
    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user.id)


@pytest.mark.asyncio
async def test_get_user_avatar_profile_raises_when_user_has_no_avatar() -> None:
    service, _ = make_user_service()
    user = make_user()
    user.avatar_url = None
    service.helper.get_user_obj_or_404 = AsyncMock(return_value=user)

    with pytest.raises(FileNotFoundException, match="Avatar file not found"):
        await service.get_user_avatar_profile(user.id)

    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user.id)


@pytest.mark.asyncio
async def test_get_user_avatar_profile_raises_when_avatar_file_does_not_exist(
    tmp_path,
) -> None:
    service, _ = make_user_service()
    user = make_user()
    user.avatar_url = str(tmp_path / "missing-avatar.png")
    service.helper.get_user_obj_or_404 = AsyncMock(return_value=user)

    with pytest.raises(FileNotFoundException, match="Avatar file not found"):
        await service.get_user_avatar_profile(user.id)

    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user.id)


@pytest.mark.asyncio
async def test_get_user_avatar_profile_propagates_user_not_found() -> None:
    service, _ = make_user_service()
    user_id = uuid4()
    service.helper.get_user_obj_or_404 = AsyncMock(
        side_effect=NotFoundException("User not found")
    )

    with pytest.raises(NotFoundException, match="User not found"):
        await service.get_user_avatar_profile(user_id)

    service.helper.get_user_obj_or_404.assert_awaited_once_with(user_id=user_id)


@pytest.mark.asyncio
async def test_update_profile_updates_fields_and_invalidates_user_caches() -> None:
    service, redis, uow = make_update_profile_service()
    user = make_user()
    uow.users.get.return_value = user
    user_update = UserUpdate(
        username="alice-updated",
        phone_number="+15550000002",
        description="Updated description",
    )

    result = await service.update_profile(user.id, user_update)

    assert result == {"detail": "User profile updated"}
    uow.users.get.assert_awaited_once_with(user.id)
    uow.users.update.assert_awaited_once_with(
        user,
        {
            "username": "alice-updated",
            "phone_number": "+15550000002",
            "description": "Updated description",
        },
    )
    assert redis.delete.await_args_list == [
        call(f"user:{user.id}"),
        call(f"user:profile:{user.id}"),
    ]


@pytest.mark.asyncio
async def test_update_profile_replaces_avatar_and_deletes_old_file() -> None:
    service, redis, uow = make_update_profile_service()
    user = make_user()
    user.avatar_url = "avatars/old.png"
    uow.users.get.return_value = user
    service.file_service.save_avatar_file = AsyncMock(
        return_value="avatars/new.png"
    )
    service.file_service.delete_file = AsyncMock()
    avatar_file = object()
    user_update = UserUpdate(username="alice-updated")

    result = await service.update_profile(
        user.id,
        user_update,
        avatar_file=avatar_file,
    )

    assert result == {"detail": "User profile updated"}
    service.file_service.save_avatar_file.assert_awaited_once_with(
        user_id=user.id,
        file=avatar_file,
    )
    uow.users.update.assert_awaited_once_with(
        user,
        {"username": "alice-updated", "avatar_url": "avatars/new.png"},
    )
    service.file_service.delete_file.assert_awaited_once_with(
        file_key="avatars/old.png"
    )
    assert redis.delete.await_count == 2


@pytest.mark.asyncio
async def test_update_profile_raises_not_found_without_updating_or_invalidating_cache() -> None:
    service, redis, uow = make_update_profile_service()
    user_id = uuid4()
    uow.users.get.return_value = None

    with pytest.raises(NotFoundException, match="User not found"):
        await service.update_profile(
            user_id,
            UserUpdate(username="alice-updated"),
        )

    uow.users.update.assert_not_awaited()
    redis.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_update_profile_wraps_database_error_and_removes_new_avatar() -> None:
    service, redis, uow = make_update_profile_service()
    user = make_user()
    uow.users.get.return_value = user
    uow.users.update.side_effect = SQLAlchemyError("update failed")
    service.file_service.save_avatar_file = AsyncMock(
        return_value="avatars/new.png"
    )
    service.file_service.delete_file = AsyncMock()
    avatar_file = object()

    with pytest.raises(DatabaseException, match="Database error"):
        await service.update_profile(
            user.id,
            UserUpdate(username="alice-updated"),
            avatar_file=avatar_file,
        )

    service.file_service.delete_file.assert_awaited_once_with(
        file_key="avatars/new.png"
    )
    redis.delete.assert_not_awaited()
