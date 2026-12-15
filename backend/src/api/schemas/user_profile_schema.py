from pydantic import BaseModel, ConfigDict
from uuid import UUID
from datetime import datetime

from .user_contact_schema import UserContactPreviewResponse


class UserProfileResponse(BaseModel):
    id: UUID
    username: str
    phone_number: str
    description: str | None = None
    avatar_url: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    contacts: list[UserContactPreviewResponse] = []
    
    model_config = ConfigDict(from_attributes=True)
    