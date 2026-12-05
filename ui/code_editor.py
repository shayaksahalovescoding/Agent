"""VS Code Dark+ / Antigravity-style tabbed code editor with breadcrumbs and diff viewer."""

from __future__ import annotations

from pathlib import Path

from pygments import lex
from pygments.lexers import TextLexer, get_lexer_for_filename
from pygments.token import Token
from pygments.util import ClassNotFound
from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QShortcut,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.theme import (
    ACCENT_BLUE,
    ACCENT_GREEN_SOLID,
    ACCENT_RED,
    BG_BASE,
    BG_EDITOR,
    BORDER,
    FONT_MONO,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
)


def _fmt(color_hex: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color_hex))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    if italic:
        fmt.setFontItalic(True)
    return fmt


# VS Code Dark+ / Antigravity palette matching the reference screenshot
_TOKEN_STYLES = {
    Token.Keyword: _fmt("#569CD6"),
    Token.Keyword.Namespace: _fmt("#C586C0"),
    Token.Keyword.Constant: _fmt("#569CD6"),
    Token.Keyword.Type: _fmt("#4EC9B0"),
    Token.Operator.Word: _fmt("#C586C0"),
    Token.Name.Function: _fmt("#DCDCAA"),
    Token.Name.Class: _fmt("#4EC9B0"),
    Token.Name.Decorator: _fmt("#DCDCAA"),
    Token.Name.Builtin: _fmt("#4EC9B0"),
    Token.Name.Builtin.Pseudo: _fmt("#569CD6"),
    Token.String: _fmt("#CE9178"),
    Token.String.Doc: _fmt("#6A9955", italic=True),
    Token.Number: _fmt("#B5CEA8"),
    Token.Comment: _fmt("#6A9955", italic=True),
    Token.Operator: _fmt("#D4D4D4"),
    Token.Punctuation: _fmt("#D4D4D4"),
}


_EXT_LANGUAGE = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript React",
    ".json": "JSON",
    ".md": "Markdown",
    ".ps1": "PowerShell",
    ".txt": "Plain Text",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
    ".html": "HTML",
    ".css": "CSS",
}


class PygmentsHighlighter(QSyntaxHighlighter):
    """Pygments-backed VS Code Dark+ syntax highlighter."""

    def __init__(self, document, filename: str = "") -> None:
        super().__init__(document)
        try:
            self.lexer = get_lexer_for_filename(filename, stripnl=False) if filename else TextLexer()
        except ClassNotFound:
            self.lexer = TextLexer()

    def highlightBlock(self, text: str) -> None:
        if not text:
            return
        idx = 0
        for tok_type, val in lex(text, self.lexer):
            length = len(val)
            fmt = self._lookup_format(tok_type)
            if fmt is not None:
                self.setFormat(idx, length, fmt)
            idx += length

    @staticmethod
    def _lookup_format(tok_type) -> QTextCharFormat | None:
        cur = tok_type
        while cur is not None:
            if cur in _TOKEN_STYLES:
                return _TOKEN_STYLES[cur]
            cur = cur.parent
        return None


class DiffHighlighter(QSyntaxHighlighter):
    """Colorizes unified diff lines (+, -, @@, header)."""

    def __init__(self, document) -> None:
        super().__init__(document)
        self.add_fmt = _fmt(ACCENT_GREEN_SOLID)
        self.del_fmt = _fmt(ACCENT_RED)
        self.hunk_fmt = _fmt(ACCENT_BLUE, bold=True)
        self.meta_fmt = _fmt(TEXT_SECONDARY, bold=True)

    def highlightBlock(self, text: str) -> None:
        if text.startswith("+++") or text.startswith("---"):
            self.setFormat(0, len(text), self.meta_fmt)
        elif text.startswith("+"):
            self.setFormat(0, len(text), self.add_fmt)
        elif text.startswith("-"):
            self.setFormat(0, len(text), self.del_fmt)
        elif text.startswith("@@"):
            self.setFormat(0, len(text), self.hunk_fmt)


class LineNumberArea(QWidget):
    def __init__(self, editor: CodeTextEdit) -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self.editor.paint_line_numbers(event)


class CodeTextEdit(QPlainTextEdit):
    """Monospace code editor with line-number gutter and current-line highlight."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        font = QFont()
        font.setFamily("Cascadia Code")
        font.setStyleHint(QFont.StyleHint.Monospace)
        font.setPointSize(10)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {BG_EDITOR}; color: #D4D4D4; "
            f"border: none; font-family: {FONT_MONO}; }}"
        )

        self.line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self._update_gutter_width(0)
        self._highlight_current_line()

    def line_number_area_width(self) -> int:
        digits = max(3, len(str(max(1, self.blockCount()))))
        return 18 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, _count: int) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def _update_gutter(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(
                0, rect.y(), self.line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width(0)

    def _highlight_current_line(self) -> None:
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(QColor("#282828"))
        selection.format.setProperty(QTextCharFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def paint_line_numbers(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor(BG_EDITOR))

        block = self.firstVisibleBlock()
        block_num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        current_block = self.textCursor().blockNumber()

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(
                    QColor("#C6C6C6") if block_num == current_block else QColor("#6E7681")
                )
                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 10,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_num + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_num += 1


class EditorTab(QWidget):
    """Single open file or diff tab."""

    dirty_changed = Signal(bool)
    cursor_moved = Signal(int, int)

    def __init__(
        self,
        file_path: str | None,
        content: str,
        breadcrumb: str = "",
        is_diff: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.file_path = str(Path(file_path).resolve()) if file_path else None
        self.is_diff = is_diff
        self.dirty = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.breadcrumb_bar = QFrame()
        self.breadcrumb_bar.setStyleSheet(
            f"QFrame {{ background-color: {BG_EDITOR}; border-bottom: 1px solid {BORDER}; }}"
        )
        b_layout = QHBoxLayout(self.breadcrumb_bar)
        b_layout.setContentsMargins(14, 3, 14, 3)
        self.breadcrumb_label = QLabel(breadcrumb)
        self.breadcrumb_label.setStyleSheet(f"color: {TEXT_SECONDARY}; font-size: 12px;")
        b_layout.addWidget(self.breadcrumb_label)
        b_layout.addStretch()
        layout.addWidget(self.breadcrumb_bar)

        self.editor = CodeTextEdit(self)
        self.editor.setPlainText(content)
        self.editor.cursorPositionChanged.connect(self._emit_cursor)

        if is_diff:
            self.editor.setReadOnly(True)
            self.highlighter = DiffHighlighter(self.editor.document())
        else:
            fname = Path(self.file_path).name if self.file_path else "untitled.txt"
            self.highlighter = PygmentsHighlighter(self.editor.document(), fname)
            self.editor.textChanged.connect(self._on_text_changed)

        layout.addWidget(self.editor, 1)

    def set_breadcrumb(self, text: str) -> None:
        self.breadcrumb_label.setText(text)

    def _emit_cursor(self) -> None:
        cur = self.editor.textCursor()
        self.cursor_moved.emit(cur.blockNumber() + 1, cur.columnNumber() + 1)

    def _on_text_changed(self) -> None:
        if not self.dirty:
            self.dirty = True
            self.dirty_changed.emit(True)

    def save(self) -> bool:
        if self.is_diff or not self.file_path:
            return False
        Path(self.file_path).write_text(self.editor.toPlainText(), encoding="utf-8")
        self.dirty = False
        self.dirty_changed.emit(False)
        return True

    def reload_from_disk(self) -> None:
        if self.is_diff or not self.file_path:
            return
        path = Path(self.file_path)
        if not path.exists():
            return
        text = path.read_text(encoding="utf-8", errors="replace")
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.dirty = False
        self.dirty_changed.emit(False)


class CodeEditorTabs(QWidget):
    """Tabbed code and diff viewer with breadcrumb bar."""

    active_file_changed = Signal(str, str)  # file_name_or_empty, language
    cursor_changed = Signal(int, int)

    def __init__(self, workspace_root: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.workspace_root = workspace_root

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)

        # Right-corner save icon on the tab bar
        corner = QWidget()
        c_layout = QHBoxLayout(corner)
        c_layout.setContentsMargins(4, 2, 8, 2)
        c_layout.setSpacing(4)
        self.save_btn = QPushButton("Save")
        self.save_btn.setToolTip("Save active file (Ctrl+S)")
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self.save_current_tab)
        c_layout.addWidget(self.save_btn)
        self.tabs.setCornerWidget(corner, Qt.Corner.TopRightCorner)

        layout.addWidget(self.tabs, 1)

        self.empty_label = QLabel(
            "Antigravity Ollama\n\nOpen a file from Explorer or ask the coding agent on the right."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            f"color: {TEXT_MUTED}; background-color: {BG_EDITOR}; font-size: 13px; padding: 24px;"
        )
        layout.addWidget(self.empty_label, 1)
        self._sync_empty_state()

        save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        save_shortcut.activated.connect(self.save_current_tab)

    @property
    def breadcrumb_label(self) -> QLabel:
        tab = self.tabs.currentWidget()
        if isinstance(tab, EditorTab):
            return tab.breadcrumb_label
        return self.empty_label

    def set_workspace(self, workspace_root: str) -> None:
        self.workspace_root = str(Path(workspace_root).resolve())
        for idx in range(self.tabs.count()):
            tab = self.tabs.widget(idx)
            if isinstance(tab, EditorTab) and not tab.is_diff and tab.file_path:
                tab.set_breadcrumb(self._format_breadcrumb(tab.file_path))
        self._on_tab_changed(self.tabs.currentIndex())

    def _format_breadcrumb(self, file_path: str) -> str:
        fp = Path(file_path)
        if self.workspace_root:
            try:
                rel = fp.relative_to(Path(self.workspace_root))
                return "  ›  ".join(rel.parts)
            except ValueError:
                pass
        return str(fp)

    def _sync_empty_state(self) -> None:
        has_tabs = self.tabs.count() > 0
        self.tabs.setVisible(has_tabs)
        self.empty_label.setVisible(not has_tabs)
        if not has_tabs:
            self.save_btn.setEnabled(False)
            self.active_file_changed.emit("", "Plain Text")

    def open_file(self, file_path: str) -> None:
        resolved = str(Path(file_path).resolve())
        for idx in range(self.tabs.count()):
            tab = self.tabs.widget(idx)
            if isinstance(tab, EditorTab) and not tab.is_diff and tab.file_path == resolved:
                self.tabs.setCurrentIndex(idx)
                return

        path = Path(resolved)
        if not path.exists() or not path.is_file():
            return
        raw = path.read_bytes()
        if b"\x00" in raw[:4096]:
            content = f"[Binary file: {path.name} ({len(raw)} bytes)]"
        else:
            content = raw.decode("utf-8", errors="replace")

        crumb = self._format_breadcrumb(resolved)
        tab = EditorTab(resolved, content, breadcrumb=crumb, is_diff=False, parent=self.tabs)
        tab.dirty_changed.connect(lambda dirty, t=tab: self._update_tab_title(t, dirty))
        tab.cursor_moved.connect(self.cursor_changed.emit)
        idx = self.tabs.addTab(tab, path.name)
        self.tabs.setCurrentIndex(idx)
        self._sync_empty_state()
        self._on_tab_changed(idx)

    def open_diff(self, title: str, diff_text: str) -> None:
        tab = EditorTab(
            None,
            diff_text or "(no diff)",
            breadcrumb=f"Diff  ›  {title}",
            is_diff=True,
            parent=self.tabs,
        )
        tab.cursor_moved.connect(self.cursor_changed.emit)
        idx = self.tabs.addTab(tab, f"Diff: {title}")
        self.tabs.setCurrentIndex(idx)
        self._sync_empty_state()
        self._on_tab_changed(idx)

    def reload_if_open(self, file_path: str) -> None:
        resolved = str(Path(file_path).resolve())
        for idx in range(self.tabs.count()):
            tab = self.tabs.widget(idx)
            if isinstance(tab, EditorTab) and not tab.is_diff and tab.file_path == resolved:
                if not tab.dirty:
                    tab.reload_from_disk()

    def close_if_open(self, file_path: str) -> None:
        resolved = str(Path(file_path).resolve())
        for idx in range(self.tabs.count()):
            tab = self.tabs.widget(idx)
            if isinstance(tab, EditorTab) and not tab.is_diff and tab.file_path == resolved:
                self.tabs.removeTab(idx)
                break
        self._sync_empty_state()

    def save_current_tab(self) -> None:
        tab = self.tabs.currentWidget()
        if isinstance(tab, EditorTab):
            tab.save()

    def _update_tab_title(self, tab: EditorTab, dirty: bool) -> None:
        idx = self.tabs.indexOf(tab)
        if idx < 0 or not tab.file_path:
            return
        name = Path(tab.file_path).name
        self.tabs.setTabText(idx, f"{name} •" if dirty else name)
        if idx == self.tabs.currentIndex():
            self.save_btn.setEnabled(dirty)

    def _close_tab(self, idx: int) -> None:
        widget = self.tabs.widget(idx)
        self.tabs.removeTab(idx)
        if widget:
            widget.deleteLater()
        self._sync_empty_state()

    def _on_tab_changed(self, idx: int) -> None:
        tab = self.tabs.widget(idx)
        if isinstance(tab, EditorTab):
            cur = tab.editor.textCursor()
            self.cursor_changed.emit(cur.blockNumber() + 1, cur.columnNumber() + 1)
            if tab.is_diff:
                self.save_btn.setEnabled(False)
                self.active_file_changed.emit(self.tabs.tabText(idx), "Diff")
            else:
                fp = Path(tab.file_path) if tab.file_path else None
                self.save_btn.setEnabled(tab.dirty)
                lang = _EXT_LANGUAGE.get(fp.suffix.lower(), "Plain Text") if fp else "Plain Text"
                self.active_file_changed.emit(fp.name if fp else "", lang)
