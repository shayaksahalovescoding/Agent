"""Main Antigravity-style PySide6 IDE Window matching VS Code / Antigravity layout."""

from __future__ import annotations

from pathlib import Path
import subprocess
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenuBar,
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
    ACCENT_GREEN_BG,
    ACCENT_GREEN_SOLID,
    ACCENT_RED,
    BG_BASE,
    BORDER,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


def _detect_git_branch(workspace: str) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", workspace, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


class MainWindow(QMainWindow):
    """Antigravity IDE window powered by `ollama list` models."""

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

        self.setWindowTitle(f"{Path(self.workspace_root).name} - Antigravity Ollama")
        self.resize(1500, 920)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Top Antigravity title/menu strip
        root_layout.addWidget(self._build_top_strip())

        # Body: Activity Bar + 3-Pane Splitter
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)

        body_layout.addWidget(self._build_activity_bar())

        self.main_split = QSplitter(Qt.Orientation.Horizontal)

        self.file_explorer = FileExplorer(self.workspace_root)
        self.main_split.addWidget(self.file_explorer)

        self.center_split = QSplitter(Qt.Orientation.Vertical)
        self.code_editor = CodeEditorTabs(self.workspace_root)
        self.terminal_panel = TerminalPanel(self.ps_session)
        self.center_split.addWidget(self.code_editor)
        self.center_split.addWidget(self.terminal_panel)
        self.center_split.setSizes([610, 240])
        self.main_split.addWidget(self.center_split)

        self.agent_panel = AgentPanel()
        self.main_split.addWidget(self.agent_panel)
        self.main_split.setSizes([240, 770, 440])

        body_layout.addWidget(self.main_split, 1)
        root_layout.addWidget(body, 1)

        # Bottom Status Bar
        root_layout.addWidget(self._build_status_bar())

        self._wire_signals()
        self.refresh_models()
        self._update_git_branch()

    @property
    def model_combo(self):
        """Expose the inline composer model dropdown for convenience & tests."""
        return self.agent_panel.model_combo

    def _build_top_strip(self) -> QFrame:
        strip = QFrame()
        strip.setObjectName("TitleStrip")
        strip.setFixedHeight(34)
        layout = QHBoxLayout(strip)
        layout.setContentsMargins(10, 0, 10, 0)
        layout.setSpacing(8)

        # Compact Antigravity mark
        logo = QLabel("▲")
        logo.setStyleSheet(f"color: {ACCENT_BLUE}; font-size: 13px; font-weight: 700;")
        layout.addWidget(logo)

        menubar = QMenuBar()
        menubar.setStyleSheet("QMenuBar { border: none; padding: 0px; }")
        file_menu = menubar.addMenu("File")
        open_folder_act = QAction("Open Folder...", self)
        open_folder_act.triggered.connect(self._choose_workspace)
        file_menu.addAction(open_folder_act)

        save_act = QAction("Save (Ctrl+S)", self)
        save_act.triggered.connect(lambda: self.code_editor.save_current_tab())
        file_menu.addAction(save_act)

        file_menu.addSeparator()
        exit_act = QAction("Exit", self)
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        view_menu = menubar.addMenu("View")
        tog_exp_act = QAction("Toggle Explorer", self)
        tog_exp_act.triggered.connect(self._toggle_explorer)
        view_menu.addAction(tog_exp_act)

        tog_term_act = QAction("Toggle Terminal", self)
        tog_term_act.triggered.connect(self._toggle_terminal)
        view_menu.addAction(tog_term_act)

        tog_agent_act = QAction("Toggle Agent Panel", self)
        tog_agent_act.triggered.connect(self._toggle_agent)
        view_menu.addAction(tog_agent_act)

        term_menu = menubar.addMenu("Terminal")
        clear_term_act = QAction("Clear PowerShell Output", self)
        clear_term_act.triggered.connect(lambda: self.terminal_panel.clear_output())
        term_menu.addAction(clear_term_act)

        help_menu = menubar.addMenu("Help")
        refresh_act = QAction("Refresh `ollama list` Models", self)
        refresh_act.triggered.connect(self.refresh_models)
        help_menu.addAction(refresh_act)

        layout.addWidget(menubar)
        layout.addStretch()

        self.title_context_lbl = QLabel(
            f"{Path(self.workspace_root).name} - Antigravity Ollama"
        )
        self.title_context_lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        layout.addWidget(self.title_context_lbl)

        layout.addStretch()

        # Layout toggle buttons matching top-right of screenshot
        self.exp_toggle_btn = QPushButton("◧")
        self.exp_toggle_btn.setFixedSize(26, 24)
        self.exp_toggle_btn.setToolTip("Toggle Primary Side Bar (Explorer)")
        self.exp_toggle_btn.clicked.connect(self._toggle_explorer)
        layout.addWidget(self.exp_toggle_btn)

        self.term_toggle_btn = QPushButton("⬓")
        self.term_toggle_btn.setFixedSize(26, 24)
        self.term_toggle_btn.setToolTip("Toggle Bottom Panel (PowerShell)")
        self.term_toggle_btn.clicked.connect(self._toggle_terminal)
        layout.addWidget(self.term_toggle_btn)

        self.agent_toggle_btn = QPushButton("◨")
        self.agent_toggle_btn.setFixedSize(26, 24)
        self.agent_toggle_btn.setToolTip("Toggle Secondary Side Bar (Agent)")
        self.agent_toggle_btn.clicked.connect(self._toggle_agent)
        layout.addWidget(self.agent_toggle_btn)

        elevated = is_admin()
        if elevated:
            admin_lbl = QLabel("ADMIN")
            admin_lbl.setStyleSheet(
                f"background-color: {ACCENT_GREEN_BG}; color: {ACCENT_GREEN_SOLID}; "
                "padding: 2px 8px; border-radius: 4px; font-size: 11px; font-weight: 700;"
            )
            layout.addWidget(admin_lbl)
        else:
            admin_btn = QPushButton("Run as Admin")
            admin_btn.setToolTip("Relaunch elevated via Windows UAC for Admin PowerShell")
            admin_btn.setStyleSheet(
                f"QPushButton {{ background-color: {ACCENT_AMBER_BG}; color: {ACCENT_AMBER}; "
                f"border: 1px solid {ACCENT_AMBER}; border-radius: 4px; padding: 2px 8px; "
                "font-size: 11px; font-weight: 600; }}"
            )
            admin_btn.clicked.connect(self._relaunch_elevated)
            layout.addWidget(admin_btn)

        return strip

    def _build_activity_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("ActivityBar")
        bar.setFixedWidth(44)
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 6, 0, 8)
        layout.setSpacing(2)

        self.act_explorer = QPushButton("❐")
        self.act_explorer.setObjectName("ActivityBtn")
        self.act_explorer.setProperty("active", "true")
        self.act_explorer.setToolTip("Explorer")
        self.act_explorer.clicked.connect(self._toggle_explorer)
        layout.addWidget(self.act_explorer)

        self.act_terminal = QPushButton(">_")
        self.act_terminal.setObjectName("ActivityBtn")
        self.act_terminal.setProperty("active", "true")
        self.act_terminal.setToolTip("PowerShell Terminal")
        self.act_terminal.clicked.connect(self._toggle_terminal)
        layout.addWidget(self.act_terminal)

        self.act_agent = QPushButton("✦")
        self.act_agent.setObjectName("ActivityBtn")
        self.act_agent.setProperty("active", "true")
        self.act_agent.setToolTip("Ollama Coding Agent")
        self.act_agent.clicked.connect(self._toggle_agent)
        layout.addWidget(self.act_agent)

        layout.addStretch()

        open_btn = QPushButton("📂")
        open_btn.setObjectName("ActivityBtn")
        open_btn.setToolTip("Open Workspace Folder")
        open_btn.clicked.connect(self._choose_workspace)
        layout.addWidget(open_btn)

        return bar

    def _build_status_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("StatusBar")
        bar.setFixedHeight(24)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 0, 12, 0)
        layout.setSpacing(14)

        self.branch_label = QLabel("⎇ master")
        self.branch_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        layout.addWidget(self.branch_label)

        self.ollama_status_label = QLabel("● Ollama")
        self.ollama_status_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        layout.addWidget(self.ollama_status_label)

        priv_text = "🛡 Admin" if is_admin() else "🛡 Standard"
        priv_lbl = QLabel(priv_text)
        priv_lbl.setStyleSheet(
            f"color: {ACCENT_GREEN_SOLID if is_admin() else ACCENT_AMBER}; font-size: 11px;"
        )
        layout.addWidget(priv_lbl)

        layout.addStretch()

        self.cursor_label = QLabel("Ln 1, Col 1")
        self.cursor_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        layout.addWidget(self.cursor_label)

        for text in ("Spaces: 4", "UTF-8", "CRLF"):
            lbl = QLabel(text)
            lbl.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
            layout.addWidget(lbl)

        self.lang_label = QLabel("{ } Plain Text")
        self.lang_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        layout.addWidget(self.lang_label)

        brand_lbl = QLabel("Antigravity")
        brand_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 11px; font-weight: 600;")
        layout.addWidget(brand_lbl)

        return bar

    def _wire_signals(self) -> None:
        self.file_explorer.file_opened.connect(self.code_editor.open_file)
        self.file_explorer.file_deleted.connect(self.code_editor.close_if_open)
        self.code_editor.active_file_changed.connect(self._on_active_file_changed)
        self.code_editor.cursor_changed.connect(
            lambda ln, col: self.cursor_label.setText(f"Ln {ln}, Col {col}")
        )
        self.terminal_panel.workspace_refresh_needed.connect(self.file_explorer.refresh)
        self.terminal_panel.close_requested.connect(self._toggle_terminal)

        self.agent_panel.prompt_submitted.connect(self._start_agent_run)
        self.agent_panel.stop_requested.connect(self._stop_agent_run)
        self.agent_panel.new_chat_requested.connect(self._new_chat)
        self.agent_panel.refresh_models_requested.connect(self.refresh_models)
        self.agent_panel.close_requested.connect(self._toggle_agent)
        self.agent_panel.open_file_requested.connect(self.code_editor.open_file)
        self.agent_panel.open_diff_requested.connect(self.code_editor.open_diff)

    def _set_activity_active(self, btn: QPushButton, active: bool) -> None:
        btn.setProperty("active", "true" if active else "false")
        btn.style().unpolish(btn)
        btn.style().polish(btn)

    def _toggle_explorer(self) -> None:
        visible = not self.file_explorer.isVisible()
        self.file_explorer.setVisible(visible)
        self._set_activity_active(self.act_explorer, visible)

    def _toggle_terminal(self) -> None:
        visible = not self.terminal_panel.isVisible()
        self.terminal_panel.setVisible(visible)
        self._set_activity_active(self.act_terminal, visible)

    def _toggle_agent(self) -> None:
        visible = not self.agent_panel.isVisible()
        self.agent_panel.setVisible(visible)
        self._set_activity_active(self.act_agent, visible)

    def _on_active_file_changed(self, filename: str, language: str) -> None:
        ws_name = Path(self.workspace_root).name
        if filename:
            title = f"{ws_name} - Antigravity Ollama - {filename}"
        else:
            title = f"{ws_name} - Antigravity Ollama"
        self.setWindowTitle(title)
        self.title_context_lbl.setText(title)
        self.lang_label.setText(f"{{ }} {language}")

    def _update_git_branch(self) -> None:
        branch = _detect_git_branch(self.workspace_root)
        if branch:
            self.branch_label.setText(f"⎇ {branch}")
            self.branch_label.setVisible(True)
        else:
            self.branch_label.setVisible(False)

    def refresh_models(self) -> None:
        previous = self.current_model_name()
        self.model_combo.clear()
        try:
            models = self.ollama_client.list_models(include_embeddings=False)
            self._models = models
            online = self.ollama_client.is_server_running()
            if online:
                self.ollama_status_label.setText(f"● Ollama ({len(models)} models)")
                self.ollama_status_label.setStyleSheet(
                    f"color: {ACCENT_GREEN_SOLID}; font-size: 11px;"
                )
            else:
                self.ollama_status_label.setText(f"● CLI list ({len(models)})")
                self.ollama_status_label.setStyleSheet(
                    f"color: {ACCENT_AMBER}; font-size: 11px;"
                )

            for m in models:
                self.model_combo.addItem(m.display_label, userData=m.name)

            target = previous or self._pick_default_model(models)
            if target:
                idx = self.model_combo.findData(target)
                if idx >= 0:
                    self.model_combo.setCurrentIndex(idx)
        except OllamaError as exc:
            self._models = []
            self.ollama_status_label.setText("● Ollama offline")
            self.ollama_status_label.setStyleSheet(f"color: {ACCENT_RED}; font-size: 11px;")
            self.ollama_status_label.setToolTip(str(exc))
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
            QMessageBox.information(
                self, "Agent Running", "Stop the agent before switching workspaces."
            )
            return
        folder = QFileDialog.getExistingDirectory(
            self, "Select Workspace Folder", self.workspace_root
        )
        if not folder:
            return
        self.workspace_root = str(Path(folder).resolve())
        self.tool_executor.set_workspace_root(self.workspace_root)
        self.file_explorer.set_workspace(self.workspace_root)
        self.code_editor.set_workspace(self.workspace_root)
        self.terminal_panel.update_cwd(self.ps_session.cwd)
        self._on_active_file_changed("", "Plain Text")
        self._update_git_branch()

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
        worker.ps_command.connect(self._on_ps_command_started)
        worker.ps_stdout.connect(self.terminal_panel.append_stdout)
        worker.ps_stderr.connect(self.terminal_panel.append_stderr)
        worker.run_finished.connect(self._on_run_finished)

        self._active_worker = worker
        worker.start()

    def _on_ps_command_started(self, command: str, cwd: str) -> None:
        if not self.terminal_panel.isVisible():
            self.terminal_panel.setVisible(True)
            self._set_activity_active(self.act_terminal, True)
        self.terminal_panel.append_command(command, cwd)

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
            self.agent_panel.status_label.setText("")

    def closeEvent(self, event) -> None:
        if self._active_worker is not None:
            self._active_worker.cancel()
            self._active_worker.wait(1500)
        super().closeEvent(event)
