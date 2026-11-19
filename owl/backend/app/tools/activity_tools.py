from collections import Counter, defaultdict
from typing import Any

from langchain.tools import tool

from app.schemas.intelligence import ActivityInput


@tool
def calculate_activity_metrics(activities: list[ActivityInput]) -> dict[str, Any]:
    """Calculate recorded activity counts and time distributions by activity type."""
    activity_counts: Counter[str] = Counter()
    minutes_by_type: defaultdict[str, int] = defaultdict(int)
    total_recorded_minutes = 0
    activities_without_duration = 0

    for activity in activities:
        activity_type = activity.activity_type or "unspecified"
        activity_counts[activity_type] += 1
        if activity.duration_minutes is None:
            activities_without_duration += 1
            continue
        duration = activity.duration_minutes
        total_recorded_minutes += duration
        minutes_by_type[activity_type] += duration

    time_distribution = {
        activity_type: {
            "minutes": minutes,
            "percentage": round(minutes / total_recorded_minutes * 100, 1)
            if total_recorded_minutes
            else 0.0,
        }
        for activity_type, minutes in sorted(minutes_by_type.items())
    }

    return {
        "activity_count": len(activities),
        "activities_without_duration": activities_without_duration,
        "total_recorded_minutes": total_recorded_minutes,
        "activity_counts_by_type": dict(sorted(activity_counts.items())),
        "time_distribution_by_activity_type": time_distribution,
    }