"""Autonomous ReAct coding agent loop and PySide6 QThread worker."""

from __future__ import annotations

from dataclasses import dataclass, field
import threading
from typing import Any, Callable

from PySide6.QtCore import QThread, Signal

from core.ollama_client import (
    OllamaClient,
    OllamaError,
    ToolsNotSupportedError,
)
from core.powershell_session import is_admin
from core.tool_parser import (
    ParsedToolCall,
    parse_native_tool_calls,
    parse_text_tool_calls,
)
from core.tools import TOOL_SCHEMAS, ToolExecutionResult, ToolExecutor, format_tools_prompt


def build_system_prompt(workspace_root: str, cwd: str) -> str:
    """Construct the system prompt describing tools, workspace, and behavior."""
    authority = "Administrator (elevated)" if is_admin() else "Standard User (ExecutionPolicy Bypass)"
    return (
        "You are an autonomous Windows coding agent inside an Antigravity-style IDE.\n"
        f"Active Workspace: {workspace_root}\n"
        f"Current PowerShell CWD: {cwd}\n"
        f"PowerShell Authority: {authority}\n\n"
        "Instructions:\n"
        "1. Inspect existing files with `list_dir` and `read_file` before making assumptions.\n"
        "2. Use `create_file`, `edit_file`, and `delete_file` for file modifications.\n"
        "3. Use `run_powershell` to run builds, tests, scripts, git, pip/npm, or system commands. "
        "Always read the returned exit code, stdout, and stderr carefully, fix any failures, "
        "and re-verify before reporting success.\n"
        "4. If native tool calling is active, invoke tools directly. Otherwise, wrap each tool call "
        "in `<tool_call>{\"name\": \"...\", \"arguments\": {...}}</tool_call>`.\n"
        "5. Only claim file paths, behaviors, or test results that you directly observed in tool output.\n\n"
        f"{format_tools_prompt()}"
    )


@dataclass
class AgentCallbacks:
    """Optional callbacks emitted by AgentRunner during execution."""

    on_status: Callable[[str], None] | None = None
    on_step_started: Callable[[int, int], None] | None = None
    on_text_delta: Callable[[str], None] | None = None
    on_thinking_delta: Callable[[str], None] | None = None
    on_assistant_final: Callable[[str], None] | None = None
    on_tool_started: Callable[[str, str, dict[str, Any]], None] | None = None
    on_tool_finished: Callable[[str, ToolExecutionResult], None] | None = None
    on_ps_command: Callable[[str, str], None] | None = None
    on_ps_stdout: Callable[[str], None] | None = None
    on_ps_stderr: Callable[[str], None] | None = None


@dataclass
class AgentRunOutcome:
    """Final result of a single user turn through AgentRunner."""

    final_text: str
    steps_taken: int
    cancelled: bool = False
    error: str | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)


class AgentRunner:
    """Framework-agnostic multi-step Ollama coding agent loop."""

    def __init__(
        self,
        client: OllamaClient,
        tool_executor: ToolExecutor,
        max_steps: int | None = None,
    ) -> None:
        self.client = client
        self.tool_executor = tool_executor
        self.max_steps = max_steps

    def run(
        self,
        model: str,
        user_prompt: str,
        history: list[dict[str, Any]] | None = None,
        cancel_event: threading.Event | None = None,
        callbacks: AgentCallbacks | None = None,
    ) -> AgentRunOutcome:
        cb = callbacks or AgentCallbacks()
        cancel = cancel_event or threading.Event()

        messages: list[dict[str, Any]] = list(history or [])
        sys_prompt = build_system_prompt(
            str(self.tool_executor.workspace_root),
            self.tool_executor.ps_session.cwd,
        )
        if messages and messages[0].get("role") == "system":
            messages[0] = {"role": "system", "content": sys_prompt}
        else:
            messages.insert(0, {"role": "system", "content": sys_prompt})

        messages.append({"role": "user", "content": user_prompt})

        use_native_tools = True
        last_text = ""

        step = 1
        while self.max_steps is None or step <= self.max_steps:
            if cancel.is_set():
                return AgentRunOutcome(
                    final_text=last_text,
                    steps_taken=step - 1,
                    cancelled=True,
                    messages=messages,
                )

            if cb.on_step_started:
                cb.on_step_started(step, self.max_steps or 0)
            if cb.on_status:
                if self.max_steps is None:
                    cb.on_status(f"Thinking with {model} (step {step})...")
                else:
                    cb.on_status(f"Thinking with {model} (step {step}/{self.max_steps})...")

            content_parts: list[str] = []
            thinking_parts: list[str] = []
            raw_native_calls: list[dict[str, Any]] = []
            used_native_for_step = use_native_tools

            try:
                stream = self.client.chat_stream(
                    model=model,
                    messages=messages,
                    tools=TOOL_SCHEMAS if use_native_tools else None,
                    cancel_event=cancel,
                )
                for chunk in stream:
                    if cancel.is_set():
                        break
                    if chunk.thinking:
                        thinking_parts.append(chunk.thinking)
                        if cb.on_thinking_delta:
                            cb.on_thinking_delta(chunk.thinking)
                    if chunk.content:
                        content_parts.append(chunk.content)
                        if cb.on_text_delta:
                            cb.on_text_delta(chunk.content)
                    if chunk.tool_calls:
                        raw_native_calls.extend(chunk.tool_calls)
            except ToolsNotSupportedError:
                use_native_tools = False
                used_native_for_step = False
                if cb.on_status:
                    cb.on_status(f"{model} uses text tool mode; retrying...")
                try:
                    stream = self.client.chat_stream(
                        model=model,
                        messages=messages,
                        tools=None,
                        cancel_event=cancel,
                    )
                    for chunk in stream:
                        if cancel.is_set():
                            break
                        if chunk.thinking:
                            thinking_parts.append(chunk.thinking)
                            if cb.on_thinking_delta:
                                cb.on_thinking_delta(chunk.thinking)
                        if chunk.content:
                            content_parts.append(chunk.content)
                            if cb.on_text_delta:
                                cb.on_text_delta(chunk.content)
                except OllamaError as exc:
                    return AgentRunOutcome(
                        final_text="",
                        steps_taken=step,
                        error=str(exc),
                        messages=messages,
                    )
            except OllamaError as exc:
                return AgentRunOutcome(
                    final_text="",
                    steps_taken=step,
                    error=str(exc),
                    messages=messages,
                )

            if cancel.is_set():
                return AgentRunOutcome(
                    final_text="".join(content_parts),
                    steps_taken=step,
                    cancelled=True,
                    messages=messages,
                )

            full_text = "".join(content_parts)
            calls: list[ParsedToolCall] = []
            parse_errors: list[str] = []
            clean_text = full_text.strip()
            used_native_calls = False

            if raw_native_calls:
                calls, parse_errors = parse_native_tool_calls(raw_native_calls)
                used_native_calls = True
            else:
                parsed = parse_text_tool_calls(full_text)
                calls = parsed.calls
                parse_errors = parsed.errors
                clean_text = parsed.clean_text

            if cb.on_assistant_final:
                cb.on_assistant_final(clean_text)

            last_text = clean_text

            if not calls and parse_errors:
                messages.append({"role": "assistant", "content": full_text})
                err_msg = "\n".join(parse_errors)
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"[Tool Call Parse Error]\n{err_msg}\n"
                            "Fix the JSON syntax inside <tool_call> and try again."
                        ),
                    }
                )
                continue

            if not calls:
                messages.append({"role": "assistant", "content": clean_text})
                return AgentRunOutcome(
                    final_text=clean_text,
                    steps_taken=step,
                    messages=messages,
                )

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": full_text}
            if used_native_calls and raw_native_calls:
                assistant_msg["tool_calls"] = raw_native_calls
            messages.append(assistant_msg)

            for call in calls:
                if cancel.is_set():
                    return AgentRunOutcome(
                        final_text=last_text,
                        steps_taken=step,
                        cancelled=True,
                        messages=messages,
                    )

                if cb.on_tool_started:
                    cb.on_tool_started(call.id, call.name, call.arguments)
                if cb.on_status:
                    cb.on_status(f"Running {call.name}...")

                if call.name == "run_powershell" and cb.on_ps_command:
                    cmd_str = str(call.arguments.get("command") or "")
                    cwd_str = str(
                        call.arguments.get("working_dir")
                        or self.tool_executor.ps_session.cwd
                    )
                    cb.on_ps_command(cmd_str, cwd_str)

                result = self.tool_executor.execute(
                    call.name,
                    call.arguments,
                    on_stdout=cb.on_ps_stdout if call.name == "run_powershell" else None,
                    on_stderr=cb.on_ps_stderr if call.name == "run_powershell" else None,
                )

                if cb.on_tool_finished:
                    cb.on_tool_finished(call.id, result)

                if used_native_for_step and used_native_calls:
                    messages.append({"role": "tool", "content": result.output_for_model})
                else:
                    messages.append(
                        {
                            "role": "user",
                            "content": f"[Tool Result: {call.name}]\n{result.output_for_model}",
                        }
                    )

            step += 1

        limit_note = (
            f"Reached maximum step limit ({self.max_steps}) before completing the task."
        )
        return AgentRunOutcome(
            final_text=last_text or limit_note,
            steps_taken=self.max_steps or (step - 1),
            error=limit_note if not last_text else None,
            messages=messages,
        )


class AgentWorker(QThread):
    """Qt background thread wrapping AgentRunner and emitting UI signals."""

    status_changed = Signal(str)
    step_started = Signal(int, int)
    text_delta = Signal(str)
    thinking_delta = Signal(str)
    assistant_final = Signal(str)
    tool_started = Signal(str, str, dict)
    tool_finished = Signal(str, object)
    ps_command = Signal(str, str)
    ps_stdout = Signal(str)
    ps_stderr = Signal(str)
    run_finished = Signal(object)

    def __init__(
        self,
        runner: AgentRunner,
        model: str,
        user_prompt: str,
        history: list[dict[str, Any]],
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self.runner = runner
        self.model = model
        self.user_prompt = user_prompt
        self.history = history
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        """Signal the agent loop and any active PowerShell command to stop."""
        self.cancel_event.set()
        self.runner.tool_executor.ps_session.cancel()

    def run(self) -> None:
        callbacks = AgentCallbacks(
            on_status=self.status_changed.emit,
            on_step_started=self.step_started.emit,
            on_text_delta=self.text_delta.emit,
            on_thinking_delta=self.thinking_delta.emit,
            on_assistant_final=self.assistant_final.emit,
            on_tool_started=self.tool_started.emit,
            on_tool_finished=self.tool_finished.emit,
            on_ps_command=self.ps_command.emit,
            on_ps_stdout=self.ps_stdout.emit,
            on_ps_stderr=self.ps_stderr.emit,
        )
        outcome = self.runner.run(
            model=self.model,
            user_prompt=self.user_prompt,
            history=self.history,
            cancel_event=self.cancel_event,
            callbacks=callbacks,
        )
        self.run_finished.emit(outcome)
