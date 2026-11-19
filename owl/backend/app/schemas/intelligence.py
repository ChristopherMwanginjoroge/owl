from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActivityClassification(str, Enum):
    HIGH_SIGNAL = "HIGH_SIGNAL"
    LOW_SIGNAL = "LOW_SIGNAL"
    NOISE = "NOISE"
    UNCERTAIN = "UNCERTAIN"


class ActivityInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, description="Unique identifier for this activity.")
    description: str = Field(
        min_length=1, description="A factual description of the activity."
    )
    duration_minutes: int | None = Field(
        default=None,
        ge=0,
        description="Recorded activity duration in minutes, if known.",
    )
    activity_type: str | None = Field(
        default=None, description="Optional user-provided category for the activity."
    )
    outcome: str | None = Field(
        default=None, description="Optional reported result or outcome."
    )

    @field_validator("id", "description")
    @classmethod
    def reject_whitespace_only(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must contain non-whitespace characters.")
        return value


class ActivityAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activity_id: str = Field(description="ID of the assessed supplied activity.")
    classification: ActivityClassification = Field(
        description="Goal-relative signal classification for the activity."
    )
    reasoning: str = Field(
        min_length=1,
        description="Explanation connecting the classification to the user's goals.",
    )
    evidence: list[str] = Field(
        min_length=1,
        description="Specific facts quoted or closely paraphrased from the input.",
    )
    confidence: float = Field(ge=0, le=1, description="Assessment confidence from 0 to 1.")


class IntelligenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    overall_summary: str = Field(min_length=1, description="Concise summary of the day.")
    assessments: list[ActivityAssessment] = Field(
        description="An evidence-based assessment for each supplied activity."
    )
    important_patterns: list[str] = Field(
        description="Notable patterns supported by the supplied activities."
    )
    potential_distractions: list[str] = Field(
        description="Activities that may have displaced goal-aligned effort, if supported."
    )
    recommendations: list[str] = Field(
        description="Practical, goal-relevant next steps grounded in the input."
    )
    uncertainties: list[str] = Field(
        description="Missing or ambiguous information affecting the assessment."
    )


class ActivityAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_goals: list[str] = Field(
        default_factory=list,
        description="User-stated goals used to assess activity relevance.",
    )
    activities: list[ActivityInput] = Field(
        min_length=1,
        description="Activities recorded for the day being assessed.",
    )