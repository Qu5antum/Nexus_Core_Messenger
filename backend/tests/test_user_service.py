from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.api.schemas.user_schema import UserOut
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
    redis.get.return_value = UserOut.model_validate(user).model_dump_json()
    service.helper.get_user_obj_or_404 = AsyncMock()

    result = await service.get_current_user_profile(user.id)

    assert isinstance(result, UserOut)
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

    assert isinstance(result, UserOut)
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
