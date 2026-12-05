"""Antigravity-style bottom PowerShell terminal drawer."""

from __future__ import annotations

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.powershell_session import PowerShellResult, PowerShellSession
from ui.theme import (
    ACCENT_BLUE,
    ACCENT_GREEN_SOLID,
    ACCENT_RED,
    BG_BASE,
    BORDER,
    FONT_MONO,
    TEXT_BRIGHT,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class _ManualPowerShellWorker(QThread):
    stdout_line = Signal(str)
    stderr_line = Signal(str)
    finished_result = Signal(object)

    def __init__(self, ps_session: PowerShellSession, command: str) -> None:
        super().__init__()
        self.ps_session = ps_session
        self.command = command

    def run(self) -> None:
        res = self.ps_session.run(
            self.command,
            on_stdout=self.stdout_line.emit,
            on_stderr=self.stderr_line.emit,
        )
        self.finished_result.emit(res)


class TerminalPanel(QWidget):
    """Collapsible bottom PowerShell console matching VS Code / Antigravity drawer."""

    workspace_refresh_needed = Signal()
    close_requested = Signal()

    def __init__(self, ps_session: PowerShellSession, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ps_session = ps_session
        self._manual_worker: _ManualPowerShellWorker | None = None
        self._agent_busy = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("PaneHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 4, 8, 4)
        h_layout.setSpacing(12)

        tab_lbl = QLabel("TERMINAL")
        tab_lbl.setStyleSheet(
            f"color: {TEXT_BRIGHT}; font-size: 11px; font-weight: 600; "
            f"border-bottom: 1px solid {ACCENT_BLUE}; padding-bottom: 2px;"
        )
        h_layout.addWidget(tab_lbl)

        ps_badge = QLabel("powershell")
        ps_badge.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        h_layout.addWidget(ps_badge)

        self.cwd_label = QLabel(self.ps_session.cwd)
        self.cwd_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        h_layout.addWidget(self.cwd_label, 1)

        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self.clear_output)
        h_layout.addWidget(clear_btn)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(22, 22)
        close_btn.setToolTip("Hide Terminal Panel")
        close_btn.clicked.connect(self.close_requested.emit)
        h_layout.addWidget(close_btn)

        layout.addWidget(header)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        font = QFont("Cascadia Code", 10)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.output.setFont(font)
        self.output.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {BG_BASE}; color: {TEXT_PRIMARY}; "
            f"border: none; font-family: {FONT_MONO}; padding: 6px 10px; }}"
        )
        layout.addWidget(self.output, 1)

        input_bar = QFrame()
        input_bar.setStyleSheet(
            f"QFrame {{ background-color: {BG_BASE}; border-top: 1px solid {BORDER}; }}"
        )
        in_layout = QHBoxLayout(input_bar)
        in_layout.setContentsMargins(10, 4, 10, 4)
        in_layout.setSpacing(6)

        prompt_lbl = QLabel("PS>")
        prompt_lbl.setStyleSheet(
            f"color: {ACCENT_BLUE}; font-family: {FONT_MONO}; font-weight: 700;"
        )
        in_layout.addWidget(prompt_lbl)

        self.cmd_input = QLineEdit()
        self.cmd_input.setPlaceholderText("Run a PowerShell command...")
        self.cmd_input.setStyleSheet(
            f"QLineEdit {{ background-color: {BG_BASE}; border: none; font-family: {FONT_MONO}; }}"
        )
        self.cmd_input.returnPressed.connect(self._run_manual_command)
        in_layout.addWidget(self.cmd_input, 1)

        self.run_btn = QPushButton("Run")
        self.run_btn.setObjectName("SubtleButton")
        self.run_btn.clicked.connect(self._run_manual_command)
        in_layout.addWidget(self.run_btn)

        layout.addWidget(input_bar)

    def set_agent_busy(self, busy: bool) -> None:
        self._agent_busy = busy
        can_type = not busy and self._manual_worker is None
        self.cmd_input.setEnabled(can_type)
        self.run_btn.setEnabled(can_type)

    def update_cwd(self, cwd: str) -> None:
        self.cwd_label.setText(cwd)

    def clear_output(self) -> None:
        self.output.clear()

    def _append_text(self, text: str, color_hex: str, bold: bool = False) -> None:
        cursor = self.output.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color_hex))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        cursor.insertText(text, fmt)
        self.output.setTextCursor(cursor)
        self.output.ensureCursorVisible()

    def append_command(self, command: str, cwd: str) -> None:
        self.update_cwd(cwd)
        self._append_text(f"\nPS {cwd}> ", ACCENT_BLUE, bold=True)
        self._append_text(f"{command.strip()}\n", TEXT_BRIGHT, bold=True)

    def append_stdout(self, chunk: str) -> None:
        self._append_text(chunk, TEXT_PRIMARY)

    def append_stderr(self, chunk: str) -> None:
        self._append_text(chunk, ACCENT_RED)

    def append_exit_code(self, exit_code: int, elapsed: float | None = None) -> None:
        color = ACCENT_GREEN_SOLID if exit_code == 0 else ACCENT_RED
        suffix = f" ({elapsed:.2f}s)" if elapsed is not None else ""
        self._append_text(f"[exit {exit_code}{suffix}]\n", color)

    def _run_manual_command(self) -> None:
        if self._agent_busy or self._manual_worker is not None:
            return
        cmd = self.cmd_input.text().strip()
        if not cmd:
            return
        self.cmd_input.clear()
        self.append_command(cmd, self.ps_session.cwd)
        self.cmd_input.setEnabled(False)
        self.run_btn.setEnabled(False)

        worker = _ManualPowerShellWorker(self.ps_session, cmd)
        worker.stdout_line.connect(self.append_stdout)
        worker.stderr_line.connect(self.append_stderr)
        worker.finished_result.connect(self._on_manual_finished)
        self._manual_worker = worker
        worker.start()

    def _on_manual_finished(self, res: PowerShellResult) -> None:
        self._manual_worker = None
        self.update_cwd(res.cwd)
        self.append_exit_code(res.exit_code, res.elapsed_seconds)
        self.set_agent_busy(self._agent_busy)
        self.workspace_refresh_needed.emit()
