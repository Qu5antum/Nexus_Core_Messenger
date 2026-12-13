from pydantic import BaseModel, SecretStr, ConfigDict, EmailStr
from uuid import UUID
from datetime import datetime
from typing import Optional

from src.database.models import UserRole


class UserBase(BaseModel):
    username: str
    phone_number: str
    is_active: bool
    description: str | None = None
    avatar_url: str | None = None

class UserCreate(UserBase):
    password: SecretStr
    confirm_password: SecretStr
    role: UserRole


class UserOut(UserBase):
    id: UUID
    last_seen_at: datetime | None = None
    is_online: bool = False
    created_at: datetime
    updated_at: datetime | None = None
    
    model_config = ConfigDict(from_attributes=True)


class CurrentUserOut(BaseModel):
    id: UUID
    username: str
    phone_number: str
    email: EmailStr | None = None
    is_active: bool
    description: str | None = None
    avatar_url: str | None = None
    created_at: datetime
    updated_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class UserUpdate(BaseModel):
    username: Optional[str] = None
    phone_number: Optional[str] = None
    email: Optional[EmailStr] = None
    description: Optional[str] = None


class CommonChatUserOut(BaseModel):
    username: str

    model_config = ConfigDict(from_attributes=True)


class PreviewUserOut(BaseModel):
    username: str

    model_config = ConfigDict(from_attributes=True)
    