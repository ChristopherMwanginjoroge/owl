from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class ProjectSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=255)
    source_updated_at: str | None = Field(default=None, max_length=64)
    data: dict = Field(default_factory=dict)


class ProjectEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=255)
    excerpt: str = Field(min_length=1, max_length=2000)


class DelegatedPrincipal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subject_id: str = Field(min_length=1, max_length=255)
    organisation_id: str | None = Field(default=None, max_length=255)
    roles: list[str] = Field(default_factory=list)
    permissions: list[str] = Field(default_factory=list)
    data_scope: str = Field(default="own")


class ProjectIntelligenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=255)
    question: str = Field(min_length=1, max_length=2000)
    requested_at: datetime
    principal: DelegatedPrincipal
    sources: list[ProjectSource] = Field(min_length=1)


class ProjectFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    summary: str = Field(min_length=1, max_length=5000)
    confidence: float = Field(ge=0, le=1)
    evidence: list[ProjectEvidence] = Field(default_factory=list)


class ProjectIntelligenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1.0"
    project_id: str = Field(min_length=1, max_length=255)
    question: str = Field(min_length=1, max_length=2000)
    executive_summary: str = Field(min_length=1, max_length=5000)
    findings: list[ProjectFinding] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    coverage: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    generated_at: datetime
