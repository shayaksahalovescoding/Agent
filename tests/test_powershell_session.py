"""Integration tests for core.powershell_session on Windows PowerShell."""

from __future__ import annotations

from pathlib import Path

from core.powershell_session import PowerShellSession, truncate_output


def test_powershell_runs_command_and_captures_stdout_and_exit(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    chunks: list[str] = []
    res = ps.run("Write-Output 'hello-ps'; exit 0", on_stdout=chunks.append)

    assert res.exit_code == 0
    assert "hello-ps" in res.stdout
    assert any("hello-ps" in c for c in chunks)


def test_powershell_captures_stderr_and_nonzero_exit(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    res = ps.run("[Console]::Error.WriteLine('err-line'); exit 7")

    assert res.exit_code == 7
    assert "err-line" in res.stderr


def test_powershell_persists_cwd_across_commands(tmp_path: Path):
    sub = tmp_path / "nested_dir"
    sub.mkdir()
    ps = PowerShellSession(tmp_path)

    res1 = ps.run("Set-Location nested_dir; (Get-Location).Path")
    assert res1.exit_code == 0
    assert Path(ps.cwd).resolve() == sub.resolve()

    res2 = ps.run("(Get-Location).Path")
    assert res2.exit_code == 0
    assert str(sub.resolve()).lower() in res2.stdout.lower()


def test_powershell_timeout_kills_process(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    res = ps.run("Start-Sleep -Seconds 15", timeout_seconds=1)

    assert res.timed_out is True
    assert res.exit_code != 0


def test_truncate_output():
    long_text = "A" * 5000 + "B" * 5000 + "C" * 5000
    truncated = truncate_output(long_text, max_chars=1000)
    assert len(truncated) < 1200
    assert "truncated" in truncated
    assert truncated.startswith("A")
    assert truncated.endswith("C")
