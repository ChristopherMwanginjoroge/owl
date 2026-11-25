from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.intelligence import IntelligenceReport
from app.schemas.memory import MemoryCategory, MemoryCandidateCreate


class ApprovalProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool_name: Literal["save_approved_memory"]
    category: MemoryCategory
    content: str = Field(min_length=1, max_length=2000)
    confidence: float = Field(ge=0, le=1)
    tool_call_id: str = Field(min_length=1, max_length=128)
    description: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def validate_candidate_content(self) -> "ApprovalProposal":
        MemoryCandidateCreate(
            category=self.category,
            content=self.content,
            confidence=self.confidence,
        )
        return self


class ApprovalPendingResponse(BaseModel):
    execution_id: str
    status: Literal["PENDING_APPROVAL"] = "PENDING_APPROVAL"
    expires_at: datetime
    approval: ApprovalProposal
    decisions: tuple[Literal["approve", "edit", "reject"], ...] = (
        "approve",
        "edit",
        "reject",
    )


class ApprovalResolutionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "edit", "reject"]
    edited_category: MemoryCategory | None = None
    edited_content: str | None = Field(default=None, min_length=1, max_length=2000)
    edited_confidence: float | None = Field(default=None, ge=0, le=1)
    message: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_resolution(self) -> "ApprovalResolutionRequest":
        edits = (self.edited_category, self.edited_content, self.edited_confidence)
        has_edits = any(value is not None for value in edits)
        if self.decision == "edit":
            if not has_edits:
                raise ValueError("An edit decision must include at least one valid edited field.")
            return self
        if has_edits:
            raise ValueError("Edited fields are only valid for an edit decision.")
        if self.decision == "approve" and self.message is not None:
            raise ValueError("Approval does not accept a message.")
        return self

    @model_validator(mode="after")
    def validate_edited_content(self) -> "ApprovalResolutionRequest":
        if self.edited_content is not None:
            MemoryCandidateCreate(
                category=self.edited_category or MemoryCategory.CONTEXT,
                content=self.edited_content,
                confidence=self.edited_confidence if self.edited_confidence is not None else 0.8,
            )
        return self


class ApprovalExecutionStatus(BaseModel):
    execution_id: str
    status: Literal[
        "RUNNING",
        "PENDING_APPROVAL",
        "RESOLVING",
        "COMPLETED",
        "REJECTED",
        "EXPIRED",
        "FAILED",
        "CANCELLED",
    ]
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None = None
    approval: ApprovalProposal | None = None
    report: IntelligenceReport | None = None
