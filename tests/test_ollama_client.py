"""Tests for core.ollama_client."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import httpx
import pytest

from core.ollama_client import (
    OllamaClient,
    OllamaConnectionError,
    ToolsNotSupportedError,
    format_size,
    parse_ollama_list_output,
)


def test_parse_ollama_list_output():
    raw = (
        "NAME                               ID              SIZE      MODIFIED\n"
        "qwen2.5-coder:14b                  9ec8897f747e    9.0 GB    2 months ago\n"
        "nomic-embed-text:latest            0a109f422b47    274 MB    2 weeks ago\n"
        "minimax-m3:cloud                   d03a959f45c0    -         6 months ago\n"
    )
    models = parse_ollama_list_output(raw)
    assert len(models) == 3
    assert models[0].name == "qwen2.5-coder:14b"
    assert models[0].size_label == "9.0 GB"
    assert not models[0].is_embedding

    assert models[1].name == "nomic-embed-text:latest"
    assert models[1].is_embedding

    assert models[2].name == "minimax-m3:cloud"
    assert models[2].size_label == "-"


def test_format_size():
    assert format_size(None) == "-"
    assert format_size(0) == "-"
    assert format_size(274 * 1024 * 1024) == "274 MB"
    assert format_size(int(9.0 * 1024**3)) == "9.0 GB"


def test_list_models_http_filters_embeddings():
    payload = {
        "models": [
            {"name": "qwen2.5-coder:7b", "size": 5 * 1024**3, "details": {"family": "qwen2"}},
            {"name": "nomic-embed-text:latest", "size": 274 * 1024**2, "details": {"family": "nomic-bert"}},
        ]
    }
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = payload

    with patch("core.ollama_client.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.get.return_value = mock_resp

        client = OllamaClient()
        chat_models = client.list_models(include_embeddings=False)
        all_models = client.list_models(include_embeddings=True)

    assert [m.name for m in chat_models] == ["qwen2.5-coder:7b"]
    assert [m.name for m in all_models] == ["qwen2.5-coder:7b", "nomic-embed-text:latest"]


def test_list_models_falls_back_to_cli():
    cli_stdout = (
        "NAME                ID              SIZE      MODIFIED\n"
        "llama3:latest       365c0bd3c000    4.7 GB    6 months ago\n"
    )
    proc = MagicMock(returncode=0, stdout=cli_stdout, stderr="")

    with patch("core.ollama_client.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.get.side_effect = httpx.ConnectError("connection refused")

        with patch("core.ollama_client.subprocess.run", return_value=proc):
            client = OllamaClient()
            models = client.list_models()

    assert len(models) == 1
    assert models[0].name == "llama3:latest"


def test_chat_stream_raises_tools_not_supported():
    mock_resp = MagicMock()
    mock_resp.status_code = 400
    mock_resp.read.return_value = b'{"error":"registry.ollama.ai/library/llama3:latest does not support tools"}'

    with patch("core.ollama_client.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.stream.return_value.__enter__.return_value = mock_resp

        client = OllamaClient()
        with pytest.raises(ToolsNotSupportedError):
            list(client.chat_stream("llama3:latest", [{"role": "user", "content": "hi"}], tools=[{}]))


def test_chat_stream_assembles_chunks():
    lines = [
        json.dumps({"message": {"role": "assistant", "content": "Hello "}, "done": False}),
        json.dumps(
            {
                "message": {
                    "role": "assistant",
                    "content": "world",
                    "tool_calls": [{"function": {"name": "list_dir", "arguments": {"path": "."}}}],
                },
                "done": True,
            }
        ),
    ]
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.iter_lines.return_value = iter(lines)

    with patch("core.ollama_client.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.stream.return_value.__enter__.return_value = mock_resp

        client = OllamaClient()
        chunks = list(client.chat_stream("qwen2.5-coder:7b", [{"role": "user", "content": "hi"}]))

    assert len(chunks) == 2
    assert chunks[0].content == "Hello "
    assert chunks[1].content == "world"
    assert chunks[1].done is True
    assert chunks[1].tool_calls[0]["function"]["name"] == "list_dir"


def test_chat_stream_connection_error():
    with patch("core.ollama_client.httpx.Client") as mock_client_cls:
        mock_client = mock_client_cls.return_value.__enter__.return_value
        mock_client.stream.side_effect = httpx.ConnectError("refused")

        client = OllamaClient()
        with pytest.raises(OllamaConnectionError):
            list(client.chat_stream("qwen2.5-coder:7b", [{"role": "user", "content": "hi"}]))
