from pydantic import BaseModel, Field


class TransferOwnershipRequest(BaseModel):
    password: str = Field(min_length=1)