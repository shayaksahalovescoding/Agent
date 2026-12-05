"""Main 3-pane Antigravity-style PySide6 IDE Window."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from core.agent_worker import AgentRunOutcome, AgentRunner, AgentWorker
from core.ollama_client import OllamaClient, OllamaError, OllamaModelInfo
from core.powershell_session import PowerShellSession, is_admin, relaunch_as_admin
from core.tools import ToolExecutionResult, ToolExecutor
from ui.agent_panel import AgentPanel
from ui.code_editor import CodeEditorTabs
from ui.file_explorer import FileExplorer
from ui.terminal_panel import TerminalPanel
from ui.theme import (
    ACCENT_AMBER,
    ACCENT_AMBER_BG,
    ACCENT_BLUE,
    ACCENT_GREEN,
    ACCENT_GREEN_BG,
    ACCENT_RED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class MainWindow(QMainWindow):
    """Antigravity-inspired 3-pane IDE powered by `ollama list` models."""

    def __init__(self, initial_workspace: str, script_path: str) -> None:
        super().__init__()
        self.script_path = script_path
        self.workspace_root = str(Path(initial_workspace).expanduser().resolve())
        self.ollama_client = OllamaClient()
        self.ps_session = PowerShellSession(self.workspace_root)
        self.tool_executor = ToolExecutor(self.workspace_root, self.ps_session)
        self.agent_runner = AgentRunner(self.ollama_client, self.tool_executor)

        self.conversation_history: list[dict[str, Any]] = []
        self._active_worker: AgentWorker | None = None
        self._models: list[OllamaModelInfo] = []

        self.setWindowTitle("Antigravity Ollama — Local Coding Agent")
        self.resize(1460, 900)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_top_bar())

        # 3-pane IDE splitter
        main_split = QSplitter(Qt.Orientation.Horizontal)

        self.file_explorer = FileExplorer(self.workspace_root)
        main_split.addWidget(self.file_explorer)

        center_split = QSplitter(Qt.Orientation.Vertical)
        self.code_editor = CodeEditorTabs()
        self.terminal_panel = TerminalPanel(self.ps_session)
        center_split.addWidget(self.code_editor)
        center_split.addWidget(self.terminal_panel)
        center_split.setSizes([560, 280])
        main_split.addWidget(center_split)

        self.agent_panel = AgentPanel()
        main_split.addWidget(self.agent_panel)
        main_split.setSizes([240, 760, 460])

        root_layout.addWidget(main_split, 1)

        self._wire_signals()
        self.refresh_models()

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(10)

        brand = QLabel("ANTIGRAVITY // OLLAMA")
        brand.setStyleSheet(
            f"color: {ACCENT_BLUE}; font-weight: 700; font-size: 13px; letter-spacing: 0.9px;"
        )
        layout.addWidget(brand)

        self.workspace_label = QLabel(self.workspace_root)
        self.workspace_label.setStyleSheet(
            f"color: {TEXT_SECONDARY}; font-size: 12px; padding-left: 8px;"
        )
        layout.addWidget(self.workspace_label, 1)

        open_ws_btn = QPushButton("Open Folder")
        open_ws_btn.clicked.connect(self._choose_workspace)
        layout.addWidget(open_ws_btn)

        self.ollama_dot = QLabel("●")
        self.ollama_dot.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        layout.addWidget(self.ollama_dot)

        model_lbl = QLabel("Model:")
        model_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        layout.addWidget(model_lbl)

        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(250)
        layout.addWidget(self.model_combo)

        refresh_models_btn = QPushButton("↻")
        refresh_models_btn.setFixedWidth(30)
        refresh_models_btn.setToolTip("Refresh models from `ollama list`")
        refresh_models_btn.clicked.connect(self.refresh_models)
        layout.addWidget(refresh_models_btn)

        elevated = is_admin()
        priv_badge = QLabel("ADMIN" if elevated else "STANDARD")
        if elevated:
            priv_badge.setStyleSheet(
                f"background-color: {ACCENT_GREEN_BG}; color: {ACCENT_GREEN}; "
                "padding: 3px 8px; border-radius: 10px; font-size: 11px; font-weight: 700;"
            )
        else:
            priv_badge.setStyleSheet(
                f"background-color: {ACCENT_AMBER_BG}; color: {ACCENT_AMBER}; "
                "padding: 3px 8px; border-radius: 10px; font-size: 11px; font-weight: 700;"
            )
        layout.addWidget(priv_badge)

        if not elevated:
            admin_btn = QPushButton("Run as Admin")
            admin_btn.setObjectName("AdminButton")
            admin_btn.setToolTip(
                "Relaunch with Windows UAC Administrator privileges for highest-authority PowerShell"
            )
            admin_btn.clicked.connect(self._relaunch_elevated)
            layout.addWidget(admin_btn)

        new_chat_btn = QPushButton("New Chat")
        new_chat_btn.clicked.connect(self._new_chat)
        layout.addWidget(new_chat_btn)

        return bar

    def _wire_signals(self) -> None:
        self.file_explorer.file_opened.connect(self.code_editor.open_file)
        self.file_explorer.file_deleted.connect(self.code_editor.close_if_open)
        self.terminal_panel.workspace_refresh_needed.connect(self.file_explorer.refresh)

        self.agent_panel.prompt_submitted.connect(self._start_agent_run)
        self.agent_panel.stop_requested.connect(self._stop_agent_run)
        self.agent_panel.open_file_requested.connect(self.code_editor.open_file)
        self.agent_panel.open_diff_requested.connect(self.code_editor.open_diff)

    def refresh_models(self) -> None:
        previous = self.current_model_name()
        self.model_combo.clear()
        try:
            models = self.ollama_client.list_models(include_embeddings=False)
            self._models = models
            online = self.ollama_client.is_server_running()
            self.ollama_dot.setStyleSheet(
                f"color: {ACCENT_GREEN if online else ACCENT_AMBER}; font-size: 12px;"
            )
            self.ollama_dot.setToolTip(
                "Ollama server online" if online else "Loaded via `ollama list` CLI"
            )

            for m in models:
                self.model_combo.addItem(m.display_label, userData=m.name)

            # Restore previous selection or prefer a coder model by default
            target = previous or self._pick_default_model(models)
            if target:
                idx = self.model_combo.findData(target)
                if idx >= 0:
                    self.model_combo.setCurrentIndex(idx)
        except OllamaError as exc:
            self._models = []
            self.ollama_dot.setStyleSheet(f"color: {ACCENT_RED}; font-size: 12px;")
            self.ollama_dot.setToolTip(str(exc))
            self.model_combo.addItem("Ollama unavailable (click ↻)", userData="")

    @staticmethod
    def _pick_default_model(models: list[OllamaModelInfo]) -> str:
        preferred = ("qwen2.5-coder:14b", "qwen2.5-coder:7b")
        names = {m.name: m.name for m in models}
        for p in preferred:
            if p in names:
                return p
        for m in models:
            if "coder" in m.name.lower():
                return m.name
        return models[0].name if models else ""

    def current_model_name(self) -> str:
        data = self.model_combo.currentData()
        return str(data) if data else ""

    def _choose_workspace(self) -> None:
        if self._active_worker is not None:
            QMessageBox.information(self, "Agent Running", "Stop the agent before switching workspaces.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Select Workspace Folder", self.workspace_root)
        if not folder:
            return
        self.workspace_root = str(Path(folder).resolve())
        self.workspace_label.setText(self.workspace_root)
        self.tool_executor.set_workspace_root(self.workspace_root)
        self.file_explorer.set_workspace(self.workspace_root)
        self.terminal_panel.update_cwd(self.ps_session.cwd)

    def _relaunch_elevated(self) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
        if relaunch_as_admin(self.script_path, ["--workspace", self.workspace_root]):
            self.close()
        else:
            QMessageBox.warning(
                self,
                "Elevation Cancelled",
                "Administrator elevation was cancelled or unavailable.",
            )

    def _new_chat(self) -> None:
        if self._active_worker is not None:
            self._stop_agent_run()
        self.conversation_history.clear()
        self.agent_panel.clear_chat()

    def _start_agent_run(self, prompt: str) -> None:
        if self._active_worker is not None:
            return
        model = self.current_model_name()
        if not model:
            self.agent_panel.add_error_banner(
                "No Ollama model selected. Ensure Ollama is running and click ↻."
            )
            return

        self.agent_panel.add_user_message(prompt)
        self.agent_panel.set_running(True)
        self.terminal_panel.set_agent_busy(True)

        worker = AgentWorker(
            runner=self.agent_runner,
            model=model,
            user_prompt=prompt,
            history=self.conversation_history,
            parent=self,
        )
        worker.status_changed.connect(self.agent_panel.status_label.setText)
        worker.step_started.connect(self.agent_panel.on_step_started)
        worker.text_delta.connect(self.agent_panel.on_text_delta)
        worker.assistant_final.connect(self.agent_panel.on_assistant_final)
        worker.tool_started.connect(self.agent_panel.on_tool_started)
        worker.tool_finished.connect(self._on_tool_finished)
        worker.ps_command.connect(self.terminal_panel.append_command)
        worker.ps_stdout.connect(self.terminal_panel.append_stdout)
        worker.ps_stderr.connect(self.terminal_panel.append_stderr)
        worker.run_finished.connect(self._on_run_finished)

        self._active_worker = worker
        worker.start()

    def _stop_agent_run(self) -> None:
        if self._active_worker is not None:
            self.agent_panel.status_label.setText("Stopping...")
            self._active_worker.cancel()

    def _on_tool_finished(self, call_id: str, result: ToolExecutionResult) -> None:
        self.agent_panel.on_tool_finished(call_id, result)
        action = result.details.get("action")
        path = result.details.get("path")

        if action == "powershell":
            self.terminal_panel.update_cwd(result.details.get("cwd", self.ps_session.cwd))
            self.terminal_panel.append_exit_code(
                int(result.details.get("exit_code", 0)),
                result.details.get("elapsed"),
            )
            self.file_explorer.refresh()
        elif action in {"created", "edited"} and path:
            self.file_explorer.refresh()
            self.code_editor.reload_if_open(path)
        elif action == "deleted" and path:
            self.file_explorer.refresh()
            self.code_editor.close_if_open(path)

    def _on_run_finished(self, outcome: AgentRunOutcome) -> None:
        self._active_worker = None
        self.agent_panel.set_running(False)
        self.terminal_panel.set_agent_busy(False)
        self.conversation_history = outcome.messages

        if outcome.error:
            self.agent_panel.add_error_banner(outcome.error)
            self.agent_panel.status_label.setText("Error")
        elif outcome.cancelled:
            self.agent_panel.status_label.setText("Cancelled")
        else:
            self.agent_panel.status_label.setText("Ready")

    def closeEvent(self, event) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self._active_worker.wait(1500)
        super().closeEvent(event)
