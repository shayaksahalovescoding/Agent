"""Ollama discovery and streaming chat client."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import subprocess
import threading
from typing import Any, Iterator

import httpx


DEFAULT_OLLAMA_URL = "http://localhost:11434"
_EMBEDDING_FAMILIES = {"bert", "nomic-bert"}


class OllamaError(Exception):
    """Base error for Ollama client operations."""


class OllamaConnectionError(OllamaError):
    """Raised when Ollama server or CLI cannot be reached."""


class ToolsNotSupportedError(OllamaError):
    """Raised when the selected Ollama model does not support native tools."""


class OllamaAPIError(OllamaError):
    """Raised for non-2xx HTTP responses from Ollama."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"Ollama HTTP {status_code}: {message}")
        self.status_code = status_code
        self.message = message


@dataclass(frozen=True)
class OllamaModelInfo:
    """Metadata describing an installed Ollama model."""

    name: str
    size_bytes: int | None = None
    size_label: str = "-"
    family: str = ""
    parameter_size: str = ""
    is_embedding: bool = False

    @property
    def display_label(self) -> str:
        """Human-readable label for the model dropdown."""
        if self.size_label and self.size_label != "-":
            return f"{self.name} ({self.size_label})"
        return self.name


@dataclass
class OllamaStreamChunk:
    """Single streamed delta from Ollama /api/chat."""

    content: str = ""
    thinking: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False


def format_size(size_bytes: int | None) -> str:
    """Format byte size into a compact human-readable string."""
    if not size_bytes or size_bytes <= 0:
        return "-"
    gb = size_bytes / (1024**3)
    if gb >= 1.0:
        return f"{gb:.1f} GB"
    mb = size_bytes / (1024**2)
    return f"{mb:.0f} MB"


def _is_embedding_model(name: str, family: str = "") -> bool:
    lower_name = name.lower()
    lower_family = family.lower()
    return "embed" in lower_name or lower_family in _EMBEDDING_FAMILIES


def parse_ollama_list_output(output: str) -> list[OllamaModelInfo]:
    """Parse stdout from `ollama list` into OllamaModelInfo entries."""
    models: list[OllamaModelInfo] = []
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if not lines:
        return models

    for idx, line in enumerate(lines):
        if idx == 0 and line.upper().startswith("NAME"):
            continue
        # Columns: NAME   ID   SIZE   MODIFIED (separated by 2+ spaces)
        parts = re.split(r"\s{2,}", line)
        if not parts:
            continue
        name = parts[0].strip()
        if not name:
            continue
        size_label = parts[2].strip() if len(parts) >= 3 else "-"
        models.append(
            OllamaModelInfo(
                name=name,
                size_bytes=None,
                size_label=size_label,
                is_embedding=_is_embedding_model(name),
            )
        )
    return models


class OllamaClient:
    """Client for local Ollama model discovery and streaming chat."""

    def __init__(self, base_url: str = DEFAULT_OLLAMA_URL) -> None:
        self.base_url = base_url.rstrip("/")

    def is_server_running(self) -> bool:
        """Return True if the Ollama HTTP server responds."""
        try:
            with httpx.Client(timeout=2.5) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except httpx.HTTPError:
            return False

    def list_models(self, include_embeddings: bool = False) -> list[OllamaModelInfo]:
        """Discover models from Ollama HTTP API, falling back to `ollama list` CLI."""
        models = self._list_via_http()
        if models is None:
            models = self._list_via_cli()

        if not include_embeddings:
            filtered = [m for m in models if not m.is_embedding]
            if filtered:
                return filtered
        return models

    def _list_via_http(self) -> list[OllamaModelInfo] | None:
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                if resp.status_code != 200:
                    return None
                data = resp.json()
        except (httpx.HTTPError, ValueError):
            return None

        raw_models = data.get("models") or []
        parsed: list[OllamaModelInfo] = []
        for item in raw_models:
            name = str(item.get("name") or item.get("model") or "").strip()
            if not name:
                continue
            details = item.get("details") or {}
            family = str(details.get("family") or "")
            param_size = str(details.get("parameter_size") or "")
            size_bytes = item.get("size")
            if isinstance(size_bytes, int):
                size_label = format_size(size_bytes)
            else:
                size_bytes = None
                size_label = "-"
            parsed.append(
                OllamaModelInfo(
                    name=name,
                    size_bytes=size_bytes,
                    size_label=size_label,
                    family=family,
                    parameter_size=param_size,
                    is_embedding=_is_embedding_model(name, family),
                )
            )
        return parsed

    def _list_via_cli(self) -> list[OllamaModelInfo]:
        try:
            proc = subprocess.run(
                ["ollama", "list"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise OllamaConnectionError(
                f"Failed to query Ollama HTTP API or `ollama list`: {exc}"
            ) from exc

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise OllamaConnectionError(f"`ollama list` failed: {detail}")

        return parse_ollama_list_output(proc.stdout)

    def chat_stream(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Iterator[OllamaStreamChunk]:
        """Stream `/api/chat` responses for a model."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            payload["tools"] = tools

        timeout = httpx.Timeout(connect=10.0, read=300.0, write=30.0, pool=10.0)
        try:
            with httpx.Client(timeout=timeout) as client:
                with client.stream(
                    "POST", f"{self.base_url}/api/chat", json=payload
                ) as response:
                    if response.status_code != 200:
                        body = response.read().decode("utf-8", errors="replace")
                        lower = body.lower()
                        if response.status_code == 400 and "tool" in lower and (
                            "not support" in lower or "unsupported" in lower
                        ):
                            raise ToolsNotSupportedError(body)
                        raise OllamaAPIError(response.status_code, body)

                    for line in response.iter_lines():
                        if cancel_event and cancel_event.is_set():
                            break
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if "error" in data and data["error"]:
                            raise OllamaAPIError(500, str(data["error"]))

                        msg = data.get("message") or {}
                        chunk = OllamaStreamChunk(
                            content=str(msg.get("content") or ""),
                            thinking=str(msg.get("thinking") or ""),
                            tool_calls=list(msg.get("tool_calls") or []),
                            done=bool(data.get("done", False)),
                        )
                        yield chunk
        except httpx.HTTPError as exc:
            raise OllamaConnectionError(
                f"Could not connect to Ollama at {self.base_url}: {exc}"
            ) from exc
