"""Right-pane Antigravity-style Agent Chat & Collapsible Tool-Call Timeline."""

from __future__ import annotations

import html
import json
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.tools import ToolExecutionResult
from ui.theme import (
    ACCENT_BLUE,
    ACCENT_BLUE_BG,
    ACCENT_GREEN,
    ACCENT_GREEN_BG,
    ACCENT_RED,
    ACCENT_RED_BG,
    BG_CARD,
    BG_ELEVATED,
    BG_INPUT,
    BG_PANEL,
    BORDER,
    FONT_MONO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class PromptInput(QPlainTextEdit):
    """Multi-line prompt box where Enter submits and Shift+Enter inserts newline."""

    submit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("Ask your Ollama coding agent to build, edit, or run PowerShell...")
        self.setFixedHeight(84)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.submit_requested.emit()
                return
        super().keyPressEvent(event)


class MessageBubble(QFrame):
    """Chat message bubble for user or assistant messages."""

    def __init__(self, role: str, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.role = role
        self._raw_text = text

        is_user = role == "user"
        bg = ACCENT_BLUE_BG if is_user else BG_ELEVATED
        border_col = "#244A7A" if is_user else BORDER
        self.setStyleSheet(
            f"QFrame {{ background-color: {bg}; border: 1px solid {border_col}; border-radius: 8px; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        role_lbl = QLabel("YOU" if is_user else "OLLAMA AGENT")
        role_lbl.setStyleSheet(
            f"color: {ACCENT_BLUE if is_user else TEXT_SECONDARY}; "
            "font-size: 10px; font-weight: 700; letter-spacing: 0.7px; border: none;"
        )
        layout.addWidget(role_lbl)

        self.body = QLabel(text)
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setStyleSheet(f"color: {TEXT_PRIMARY}; border: none; font-size: 13px;")
        layout.addWidget(self.body)
        self.set_text(text)

    def append_text(self, delta: str) -> None:
        self._raw_text += delta
        self.set_text(self._raw_text)

    def set_text(self, text: str) -> None:
        self._raw_text = text
        self.body.setText(_render_simple_markdown(text))


def _render_simple_markdown(text: str) -> str:
    """Convert basic fenced code blocks and inline code to safe HTML."""
    lines = text.splitlines()
    out: list[str] = []
    in_code = False
    code_buf: list[str] = []

    for line in lines:
        if line.strip().startswith("```"):
            if not in_code:
                in_code = True
                code_buf = []
            else:
                in_code = False
                escaped = html.escape("\n".join(code_buf))
                out.append(
                    f'<pre style="background:#0B0E14; padding:8px; border-radius:5px; '
                    f'font-family:Cascadia Code,Consolas,monospace; font-size:12px; '
                    f'white-space:pre-wrap;">{escaped}</pre>'
                )
            continue

        if in_code:
            code_buf.append(line)
        else:
            escaped_line = html.escape(line)
            # Inline `code` highlighting
            parts = escaped_line.split("`")
            if len(parts) > 2:
                rebuilt: list[str] = []
                for i, part in enumerate(parts):
                    if i % 2 == 1:
                        rebuilt.append(
                            f'<code style="background:#0B0E14; padding:1px 4px; '
                            f'border-radius:3px; font-family:Cascadia Code,Consolas,monospace;">'
                            f"{part}</code>"
                        )
                    else:
                        rebuilt.append(part)
                escaped_line = "".join(rebuilt)
            out.append(escaped_line if escaped_line else "<br>")

    if in_code and code_buf:
        escaped = html.escape("\n".join(code_buf))
        out.append(
            f'<pre style="background:#0B0E14; padding:8px; border-radius:5px; '
            f'font-family:Cascadia Code,Consolas,monospace; font-size:12px; '
            f'white-space:pre-wrap;">{escaped}</pre>'
        )

    return "<br>".join(out)


class ToolCardWidget(QFrame):
    """Collapsible Antigravity-style card representing a single tool call."""

    open_file_requested = Signal(str)
    open_diff_requested = Signal(str, str)

    def __init__(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.tool_name = tool_name
        self.arguments = arguments
        self._expanded = False
        self._result: ToolExecutionResult | None = None

        self.setStyleSheet(
            f"QFrame {{ background-color: {BG_CARD}; border: 1px solid {BORDER}; border-radius: 7px; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 6, 8, 6)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)

        self.toggle_btn = QPushButton("▸")
        self.toggle_btn.setFixedSize(22, 22)
        self.toggle_btn.clicked.connect(self._toggle_expanded)
        top.addWidget(self.toggle_btn)

        title_text = self._initial_summary(tool_name, arguments)
        self.title_lbl = QLabel(title_text)
        self.title_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-weight: 600; border: none;")
        self.title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top.addWidget(self.title_lbl, 1)

        self.status_lbl = QLabel("Running...")
        self.status_lbl.setStyleSheet(
            f"background-color: {ACCENT_BLUE_BG}; color: {ACCENT_BLUE}; "
            "padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 600; border: none;"
        )
        top.addWidget(self.status_lbl)
        root.addLayout(top)

        self.details_box = QWidget()
        self.details_box.setVisible(False)
        d_layout = QVBoxLayout(self.details_box)
        d_layout.setContentsMargins(4, 2, 4, 2)
        d_layout.setSpacing(6)

        self.detail_text = QPlainTextEdit()
        self.detail_text.setReadOnly(True)
        self.detail_text.setMaximumHeight(180)
        self.detail_text.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {BG_INPUT}; font-family: {FONT_MONO}; font-size: 11px; }}"
        )
        self.detail_text.setPlainText(json.dumps(arguments, indent=2, ensure_ascii=False))
        d_layout.addWidget(self.detail_text)

        self.action_row = QHBoxLayout()
        self.action_row.addStretch()
        self.open_file_btn = QPushButton("Open File")
        self.open_file_btn.setVisible(False)
        self.open_diff_btn = QPushButton("View Diff")
        self.open_diff_btn.setVisible(False)
        self.action_row.addWidget(self.open_file_btn)
        self.action_row.addWidget(self.open_diff_btn)
        d_layout.addLayout(self.action_row)

        root.addWidget(self.details_box)

    @staticmethod
    def _initial_summary(tool_name: str, args: dict[str, Any]) -> str:
        if tool_name == "run_powershell":
            cmd = str(args.get("command") or "").strip().splitlines()[0][:48]
            return f"PowerShell: {cmd}"
        if "path" in args:
            return f"{tool_name}: {args['path']}"
        return tool_name

    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.toggle_btn.setText("▾" if self._expanded else "▸")
        self.details_box.setVisible(self._expanded)

    def set_result(self, result: ToolExecutionResult) -> None:
        self._result = result
        self.title_lbl.setText(result.summary)
        if result.success:
            self.status_lbl.setText("Success")
            self.status_lbl.setStyleSheet(
                f"background-color: {ACCENT_GREEN_BG}; color: {ACCENT_GREEN}; "
                "padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 600; border: none;"
            )
        else:
            exit_code = result.details.get("exit_code")
            label = f"Exit {exit_code}" if exit_code is not None else "Failed"
            self.status_lbl.setText(label)
            self.status_lbl.setStyleSheet(
                f"background-color: {ACCENT_RED_BG}; color: {ACCENT_RED}; "
                "padding: 2px 7px; border-radius: 10px; font-size: 11px; font-weight: 600; border: none;"
            )

        if result.tool_name == "run_powershell":
            cmd = result.details.get("command", "")
            out = (result.details.get("stdout") or "").strip()
            err = (result.details.get("stderr") or "").strip()
            body = f"$ {cmd}\n\n[STDOUT]\n{out or '(empty)'}"
            if err:
                body += f"\n\n[STDERR]\n{err}"
            self.detail_text.setPlainText(body)
        else:
            self.detail_text.setPlainText(result.output_for_model)

        file_path = result.details.get("path")
        action = result.details.get("action")
        if file_path and action in {"created", "edited", "read"}:
            self.open_file_btn.setVisible(True)
            self.open_file_btn.clicked.connect(lambda: self.open_file_requested.emit(file_path))

        diff = result.details.get("diff")
        if diff:
            self.open_diff_btn.setVisible(True)
            title = str(self.arguments.get("path") or "file")
            self.open_diff_btn.clicked.connect(lambda: self.open_diff_requested.emit(title, diff))


class AgentPanel(QWidget):
    """Right-pane Agent Chat timeline and prompt composer."""

    prompt_submitted = Signal(str)
    stop_requested = Signal()
    open_file_requested = Signal(str)
    open_diff_requested = Signal(str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._running = False
        self._active_assistant_bubble: MessageBubble | None = None
        self._tool_cards: dict[str, ToolCardWidget] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("PaneHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(10, 6, 10, 6)
        title = QLabel("AGENT")
        title.setObjectName("SectionTitle")
        h_layout.addWidget(title)
        h_layout.addStretch()
        self.step_label = QLabel("Idle")
        self.step_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px;")
        h_layout.addWidget(self.step_label)
        layout.addWidget(header)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.timeline_container = QWidget()
        self.timeline_container.setStyleSheet(f"background-color: {BG_PANEL};")
        self.timeline_layout = QVBoxLayout(self.timeline_container)
        self.timeline_layout.setContentsMargins(10, 10, 10, 10)
        self.timeline_layout.setSpacing(8)
        self.timeline_layout.addStretch()
        self.scroll.setWidget(self.timeline_container)
        layout.addWidget(self.scroll, 1)

        composer = QFrame()
        composer.setStyleSheet(
            f"QFrame {{ background-color: {BG_PANEL}; border-top: 1px solid {BORDER}; }}"
        )
        c_layout = QVBoxLayout(composer)
        c_layout.setContentsMargins(10, 8, 10, 10)
        c_layout.setSpacing(6)

        self.prompt_input = PromptInput()
        self.prompt_input.submit_requested.connect(self._on_submit)
        c_layout.addWidget(self.prompt_input)

        btn_row = QHBoxLayout()
        self.status_label = QLabel("Ready")
        self.status_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px;")
        btn_row.addWidget(self.status_label, 1)

        self.send_btn = QPushButton("Send")
        self.send_btn.setObjectName("PrimaryButton")
        self.send_btn.clicked.connect(self._on_send_or_stop)
        btn_row.addWidget(self.send_btn)
        c_layout.addLayout(btn_row)

        layout.addWidget(composer)

    def clear_chat(self) -> None:
        while self.timeline_layout.count() > 1:
            item = self.timeline_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self._active_assistant_bubble = None
        self._tool_cards.clear()
        self.step_label.setText("Idle")
        self.status_label.setText("Ready")

    def set_running(self, running: bool) -> None:
        self._running = running
        self.prompt_input.setReadOnly(running)
        if running:
            self.send_btn.setText("Stop")
            self.send_btn.setObjectName("StopButton")
        else:
            self.send_btn.setText("Send")
            self.send_btn.setObjectName("PrimaryButton")
            self.step_label.setText("Idle")
        self.send_btn.style().unpolish(self.send_btn)
        self.send_btn.style().polish(self.send_btn)

    def _add_timeline_widget(self, widget: QWidget) -> None:
        idx = max(0, self.timeline_layout.count() - 1)
        self.timeline_layout.insertWidget(idx, widget)
        self._scroll_to_bottom()

    def _scroll_to_bottom(self) -> None:
        sb = self.scroll.verticalScrollBar()
        sb.setValue(sb.maximum())

    def add_user_message(self, text: str) -> None:
        self._active_assistant_bubble = None
        self._add_timeline_widget(MessageBubble("user", text))

    def add_error_banner(self, error_text: str) -> None:
        lbl = QLabel(f"Error: {error_text}")
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"background-color: {ACCENT_RED_BG}; color: {ACCENT_RED}; "
            f"border: 1px solid {ACCENT_RED}; border-radius: 6px; padding: 8px;"
        )
        self._add_timeline_widget(lbl)

    def on_step_started(self, step: int, max_steps: int) -> None:
        self.step_label.setText(f"Step {step}/{max_steps}")
        self._active_assistant_bubble = None

    def on_text_delta(self, delta: str) -> None:
        if self._active_assistant_bubble is None:
            bubble = MessageBubble("assistant", "")
            self._active_assistant_bubble = bubble
            self._add_timeline_widget(bubble)
        self._active_assistant_bubble.append_text(delta)
        self._scroll_to_bottom()

    def on_assistant_final(self, clean_text: str) -> None:
        if self._active_assistant_bubble is not None:
            if clean_text.strip():
                self._active_assistant_bubble.set_text(clean_text)
            else:
                self._active_assistant_bubble.setVisible(False)
            self._active_assistant_bubble = None

    def on_tool_started(self, call_id: str, tool_name: str, arguments: dict[str, Any]) -> None:
        card = ToolCardWidget(tool_name, arguments)
        card.open_file_requested.connect(self.open_file_requested.emit)
        card.open_diff_requested.connect(self.open_diff_requested.emit)
        self._tool_cards[call_id] = card
        self._add_timeline_widget(card)

    def on_tool_finished(self, call_id: str, result: ToolExecutionResult) -> None:
        card = self._tool_cards.get(call_id)
        if card is not None:
            card.set_result(result)
        self._scroll_to_bottom()

    def _on_send_or_stop(self) -> None:
        if self._running:
            self.stop_requested.emit()
        else:
            self._on_submit()

    def _on_submit(self) -> None:
        if self._running:
            return
        text = self.prompt_input.toPlainText().strip()
        if not text:
            return
        self.prompt_input.clear()
        self.prompt_submitted.emit(text)
