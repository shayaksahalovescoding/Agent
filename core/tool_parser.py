"""Hybrid tool-call parser supporting native Ollama tool calls and text fallback."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
from typing import Any
import uuid


_TOOL_TAG_RE = re.compile(r"<tool_call>\s*(.*?)\s*</tool_call>", re.DOTALL | re.IGNORECASE)
_FENCED_TOOL_RE = re.compile(
    r"```(?:tool_call|json)\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE
)


@dataclass
class ParsedToolCall:
    """Normalized representation of a single tool invocation."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ToolParseResult:
    """Result of parsing model output for tool invocations."""

    calls: list[ParsedToolCall] = field(default_factory=list)
    clean_text: str = ""
    errors: list[str] = field(default_factory=list)


def _new_call_id() -> str:
    return f"call_{uuid.uuid4().hex[:10]}"


def _coerce_arguments(raw_args: Any) -> dict[str, Any]:
    if raw_args is None:
        return {}
    if isinstance(raw_args, dict):
        return raw_args
    if isinstance(raw_args, str):
        stripped = raw_args.strip()
        if not stripped:
            return {}
        loaded = json.loads(stripped)
        if isinstance(loaded, dict):
            return loaded
        raise ValueError("Tool arguments JSON must decode to an object.")
    raise ValueError(f"Unsupported tool arguments type: {type(raw_args).__name__}")


def parse_native_tool_calls(
    raw_tool_calls: list[dict[str, Any]],
) -> tuple[list[ParsedToolCall], list[str]]:
    """Parse native Ollama `message.tool_calls` entries."""
    calls: list[ParsedToolCall] = []
    errors: list[str] = []

    for entry in raw_tool_calls:
        if not isinstance(entry, dict):
            errors.append(f"Invalid native tool call entry: {entry!r}")
            continue
        fn = entry.get("function") or entry
        name = str(fn.get("name") or "").strip()
        if not name:
            errors.append(f"Tool call missing function name: {entry!r}")
            continue
        try:
            args = _coerce_arguments(fn.get("arguments"))
        except (ValueError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid arguments for tool '{name}': {exc}")
            continue

        call_id = str(entry.get("id") or _new_call_id())
        calls.append(ParsedToolCall(id=call_id, name=name, arguments=args))

    return calls, errors


def _decode_json_payload(raw_json: str) -> list[dict[str, Any]]:
    """Decode one or multiple tool-call JSON objects from text."""
    text = raw_json.strip()
    loaded = json.loads(text)
    if isinstance(loaded, dict):
        return [loaded]
    if isinstance(loaded, list):
        return [item for item in loaded if isinstance(item, dict)]
    raise ValueError("Tool call JSON must be an object or array of objects.")


def _extract_objects_from_matches(
    matches: list[re.Match[str]],
    require_tool_keys: bool = False,
) -> tuple[list[ParsedToolCall], list[str], list[tuple[int, int]]]:
    calls: list[ParsedToolCall] = []
    errors: list[str] = []
    spans: list[tuple[int, int]] = []

    for match in matches:
        raw_block = match.group(1).strip()
        if not raw_block:
            continue
        try:
            objects = _decode_json_payload(raw_block)
        except (ValueError, json.JSONDecodeError) as exc:
            if not require_tool_keys:
                errors.append(f"Malformed JSON inside <tool_call>: {exc}")
            continue

        matched_any = False
        for obj in objects:
            name = str(obj.get("name") or obj.get("tool") or "").strip()
            if not name:
                if not require_tool_keys:
                    errors.append(f"Tool call JSON missing 'name': {raw_block[:120]}")
                continue
            if require_tool_keys and "arguments" not in obj and "args" not in obj:
                continue
            raw_args = obj.get("arguments")
            if raw_args is None and "args" in obj:
                raw_args = obj.get("args")
            try:
                args = _coerce_arguments(raw_args)
            except (ValueError, json.JSONDecodeError) as exc:
                errors.append(f"Invalid arguments for tool '{name}': {exc}")
                continue
            calls.append(ParsedToolCall(id=_new_call_id(), name=name, arguments=args))
            matched_any = True

        if matched_any:
            spans.append(match.span())

    return calls, errors, spans


def parse_text_tool_calls(text: str) -> ToolParseResult:
    """Extract `<tool_call>` blocks (or fenced tool JSON) from assistant prose."""
    if not text:
        return ToolParseResult()

    tag_matches = list(_TOOL_TAG_RE.finditer(text))
    if tag_matches:
        calls, errors, spans = _extract_objects_from_matches(tag_matches, require_tool_keys=False)
        clean_text = _remove_spans(text, spans) if spans else _TOOL_TAG_RE.sub("", text).strip()
        return ToolParseResult(calls=calls, clean_text=clean_text, errors=errors)

    fenced_matches = list(_FENCED_TOOL_RE.finditer(text))
    if fenced_matches:
        calls, errors, spans = _extract_objects_from_matches(fenced_matches, require_tool_keys=True)
        if calls or errors:
            clean_text = _remove_spans(text, spans) if spans else text.strip()
            return ToolParseResult(calls=calls, clean_text=clean_text, errors=errors)

    bare_calls, bare_errors, bare_spans = _extract_bare_json_calls(text)
    if bare_calls or bare_errors:
        clean_text = _remove_spans(text, bare_spans) if bare_spans else text.strip()
        return ToolParseResult(calls=bare_calls, clean_text=clean_text, errors=bare_errors)

    return ToolParseResult(calls=[], clean_text=text.strip(), errors=[])


def _extract_bare_json_calls(
    text: str,
) -> tuple[list[ParsedToolCall], list[str], list[tuple[int, int]]]:
    """Extract bare JSON tool-call objects emitted without XML tags or fences."""
    decoder = json.JSONDecoder()
    calls: list[ParsedToolCall] = []
    errors: list[str] = []
    spans: list[tuple[int, int]] = []

    idx = 0
    length = len(text)
    while idx < length:
        brace = text.find("{", idx)
        if brace < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, brace)
        except json.JSONDecodeError:
            idx = brace + 1
            continue

        if isinstance(obj, dict):
            name = str(obj.get("name") or obj.get("tool") or "").strip()
            if name and ("arguments" in obj or "args" in obj):
                raw_args = obj.get("arguments")
                if raw_args is None and "args" in obj:
                    raw_args = obj.get("args")
                try:
                    args = _coerce_arguments(raw_args)
                    calls.append(ParsedToolCall(id=_new_call_id(), name=name, arguments=args))
                    spans.append((brace, end))
                except (ValueError, json.JSONDecodeError) as exc:
                    errors.append(f"Invalid arguments for tool '{name}': {exc}")
        idx = max(brace + 1, end)

    return calls, errors, spans


def _remove_spans(text: str, spans: list[tuple[int, int]]) -> str:
    pieces: list[str] = []
    cursor = 0
    for start, end in sorted(spans):
        pieces.append(text[cursor:start])
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces).strip()
