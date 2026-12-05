"""Right-pane Antigravity-style Agent Chat & Inline Model Composer."""

from __future__ import annotations

import html
import json
import re
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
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
    ACCENT_GREEN_BG,
    ACCENT_GREEN_SOLID,
    ACCENT_RED,
    ACCENT_RED_BG,
    BG_BASE,
    BG_CARD,
    BG_ELEVATED,
    BG_HOVER,
    BORDER,
    BORDER_SUBTLE,
    FONT_MONO,
    TEXT_BRIGHT,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


class PromptInput(QPlainTextEdit):
    """Borderless multi-line prompt box inside the Composer card."""

    submit_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText("Ask anything, @ to mention, / for actions")
        self.setFixedHeight(58)
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: transparent; color: {TEXT_BRIGHT}; "
            "border: none; padding: 2px; font-size: 13px; }}"
        )

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.submit_requested.emit()
                return
        super().keyPressEvent(event)


def _format_inline_markdown(escaped: str) -> str:
    # Bold **text**
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    # Inline `code`
    escaped = re.sub(
        r"`([^`]+)`",
        r'<code style="background:#2A2A2E; color:#E8E8E8; padding:1px 5px; '
        r'border-radius:4px; font-family:Cascadia Code,Consolas,monospace; font-size:12px;">\1</code>',
        escaped,
    )
    return escaped


def _render_markdown_html(text: str) -> str:
    """Render Antigravity-style clean markdown HTML for assistant responses."""
    lines = text.splitlines()
    out: list[str] = []
    in_code = False
    code_lang = ""
    code_buf: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip()
                code_buf = []
            else:
                in_code = False
                lang_bar = (
                    f'<div style="color:#9D9D9D; font-size:11px; margin-bottom:4px;">'
                    f"{html.escape(code_lang)}</div>"
                    if code_lang
                    else ""
                )
                escaped_code = html.escape("\n".join(code_buf))
                out.append(
                    f'<div style="background:#141416; border:1px solid #2B2B2E; '
                    f'border-radius:7px; padding:8px 10px; margin:6px 0;">'
                    f"{lang_bar}"
                    f'<pre style="margin:0; font-family:Cascadia Code,Consolas,monospace; '
                    f'font-size:12px; color:#E8E8E8; white-space:pre-wrap;">{escaped_code}</pre>'
                    f"</div>"
                )
            continue

        if in_code:
            code_buf.append(line)
            continue

        if stripped.startswith("### "):
            heading = _format_inline_markdown(html.escape(stripped[4:]))
            out.append(f'<div style="font-size:14px; font-weight:700; color:#E8E8E8; margin:8px 0 4px 0;">{heading}</div>')
        elif stripped.startswith("## "):
            heading = _format_inline_markdown(html.escape(stripped[3:]))
            out.append(f'<div style="font-size:15px; font-weight:700; color:#E8E8E8; margin:10px 0 4px 0;">{heading}</div>')
        elif stripped.startswith("- ") or stripped.startswith("* "):
            bullet = _format_inline_markdown(html.escape(stripped[2:]))
            out.append(f'<div style="margin:2px 0 2px 10px;">•&nbsp;&nbsp;{bullet}</div>')
        elif not stripped:
            out.append('<div style="height:6px;"></div>')
        else:
            out.append(f'<div style="margin:2px 0; line-height:1.45;">{_format_inline_markdown(html.escape(line))}</div>')

    if in_code and code_buf:
        escaped_code = html.escape("\n".join(code_buf))
        out.append(
            f'<pre style="background:#141416; border:1px solid #2B2B2E; border-radius:7px; '
            f'padding:8px 10px; font-family:Cascadia Code,Consolas,monospace; font-size:12px; '
            f'white-space:pre-wrap;">{escaped_code}</pre>'
        )

    return "".join(out)


class MessageBubble(QFrame):
    """User pill or borderless Antigravity assistant response."""

    def __init__(self, role: str, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.role = role
        self._raw_text = text

        is_user = role == "user"
        if is_user:
            self.setStyleSheet(
                f"QFrame {{ background-color: {BG_ELEVATED}; border: 1px solid {BORDER_SUBTLE}; "
                "border-radius: 8px; }}"
            )
        else:
            self.setStyleSheet("QFrame { background-color: transparent; border: none; }")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12 if is_user else 2, 9 if is_user else 4, 12 if is_user else 2, 9 if is_user else 4)
        layout.setSpacing(2)

        self.body = QLabel()
        self.body.setWordWrap(True)
        self.body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.body.setTextFormat(Qt.TextFormat.RichText)
        self.body.setStyleSheet(
            f"color: {TEXT_BRIGHT if is_user else TEXT_PRIMARY}; border: none; font-size: 13px;"
        )
        layout.addWidget(self.body)
        self.set_text(text)

    def append_text(self, delta: str) -> None:
        self._raw_text += delta
        self.set_text(self._raw_text)

    def set_text(self, text: str) -> None:
        self._raw_text = text
        if self.role == "user":
            self.body.setText(html.escape(text).replace("\n", "<br>"))
        else:
            self.body.setText(_render_markdown_html(text))


class ToolCardWidget(QFrame):
    """Compact Antigravity-style collapsible execution/file card."""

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

        self.setStyleSheet(
            f"QFrame {{ background-color: {BG_CARD}; border: 1px solid {BORDER_SUBTLE}; "
            "border-radius: 8px; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(10, 7, 10, 7)
        root.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(6)

        self.toggle_btn = QPushButton("▸")
        self.toggle_btn.setFixedSize(20, 20)
        self.toggle_btn.clicked.connect(self._toggle_expanded)
        top.addWidget(self.toggle_btn)

        self.title_lbl = QLabel(self._initial_summary(tool_name, arguments))
        self.title_lbl.setStyleSheet(
            f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 500; border: none;"
        )
        self.title_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        top.addWidget(self.title_lbl, 1)

        self.open_file_btn = QPushButton("Open")
        self.open_file_btn.setVisible(False)
        top.addWidget(self.open_file_btn)

        self.open_diff_btn = QPushButton("Diff")
        self.open_diff_btn.setVisible(False)
        top.addWidget(self.open_diff_btn)

        self.status_lbl = QLabel("Running")
        self.status_lbl.setStyleSheet(
            f"background-color: {ACCENT_BLUE_BG}; color: {ACCENT_BLUE}; "
            "padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 600; border: none;"
        )
        top.addWidget(self.status_lbl)
        root.addLayout(top)

        self.details_box = QWidget()
        self.details_box.setVisible(False)
        d_layout = QVBoxLayout(self.details_box)
        d_layout.setContentsMargins(2, 2, 2, 0)
        d_layout.setSpacing(4)

        self.detail_text = QPlainTextEdit()
        self.detail_text.setReadOnly(True)
        self.detail_text.setMaximumHeight(170)
        self.detail_text.setStyleSheet(
            f"QPlainTextEdit {{ background-color: #141416; color: {TEXT_PRIMARY}; "
            f"border: 1px solid {BORDER}; font-family: {FONT_MONO}; font-size: 11px; }}"
        )
        self.detail_text.setPlainText(json.dumps(arguments, indent=2, ensure_ascii=False))
        d_layout.addWidget(self.detail_text)

        root.addWidget(self.details_box)

    @staticmethod
    def _initial_summary(tool_name: str, args: dict[str, Any]) -> str:
        if tool_name == "run_powershell":
            cmd = str(args.get("command") or "").strip().splitlines()[0][:50]
            return f"powershell  ·  {cmd}"
        if "path" in args:
            return f"{tool_name}  ·  {args['path']}"
        return tool_name

    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.toggle_btn.setText("▾" if self._expanded else "▸")
        self.details_box.setVisible(self._expanded)

    def set_result(self, result: ToolExecutionResult) -> None:
        self.title_lbl.setText(result.summary)
        if result.success:
            self.status_lbl.setText("Done")
            self.status_lbl.setStyleSheet(
                f"background-color: {ACCENT_GREEN_BG}; color: {ACCENT_GREEN_SOLID}; "
                "padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 600; border: none;"
            )
        else:
            exit_code = result.details.get("exit_code")
            label = f"Exit {exit_code}" if exit_code is not None else "Failed"
            self.status_lbl.setText(label)
            self.status_lbl.setStyleSheet(
                f"background-color: {ACCENT_RED_BG}; color: {ACCENT_RED}; "
                "padding: 2px 7px; border-radius: 4px; font-size: 11px; font-weight: 600; border: none;"
            )

        if result.tool_name == "run_powershell":
            cmd = result.details.get("command", "")
            out = (result.details.get("stdout") or "").strip()
            err = (result.details.get("stderr") or "").strip()
            body = f"PS> {cmd}\n\n[STDOUT]\n{out or '(empty)'}"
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
    """Right-pane Antigravity Agent sidebar with inline Composer & Ollama model selector."""

    prompt_submitted = Signal(str)
    stop_requested = Signal()
    new_chat_requested = Signal()
    refresh_models_requested = Signal()
    close_requested = Signal()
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

        # Top header matching screenshot: "Ollama Coding Agent" + "+", "↻", "×"
        header = QFrame()
        header.setObjectName("PaneHeader")
        h_layout = QHBoxLayout(header)
        h_layout.setContentsMargins(12, 6, 8, 6)
        h_layout.setSpacing(4)

        title = QLabel("Ollama Powered Coding Agent")
        title.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 500;")
        h_layout.addWidget(title)
        h_layout.addStretch()

        self.step_label = QLabel("")
        self.step_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 11px; padding-right: 6px;")
        h_layout.addWidget(self.step_label)

        new_btn = QPushButton("+")
        new_btn.setFixedSize(24, 22)
        new_btn.setToolTip("New Conversation")
        new_btn.clicked.connect(self.new_chat_requested.emit)
        h_layout.addWidget(new_btn)

        refresh_btn = QPushButton("↻")
        refresh_btn.setFixedSize(24, 22)
        refresh_btn.setToolTip("Refresh models from `ollama list`")
        refresh_btn.clicked.connect(self.refresh_models_requested.emit)
        h_layout.addWidget(refresh_btn)

        close_btn = QPushButton("✕")
        close_btn.setFixedSize(24, 22)
        close_btn.setToolTip("Hide Agent Panel")
        close_btn.clicked.connect(self.close_requested.emit)
        h_layout.addWidget(close_btn)

        layout.addWidget(header)

        # Timeline
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.timeline_container = QWidget()
        self.timeline_container.setStyleSheet(f"background-color: {BG_BASE};")
        self.timeline_layout = QVBoxLayout(self.timeline_container)
        self.timeline_layout.setContentsMargins(14, 12, 14, 12)
        self.timeline_layout.setSpacing(10)
        self.timeline_layout.addStretch()
        self.scroll.setWidget(self.timeline_container)
        layout.addWidget(self.scroll, 1)

        # Bottom Antigravity unified Composer Card
        composer_wrap = QWidget()
        composer_wrap.setStyleSheet(f"background-color: {BG_BASE};")
        wrap_layout = QVBoxLayout(composer_wrap)
        wrap_layout.setContentsMargins(12, 6, 12, 12)
        wrap_layout.setSpacing(4)

        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background-color: {BG_CARD}; border: 1px solid {BORDER_SUBTLE}; "
            "border-radius: 10px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(6)

        self.prompt_input = PromptInput()
        self.prompt_input.submit_requested.connect(self._on_submit)
        card_layout.addWidget(self.prompt_input)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)

        plus_btn = QPushButton("+")
        plus_btn.setFixedSize(26, 26)
        plus_btn.setToolTip("New Conversation")
        plus_btn.clicked.connect(self.new_chat_requested.emit)
        toolbar.addWidget(plus_btn)

        spark_lbl = QLabel("✦")
        spark_lbl.setStyleSheet(f"color: {ACCENT_BLUE}; font-size: 12px; border: none; padding-left: 2px;")
        toolbar.addWidget(spark_lbl)

        self.model_combo = QComboBox()
        self.model_combo.setToolTip("Select Ollama model from `ollama list`")
        self.model_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.model_combo.setStyleSheet(
            f"QComboBox {{ background-color: transparent; color: {TEXT_PRIMARY}; "
            f"border: none; padding: 3px 6px; font-size: 12px; }}"
            f"QComboBox:hover {{ background-color: {BG_HOVER}; border-radius: 5px; }}"
        )
        toolbar.addWidget(self.model_combo)

        toolbar.addStretch()

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 11px; border: none; padding-right: 4px;")
        toolbar.addWidget(self.status_label)

        self.send_btn = QPushButton("→")
        self.send_btn.setObjectName("SendCircle")
        self.send_btn.setFixedSize(28, 28)
        self.send_btn.setToolTip("Send (Enter)")
        self.send_btn.clicked.connect(self._on_send_or_stop)
        toolbar.addWidget(self.send_btn)

        card_layout.addLayout(toolbar)
        wrap_layout.addWidget(card)
        layout.addWidget(composer_wrap)

    def clear_chat(self) -> None:
        while self.timeline_layout.count() > 1:
            item = self.timeline_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self._active_assistant_bubble = None
        self._tool_cards.clear()
        self.step_label.setText("")
        self.status_label.setText("")

    def set_running(self, running: bool) -> None:
        self._running = running
        self.prompt_input.setReadOnly(running)
        if running:
            self.send_btn.setText("■")
            self.send_btn.setObjectName("StopCircle")
            self.send_btn.setToolTip("Stop Agent")
        else:
            self.send_btn.setText("→")
            self.send_btn.setObjectName("SendCircle")
            self.send_btn.setToolTip("Send (Enter)")
            self.step_label.setText("")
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
        if max_steps > 0:
            self.step_label.setText(f"Step {step}/{max_steps}")
        else:
            self.step_label.setText(f"Step {step}")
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
