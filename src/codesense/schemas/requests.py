from uuid import UUID

from pydantic import BaseModel, Field


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)


MAX_UPLOADED_DIFF_BYTES = 4_000_000


class Review(BaseModel):
    repository: UUID
    diff: str = Field(min_length=1, max_length=MAX_UPLOADED_DIFF_BYTES)
    standard_version: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    standards: str = Field(default="", max_length=16000)
