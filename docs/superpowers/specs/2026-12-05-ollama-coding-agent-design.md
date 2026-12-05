# Antigravity-Style Ollama Coding Agent — Design Spec

**Date:** 2026-12-05
**Workspace:** `d:\Agent`
**Runtime:** Python 3.14, PySide6 (`6.11.2`), Ollama (local HTTP API + `ollama list`)

---

## 1. Overview & Goals

Build a native Windows desktop coding agent application styled after Antigravity. The application dynamically discovers all models available via `ollama list` and uses them to power an autonomous coding agent that can create, read, edit, and delete files, list directories, and execute Windows PowerShell commands with full unrestricted execution authority—reading command output and exit codes to iterate autonomously until a coding task is complete.

---

## 2. System Architecture & Module Layout

```text
d:\Agent\
├── main.py                      # Entry point, Admin elevation helper, QApplication boot
├── requirements.txt             # PySide6, httpx, Pygments, pytest
├── core/
│   ├── __init__.py
│   ├── ollama_client.py         # Model discovery (`ollama list` / `/api/tags`) + streaming `/api/chat`
│   ├── tools.py                 # File CRUD + PowerShell tool schemas, validation & execution
│   ├── powershell_session.py    # PowerShell runner (-ExecutionPolicy Bypass), cwd tracking, streaming, kill
│   ├── tool_parser.py           # Hybrid parser: native Ollama tool_calls + `<tool_call>` JSON fallback
│   └── agent_worker.py          # Autonomous ReAct loop on QThread with max steps, cancel, error recovery
├── ui/
│   ├── __init__.py
│   ├── theme.py                 # Antigravity-inspired dark QSS theme, color tokens & fonts
│   ├── main_window.py           # 3-pane IDE window, top bar (workspace, model picker, Admin/UAC button)
│   ├── file_explorer.py         # Left pane: live workspace QTreeView with refresh & context menu
│   ├── code_editor.py           # Center top: tabbed Pygments syntax-highlighted editor + diff viewer
│   ├── terminal_panel.py        # Center bottom: live PowerShell stream + manual command input
│   └── agent_panel.py           # Right pane: streaming chat, collapsible tool-call cards, Stop/Send
└── tests/
    ├── test_ollama_client.py
    ├── test_tools.py
    ├── test_tool_parser.py
    ├── test_powershell_session.py
    └── test_agent_worker.py
```

### Architectural Boundaries

- **`core/` has zero PySide6 UI dependencies** (only `PySide6.QtCore.QObject` / `Signal` in `agent_worker.py`, or pure callbacks wrapped by `agent_worker.py`) so all core logic—model discovery, parsing, file tools, PowerShell execution, and the agent loop—is independently unit-testable with `pytest`.
- **`ui/` consumes signals** emitted by `AgentWorker` and `PowerShellSession` and emits user actions (`send_prompt`, `cancel_run`, `change_workspace`, `select_model`, `relaunch_as_admin`).

---

## 3. Core Components & Data Flow

### 3.1 Model Discovery & Chat Client (`core/ollama_client.py`)

- **Model Discovery (`list_models()`):**
  - Primary: `GET http://localhost:11434/api/tags` via `httpx`.
  - Fallback: runs `ollama list` via subprocess and parses table columns (`NAME`, `ID`, `SIZE`, `MODIFIED`) if HTTP metadata is unavailable or to cross-check CLI output.
  - Marks pure embedding models (e.g., names containing `embed` such as `nomic-embed-text:latest`) so the chat model dropdown defaults to coding/chat models while optionally allowing all models.
- **Streaming Chat (`chat_stream()`):**
  - Calls `POST http://localhost:11434/api/chat` with `model`, `messages`, `tools` (when enabled), and `stream=True`.
  - Yields typed stream events: text content delta, thinking delta (if a model emits `thinking`), native `tool_calls`, and final done/metrics metadata.
  - If Ollama returns HTTP 400 indicating the selected model does not support native `tools`, raises a specific `ToolsNotSupportedError` so the agent retries seamlessly in prompt-based tool mode.

### 3.2 Hybrid Tool Calling (`core/tool_parser.py` & `core/tools.py`)

Because `ollama list` may contain both tool-capable models (`qwen2.5-coder:14b`, `qwen2.5-coder:7b`) and models without reliable native function-calling (`llama3:latest`, custom uncensored models), the agent uses a **hybrid strategy**:

1. **Native Mode:** Passes JSON tool schemas in Ollama's `/api/chat` `tools` parameter. Any `message.tool_calls` returned are parsed directly.
2. **Fallback Mode:** The system prompt always defines the exact `<tool_call>{"name": "...", "arguments": {...}}</tool_call>` protocol. If a model emits zero native `tool_calls` (or does not support native `tools`), `tool_parser.py` extracts `<tool_call>...</tool_call>` blocks (and fenced ```tool_call``` / JSON tool objects as a secondary match) from the assistant text.
3. **Resilience:** Malformed JSON or unknown tool names return a clear structured error message back to the model in the next turn so it self-corrects rather than crashing the loop.

### 3.3 Agent Tools (`core/tools.py`)

Each tool accepts workspace-relative or absolute paths (resolved relative to the active workspace root, while allowing absolute paths for system/highest-authority tasks):

| Tool | Parameters | Behavior & Output |
| --- | --- | --- |
| `create_file` | `path: str, content: str, overwrite: bool = True` | Creates parent directories as needed; writes UTF-8 file; captures previous content if overwritten so the UI can show a diff. |
| `read_file` | `path: str, start_line: int \| None, end_line: int \| None` | Returns numbered lines (default capped at 400 lines / ~32 KB per read with truncation indicator). |
| `edit_file` | `path: str, target: str, replacement: str` | Exact match replacement (if `target` appears multiple times, returns error asking for more context; if missing, returns helpful snippet/hint). Captures unified diff for UI card & diff tab. |
| `delete_file` | `path: str` | Deletes the specified file (or empty/recursive directory if explicitly requested via `recursive=True`, defaulting to file-only safety). |
| `list_dir` | `path: str = "."` | Lists entries with `[DIR]` / `[FILE]` and byte sizes, skipping `.git`/`__pycache__` noise unless targeted directly. |
| `run_powershell` | `command: str, working_dir: str \| None, timeout_seconds: int = 120` | Executes command via `PowerShellSession`, streams live output to UI, and returns `{exit_code, stdout, stderr, cwd, timed_out}`. |

### 3.4 Highest-Authority PowerShell Runner (`core/powershell_session.py`)

- Launches commands using `powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command ...` with UTF-8 output encoding (`[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`).
- **Working Directory Persistence:** Tracks `current_cwd` across commands by appending a unique sentinel token printing `(Get-Location).Path` and `$LASTEXITCODE` after the user/agent command finishes.
- **Live Streaming & Output Bounding:** Reads stdout and stderr asynchronously on reader threads and emits line callbacks immediately to the UI Terminal Panel. Output returned to the LLM is truncated cleanly at ~12,000 characters (preserving head + tail) so huge build logs never exceed model context limits.
- **Process Tree Cancellation:** Clicking **Stop** or hitting timeout terminates the entire child process tree via `taskkill /F /T /PID <pid>` so background processes spawned by PowerShell don't hang.
- **Windows Admin Elevation:**
  - `is_admin()` checks `ctypes.windll.shell32.IsUserAnAdmin()`.
  - When the app is launched as Administrator, every PowerShell command automatically inherits full Administrator privileges.
  - Clicking **Run as Admin** in the top bar invokes `ShellExecuteW(None, "runas", sys.executable, ...)` passing the current workspace path and closes the standard instance cleanly.

### 3.5 Autonomous Agent Loop (`core/agent_worker.py`)

1. Receives user prompt + conversation history + selected Ollama model + active workspace path.
2. Runs up to `max_steps = 25` iterations in a background `QThread`:
   - Calls `OllamaClient.chat_stream()`.
   - Streams assistant text to the Agent Panel.
   - Extracts tool calls via `tool_parser.py`.
   - If no tool calls are present, the turn completes and the final assistant message is committed.
   - Otherwise, executes each tool sequentially, emits `tool_started` and `tool_finished` signals (updating the UI tool cards, File Explorer, Code Editor, and Terminal Panel), appends tool results (`role: "tool"` in native mode or formatted `[Tool Result]` user message in fallback mode), and continues the loop so the model inspects PowerShell stdout/stderr/exit code and takes the next coding step.
3. Supports immediate cancellation between tokens, during tool execution, and mid-PowerShell run.

---

## 4. Antigravity-Style PySide6 UI (`ui/`)

- **Visual Style (`ui/theme.py`):** Deep slate/obsidian dark palette (`#0D1117` canvas, `#161B22` panels, `#21262D` cards/borders, `#58A6FF` / `#3FB950` / `#F85149` accents, `Cascadia Code` / `Consolas` monospace for code & terminal, `Segoe UI` for UI chrome).
- **Top Bar (`ui/main_window.py`):**
  - Workspace folder label + **Open Folder** button
  - **Model Dropdown** (populated from `ollama list`) + **Refresh** icon button + Ollama online/offline status dot
  - **ADMIN** (green) / **STANDARD** (amber) badge + **Run as Admin** UAC button (hidden when already Admin)
  - **New Chat** button
- **Left Pane (`ui/file_explorer.py`):** `QTreeView` backed by `QFileSystemModel`, auto-synced on agent file operations, double-click opens file in editor, right-click context menu (`New File`, `Delete`, `Copy Path`, `Refresh`).
- **Center Top (`ui/code_editor.py`):** `QTabWidget` of code editors with line-number gutter, Pygments dark lexer highlighting, `Ctrl+S` save, automatic reload when the agent modifies an open file, and a **Diff** button/tab showing unified before/after changes for agent edits.
- **Center Bottom (`ui/terminal_panel.py`):** Read-only colorized live stream of all PowerShell commands & outputs + an interactive input line at the bottom (`PS D:\Workspace> ...`) so the user can also run commands in the same session.
- **Right Pane (`ui/agent_panel.py`):**
  - Scrollable timeline of user bubbles, streaming assistant markdown/code blocks, and **collapsible Tool-Call Cards** (showing tool badge, target/command summary, status pill, and expandable payload/stdout/stderr/diff).
  - Bottom composer with multi-line input (`Enter` sends, `Shift+Enter` newline), **Send** / **Stop** toggle button, and step/status indicator.

---

## 5. Testing & Verification Plan

1. **Automated Unit & Integration Tests (`pytest`):**
   - `test_ollama_client.py`: Parses `ollama list` CLI output and `/api/tags` JSON, filters embedding models, assembles streamed `/api/chat` chunks, handles `ToolsNotSupportedError`.
   - `test_tool_parser.py`: Extracts native `tool_calls`, parses `<tool_call>` blocks, handles fenced JSON blocks and malformed JSON gracefully.
   - `test_tools.py`: Tests `create_file`, `read_file`, `edit_file` (unique match, missing target, duplicate target), `delete_file`, `list_dir` in `tmp_path`.
   - `test_powershell_session.py`: Executes real PowerShell commands with `-ExecutionPolicy Bypass`, verifies stdout/stderr separation, non-zero exit codes, persistent `cd` across calls, and timeout termination.
   - `test_agent_worker.py`: Simulates a multi-step coding loop (create script -> run PowerShell -> hit error exit code -> edit script -> re-run PowerShell -> exit 0 -> final response) using mocked `OllamaClient`.
2. **End-to-End GUI & Live Ollama Verification:**
   - Launch `python main.py`, verify `ollama list` populates the model dropdown cleanly, verify file tree/editor/terminal/agent panel layout, and run a real coding prompt using a local model (e.g., `qwen2.5-coder:7b`).
