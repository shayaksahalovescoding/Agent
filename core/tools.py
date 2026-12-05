"""File CRUD and PowerShell tools exposed to the Ollama coding agent."""

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import json
import os
from pathlib import Path
import shutil
from typing import Any, Callable

from core.powershell_session import PowerShellSession, truncate_output


_MAX_READ_LINES = 400
_MAX_READ_BYTES = 32768
_SKIP_LIST_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "create_file",
            "description": (
                "Create a new file or overwrite an existing file with UTF-8 text. "
                "Automatically creates parent directories."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative (to workspace) or absolute file path.",
                    },
                    "content": {
                        "type": "string",
                        "description": "Full text content to write to the file.",
                    },
                    "overwrite": {
                        "type": "boolean",
                        "description": "Whether to overwrite if the file already exists (default true).",
                    },
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a text file with 1-based line numbers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative (to workspace) or absolute file path.",
                    },
                    "start_line": {
                        "type": "integer",
                        "description": "Optional 1-based start line.",
                    },
                    "end_line": {
                        "type": "integer",
                        "description": "Optional 1-based end line (inclusive).",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": (
                "Edit an existing file by replacing an exact target snippet with replacement text. "
                "Include enough context so `target` matches uniquely once."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative (to workspace) or absolute file path.",
                    },
                    "target": {
                        "type": "string",
                        "description": "Exact existing text to replace.",
                    },
                    "replacement": {
                        "type": "string",
                        "description": "New text to replace the target with.",
                    },
                },
                "required": ["path", "target", "replacement"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_file",
            "description": "Delete a file (or a directory when recursive=true).",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Relative (to workspace) or absolute path to delete.",
                    },
                    "recursive": {
                        "type": "boolean",
                        "description": "Set true only when deleting a directory recursively.",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_dir",
            "description": "List files and subdirectories in a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Directory path (defaults to workspace root '.').",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_powershell",
            "description": (
                "Execute a Windows PowerShell command with ExecutionPolicy Bypass and full "
                "process authority. Returns exit code, stdout, stderr, and working directory."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "PowerShell command or script block to execute.",
                    },
                    "working_dir": {
                        "type": "string",
                        "description": "Optional working directory override.",
                    },
                    "timeout_seconds": {
                        "type": "integer",
                        "description": "Command timeout in seconds (default 120).",
                    },
                },
                "required": ["command"],
            },
        },
    },
]


def format_tools_prompt() -> str:
    """Return a concise tool specification block for models without native tool calling."""
    lines = [
        "Available tools (invoke using `<tool_call>{\"name\": \"...\", \"arguments\": {...}}</tool_call>`):"
    ]
    for schema in TOOL_SCHEMAS:
        fn = schema["function"]
        lines.append(f"- {fn['name']}: {fn['description']}")
        lines.append(f"  parameters: {json.dumps(fn['parameters'])}")
    return "\n".join(lines)


@dataclass
class ToolExecutionResult:
    """Structured result from executing a single agent tool."""

    tool_name: str
    success: bool
    output_for_model: str
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


def _unified_diff(old_text: str, new_text: str, path_label: str) -> str:
    diff_lines = list(
        difflib.unified_diff(
            old_text.splitlines(keepends=True),
            new_text.splitlines(keepends=True),
            fromfile=f"a/{path_label}",
            tofile=f"b/{path_label}",
            n=3,
        )
    )
    return "".join(diff_lines)


class ToolExecutor:
    """Executes file CRUD and PowerShell commands within and beyond the workspace."""

    def __init__(
        self,
        workspace_root: str | Path,
        ps_session: PowerShellSession,
    ) -> None:
        self.workspace_root = Path(workspace_root).expanduser().resolve()
        self.ps_session = ps_session

    def set_workspace_root(self, workspace_root: str | Path) -> None:
        self.workspace_root = Path(workspace_root).expanduser().resolve()
        self.ps_session.set_cwd(self.workspace_root)

    def resolve_path(self, raw_path: str) -> Path:
        expanded = os.path.expandvars(os.path.expanduser(raw_path.strip()))
        candidate = Path(expanded)
        if not candidate.is_absolute():
            candidate = self.workspace_root / candidate
        return candidate.resolve()

    def execute(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
    ) -> ToolExecutionResult:
        """Dispatch a tool invocation by name."""
        handlers: dict[str, Callable[..., ToolExecutionResult]] = {
            "create_file": self._handle_create_file,
            "read_file": self._handle_read_file,
            "edit_file": self._handle_edit_file,
            "delete_file": self._handle_delete_file,
            "list_dir": self._handle_list_dir,
            "run_powershell": self._handle_run_powershell,
        }
        handler = handlers.get(tool_name)
        if handler is None:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                output_for_model=f"Unknown tool '{tool_name}'. Available tools: {', '.join(handlers)}.",
                summary=f"Unknown tool: {tool_name}",
            )

        try:
            if tool_name == "run_powershell":
                return handler(arguments, on_stdout=on_stdout, on_stderr=on_stderr)
            return handler(arguments)
        except Exception as exc:
            return ToolExecutionResult(
                tool_name=tool_name,
                success=False,
                output_for_model=f"Tool '{tool_name}' failed with error: {exc}",
                summary=f"{tool_name} failed: {exc}",
            )

    def _handle_create_file(self, args: dict[str, Any]) -> ToolExecutionResult:
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return ToolExecutionResult(
                tool_name="create_file",
                success=False,
                output_for_model="Missing required argument 'path'.",
                summary="create_file: missing path",
            )
        content = args.get("content")
        if content is None:
            return ToolExecutionResult(
                tool_name="create_file",
                success=False,
                output_for_model="Missing required argument 'content'.",
                summary="create_file: missing content",
            )
        content_str = str(content)
        overwrite = bool(args.get("overwrite", True))
        target = self.resolve_path(raw_path)

        existed = target.exists()
        if existed and target.is_dir():
            return ToolExecutionResult(
                tool_name="create_file",
                success=False,
                output_for_model=f"Cannot create file; path is a directory: {target}",
                summary=f"create_file failed: {target.name} is a directory",
            )
        if existed and not overwrite:
            return ToolExecutionResult(
                tool_name="create_file",
                success=False,
                output_for_model=f"File already exists and overwrite=false: {target}",
                summary=f"Skipped existing file: {target.name}",
            )

        old_text = ""
        if existed:
            old_text = target.read_text(encoding="utf-8", errors="replace")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content_str, encoding="utf-8")

        action = "overwrote" if existed else "created"
        diff = _unified_diff(old_text, content_str, target.name)
        line_count = len(content_str.splitlines())
        return ToolExecutionResult(
            tool_name="create_file",
            success=True,
            output_for_model=f"Successfully {action} {target} ({line_count} lines).",
            summary=f"{'Updated' if existed else 'Created'} {target.name}",
            details={
                "action": "edited" if existed else "created",
                "path": str(target),
                "diff": diff,
                "content": content_str,
            },
        )

    def _handle_read_file(self, args: dict[str, Any]) -> ToolExecutionResult:
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return ToolExecutionResult(
                tool_name="read_file",
                success=False,
                output_for_model="Missing required argument 'path'.",
                summary="read_file: missing path",
            )
        target = self.resolve_path(raw_path)
        if not target.exists():
            return ToolExecutionResult(
                tool_name="read_file",
                success=False,
                output_for_model=f"File not found: {target}",
                summary=f"File not found: {target.name}",
            )
        if target.is_dir():
            return ToolExecutionResult(
                tool_name="read_file",
                success=False,
                output_for_model=f"Path is a directory, not a file: {target}. Use list_dir instead.",
                summary=f"Cannot read directory: {target.name}",
            )

        raw_bytes = target.read_bytes()
        if b"\x00" in raw_bytes[:4096]:
            return ToolExecutionResult(
                tool_name="read_file",
                success=False,
                output_for_model=f"File appears to be binary ({len(raw_bytes)} bytes): {target}",
                summary=f"Binary file: {target.name}",
            )

        text = raw_bytes.decode("utf-8", errors="replace")
        all_lines = text.splitlines()
        total_lines = len(all_lines)

        start = int(args.get("start_line") or 1)
        end = int(args.get("end_line") or total_lines)
        start = max(1, start)
        end = min(total_lines, max(start, end)) if total_lines > 0 else 0

        if end - start + 1 > _MAX_READ_LINES:
            end = start + _MAX_READ_LINES - 1

        selected = all_lines[start - 1 : end] if total_lines > 0 else []
        formatted_lines: list[str] = []
        byte_budget = 0
        truncated_by_bytes = False
        for offset, line_text in enumerate(selected):
            numbered = f"{start + offset}: {line_text}"
            byte_budget += len(numbered.encode("utf-8")) + 1
            if byte_budget > _MAX_READ_BYTES and formatted_lines:
                truncated_by_bytes = True
                end = start + offset - 1
                break
            formatted_lines.append(numbered)

        header = f"File: {target} (lines {start}-{end} of {total_lines})"
        if end < total_lines or truncated_by_bytes:
            header += " [truncated; specify start_line/end_line for more]"
        body = "\n".join(formatted_lines) if formatted_lines else "(empty file)"

        return ToolExecutionResult(
            tool_name="read_file",
            success=True,
            output_for_model=f"{header}\n{body}",
            summary=f"Read {target.name} (L{start}-{end})",
            details={"action": "read", "path": str(target)},
        )

    def _handle_edit_file(self, args: dict[str, Any]) -> ToolExecutionResult:
        raw_path = str(args.get("path") or "").strip()
        target_str = args.get("target")
        replacement_str = args.get("replacement")

        if not raw_path:
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model="Missing required argument 'path'.",
                summary="edit_file: missing path",
            )
        if target_str is None or replacement_str is None:
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model="Both 'target' and 'replacement' arguments are required.",
                summary="edit_file: missing target/replacement",
            )

        target_path = self.resolve_path(raw_path)
        if not target_path.exists() or not target_path.is_file():
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model=f"File not found: {target_path}",
                summary=f"File not found: {target_path.name}",
            )

        old_text = target_path.read_text(encoding="utf-8", errors="replace")
        target_text = str(target_str)
        replacement_text = str(replacement_str)

        if not target_text:
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model="'target' cannot be empty. Use create_file to overwrite a full file.",
                summary="edit_file: empty target",
            )

        occurrences = old_text.count(target_text)
        if occurrences == 0:
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model=(
                    f"Target snippet not found in {target_path}. "
                    "Read the file first to verify exact whitespace and line content."
                ),
                summary=f"Edit failed (target not found): {target_path.name}",
            )
        if occurrences > 1:
            return ToolExecutionResult(
                tool_name="edit_file",
                success=False,
                output_for_model=(
                    f"Target snippet matched {occurrences} times in {target_path}. "
                    "Provide a larger unique `target` snippet."
                ),
                summary=f"Edit failed (ambiguous match): {target_path.name}",
            )

        new_text = old_text.replace(target_text, replacement_text, 1)
        target_path.write_text(new_text, encoding="utf-8")
        diff = _unified_diff(old_text, new_text, target_path.name)

        return ToolExecutionResult(
            tool_name="edit_file",
            success=True,
            output_for_model=f"Successfully edited {target_path}.\nDiff:\n{diff}",
            summary=f"Edited {target_path.name}",
            details={
                "action": "edited",
                "path": str(target_path),
                "diff": diff,
            },
        )

    def _handle_delete_file(self, args: dict[str, Any]) -> ToolExecutionResult:
        raw_path = str(args.get("path") or "").strip()
        if not raw_path:
            return ToolExecutionResult(
                tool_name="delete_file",
                success=False,
                output_for_model="Missing required argument 'path'.",
                summary="delete_file: missing path",
            )
        target = self.resolve_path(raw_path)
        if not target.exists():
            return ToolExecutionResult(
                tool_name="delete_file",
                success=False,
                output_for_model=f"Path does not exist: {target}",
                summary=f"Not found: {target.name}",
            )

        recursive = bool(args.get("recursive", False))
        if target.is_dir():
            if not recursive:
                return ToolExecutionResult(
                    tool_name="delete_file",
                    success=False,
                    output_for_model=(
                        f"{target} is a directory. Pass recursive=true to delete a directory."
                    ),
                    summary=f"Refused dir delete without recursive=true: {target.name}",
                )
            shutil.rmtree(target)
            return ToolExecutionResult(
                tool_name="delete_file",
                success=True,
                output_for_model=f"Deleted directory recursively: {target}",
                summary=f"Deleted dir {target.name}",
                details={"action": "deleted", "path": str(target)},
            )

        target.unlink()
        return ToolExecutionResult(
            tool_name="delete_file",
            success=True,
            output_for_model=f"Deleted file: {target}",
            summary=f"Deleted {target.name}",
            details={"action": "deleted", "path": str(target)},
        )

    def _handle_list_dir(self, args: dict[str, Any]) -> ToolExecutionResult:
        raw_path = str(args.get("path") or ".").strip() or "."
        target = self.resolve_path(raw_path)
        if not target.exists():
            return ToolExecutionResult(
                tool_name="list_dir",
                success=False,
                output_for_model=f"Directory not found: {target}",
                summary=f"Dir not found: {target.name}",
            )
        if not target.is_dir():
            return ToolExecutionResult(
                tool_name="list_dir",
                success=False,
                output_for_model=f"Path is a file, not a directory: {target}",
                summary=f"Not a dir: {target.name}",
            )

        entries = sorted(
            target.iterdir(),
            key=lambda p: (not p.is_dir(), p.name.lower()),
        )
        lines: list[str] = [f"Directory: {target}"]
        shown = 0
        for entry in entries:
            if entry.name in _SKIP_LIST_DIRS:
                continue
            if entry.is_dir():
                lines.append(f"[DIR]  {entry.name}/")
            else:
                try:
                    size = entry.stat().st_size
                except OSError:
                    size = 0
                lines.append(f"[FILE] {entry.name} ({size} bytes)")
            shown += 1
            if shown >= 200:
                lines.append("... [truncated at 200 entries]")
                break

        if shown == 0:
            lines.append("(empty)")

        return ToolExecutionResult(
            tool_name="list_dir",
            success=True,
            output_for_model="\n".join(lines),
            summary=f"Listed {target.name or str(target)} ({shown} items)",
            details={"action": "listed", "path": str(target)},
        )

    def _handle_run_powershell(
        self,
        args: dict[str, Any],
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
    ) -> ToolExecutionResult:
        command = str(args.get("command") or "").strip()
        if not command:
            return ToolExecutionResult(
                tool_name="run_powershell",
                success=False,
                output_for_model="Missing required argument 'command'.",
                summary="run_powershell: empty command",
            )
        working_dir = args.get("working_dir")
        timeout = int(args.get("timeout_seconds") or 120)

        res = self.ps_session.run(
            command=command,
            working_dir=str(working_dir) if working_dir else None,
            timeout_seconds=timeout,
            on_stdout=on_stdout,
            on_stderr=on_stderr,
        )

        stdout_trimmed = truncate_output(res.stdout.strip()) if res.stdout.strip() else "(empty)"
        stderr_trimmed = truncate_output(res.stderr.strip()) if res.stderr.strip() else "(empty)"
        status_note = ""
        if res.timed_out:
            status_note = f" [TIMED OUT after {timeout}s]"
        elif res.cancelled:
            status_note = " [CANCELLED]"

        model_text = (
            f"PowerShell command exited with code {res.exit_code}{status_note}\n"
            f"CWD: {res.cwd}\n"
            f"--- STDOUT ---\n{stdout_trimmed}\n"
            f"--- STDERR ---\n{stderr_trimmed}"
        )

        short_cmd = command.splitlines()[0][:55]
        if len(command.splitlines()[0]) > 55 or "\n" in command:
            short_cmd += "..."

        return ToolExecutionResult(
            tool_name="run_powershell",
            success=(res.exit_code == 0 and not res.timed_out and not res.cancelled),
            output_for_model=model_text,
            summary=f"PS ({res.exit_code}): {short_cmd}",
            details={
                "action": "powershell",
                "command": command,
                "exit_code": res.exit_code,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "cwd": res.cwd,
                "timed_out": res.timed_out,
                "cancelled": res.cancelled,
                "elapsed": round(res.elapsed_seconds, 2),
            },
        )
