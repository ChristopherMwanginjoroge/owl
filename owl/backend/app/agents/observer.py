import json
from typing import Any

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy

from app.core.model import create_chat_model
from app.schemas.intelligence import ActivityInput, IntelligenceReport
from app.tools.activity_tools import calculate_activity_metrics

OBSERVER_SYSTEM_PROMPT = """You are the Personal Signal Intelligence Observer, a baseline daily-activity assessor.

Assess every supplied activity against the user's explicitly stated goals. Consider the reported outcome, duration when present, and activity context. An activity can be valuable without being paid or conventional work: exploration, rest, learning, experimentation, and recreation are not noise merely because they are non-work activities. Consider whether the input supports a goal-related benefit; do not assume one.

Before discussing any activity counts, recorded time, or time distribution, call calculate_activity_metrics once with the complete activity list. Use its values for all quantitative statements. Do not recalculate or estimate those metrics yourself.

Use only facts present in the supplied goals and activities. Do not invent intent, outcomes, duration, context, or causal claims. Every activity must receive exactly one assessment with a concise rationale and evidence grounded in its supplied description, type, duration, or outcome. When a relationship to goals is supported, distinguish direct progress from indirect learning or exploration. Use LOW_SIGNAL for activity with limited demonstrated goal relevance, not as a synonym for non-work.

Use NOISE only when the supplied evidence supports that an activity was irrelevant or unproductive relative to the stated goals. Use UNCERTAIN when the activity's purpose, result, context, or goal relationship cannot be determined from the input; explicitly describe the information gap. Do not disguise missing information as noise. Confidence must reflect the strength of the supplied evidence.

Summarize only patterns supported by the activities. Recommendations must be practical and grounded in the user's goals and input. State uncertainty explicitly. Do not make psychological, medical, or other personal diagnoses. Return only the required structured report."""


def create_observer_agent() -> Any:
    return create_agent(
        model=create_chat_model(),
        tools=[calculate_activity_metrics],
        system_prompt=OBSERVER_SYSTEM_PROMPT,
        response_format=ToolStrategy(IntelligenceReport),
        name="personal_signal_observer",
    )


async def analyze_activities(
    activities: list[ActivityInput], user_goals: list[str] | None = None
) -> IntelligenceReport:
    agent = create_observer_agent()
    user_input = {
        "user_goals": user_goals or [],
        "activities": [activity.model_dump(mode="json") for activity in activities],
    }
    state = await agent.ainvoke(
        {"messages": [{"role": "user", "content": json.dumps(user_input)}]}
    )
    report = IntelligenceReport.model_validate(state["structured_response"])

    requested_ids = [activity.id for activity in activities]
    assessed_ids = [assessment.activity_id for assessment in report.assessments]
    if len(assessed_ids) != len(requested_ids) or set(assessed_ids) != set(requested_ids):
        raise ValueError("Agent report must assess each supplied activity exactly once.")
    return report