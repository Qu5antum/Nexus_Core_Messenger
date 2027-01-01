from datetime import datetime, timezone
from pydantic import BaseModel, field_validator


class MuteParticipantRequest(BaseModel):
    muted_until: datetime | None = None

    @field_validator("muted_until")
    @classmethod
    def validate_future(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        
        normalized = (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )

        if normalized <= datetime.now(timezone.utc):
            raise ValueError("muted_until must be in the future")
        
        return normalized