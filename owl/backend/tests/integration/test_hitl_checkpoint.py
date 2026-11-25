import asyncio
import tempfile
import unittest
from pathlib import Path
from typing import Any
from pydantic import ValidationError

from langchain.agents import create_agent
from langchain.agents.middleware import HumanInTheLoopMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.types import Command


class ScriptedApprovalModel(BaseChatModel):
    model: str
    scripted_replies: list[AIMessage]

    @property
    def _llm_type(self) -> str:
        return "scripted-approval-model"

    def bind_tools(self, tools: list[object], **kwargs: object) -> BaseChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: object | None = None,
        **kwargs: object,
    ) -> ChatResult:
        if not self.scripted_replies:
            raise AssertionError("Unexpected model call after scripted approval.")
        return ChatResult(generations=[ChatGeneration(message=self.scripted_replies.pop(0))])


def _call_tool(name: str, args: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}],
    )


class DurableHumanInTheLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_native_hitl_interrupt_resumes_after_sqlite_saver_reopen_once(self) -> None:
        executed: list[dict[str, Any]] = []

        @tool
        def save_approved_memory(content: str) -> str:
            """Persist a memory value after approval."""
            executed.append({"content": content})
            return "saved"

        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "checkpoints.sqlite3"
            thread_id = "durable-approval-execution"
            config = {"configurable": {"thread_id": thread_id}}

            first_model = ScriptedApprovalModel(
                model="approval-test",
                scripted_replies=[
                    _call_tool(
                        "save_approved_memory",
                        {"content": "Approved preference."},
                        "save-call-1",
                    )
                ],
            )
            async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
                await saver.setup()
                first_agent = create_agent(
                    first_model,
                    tools=[save_approved_memory],
                    middleware=[
                        HumanInTheLoopMiddleware(
                            interrupt_on={
                                "save_approved_memory": {
                                    "allowed_decisions": ["approve", "edit", "reject"],
                                    "description": "Review the memory write.",
                                }
                            },
                            interrupt_mode="per_call",
                        )
                    ],
                    checkpointer=saver,
                )
                first_state = await first_agent.ainvoke(
                    {"messages": [{"role": "user", "content": "Save this preference."}]},
                    config,
                )
                self.assertEqual(executed, [])
                snapshot = await first_agent.aget_state(config)
                interrupts = [item for task in snapshot.tasks for item in task.interrupts]
                self.assertEqual(len(interrupts), 1)
                self.assertEqual(interrupts[0].value["name"], "save_approved_memory")
                interrupt_id = interrupts[0].id
                self.assertEqual(first_state["messages"][-1].tool_calls[0]["name"], "save_approved_memory")

            second_model = ScriptedApprovalModel(
                model="approval-test",
                scripted_replies=[AIMessage(content="Approved memory saved.")],
            )
            async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
                await saver.setup()
                resumed_agent = create_agent(
                    second_model,
                    tools=[save_approved_memory],
                    middleware=[
                        HumanInTheLoopMiddleware(
                            interrupt_on={
                                "save_approved_memory": {
                                    "allowed_decisions": ["approve", "edit", "reject"],
                                    "description": "Review the memory write.",
                                }
                            },
                            interrupt_mode="per_call",
                        )
                    ],
                    checkpointer=saver,
                )
                result = await resumed_agent.ainvoke(
                    Command(resume={interrupt_id: {"type": "edit", "edited_action": {
                        "name": "save_approved_memory",
                        "args": {"content": "Edited approved preference."},
                    }}}),
                    config,
                )
                state = await resumed_agent.aget_state(config)
                self.assertEqual(state.next, ())
                self.assertEqual(executed, [{"content": "Edited approved preference."}])
                self.assertTrue(
                    any(
                        isinstance(message, ToolMessage) and "saved" in str(message.content)
                        for message in result["messages"]
                    )
                )

            third_model = ScriptedApprovalModel(model="approval-test", scripted_replies=[])
            async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
                await saver.setup()
                resumed_again = create_agent(
                    third_model,
                    tools=[save_approved_memory],
                    middleware=[
                        HumanInTheLoopMiddleware(
                            interrupt_on={
                                "save_approved_memory": {
                                    "allowed_decisions": ["approve", "edit", "reject"],
                                    "description": "Review the memory write.",
                                }
                            },
                            interrupt_mode="per_call",
                        )
                    ],
                    checkpointer=saver,
                )
                await resumed_again.ainvoke(
                    Command(resume={interrupt_id: {"type": "approve"}}), config
                )
                self.assertEqual(executed, [{"content": "Edited approved preference."}])

    async def test_native_hitl_rejects_without_executing_gated_tool(self) -> None:
        executed: list[str] = []

        @tool
        def save_approved_memory(content: str) -> str:
            """Persist a memory value after approval."""
            executed.append(content)
            return "saved"

        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "checkpoints.sqlite3"
            config = {"configurable": {"thread_id": "rejected-approval"}}
            model = ScriptedApprovalModel(
                model="approval-test",
                scripted_replies=[
                    _call_tool(
                        "save_approved_memory", {"content": "do not persist"}, "reject-call"
                    ),
                    AIMessage(content="The proposed memory was rejected."),
                ],
            )
            async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
                await saver.setup()
                agent = create_agent(
                    model,
                    tools=[save_approved_memory],
                    middleware=[
                        HumanInTheLoopMiddleware(
                            interrupt_on={
                                "save_approved_memory": {
                                    "allowed_decisions": ["approve", "edit", "reject"]
                                }
                            },
                            interrupt_mode="per_call",
                        )
                    ],
                    checkpointer=saver,
                )
                await agent.ainvoke(
                    {"messages": [{"role": "user", "content": "Review the proposal."}]},
                    config,
                )
                interrupt = next(
                    interrupt
                    for task in (await agent.aget_state(config)).tasks
                    for interrupt in task.interrupts
                )
                self.assertEqual(executed, [])
                result = await agent.ainvoke(
                    Command(
                        resume={
                            interrupt.id: {
                                "type": "reject",
                                "message": "I do not want this saved.",
                            }
                        }
                    ),
                    config,
                )
                self.assertEqual(executed, [])
                self.assertTrue(any("rejected" in str(message.content).lower() for message in result["messages"]))

    async def test_native_hitl_validates_edited_arguments(self) -> None:
        executed: list[str] = []

        @tool
        def save_approved_memory(content: str) -> str:
            """Persist a memory value after approval."""
            executed.append(content)
            return "saved"

        with tempfile.TemporaryDirectory() as temporary_directory:
            database_path = Path(temporary_directory) / "checkpoints.sqlite3"
            config = {"configurable": {"thread_id": "invalid-edited-approval"}}
            model = ScriptedApprovalModel(
                model="approval-test",
                scripted_replies=[_call_tool("save_approved_memory", {"content": "draft"}, "edit-call")],
            )
            async with AsyncSqliteSaver.from_conn_string(str(database_path)) as saver:
                await saver.setup()
                agent = create_agent(
                    model,
                    tools=[save_approved_memory],
                    middleware=[
                        HumanInTheLoopMiddleware(
                            interrupt_on={
                                "save_approved_memory": {
                                    "allowed_decisions": ["approve", "edit", "reject"]
                                }
                            },
                            interrupt_mode="per_call",
                        )
                    ],
                    checkpointer=saver,
                )
                await agent.ainvoke(
                    {"messages": [{"role": "user", "content": "Review the proposal."}]},
                    config,
                )
                interrupt = next(
                    interrupt
                    for task in (await agent.aget_state(config)).tasks
                    for interrupt in task.interrupts
                )
                with self.assertRaises(ValidationError):
                    await agent.ainvoke(
                        Command(
                            resume={
                                interrupt.id: {
                                    "type": "edit",
                                    "edited_action": {
                                        "name": "save_approved_memory",
                                        "args": {"content": 123},
                                    },
                                }
                            }
                        ),
                        config,
                    )
                self.assertEqual(executed, [])
                still_pending = await agent.aget_state(config)
                self.assertTrue(any(task.interrupts for task in still_pending.tasks))


if __name__ == "__main__":
    unittest.main()
