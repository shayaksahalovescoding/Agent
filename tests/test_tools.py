"""Tests for core.tools."""

from __future__ import annotations

from pathlib import Path

from core.powershell_session import PowerShellSession
from core.tools import ToolExecutor


def test_file_crud_and_list_dir(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)

    # create_file
    created = executor.execute(
        "create_file",
        {"path": "src/hello.py", "content": "def greet():\n    return 'hi'\n"},
    )
    assert created.success
    assert (tmp_path / "src" / "hello.py").exists()

    # list_dir
    listed = executor.execute("list_dir", {"path": "src"})
    assert listed.success
    assert "hello.py" in listed.output_for_model

    # read_file
    read_res = executor.execute("read_file", {"path": "src/hello.py"})
    assert read_res.success
    assert "1: def greet():" in read_res.output_for_model

    # edit_file
    edited = executor.execute(
        "edit_file",
        {
            "path": "src/hello.py",
            "target": "return 'hi'",
            "replacement": "return 'hello world'",
        },
    )
    assert edited.success
    assert "hello world" in (tmp_path / "src" / "hello.py").read_text(encoding="utf-8")
    assert "+    return 'hello world'" in edited.details["diff"]

    # delete_file
    deleted = executor.execute("delete_file", {"path": "src/hello.py"})
    assert deleted.success
    assert not (tmp_path / "src" / "hello.py").exists()


def test_edit_file_error_on_missing_or_ambiguous(tmp_path: Path):
    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)
    (tmp_path / "dup.txt").write_text("alpha\nbeta\nalpha\n", encoding="utf-8")

    missing = executor.execute(
        "edit_file",
        {"path": "dup.txt", "target": "gamma", "replacement": "delta"},
    )
    assert not missing.success
    assert "not found" in missing.output_for_model.lower()

    ambiguous = executor.execute(
        "edit_file",
        {"path": "dup.txt", "target": "alpha", "replacement": "omega"},
    )
    assert not ambiguous.success
    assert "2 times" in ambiguous.output_for_model


def test_delete_directory_requires_recursive(tmp_path: Path):
    sub = tmp_path / "folder"
    sub.mkdir()
    (sub / "a.txt").write_text("x", encoding="utf-8")

    ps = PowerShellSession(tmp_path)
    executor = ToolExecutor(tmp_path, ps)

    refused = executor.execute("delete_file", {"path": "folder"})
    assert not refused.success
    assert sub.exists()

    allowed = executor.execute("delete_file", {"path": "folder", "recursive": True})
    assert allowed.success
    assert not sub.exists()
