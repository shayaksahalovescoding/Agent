"""Tests for core.tool_parser."""

from __future__ import annotations

from core.tool_parser import parse_native_tool_calls, parse_text_tool_calls


def test_parse_native_tool_calls_dict_and_json_str():
    raw = [
        {"id": "c1", "function": {"name": "read_file", "arguments": {"path": "app.py"}}},
        {"function": {"name": "run_powershell", "arguments": '{"command": "pytest"}'}},
    ]
    calls, errors = parse_native_tool_calls(raw)
    assert not errors
    assert len(calls) == 2
    assert calls[0].id == "c1"
    assert calls[0].name == "read_file"
    assert calls[0].arguments == {"path": "app.py"}
    assert calls[1].name == "run_powershell"
    assert calls[1].arguments == {"command": "pytest"}


def test_parse_text_tool_calls_tags():
    text = (
        "Let me check the directory first.\n"
        '<tool_call>{"name": "list_dir", "arguments": {"path": "."}}</tool_call>\n'
        "And run tests:\n"
        '<tool_call>{"name": "run_powershell", "arguments": {"command": "pytest"}}</tool_call>'
    )
    res = parse_text_tool_calls(text)
    assert not res.errors
    assert len(res.calls) == 2
    assert res.calls[0].name == "list_dir"
    assert res.calls[1].name == "run_powershell"
    assert "<tool_call>" not in res.clean_text
    assert "Let me check the directory first." in res.clean_text


def test_parse_text_tool_calls_fenced_fallback():
    text = (
        "I'll create the file now.\n"
        "```json\n"
        '{"name": "create_file", "arguments": {"path": "hi.py", "content": "print(1)"}}'
        "\n```"
    )
    res = parse_text_tool_calls(text)
    assert not res.errors
    assert len(res.calls) == 1
    assert res.calls[0].name == "create_file"
    assert res.calls[0].arguments["path"] == "hi.py"


def test_parse_text_tool_calls_malformed_json_reports_error():
    text = "<tool_call>{bad json</tool_call>"
    res = parse_text_tool_calls(text)
    assert not res.calls
    assert len(res.errors) == 1
    assert "Malformed JSON" in res.errors[0]


def test_parse_text_tool_calls_bare_json_fallback():
    text = (
        "Sure, running it now.\n"
        '{"name": "create_file", "arguments": {"path": "hello.py", "content": "print(6*7)"}}\n'
        '{"name": "run_powershell", "arguments": {"command": "python hello.py"}}'
    )
    res = parse_text_tool_calls(text)
    assert not res.errors
    assert len(res.calls) == 2
    assert res.calls[0].name == "create_file"
    assert res.calls[1].name == "run_powershell"
    assert res.clean_text == "Sure, running it now."
