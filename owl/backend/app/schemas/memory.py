from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MemoryCategory(str, Enum):
    GOAL = "GOAL"
    PRIORITY = "PRIORITY"
    PREFERENCE = "PREFERENCE"
    CORRECTION = "CORRECTION"
    CONFIRMED_PATTERN = "CONFIRMED_PATTERN"
    CONTEXT = "CONTEXT"


class MemorySource(str, Enum):
    EXPLICIT_USER_STATEMENT = "explicit_user_statement"
    USER_CORRECTION = "user_correction"
    AGENT_PROPOSAL = "agent_proposal"
    USER_APPROVED_PROPOSAL = "user_approved_proposal"


class MemoryCandidateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory
    content: str = Field(min_length=1, max_length=2000)
    source: MemorySource = MemorySource.EXPLICIT_USER_STATEMENT
    confidence: float = Field(default=1.0, ge=0, le=1)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Memory content must not be blank.")
        lowered = value.lower()
        if any(
            marker in lowered
            for marker in ("api_key=", "password=", "secret=", "access_token=")
        ):
            raise ValueError("Credentials and secrets must not be stored in memory.")
        return value


class MemoryCandidateSubmission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory
    content: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(default=1.0, ge=0, le=1)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return MemoryCandidateCreate.validate_content(value)


class MemoryCandidate(MemoryCandidateCreate):
    id: str
    approved: Literal[False] = False
    created_at: datetime


class MemoryRecord(MemoryCandidateCreate):
    id: str
    approved: Literal[True] = True
    source: MemorySource
    created_at: datetime
    updated_at: datetime


class MemoryCandidateResponse(BaseModel):
    id: str
    status: Literal["pending"] = "pending"


class MemoryCollection(BaseModel):
    memories: list[MemoryRecord]


class MemoryCandidateCollection(BaseModel):
    candidates: list[MemoryCandidate]


class MemoryCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: MemoryCategory | None = None
    content: str | None = Field(default=None, min_length=1, max_length=2000)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return MemoryCandidateCreate.validate_content(value)

    @model_validator(mode="after")
    def require_non_null_correction(self) -> "MemoryCorrection":
        if not self.model_fields_set:
            raise ValueError("A memory correction must include a changed field.")
        if any(getattr(self, field_name) is None for field_name in self.model_fields_set):
            raise ValueError("Memory correction fields must not be null.")
        return self
