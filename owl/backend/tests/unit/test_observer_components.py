import os
import unittest
from unittest.mock import AsyncMock, patch

from langchain.agents.structured_output import ToolStrategy

from app.agents.observer import analyze_activities, create_observer_agent
from app.core.model import ModelConfigurationError, create_chat_model
from app.schemas.intelligence import (
    ActivityAssessment,
    ActivityClassification,
    ActivityInput,
    IntelligenceReport,
)
from app.tools.activity_tools import calculate_activity_metrics


class IntelligenceSchemaTests(unittest.TestCase):
    def test_activity_requires_non_empty_description(self) -> None:
        with self.assertRaises(ValueError):
            ActivityInput(id="A1", description="  ")

    def test_classification_rejects_unknown_value(self) -> None:
        with self.assertRaises(ValueError):
            ActivityAssessment(
                activity_id="A1",
                classification="MEDIUM_SIGNAL",
                reasoning="Not supported.",
                evidence=["description"],
                confidence=0.5,
            )

    def test_confidence_must_be_between_zero_and_one(self) -> None:
        with self.assertRaises(ValueError):
            ActivityAssessment(
                activity_id="A1",
                classification=ActivityClassification.UNCERTAIN,
                reasoning="Insufficient details.",
                evidence=["description"],
                confidence=1.1,
            )


class ActivityMetricTests(unittest.TestCase):
    def test_calculates_counts_time_distribution_and_missing_durations(self) -> None:
        activities = [
            ActivityInput(
                id="A1", description="Build", activity_type="engineering", duration_minutes=90
            ),
            ActivityInput(
                id="A2", description="Study", activity_type="learning", duration_minutes=30
            ),
            ActivityInput(id="A3", description="Explore", activity_type="learning"),
            ActivityInput(id="A4", description="Break", duration_minutes=0),
        ]

        result = calculate_activity_metrics.invoke(
            {"activities": [activity.model_dump() for activity in activities]}
        )

        self.assertEqual(result["activity_count"], 4)
        self.assertEqual(result["activities_without_duration"], 1)
        self.assertEqual(result["total_recorded_minutes"], 120)
        self.assertEqual(
            result["activity_counts_by_type"],
            {"engineering": 1, "learning": 2, "unspecified": 1},
        )
        self.assertEqual(
            result["time_distribution_by_activity_type"],
            {
                "engineering": {"minutes": 90, "percentage": 75.0},
                "learning": {"minutes": 30, "percentage": 25.0},
                "unspecified": {"minutes": 0, "percentage": 0.0},
            },
        )

    def test_missing_durations_produce_zero_safe_distribution(self) -> None:
        result = calculate_activity_metrics.invoke(
            {"activities": [{"id": "A1", "description": "Unknown duration"}]}
        )

        self.assertEqual(result["total_recorded_minutes"], 0)
        self.assertEqual(result["time_distribution_by_activity_type"], {})


class ModelConfigurationTests(unittest.TestCase):
    def test_missing_nvidia_credentials_raise_configuration_error(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(os.environ, {}, clear=True),
        ):
            with self.assertRaisesRegex(ModelConfigurationError, "NVIDIA_API_KEY"):
                create_chat_model()


class ObserverAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_extracts_structured_report_from_agent_state(self) -> None:
        report = IntelligenceReport(
            overall_summary="One completed build activity.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The reported implementation supports the stated goal.",
                    "evidence": ["Implemented a LangChain tool"],
                    "confidence": 0.9,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        agent = AsyncMock()
        agent.ainvoke.return_value = {"structured_response": report}
        activity = ActivityInput(id="A1", description="Implemented a LangChain tool")

        with patch("app.agents.observer.create_observer_agent", return_value=agent):
            result = await analyze_activities([activity], ["Build useful AI products"])

        self.assertEqual(result, report)
        agent.ainvoke.assert_awaited_once()

    def test_agent_factory_uses_tool_and_pydantic_structured_response(self) -> None:
        with (
            patch("app.agents.observer.create_chat_model", return_value=object()),
            patch("app.agents.observer.create_agent") as create_agent_mock,
        ):
            create_observer_agent()

        kwargs = create_agent_mock.call_args.kwargs
        self.assertIs(kwargs["tools"][0], calculate_activity_metrics)
        self.assertIsInstance(kwargs["response_format"], ToolStrategy)
        self.assertIs(kwargs["response_format"].schema, IntelligenceReport)
        self.assertEqual(kwargs["name"], "personal_signal_observer")


if __name__ == "__main__":
    unittest.main()
