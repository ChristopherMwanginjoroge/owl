import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from deepagents import GeneralPurposeSubagentProfile, HarnessProfile
from deepagents import FilesystemPermission
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from deepagents.middleware import FilesystemMiddleware
from deepagents.middleware.memory import MemoryMiddleware
from app.core.agent_middleware import AuditMiddleware, ExecutionLimitsMiddleware, ToolPolicyMiddleware
from langchain.agents.middleware import HumanInTheLoopMiddleware
from deepagents.middleware.skills import _parse_skill_metadata
from langchain.agents.middleware import TodoListMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.store.memory import InMemoryStore
from langgraph.checkpoint.memory import InMemorySaver

from app.agents.observer import (
    _validate_synthesis_against_specialists,
    _validated_subagent_results,
    _invoke_analysis,
    analyze_activities,
    create_observer_agent,
)
from app.core.model import ModelConfigurationError, create_chat_model
from app.core.memory_service import (
    approve_candidate,
    create_candidate,
    list_memories,
    list_pending_candidates,
    memory_namespace,
)
from app.core.skills import (
    SKILL_LIBRARY_ROOT,
    SKILL_DIRECTORY_BY_ROLE,
    SKILL_NAMES_BY_ROLE,
    SKILL_SOURCES,
    SkillLibraryError,
    load_project_skill_files,
)
from app.core.sqlite_store import SQLiteStore
from app.schemas.intelligence import (
    ActivityAssessment,
    ActivityClassification,
    ActivityInput,
    IntelligenceReport,
)
from app.schemas.memory import MemoryCandidateCreate, MemoryCategory, MemorySource
from app.schemas.subagents import (
    ActivityReviewerResult,
    PatternAnalystResult,
)
from app.tools.activity_tools import calculate_activity_metrics


class ScriptedToolChatModel(BaseChatModel):
    model: str
    scripted_replies: list[AIMessage]
    seen_messages: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted-tool-chat-model"

    def bind_tools(self, tools: list[object], **kwargs: object) -> BaseChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: object | None = None,
        **kwargs: object,
    ) -> ChatResult:
        self.seen_messages.append(list(messages))
        if not self.scripted_replies:
            raise AssertionError("Agent made an unexpected additional model call.")
        return ChatResult(generations=[ChatGeneration(message=self.scripted_replies.pop(0))])


def _tool_message(name: str, args: dict[str, object], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


def _complex_run_replies(activities: list[dict[str, object]]) -> list[AIMessage]:
    activity_ids = [str(activity["id"]) for activity in activities]
    metrics = calculate_activity_metrics.invoke({"activities": activities})
    report = IntelligenceReport(
        overall_summary="The supplied activities include goal-related implementation and exploration.",
        assessments=[
            {
                "activity_id": activity_id,
                "classification": "HIGH_SIGNAL",
                "reasoning": "The supplied outcome indicates a potentially useful contribution.",
                "evidence": [str(activities[index]["description"])],
                "confidence": 0.8,
            }
            for index, activity_id in enumerate(activity_ids)
        ],
        important_patterns=["Several activities report concrete outcomes."],
        potential_distractions=[],
        recommendations=["Continue linking learning to practical outcomes."],
        uncertainties=[
            "The reviewed outcomes indicate progress, while the activity durations may represent a time trade-off."
        ],
    )
    pending_todos = [
        {"content": "Inspect goals and activities", "status": "in_progress"},
        {"content": "Calculate metrics and assess each activity", "status": "pending"},
        {"content": "Write and verify analysis artifacts", "status": "pending"},
        {"content": "Generate the final report", "status": "pending"},
    ]
    progressing_todos = [
        {"content": "Inspect goals and activities", "status": "completed"},
        {"content": "Calculate metrics and assess each activity", "status": "completed"},
        {"content": "Write and verify analysis artifacts", "status": "completed"},
        {"content": "Generate the final report", "status": "in_progress"},
    ]
    completed_todos = [
        {"content": todo["content"], "status": "completed"}
        for todo in progressing_todos
    ]
    analysis_artifact = json.dumps(
        {
            "activity_ids": activity_ids,
            "metrics": metrics,
            "observations": [f"Observed supplied activity {item_id}." for item_id in activity_ids],
        }
    )
    report_artifact = report.model_dump_json()
    reviewer_result = ActivityReviewerResult(
        assessments=report.assessments,
        uncertainties=[],
    )
    pattern_result = PatternAnalystResult(
        important_patterns=[
            {
                "finding": "Multiple activities report concrete outcomes.",
                "activity_ids": activity_ids[:2],
                "evidence": [
                    str(activities[0]["outcome"]),
                    str(activities[1]["outcome"]),
                ],
            }
        ],
        potential_distractions=[
            {
                "finding": "The first two activities may also compete for limited time.",
                "activity_ids": activity_ids[:2],
                "evidence": [
                    str(activities[0]["duration_minutes"]),
                    str(activities[1]["duration_minutes"]),
                ],
            }
        ],
        uncertainties=[],
    )

    return [
        _tool_message("write_todos", {"todos": pending_todos}, "todo-1"),
        _tool_message(
            "task",
            {
                "subagent_type": "activity_reviewer",
                "description": json.dumps(
                    {"user_goals": ["Synthetic goal"], "activities": activities}
                ),
            },
            "task-reviewer",
        ),
        _tool_message(
            "ActivityReviewerResult",
            reviewer_result.model_dump(mode="json"),
            "reviewer-structured-result",
        ),
        _tool_message(
            "task",
            {
                "subagent_type": "pattern_analyst",
                "description": json.dumps(
                    {"user_goals": ["Synthetic goal"], "activities": activities}
                ),
            },
            "task-patterns",
        ),
        _tool_message(
            "PatternAnalystResult",
            pattern_result.model_dump(mode="json"),
            "pattern-structured-result",
        ),
        _tool_message("ls", {"path": "/workspace/"}, "ls-workspace"),
        _tool_message(
            "read_file",
            {"file_path": "/workspace/activities/input.json"},
            "read-activities",
        ),
        _tool_message(
            "read_file",
            {"file_path": "/workspace/context/user-goals.json"},
            "read-goals",
        ),
        _tool_message("calculate_activity_metrics", {"activities": activities}, "metrics"),
        _tool_message("write_todos", {"todos": progressing_todos}, "todo-2"),
        _tool_message(
            "write_file",
            {"file_path": "/workspace/analysis/activity-analysis.json", "content": analysis_artifact},
            "write-analysis",
        ),
        _tool_message(
            "read_file",
            {"file_path": "/workspace/analysis/activity-analysis.json"},
            "read-analysis",
        ),
        _tool_message(
            "write_file",
            {"file_path": "/workspace/reports/intelligence-report.json", "content": report_artifact},
            "write-report",
        ),
        _tool_message(
            "read_file",
            {"file_path": "/workspace/reports/intelligence-report.json"},
            "read-report",
        ),
        _tool_message("write_todos", {"todos": completed_todos}, "todo-3"),
        _tool_message("IntelligenceReport", report.model_dump(mode="json"), "report"),
    ]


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

    def test_pattern_finding_requires_multiple_distinct_ids_and_evidence(self) -> None:
        with self.assertRaises(ValueError):
            PatternAnalystResult.model_validate(
                {
                    "important_patterns": [
                        {"finding": "One activity stands out", "activity_ids": ["A1"], "evidence": ["Observed"]}
                    ],
                    "potential_distractions": [],
                    "uncertainties": [],
                }
            )

        with self.assertRaises(ValueError):
            PatternAnalystResult.model_validate(
                {
                    "important_patterns": [
                        {
                            "finding": "Repeated activity",
                            "activity_ids": ["A1", "A1"],
                            "evidence": ["Observed"],
                        }
                    ],
                    "potential_distractions": [],
                    "uncertainties": [],
                }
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
    def setUp(self) -> None:
        create_chat_model.cache_clear()

    def tearDown(self) -> None:
        create_chat_model.cache_clear()

    def test_ollama_requires_a_model(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(os.environ, {"MODEL_PROVIDER": "ollama"}, clear=True),
        ):
            with self.assertRaisesRegex(ModelConfigurationError, "OLLAMA_MODEL"):
                create_chat_model()

    def test_ollama_does_not_require_nvidia(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(os.environ, {
                "MODEL_PROVIDER": "ollama",
                "OLLAMA_MODEL": "qwen3.5:4b",
                "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
            }, clear=True),
            patch("langchain_ollama.ChatOllama") as ollama,
            patch("app.core.model.ChatNVIDIA.get_available_models") as catalog,
        ):
            self.assertIs(create_chat_model(), ollama.return_value)
            ollama.assert_called_once_with(
                model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0, reasoning=False
            )
            catalog.assert_not_called()

    def test_unknown_provider_is_rejected(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(os.environ, {"MODEL_PROVIDER": "unknown"}, clear=True),
        ):
            with self.assertRaisesRegex(ModelConfigurationError, "MODEL_PROVIDER"):
                create_chat_model()

    def test_missing_nvidia_credentials_raise_configuration_error(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(os.environ, {}, clear=True),
        ):
            with self.assertRaisesRegex(ModelConfigurationError, "NVIDIA_API_KEY"):
                create_chat_model()

    def test_model_without_advertised_tool_support_is_rejected(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(
                os.environ,
                {"NVIDIA_API_KEY": "test-key", "NVIDIA_MODEL": "test-model"},
                clear=True,
            ),
            patch(
                "app.core.model.ChatNVIDIA.get_available_models",
                return_value=[
                    SimpleNamespace(
                        id="nvidia/nemotron-3-nano-30b-a3b", supports_tools=False
                    )
                ],
            ),
            patch.dict(
                os.environ,
                {
                    "NVIDIA_API_KEY": "test-key",
                    "NVIDIA_MODEL": "nvidia/nemotron-3-nano-30b-a3b",
                },
                clear=True,
            ),
        ):
            with self.assertRaisesRegex(ModelConfigurationError, "tool-calling support"):
                create_chat_model()

    def test_tool_capable_catalog_model_creates_reusable_chat_model(self) -> None:
        with (
            patch("app.core.model.configure_environment"),
            patch.dict(
                os.environ,
                {"NVIDIA_API_KEY": "test-key", "NVIDIA_MODEL": "test-model"},
                clear=True,
            ),
            patch(
                "app.core.model.ChatNVIDIA.get_available_models",
                return_value=[
                    SimpleNamespace(
                        id="nvidia/nemotron-3-nano-30b-a3b", supports_tools=True
                    )
                ],
            ),
            patch.dict(
                os.environ,
                {
                    "NVIDIA_API_KEY": "test-key",
                    "NVIDIA_MODEL": "nvidia/nemotron-3-nano-30b-a3b",
                },
                clear=True,
            ),
        ):
            model = create_chat_model()
            cached_model = create_chat_model()

        self.assertIs(model, cached_model)
        self.assertEqual(model.model, "nvidia/nemotron-3-nano-30b-a3b")
        self.assertEqual(model.temperature, 0)


class ObserverAgentTests(unittest.IsolatedAsyncioTestCase):
    def test_skill_files_are_valid_role_scoped_and_fresh_per_run(self) -> None:
        first_files = load_project_skill_files()
        second_files = load_project_skill_files()

        self.assertIsNot(first_files, second_files)
        self.assertEqual(set(first_files), set(second_files))
        self.assertEqual(
            {path.split("/")[2] for path in first_files},
            set(SKILL_DIRECTORY_BY_ROLE.values()),
        )
        for path, file_data in first_files.items():
            skill_name = path.split("/")[-2]
            metadata = _parse_skill_metadata(file_data["content"], path, skill_name)
            self.assertIsNotNone(metadata, path)
            self.assertEqual(metadata["name"], skill_name)

        supervisor_files = load_project_skill_files(include_specialists=False)
        self.assertEqual(
            {path.split("/")[2] for path in supervisor_files}, {"supervisor"}
        )
        self.assertEqual(
            len(supervisor_files), len(SKILL_NAMES_BY_ROLE["supervisor"])
        )

    def test_missing_and_malformed_project_skills_are_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            with patch(
                "app.core.skills.SKILL_LIBRARY_ROOT", Path(temporary_directory)
            ):
                with self.assertRaisesRegex(SkillLibraryError, "unavailable"):
                    load_project_skill_files(include_specialists=False)

        with tempfile.TemporaryDirectory() as temporary_directory:
            skill_directory = Path(temporary_directory) / "goal-alignment"
            skill_directory.mkdir()
            (skill_directory / "SKILL.md").write_text(
                "---\nname: wrong-name\ndescription: Invalid directory name.\n---\nBody\n",
                encoding="utf-8",
            )
            with patch(
                "app.core.skills.SKILL_LIBRARY_ROOT", Path(temporary_directory)
            ):
                with self.assertRaisesRegex(SkillLibraryError, "metadata is invalid"):
                    load_project_skill_files(include_specialists=False)

    async def test_native_skills_middleware_discloses_body_only_after_read(self) -> None:
        report = IntelligenceReport(
            overall_summary="The activity was assessed against the supplied goal.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The reported outcome supports the stated goal.",
                    "evidence": ["Built a prototype"],
                    "confidence": 0.8,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        scripted_model = ScriptedToolChatModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                _tool_message(
                    "read_file",
                    {"file_path": "/skills/supervisor/goal-alignment/SKILL.md"},
                    "read-goal-skill",
                ),
                _tool_message(
                    "IntelligenceReport", report.model_dump(mode="json"), "report"
                ),
            ],
        )
        create_observer_agent.cache_clear()
        with patch(
            "app.agents.observer.create_chat_model", return_value=scripted_model
        ):
            agent = create_observer_agent(
                False, InMemoryStore(), "native-skills-test", InMemorySaver(), "native-skills-test"
            )
            result = await agent.ainvoke(
                {
                    "messages": [
                        {"role": "user", "content": "Assess activity A1."}
                    ],
                    "files": load_project_skill_files(include_specialists=False),
                },
                config={"configurable": {"thread_id": "native-skills-test"}},
            )
        create_observer_agent.cache_clear()

        first_system = next(
            message
            for message in scripted_model.seen_messages[0]
            if isinstance(message, SystemMessage)
        )
        self.assertIn("goal-alignment", str(first_system.content))
        self.assertIn("evidence-based-assessment", str(first_system.content))
        self.assertNotIn("# Goal Alignment", str(first_system.content))
        read_result = next(
            message
            for message in scripted_model.seen_messages[1]
            if isinstance(message, ToolMessage) and message.name == "read_file"
        )
        self.assertIn("# Goal Alignment", str(read_result.content))
        self.assertNotIn("# Evidence-Based Assessment", str(read_result.content))
        self.assertEqual(result["structured_response"], report)

    async def test_native_memory_loads_only_approved_data_after_store_reopen(self) -> None:
        report = IntelligenceReport(
            overall_summary="The activity was assessed against the current goal.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The reported outcome supports the current goal.",
                    "evidence": ["Built a prototype"],
                    "confidence": 0.8,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        scripted_model = ScriptedToolChatModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                _tool_message("IntelligenceReport", report.model_dump(mode="json"), "report-1"),
                _tool_message("IntelligenceReport", report.model_dump(mode="json"), "report-2"),
            ],
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "memory.sqlite3"
            user_id = "native-memory-test-user"
            store = SQLiteStore(database_path)
            candidate = create_candidate(
                store,
                user_id,
                MemoryCandidateCreate(
                    category=MemoryCategory.PREFERENCE,
                    content="Focus reports on outcomes rather than hours.",
                    source=MemorySource.AGENT_PROPOSAL,
                ),
            )
            create_observer_agent.cache_clear()
            with patch(
                "app.agents.observer.create_chat_model", return_value=scripted_model
            ):
                first_agent = create_observer_agent(
                    False, store, user_id, InMemorySaver(), "memory-pending-thread"
                )
                await first_agent.ainvoke(
                    {
                        "messages": [{"role": "user", "content": "Assess activity A1."}],
                        "files": load_project_skill_files(include_specialists=False),
                    },
                    config={"configurable": {"thread_id": "memory-pending-thread"}},
                )
            first_system = next(
                message
                for message in scripted_model.seen_messages[0]
                if isinstance(message, SystemMessage)
            )
            self.assertNotIn("Focus reports on outcomes", str(first_system.content))
            self.assertIn("approval workflow", str(first_system.content))
            self.assertNotIn("To persist new knowledge, call", str(first_system.content))
            self.assertEqual(store.search((*memory_namespace(user_id), "records"), limit=10), [])

            approved = approve_candidate(store, user_id, candidate.id)
            self.assertEqual(approved.source, MemorySource.USER_APPROVED_PROPOSAL)
            store.close()

            reopened_store = SQLiteStore(database_path)
            create_observer_agent.cache_clear()
            with patch(
                "app.agents.observer.create_chat_model", return_value=scripted_model
            ):
                second_agent = create_observer_agent(
                    False, reopened_store, user_id, InMemorySaver(), "memory-approved-thread"
                )
                await second_agent.ainvoke(
                    {
                        "messages": [{"role": "user", "content": "Assess activity A1."}],
                        "files": load_project_skill_files(include_specialists=False),
                    },
                    config={"configurable": {"thread_id": "memory-approved-thread"}},
                )
            second_system = next(
                message
                for message in scripted_model.seen_messages[1]
                if isinstance(message, SystemMessage)
            )
            self.assertIn("Focus reports on outcomes rather than hours", str(second_system.content))
            self.assertIn("user_approved_proposal", str(second_system.content))
            self.assertEqual(scripted_model.scripted_replies, [])
            reopened_store.close()
            create_observer_agent.cache_clear()

    async def test_observer_cannot_write_to_persistent_memory(self) -> None:
        report = IntelligenceReport(
            overall_summary="The activity was assessed using the supplied information.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "UNCERTAIN",
                    "reasoning": "There is not enough activity context.",
                    "evidence": ["Built a prototype"],
                    "confidence": 0.4,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=["The activity's relationship to the user's goals is unclear."],
        )
        scripted_model = ScriptedToolChatModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                _tool_message(
                    "save_approved_memory",
                    {
                        "category": "PREFERENCE",
                        "content": "Unapproved autonomous memory update.",
                        "confidence": 0.8,
                    },
                    "memory-candidate",
                ),
            ],
        )
        with tempfile.TemporaryDirectory() as temporary_directory:
            store = SQLiteStore(Path(temporary_directory) / "memory.sqlite3")
            user_id = "memory-write-denial-user"
            candidate = create_candidate(
                store,
                user_id,
                MemoryCandidateCreate(
                    category=MemoryCategory.PREFERENCE,
                    content="Approved preference remains unchanged.",
                ),
            )
            approve_candidate(store, user_id, candidate.id)
            create_observer_agent.cache_clear()
            with patch(
                "app.agents.observer.create_chat_model", return_value=scripted_model
            ):
                agent = create_observer_agent(
                    True, store, user_id, InMemorySaver(), "memory-write-denial-thread"
                )
                await agent.ainvoke(
                    {
                        "messages": [{"role": "user", "content": "Assess activity A1."}],
                        "files": load_project_skill_files(),
                    },
                    config={"configurable": {"thread_id": "memory-write-denial-thread"}},
                )
                snapshot = await agent.aget_state(
                    {"configurable": {"thread_id": "memory-write-denial-thread"}}
                )
            interrupts = [item for task in snapshot.tasks for item in task.interrupts]
            self.assertEqual(len(interrupts), 1)
            self.assertEqual(interrupts[0].value["name"], "save_approved_memory")
            self.assertEqual(len(list_pending_candidates(store, user_id)), 0)
            self.assertEqual(len(list_memories(store, user_id)), 1)
            stored_memory = store.get(memory_namespace(user_id), "/AGENTS.md")
            self.assertIn("Approved preference remains unchanged.", stored_memory.value["content"])
            self.assertNotIn("Unapproved autonomous memory update", stored_memory.value["content"])
            store.close()
            create_observer_agent.cache_clear()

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
        agent.aget_state.return_value = SimpleNamespace(tasks=[])
        agent.aget_state.return_value = SimpleNamespace(tasks=[])
        activity = ActivityInput(id="A1", description="Implemented a LangChain tool")

        with patch("app.agents.observer.create_observer_agent", return_value=agent):
            result = await analyze_activities(
                [activity],
                ["Build useful AI products"],
                memory_store=InMemoryStore(),
                trusted_user_id="unit-test-user",
                checkpointer=InMemorySaver(),
            )

        self.assertEqual(result, report)
        agent.ainvoke.assert_awaited_once()

    def test_agent_factory_uses_tool_and_pydantic_structured_response(self) -> None:
        create_observer_agent.cache_clear()
        model = SimpleNamespace(model="test-model")
        with (
            patch("app.agents.observer.create_chat_model", return_value=model),
            patch("app.agents.observer.register_harness_profile") as profile_mock,
            patch("app.agents.observer.create_deep_agent") as create_deep_agent_mock,
        ):
            create_observer_agent(
                True, InMemoryStore(), "unit-test-user", InMemorySaver(), "factory-test"
            )

        kwargs = create_deep_agent_mock.call_args.kwargs
        self.assertIs(kwargs["tools"][0], calculate_activity_metrics)
        self.assertIs(kwargs["response_format"], IntelligenceReport)
        self.assertIsInstance(kwargs["backend"], CompositeBackend)
        self.assertIsInstance(kwargs["backend"].default, StateBackend)
        self.assertIsInstance(kwargs["backend"].routes["/memories/"], StoreBackend)
        self.assertEqual(len(kwargs["middleware"]), 7)
        self.assertIsInstance(kwargs["middleware"][0], TodoListMiddleware)
        self.assertIsInstance(kwargs["middleware"][1], FilesystemMiddleware)
        self.assertIsInstance(kwargs["middleware"][2], ToolPolicyMiddleware)
        self.assertIsInstance(kwargs["middleware"][3], ExecutionLimitsMiddleware)
        self.assertIsInstance(kwargs["middleware"][4], AuditMiddleware)
        hitl_middleware = next(
            item
            for item in kwargs["middleware"]
            if isinstance(item, HumanInTheLoopMiddleware)
        )
        self.assertEqual(hitl_middleware.interrupt_mode, "per_call")
        self.assertEqual(
            hitl_middleware.interrupt_on["save_approved_memory"]["allowed_decisions"],
            ["approve", "edit", "reject"],
        )
        self.assertIsInstance(kwargs["middleware"][-1], MemoryMiddleware)
        self.assertEqual(kwargs["memory"], ["/memories/AGENTS.md"])
        self.assertNotIn("interrupt_on", kwargs)
        self.assertIsInstance(kwargs["checkpointer"], InMemorySaver)
        self.assertEqual(kwargs["name"], "personal_signal_observer")
        self.assertEqual(
            [subagent["name"] for subagent in kwargs["subagents"]],
            ["activity_reviewer", "pattern_analyst"],
        )
        self.assertIs(kwargs["subagents"][0]["response_format"], ActivityReviewerResult)
        self.assertIs(kwargs["subagents"][1]["response_format"], PatternAnalystResult)
        self.assertEqual(kwargs["subagents"][0]["tools"], [])
        self.assertEqual(kwargs["subagents"][1]["tools"], [])
        self.assertEqual(
            [tool.name for tool in kwargs["subagents"][0]["middleware"][0].tools],
            ["read_file"],
        )
        self.assertEqual(
            [tool.name for tool in kwargs["subagents"][1]["middleware"][0].tools],
            ["read_file"],
        )
        self.assertTrue(
            all(
                isinstance(subagent["middleware"][1], ToolPolicyMiddleware)
                and isinstance(subagent["middleware"][2], ExecutionLimitsMiddleware)
                and isinstance(subagent["middleware"][3], AuditMiddleware)
                and isinstance(subagent["middleware"][4], MemoryMiddleware)
                for subagent in kwargs["subagents"]
            )
        )
        self.assertEqual(kwargs["skills"], SKILL_SOURCES["supervisor"])
        self.assertEqual(
            kwargs["subagents"][0]["skills"], SKILL_SOURCES["activity_reviewer"]
        )
        self.assertEqual(
            kwargs["subagents"][1]["skills"], SKILL_SOURCES["pattern_analyst"]
        )
        self.assertTrue(
            any(
                isinstance(permission, FilesystemPermission)
                and permission.operations == ["write"]
                and permission.paths == ["/skills/**", "/memories/**"]
                and permission.mode == "deny"
                for permission in kwargs["permissions"]
            )
        )
        self.assertTrue(all(subagent["model"] is model for subagent in kwargs["subagents"]))
        self.assertEqual(kwargs["name"], "personal_signal_observer")
        profile_mock.assert_called_once_with(
            "NVIDIA:test-model",
            HarnessProfile(
                general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)
            ),
        )
        create_observer_agent.cache_clear()

    def test_complex_graph_exposes_only_configured_specialists(self) -> None:
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        create_observer_agent.cache_clear()
        model = ChatNVIDIA(
            model="nvidia/nemotron-3-nano-30b-a3b",
            nvidia_api_key="test-only-key",
            temperature=0,
        )
        with patch("app.agents.observer.create_chat_model", return_value=model):
            agent = create_observer_agent(
                True, InMemoryStore(), "unit-test-user", InMemorySaver(), "graph-test"
            )

        tool_node = agent.nodes["tools"].bound
        tool_names = set(tool_node.tools_by_name)
        self.assertIn("calculate_activity_metrics", tool_names)
        self.assertIn("save_approved_memory", tool_names)
        self.assertIn("write_todos", tool_names)
        self.assertTrue({"ls", "read_file", "write_file", "edit_file", "glob", "grep"}.issubset(tool_names))
        self.assertIn("task", tool_names)
        self.assertNotIn("execute", tool_names)
        self.assertNotIn("delete", tool_names)
        task_description = tool_node.tools_by_name["task"].description
        self.assertIn("activity_reviewer", task_description)
        self.assertIn("pattern_analyst", task_description)
        create_observer_agent.cache_clear()

    def test_simple_graph_has_no_delegation_or_planning_tools(self) -> None:
        from langchain_nvidia_ai_endpoints import ChatNVIDIA

        create_observer_agent.cache_clear()
        model = ChatNVIDIA(
            model="nvidia/nemotron-3-nano-30b-a3b",
            nvidia_api_key="test-only-key",
            temperature=0,
        )
        with patch("app.agents.observer.create_chat_model", return_value=model):
            agent = create_observer_agent(
                False, InMemoryStore(), "unit-test-user", InMemorySaver(), "simple-graph-test"
            )

        tool_names = set(agent.nodes["tools"].bound.tools_by_name)
        self.assertIn("calculate_activity_metrics", tool_names)
        self.assertNotIn("task", tool_names)
        self.assertNotIn("write_todos", tool_names)
        self.assertNotIn("write_file", tool_names)
        self.assertNotIn("edit_file", tool_names)
        create_observer_agent.cache_clear()

    def test_simple_factory_has_no_subagents_todos_or_write_access(self) -> None:
        create_observer_agent.cache_clear()
        model = SimpleNamespace(model="test-model")
        with (
            patch("app.agents.observer.create_chat_model", return_value=model),
            patch("app.agents.observer.register_harness_profile"),
            patch("app.agents.observer.create_deep_agent") as create_deep_agent_mock,
        ):
            create_observer_agent(
                False, InMemoryStore(), "unit-test-user", InMemorySaver(), "simple-factory-test"
            )

        kwargs = create_deep_agent_mock.call_args.kwargs
        self.assertEqual(kwargs["subagents"], [])
        self.assertEqual(len(kwargs["middleware"]), 6)
        self.assertIsInstance(kwargs["middleware"][0], FilesystemMiddleware)
        self.assertIsInstance(kwargs["middleware"][1], ToolPolicyMiddleware)
        self.assertIsInstance(kwargs["middleware"][2], ExecutionLimitsMiddleware)
        self.assertIsInstance(kwargs["middleware"][3], AuditMiddleware)
        self.assertTrue(any(isinstance(item, HumanInTheLoopMiddleware) for item in kwargs["middleware"]))
        self.assertIsInstance(kwargs["middleware"][-1], MemoryMiddleware)
        self.assertEqual(
            [tool.name for tool in kwargs["middleware"][0].tools],
            ["ls", "read_file", "glob", "grep"],
        )
        self.assertFalse(any(isinstance(item, TodoListMiddleware) for item in kwargs["middleware"]))
        create_observer_agent.cache_clear()

    async def test_invalid_structured_response_is_rejected(self) -> None:
        agent = AsyncMock()
        agent.ainvoke.return_value = {"structured_response": {"unexpected": "shape"}}
        agent.aget_state.return_value = SimpleNamespace(tasks=[])
        activity = ActivityInput(id="A1", description="Implemented a tool")

        with patch("app.agents.observer.create_observer_agent", return_value=agent):
            with self.assertRaises(ValueError):
                await analyze_activities(
                    [activity],
                    memory_store=InMemoryStore(),
                    trusted_user_id="unit-test-user",
                    checkpointer=InMemorySaver(),
                )

    async def test_trivial_request_skips_todos_delegation_and_artifacts(self) -> None:
        activity = ActivityInput(
            id="A1", description="Built a prototype", outcome="Tested a prototype"
        )
        report = IntelligenceReport(
            overall_summary="A prototype was tested.",
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "The reported outcome supports the stated goal.",
                    "evidence": ["Tested a prototype"],
                    "confidence": 0.8,
                }
            ],
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        state = {
            "structured_response": report,
            "messages": [AIMessage(content="Report complete.")],
            "files": {},
        }
        agent = AsyncMock()
        agent.ainvoke.return_value = state
        agent.aget_state.return_value = SimpleNamespace(tasks=[])
        create_observer_agent.cache_clear()

        with patch(
            "app.agents.observer.create_observer_agent", return_value=agent
        ) as factory:
            result = await analyze_activities(
                [activity],
                ["Build products"],
                memory_store=InMemoryStore(),
                trusted_user_id="unit-test-user",
                checkpointer=InMemorySaver(),
            )

        self.assertEqual(result, report)
        factory.assert_called_once()
        self.assertIs(factory.call_args.args[0], False)
        self.assertEqual(factory.call_args.args[2], "unit-test-user")
        input_state = agent.ainvoke.call_args.args[0]
        self.assertEqual(
            set(input_state["files"]),
            {
                "/skills/supervisor/goal-alignment/SKILL.md",
                "/skills/supervisor/evidence-based-assessment/SKILL.md",
                "/skills/supervisor/pattern-analysis/SKILL.md",
            },
        )

    def test_specialist_results_reject_unknown_and_duplicate_activity_ids(self) -> None:
        activities = [
            ActivityInput(id="A1", description="Build", outcome="Built"),
            ActivityInput(id="A2", description="Research", outcome="Found an approach"),
        ]
        reviewer = ActivityReviewerResult(
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "Evidence.",
                    "evidence": ["Built"],
                    "confidence": 0.8,
                },
                {
                    "activity_id": "A1",
                    "classification": "UNCERTAIN",
                    "reasoning": "Duplicate entry.",
                    "evidence": ["Build"],
                    "confidence": 0.2,
                },
            ],
            uncertainties=[],
        )
        patterns = PatternAnalystResult(
            important_patterns=[
                {
                    "finding": "Two activities relate.",
                    "activity_ids": ["A1", "UNKNOWN"],
                    "evidence": ["Built", "Found an approach"],
                }
            ],
            potential_distractions=[],
            uncertainties=[],
        )
        state = {
            "messages": [
                _tool_message("task", {"subagent_type": "activity_reviewer", "description": "review"}, "review-call"),
                ToolMessage(content=reviewer.model_dump_json(), tool_call_id="review-call"),
                _tool_message("task", {"subagent_type": "pattern_analyst", "description": "patterns"}, "pattern-call"),
                ToolMessage(content=patterns.model_dump_json(), tool_call_id="pattern-call"),
            ]
        }

        with self.assertRaisesRegex(ValueError, "exactly once"):
            _validated_subagent_results(state, activities)

        reviewer.assessments = reviewer.assessments[:1] + [
            ActivityAssessment(
                activity_id="A2",
                classification="HIGH_SIGNAL",
                reasoning="Evidence.",
                evidence=["Found an approach"],
                confidence=0.8,
            )
        ]
        state["messages"][1] = ToolMessage(
            content=reviewer.model_dump_json(), tool_call_id="review-call"
        )
        with self.assertRaisesRegex(ValueError, "unknown activity ID"):
            _validated_subagent_results(state, activities)

    def test_missing_and_malformed_specialist_results_are_rejected(self) -> None:
        activity = ActivityInput(id="A1", description="Build")
        missing_state = {
            "messages": [
                _tool_message("task", {"subagent_type": "activity_reviewer", "description": "review"}, "review-call"),
                ToolMessage(content="{}", tool_call_id="review-call"),
            ]
        }
        with self.assertRaisesRegex(ValueError, "pattern_analyst"):
            _validated_subagent_results(missing_state, [activity])

        malformed_state = {
            "messages": [
                _tool_message("task", {"subagent_type": "activity_reviewer", "description": "review"}, "review-call"),
                ToolMessage(content="not-json", tool_call_id="review-call"),
                _tool_message("task", {"subagent_type": "pattern_analyst", "description": "patterns"}, "pattern-call"),
                ToolMessage(content="{}", tool_call_id="pattern-call"),
            ]
        }
        with self.assertRaisesRegex(ValueError, "malformed structured JSON"):
            _validated_subagent_results(malformed_state, [activity])

    def test_supervisor_requires_uncertainty_when_specialists_conflict(self) -> None:
        reviewer = ActivityReviewerResult(
            assessments=[
                {
                    "activity_id": "A1",
                    "classification": "HIGH_SIGNAL",
                    "reasoning": "Reported outcome supports the goal.",
                    "evidence": ["Built a useful prototype"],
                    "confidence": 0.8,
                }
            ],
            uncertainties=[],
        )
        patterns = PatternAnalystResult(
            important_patterns=[],
            potential_distractions=[
                {
                    "finding": "The activity might displace another priority.",
                    "activity_ids": ["A1", "A2"],
                    "evidence": ["90 minutes recorded", "another goal is unstated"],
                }
            ],
            uncertainties=[],
        )
        report = IntelligenceReport(
            overall_summary="A potentially useful prototype was built.",
            assessments=reviewer.assessments,
            important_patterns=[],
            potential_distractions=[],
            recommendations=[],
            uncertainties=[],
        )
        with self.assertRaisesRegex(ValueError, "competing progress/distraction"):
            _validate_synthesis_against_specialists(report, reviewer, patterns)

        report.uncertainties = ["It is unclear what other priorities were displaced."]
        _validate_synthesis_against_specialists(report, reviewer, patterns)

    async def test_complex_graph_plans_writes_reads_and_isolates_workspace_state(self) -> None:
        first_activities = [
            ActivityInput(
                id=f"A{index}",
                description=f"Synthetic activity {index}",
                duration_minutes=15 * index,
                activity_type="learning" if index % 2 else "engineering",
                outcome=f"Synthetic outcome {index}",
            )
            for index in range(1, 5)
        ]
        second_activities = [
            ActivityInput(
                description=f"Separate synthetic activity {index}",
                id=f"B{index}",
                duration_minutes=10 * index,
                activity_type="research",
                outcome=f"Separate synthetic outcome {index}",
            )
            for index in range(1, 5)
        ]
        first_data = [activity.model_dump(mode="json") for activity in first_activities]
        second_data = [activity.model_dump(mode="json") for activity in second_activities]
        scripted_model = ScriptedToolChatModel(
            model="nvidia/nemotron-3-nano-30b-a3b",
            scripted_replies=[
                *_complex_run_replies(first_data),
                *_complex_run_replies(second_data),
            ],
        )

        create_observer_agent.cache_clear()
        test_store = InMemoryStore()
        test_store.put(
            memory_namespace("unit-test-user"),
            "/AGENTS.md",
            {
                "content": "Approved reference: the user prioritizes outcome-focused evaluation.",
                "encoding": "utf-8",
            },
        )
        test_checkpointer = InMemorySaver()
        with patch("app.agents.observer.create_chat_model", return_value=scripted_model):
            first_report, first_state = await _invoke_analysis(
                first_activities,
                ["Build useful AI products"],
                memory_store=test_store,
                trusted_user_id="unit-test-user",
                checkpointer=test_checkpointer,
                execution_id="complex-run-a",
            )
            second_report, second_state = await _invoke_analysis(
                second_activities,
                ["Explore new ML methods"],
                memory_store=test_store,
                trusted_user_id="unit-test-user",
                checkpointer=test_checkpointer,
                execution_id="complex-run-b",
            )
        create_observer_agent.cache_clear()

        self.assertEqual(len(first_report.assessments), 4)
        self.assertEqual(len(second_report.assessments), 4)
        reviewer_prompt = next(
            str(message.content)
            for batch in scripted_model.seen_messages
            for message in batch
            if isinstance(message, SystemMessage)
            and "You are activity_reviewer" in str(message.content)
        )
        analyst_prompt = next(
            str(message.content)
            for batch in scripted_model.seen_messages
            for message in batch
            if isinstance(message, SystemMessage)
            and "You are pattern_analyst" in str(message.content)
        )
        self.assertIn("goal-alignment", reviewer_prompt)
        self.assertIn("evidence-based-assessment", reviewer_prompt)
        self.assertIn("outcome-focused evaluation", reviewer_prompt)
        self.assertNotIn("pattern-analysis", reviewer_prompt)
        self.assertIn("evidence-based-assessment", analyst_prompt)
        self.assertIn("pattern-analysis", analyst_prompt)
        self.assertIn("outcome-focused evaluation", analyst_prompt)
        self.assertNotIn("goal-alignment", analyst_prompt)
        self.assertEqual(first_state["todos"][-1]["status"], "completed")
        self.assertTrue(all(todo["status"] == "completed" for todo in second_state["todos"]))
        todo_updates = [
            call["args"]["todos"]
            for message in first_state["messages"]
            if isinstance(message, AIMessage)
            for call in message.tool_calls
            if call["name"] == "write_todos"
        ]
        self.assertGreaterEqual(len(todo_updates), 2)
        self.assertTrue(any(todo["status"] == "in_progress" for todo in todo_updates[0]))
        self.assertTrue(all(todo["status"] == "completed" for todo in todo_updates[-1]))
        self.assertEqual(
            set(json.loads(first_state["files"]["/workspace/activities/input.json"]["content"])[i]["id"] for i in range(4)),
            {"A1", "A2", "A3", "A4"},
        )
        self.assertEqual(
            set(json.loads(second_state["files"]["/workspace/activities/input.json"]["content"])[i]["id"] for i in range(4)),
            {"B1", "B2", "B3", "B4"},
        )
        first_analysis = json.loads(
            first_state["files"]["/workspace/analysis/activity-analysis.json"]["content"]
        )
        second_analysis = json.loads(
            second_state["files"]["/workspace/analysis/activity-analysis.json"]["content"]
        )
        self.assertEqual(set(first_analysis["activity_ids"]), {"A1", "A2", "A3", "A4"})
        self.assertEqual(set(second_analysis["activity_ids"]), {"B1", "B2", "B3", "B4"})
        self.assertEqual(
            IntelligenceReport.model_validate(
                json.loads(second_state["files"]["/workspace/reports/intelligence-report.json"]["content"])
            ),
            second_report,
        )
        self.assertEqual(scripted_model.scripted_replies, [])


if __name__ == "__main__":
    unittest.main()
