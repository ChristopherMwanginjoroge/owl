import json
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.model import create_chat_model
from app.schemas.project_intelligence import (
    ProjectEvidence,
    ProjectIntelligenceReport,
    ProjectIntelligenceRequest,
)


SYSTEM_PROMPT = """You are a company project intelligence analyst.
Use only the authorised source snapshot supplied in the request.
Do not infer missing status, progress, outcomes, intent, causes, or source records.
Every finding and recommendation must be evidence-grounded.
Every evidence item must use an exact source_type and source_id from the supplied snapshot.
Distinguish reported facts from uncertainty. A missing source does not prove failure.
Do not diagnose people or rank employees. Do not expose private chain-of-thought.
Return only the required structured project report."""


async def build_project_intelligence_report(
    request: ProjectIntelligenceRequest,
) -> ProjectIntelligenceReport:
    """Synthesize an authorised OS snapshot with the configured NVIDIA model."""
    source_index = {
        (source.source_type, source.source_id): source
        for source in request.sources
    }
    snapshot = json.dumps(
        {
            "project_id": request.project_id,
            "question": request.question,
            "sources": [
                {
                    "source_type": source.source_type,
                    "source_id": source.source_id,
                    "source_updated_at": source.source_updated_at,
                    "data": source.data,
                }
                for source in request.sources
            ],
        },
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
    )

    model = create_chat_model()
    structured_model = model.with_structured_output(ProjectIntelligenceReport)
    report = await structured_model.ainvoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=snapshot),
        ]
    )

    if not isinstance(report, ProjectIntelligenceReport):
        raise ValueError("NVIDIA model did not return a valid project report.")

    validated_findings = []
    for finding in report.findings:
        validated_evidence: list[ProjectEvidence] = []
        for evidence in finding.evidence:
            source = source_index.get((evidence.source_type, evidence.source_id))
            if source is None:
                raise ValueError("NVIDIA model cited a source outside the authorised snapshot.")
            if not evidence.excerpt.strip():
                raise ValueError("NVIDIA model returned empty evidence text.")
            validated_evidence.append(
                ProjectEvidence(
                    source_type=evidence.source_type,
                    source_id=evidence.source_id,
                    excerpt=evidence.excerpt,
                )
            )
        category_aliases = {
            "project status": "progress",
            "status": "progress",
            "progress": "progress",
            "risk": "risk",
            "risks": "risk",
            "blocker": "blocker",
            "blockers": "blocker",
            "dependency": "dependency",
            "dependencies": "dependency",
            "pattern": "pattern",
            "issue tracking": "pattern",
            "information gap": "information_gap",
            "information gaps": "information_gap",
            "information_gap": "information_gap",
        }
        category_key = finding.category.strip().lower()
        normalized_category = category_aliases.get(category_key)
        if normalized_category is None:
            if "block" in category_key:
                normalized_category = "blocker"
            elif "risk" in category_key:
                normalized_category = "risk"
            elif "depend" in category_key:
                normalized_category = "dependency"
            elif "progress" in category_key or "status" in category_key or "deliver" in category_key:
                normalized_category = "progress"
            elif "gap" in category_key or "missing" in category_key:
                normalized_category = "information_gap"
            elif "issue" in category_key or "track" in category_key or "pattern" in category_key:
                normalized_category = "pattern"
            else:
                normalized_category = "pattern"
        validated_findings.append(
            finding.model_copy(update={
                "category": normalized_category,
                "evidence": validated_evidence,
            })
        )

    coverage = sorted(
        {f"{source.source_type}:{source.source_id}" for source in request.sources}
    )
    limitations = list(report.limitations)
    required_limitations = (
        "This report uses only the authorised project snapshot supplied by Nairobytes OS.",
        "Source records were not independently verified.",
    )
    for limitation in required_limitations:
        if limitation not in limitations:
            limitations.append(limitation)

    return report.model_copy(update={
        "project_id": request.project_id,
        "question": request.question,
        "findings": validated_findings,
        "coverage": coverage,
        "limitations": limitations,
        "generated_at": datetime.now(timezone.utc),
    })
