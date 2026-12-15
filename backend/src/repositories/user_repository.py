from sqlalchemy import select
from typing import Optional
from uuid import UUID
from datetime import datetime, timezone

from .base_repository import BaseRepository
from src.database.models import User, UserContact
from src.api.schemas.user_profile_schema import UserProfileResponse
from src.api.schemas.user_contact_schema import UserContactPreviewResponse


class UserRepository(BaseRepository):
    model = User

    async def get_user_with_username(self, username: str) -> Optional[User]:
        result = await self.session.execute(
            select(self.model).where(self.model.username == username)
        )

        return result.scalar_one_or_none()

    async def get_user_id_by_phone_number(self, phone_number: str) -> Optional[User]:
        result = await self.session.execute(
            select(self.model.id).where(self.model.phone_number == phone_number)
        )

        return result.scalar_one_or_none()

    async def get_user_by_phone_number(self, phone_number: str) -> Optional[User]:
        result = await self.session.execute(
            select(self.model).where(self.model.phone_number == phone_number)
        )

        return result.scalar_one_or_none()

    async def get_username_by_user_id(self, user_id: UUID) -> str | None:
        result = await self.session.execute(
            select(self.model.username)
            .where(self.model.id == user_id)
        )

        return result.scalar_one_or_none()

    async def get_user_avatar_url_by_id(self, user_id: UUID) -> str | None:
        result = await self.session.execute(
            select(self.model.avatar_url)
            .where(self.model.id==user_id)
        )

        return result.scalar_one_or_none()

    async def update_user_last_seen(self, user_id: UUID) -> None:
        user = await self.session.get(self.model, user_id)

        if not user:
            return 

        user.last_seen_at = datetime.now(timezone.utc)
        await self.session.commit()

    async def get_user_last_seen_at(self, user_id: UUID) -> datetime | None:
        result = await self.session.execute(
            select(self.model.last_seen_at)
            .where(self.model.id == user_id)
        )

        return result.scalar_one_or_none()

    async def get_user_profile_with_alias(
        self,
        user_id: UUID,
        current_user_id: UUID,
    ) -> Optional[UserProfileResponse]:
        user_result = await self.session.execute(
            select(self.model).where(self.model.id == user_id)
        )
        user = user_result.scalar_one_or_none()
        if user is None:
            return None

        contact_result = await self.session.execute(
            select(UserContact).where(
                UserContact.owner_id == current_user_id,
                UserContact.contact_user_id == user_id,
            )
        )
        contact = contact_result.scalar_one_or_none()

        contacts_dto = (
            [UserContactPreviewResponse.model_validate(contact)]
            if contact is not None
            else []
        )

        return UserProfileResponse(
            id=user.id,
            username=user.username,
            phone_number=user.phone_number,
            description=user.description,
            avatar_url=user.avatar_url,
            created_at=user.created_at,
            updated_at=user.updated_at,
            contacts=contacts_dto,
        )
    