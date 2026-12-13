from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .base_repository import BaseRepository
from src.database.models import UserContact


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
    