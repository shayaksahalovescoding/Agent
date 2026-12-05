"""Windows PowerShell execution session with live streaming and UAC elevation helpers."""

from __future__ import annotations

import base64
import ctypes
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Callable


_CWD_MARKER = "__ANTIGRAVITY_CWD__:"
_EXIT_MARKER = "__ANTIGRAVITY_EXIT__:"
_DEFAULT_MAX_OUTPUT_CHARS = 12000


def is_admin() -> bool:
    """Return True if the current Windows process has Administrator privileges."""
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def relaunch_as_admin(script_path: str, args: list[str] | None = None) -> bool:
    """Relaunch the Python application with a Windows UAC elevation prompt."""
    if os.name != "nt":
        return False
    cmd_args = [f'"{script_path}"']
    for arg in args or []:
        escaped = arg.replace('"', '\\"')
        cmd_args.append(f'"{escaped}"')
    params = " ".join(cmd_args)
    try:
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, params, None, 1
        )
        return int(ret) > 32
    except OSError:
        return False


def truncate_output(text: str, max_chars: int = _DEFAULT_MAX_OUTPUT_CHARS) -> str:
    """Keep head and tail of very large command outputs for LLM context safety."""
    if len(text) <= max_chars:
        return text
    head_len = int(max_chars * 0.35)
    tail_len = max_chars - head_len
    omitted = len(text) - head_len - tail_len
    return (
        f"{text[:head_len]}\n"
        f"... [truncated {omitted} characters] ...\n"
        f"{text[-tail_len:]}"
    )


@dataclass
class PowerShellResult:
    """Outcome of executing a PowerShell command."""

    command: str
    exit_code: int
    stdout: str
    stderr: str
    cwd: str
    timed_out: bool = False
    cancelled: bool = False
    elapsed_seconds: float = 0.0


def _ps_single_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _build_wrapped_script(command: str, cwd: str) -> str:
    escaped_cwd = _ps_single_quote(cwd)
    return (
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\n"
        "$OutputEncoding = [System.Text.Encoding]::UTF8\n"
        f"Set-Location -LiteralPath {escaped_cwd}\n"
        "$global:LASTEXITCODE = 0\n"
        "$__ag_threw = $false\n"
        "try {\n"
        f"{command}\n"
        "} catch {\n"
        "    $__ag_threw = $true\n"
        "    [Console]::Error.WriteLine(($_ | Out-String).TrimEnd())\n"
        "}\n"
        "$__ag_ok = $?\n"
        "$__ag_code = $LASTEXITCODE\n"
        "if ($__ag_threw) {\n"
        "    if ($null -eq $__ag_code -or $__ag_code -eq 0) { $__ag_code = 1 }\n"
        "} elseif ($null -eq $__ag_code) {\n"
        "    if ($__ag_ok) { $__ag_code = 0 } else { $__ag_code = 1 }\n"
        "} elseif ($__ag_code -eq 0 -and -not $__ag_ok) {\n"
        "    $__ag_code = 1\n"
        "}\n"
        f"Write-Output ({_ps_single_quote(_CWD_MARKER)} + (Get-Location).Path)\n"
        f"Write-Output ({_ps_single_quote(_EXIT_MARKER)} + $__ag_code)\n"
        "exit $__ag_code\n"
    )


class PowerShellSession:
    """Executes PowerShell commands with `-ExecutionPolicy Bypass` and persistent CWD."""

    def __init__(self, initial_cwd: str | Path) -> None:
        resolved = Path(initial_cwd).expanduser().resolve()
        if not resolved.exists() or not resolved.is_dir():
            resolved = Path.cwd()
        self._cwd = str(resolved)
        self._lock = threading.Lock()
        self._active_proc: subprocess.Popen[str] | None = None
        self._cancel_requested = False

    @property
    def cwd(self) -> str:
        return self._cwd

    def set_cwd(self, path: str | Path) -> str:
        resolved = Path(path).expanduser().resolve()
        if resolved.exists() and resolved.is_dir():
            self._cwd = str(resolved)
        return self._cwd

    def cancel(self) -> None:
        """Terminate any currently running PowerShell process tree."""
        self._cancel_requested = True
        with self._lock:
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            self._kill_process_tree(proc.pid)

    @staticmethod
    def _kill_process_tree(pid: int) -> None:
        if os.name == "nt":
            try:
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(pid)],
                    capture_output=True,
                    timeout=5,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.SubprocessError):
                pass
        else:
            try:
                os.kill(pid, 9)
            except OSError:
                pass

    def run(
        self,
        command: str,
        working_dir: str | None = None,
        timeout_seconds: int = 120,
        on_stdout: Callable[[str], None] | None = None,
        on_stderr: Callable[[str], None] | None = None,
    ) -> PowerShellResult:
        """Execute a PowerShell command and stream stdout/stderr in real time."""
        self._cancel_requested = False
        target_cwd = self._cwd
        if working_dir:
            candidate = Path(working_dir).expanduser()
            if not candidate.is_absolute():
                candidate = Path(self._cwd) / candidate
            candidate = candidate.resolve()
            if not candidate.exists() or not candidate.is_dir():
                return PowerShellResult(
                    command=command,
                    exit_code=1,
                    stdout="",
                    stderr=f"Working directory does not exist: {candidate}",
                    cwd=self._cwd,
                )
            target_cwd = str(candidate)

        script = _build_wrapped_script(command, target_cwd)
        encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
        cmd_args = [
            "powershell.exe",
            "-NoLogo",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded,
        ]

        start_time = time.monotonic()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd_args,
            cwd=target_cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            creationflags=creationflags,
        )
        with self._lock:
            self._active_proc = proc

        stdout_lines: list[str] = []
        stderr_lines: list[str] = []
        new_cwd = target_cwd
        sentinel_exit: int | None = None

        def _read_stdout() -> None:
            nonlocal new_cwd, sentinel_exit
            assert proc.stdout is not None
            for line in proc.stdout:
                stripped = line.rstrip("\r\n")
                if stripped.startswith(_CWD_MARKER):
                    cand = stripped[len(_CWD_MARKER) :].strip()
                    if cand and Path(cand).is_dir():
                        new_cwd = cand
                    continue
                if stripped.startswith(_EXIT_MARKER):
                    val = stripped[len(_EXIT_MARKER) :].strip()
                    try:
                        sentinel_exit = int(val)
                    except ValueError:
                        pass
                    continue
                stdout_lines.append(line)
                if on_stdout:
                    on_stdout(line)

        def _read_stderr() -> None:
            assert proc.stderr is not None
            for line in proc.stderr:
                stderr_lines.append(line)
                if on_stderr:
                    on_stderr(line)

        t_out = threading.Thread(target=_read_stdout, daemon=True)
        t_err = threading.Thread(target=_read_stderr, daemon=True)
        t_out.start()
        t_err.start()

        timed_out = False
        try:
            proc.wait(timeout=max(1, int(timeout_seconds)))
        except subprocess.TimeoutExpired:
            timed_out = True
            self._kill_process_tree(proc.pid)
            proc.wait(timeout=5)
        finally:
            t_out.join(timeout=2)
            t_err.join(timeout=2)
            with self._lock:
                self._active_proc = None

        elapsed = time.monotonic() - start_time
        self._cwd = new_cwd

        exit_code = sentinel_exit if sentinel_exit is not None else (proc.returncode or 0)
        if timed_out and exit_code == 0:
            exit_code = 124
        if self._cancel_requested and exit_code == 0:
            exit_code = 130

        return PowerShellResult(
            command=command,
            exit_code=exit_code,
            stdout="".join(stdout_lines),
            stderr="".join(stderr_lines),
            cwd=self._cwd,
            timed_out=timed_out,
            cancelled=self._cancel_requested,
            elapsed_seconds=elapsed,
        )
