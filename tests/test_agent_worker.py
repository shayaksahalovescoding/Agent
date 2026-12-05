"""Tests for core.agent_worker.AgentRunner multi-step loop."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from core.agent_worker import AgentCallbacks, AgentRunner
from core.ollama_client import OllamaStreamChunk, ToolsNotSupportedError
from core.powershell_session import PowerShellSession
from core.tools import ToolExecutor


class FakeOllamaClient:
    """Scripted OllamaClient returning predefined stream turns."""

    def __init__(self, turns: list[Any]) -> None:
        self.turns = list(turns)
        self.calls: list[dict[str, Any]] = []

    def chat_stream(self, model, messages, tools=None, cancel_event=None):
        self.calls.append({"model": model, "messages": list(messages), "tools": tools})
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        for chunk in turn:
            yield chunk


def test_agent_loop_creates_runs_fixes_and_verifies(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)

    # Turn 1: create buggy script
    # Turn 2: run powershell -> fails with exit 1
    # Turn 3: edit script to fix bug
    # Turn 4: re-run powershell -> exits 0
    # Turn 5: final answer
    client = FakeOllamaClient(
        [
            [
                OllamaStreamChunk(
                    tool_calls=[
                        {
                            "function": {
                                "name": "create_file",
                                "arguments": {
                                    "path": "calc.py",
                                    "content": "print(1 / 0)\n",
                                },
                            }
                        }
                    ],
                    done=True,
                )
            ],
            [
                OllamaStreamChunk(
                    tool_calls=[
                        {
                            "function": {
                                "name": "run_powershell",
                                "arguments": {"command": "python calc.py"},
                            }
                        }
                    ],
                    done=True,
                )
            ],
            [
                OllamaStreamChunk(
                    tool_calls=[
                        {
                            "function": {
                                "name": "edit_file",
                                "arguments": {
                                    "path": "calc.py",
                                    "target": "print(1 / 0)",
                                    "replacement": "print(2 + 2)",
                                },
                            }
                        }
                    ],
                    done=True,
                )
            ],
            [
                OllamaStreamChunk(
                    tool_calls=[
                        {
                            "function": {
                                "name": "run_powershell",
                                "arguments": {"command": "python calc.py"},
                            }
                        }
                    ],
                    done=True,
                )
            ],
            [OllamaStreamChunk(content="Fixed `calc.py` and verified output is `4`.", done=True)],
        ]
    )

    tool_events: list[tuple[str, bool]] = []
    cb = AgentCallbacks(
        on_tool_finished=lambda _cid, res: tool_events.append((res.tool_name, res.success))
    )
    runner = AgentRunner(client=client, tool_executor=executor, max_steps=10)
    outcome = runner.run("qwen2.5-coder:7b", "Write calc.py and test it", callbacks=cb)

    assert outcome.error is None
    assert not outcome.cancelled
    assert outcome.steps_taken == 5
    assert "4" in outcome.final_text
    assert tool_events == [
        ("create_file", True),
        ("run_powershell", False),
        ("edit_file", True),
        ("run_powershell", True),
    ]


def test_agent_loop_falls_back_when_tools_not_supported(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)

    client = FakeOllamaClient(
        [
            ToolsNotSupportedError("llama3 does not support tools"),
            [
                OllamaStreamChunk(
                    content=(
                        "Creating file.\n"
                        '<tool_call>{"name": "create_file", "arguments": {"path": "note.txt", "content": "ok"}}</tool_call>'
                    ),
                    done=True,
                )
            ],
            [OllamaStreamChunk(content="Done creating note.txt.", done=True)],
        ]
    )

    runner = AgentRunner(client=client, tool_executor=executor, max_steps=5)
    outcome = runner.run("llama3:latest", "Create note.txt with ok")

    assert outcome.error is None
    assert (tmp_path / "note.txt").read_text(encoding="utf-8") == "ok"
    assert outcome.final_text == "Done creating note.txt."
    # First call passed tools, retry passed tools=None
    assert client.calls[0]["tools"] is not None
    assert client.calls[1]["tools"] is None
    assert client.calls[2]["tools"] is None


def test_agent_loop_supports_unlimited_steps_past_25(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)

    turns = []
    for i in range(30):
        turns.append(
            [
                OllamaStreamChunk(
                    tool_calls=[
                        {
                            "function": {
                                "name": "create_file",
                                "arguments": {"path": f"f_{i}.txt", "content": str(i)},
                            }
                        }
                    ],
                    done=True,
                )
            ]
        )
    turns.append([OllamaStreamChunk(content="Completed 30 tool steps.", done=True)])

    client = FakeOllamaClient(turns)
    runner = AgentRunner(client=client, tool_executor=executor)
    outcome = runner.run("qwen2.5-coder:7b", "Create 30 files")

    assert outcome.error is None
    assert outcome.steps_taken == 31
    assert outcome.final_text == "Completed 30 tool steps."
    assert (tmp_path / "f_29.txt").read_text(encoding="utf-8") == "29"
