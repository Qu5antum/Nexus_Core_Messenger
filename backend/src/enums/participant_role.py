from enum import StrEnum
from pydantic import BaseModel

from src.database.models import ChatRole

class ParticipantEnum(StrEnum):
    ADMIN = "admin"
    MEMBER = "member"

    def to_chat_role(self) -> ChatRole:
        return ChatRole(self.value)


class SetParticipantRoleRequest(BaseModel):
    role: ParticipantEnum
    