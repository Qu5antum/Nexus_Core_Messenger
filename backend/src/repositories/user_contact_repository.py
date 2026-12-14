from uuid import UUID
from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload, contains_eager
from typing import Optional

from .base_repository import BaseRepository
from src.database.models import User, UserContact


class UserContactRepository(BaseRepository):
    model = UserContact

    async def get_user_contacts(self, current_user_id: UUID) -> list[UserContact]:
        result = await self.session.execute(
            select(self.model)
            .where(self.model.owner_id == current_user_id)
            .options(selectinload(self.model.contact_user))
            .order_by(self.model.created_at.desc(), self.model.id.desc())
        )

        return list(result.scalars().all())

    async def get_user_id_by_contact_id(self, contact_id: UUID, current_user_id: UUID) -> Optional[UUID]:
        result = await self.session.execute(
            select(self.model.contact_user_id)
            .where(
                self.model.owner_id == current_user_id,
                self.model.id == contact_id
            )
        )

        return result.scalar_one_or_none()

    async def search_contact_of_user(self, contact: str, current_user_id: UUID) -> list[UserContact]:
        cleaned = contact.strip()

        if not cleaned:
            return []

        search_pattern = f"%{cleaned}%"

        result = await self.session.execute(
            select(self.model)
            .join(self.model.contact_user)
            .options(contains_eager(self.model.contact_user))
            .where(
                self.model.owner_id == current_user_id,
                or_(
                    self.model.alias.ilike(search_pattern),
                    User.username.ilike(search_pattern),
                    User.phone_number.ilike(search_pattern),
                ),
            )
            .order_by(self.model.created_at.desc(), self.model.id.desc())
        )

        return list(result.scalars().all())
