from pydantic import BaseModel, Field, ConfigDict, field_validator
from typing import Optional
from uuid import UUID
from datetime import datetime

from .user_schema import UserOut


class UserContactCreate(BaseModel):
    phone_number: str = Field(min_length=1, max_length=20)
    alias: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @field_validator("phone_number")
    @classmethod
    def normalize_phone(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("Phone number must not be empty")
        return cleaned

    @field_validator("alias")
    @classmethod
    def normalize_alias(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class UserContactUpdate(BaseModel):
    alias: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @field_validator("alias")
    @classmethod
    def normalize_alias(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None


class UserContactResponse(BaseModel):
    id: UUID
    owner_id: UUID
    contact_user_id: UUID
    contact_user: UserOut
    alias: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

class UserContactPreviewResponse(BaseModel):
    id: UUID
    owner_id: UUID
    contact_user_id: UUID
    alias: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)
