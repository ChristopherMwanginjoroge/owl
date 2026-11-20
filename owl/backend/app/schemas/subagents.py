from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.intelligence import ActivityAssessment


class ActivityReviewerResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assessments: list[ActivityAssessment] = Field(
        description="One evidence-grounded assessment for each supplied activity."
    )
    uncertainties: list[str] = Field(
        description="Evidence gaps that limit individual activity assessments."
    )


class PatternFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding: str = Field(min_length=1, description="A concise observed pattern or possible distraction.")
    activity_ids: list[str] = Field(
        min_length=2,
        description="At least two supplied activity IDs supporting this cross-activity finding.",
    )
    evidence: list[str] = Field(
        min_length=1,
        description="Specific supplied facts supporting this finding.",
    )

    @field_validator("activity_ids")
    @classmethod
    def reject_duplicate_ids(cls, activity_ids: list[str]) -> list[str]:
        if len(activity_ids) != len(set(activity_ids)):
            raise ValueError("A pattern finding cannot repeat an activity ID.")
        return activity_ids


class PatternAnalystResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    important_patterns: list[PatternFinding] = Field(
        description="Recurring or relational patterns supported by multiple activities."
    )
    potential_distractions: list[PatternFinding] = Field(
        description="Possible goal displacement patterns supported by activity evidence."
    )
    uncertainties: list[str] = Field(
        description="Limits on cross-activity conclusions and possible explanations."
    )
