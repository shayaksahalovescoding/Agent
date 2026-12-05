"""Antigravity-style Explorer sidebar with file-type icons."""

from __future__ import annotations

from pathlib import Path
import shutil

from PySide6.QtCore import QDir, QModelIndex, Qt, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileIconProvider,
    QFileSystemModel,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMenu,
    QMessageBox,
    QPushButton,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from ui.theme import BG_BASE, BORDER, TEXT_BRIGHT, TEXT_PRIMARY, TEXT_SECONDARY


def _badge_icon(label: str, fg_hex: str, is_folder: bool = False) -> QIcon:
    pix = QPixmap(16, 16)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if is_folder:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(fg_hex))
        p.drawRoundedRect(1, 3, 6, 3, 1, 1)
        p.drawRoundedRect(1, 5, 14, 9, 2, 2)
    else:
        p.setPen(QColor(fg_hex))
        font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(pix.rect(), Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    return QIcon(pix)


class _DevFileIconProvider(QFileIconProvider):
    """Provides VS Code / Antigravity colored file-type badges in the Explorer tree."""

    def __init__(self) -> None:
        super().__init__()
        self._folder_icon = _badge_icon("", "#8A94A6", is_folder=True)
        self._ext_icons = {
            ".py": _badge_icon("PY", "#4EC9B0"),
            ".js": _badge_icon("JS", "#F1E05A"),
            ".ts": _badge_icon("TS", "#3794FF"),
            ".tsx": _badge_icon("TX", "#3794FF"),
            ".json": _badge_icon("{}", "#CBCB41"),
            ".md": _badge_icon("M↓", "#519ABA"),
            ".ps1": _badge_icon("PS", "#58A6FF"),
            ".txt": _badge_icon("≡", "#9D9D9D"),
            ".yml": _badge_icon("Y", "#A074C4"),
            ".yaml": _badge_icon("Y", "#A074C4"),
            ".toml": _badge_icon("T", "#9D9D9D"),
            ".gitignore": _badge_icon("◆", "#F14C4C"),
            ".html": _badge_icon("<>", "#E34C26"),
            ".css": _badge_icon("#", "#563D7C"),
        }
        self._default_file = _badge_icon("□", "#9D9D9D")

    def icon(self, arg):  # type: ignore[override]
        if isinstance(arg, QFileIconProvider.IconType):
            if arg == QFileIconProvider.IconType.Folder:
                return self._folder_icon
            return self._default_file
        info = arg
        if info.isDir():
            return self._folder_icon
        name = info.fileName().lower()
        if name in self._ext_icons:
            return self._ext_icons[name]
        suffix = Path(name).suffix.lower()
        return self._ext_icons.get(suffix, self._default_file)


class FileExplorer(QWidget):
    """Left-pane live workspace explorer matching Antigravity's Explorer sidebar."""

    file_opened = Signal(str)
    file_deleted = Signal(str)

    def __init__(self, workspace_root: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.workspace_root = str(Path(workspace_root).resolve())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Top header: "Explorer" + subtle icon actions
        header = QFrame()
        header.setObjectName("PaneHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(12, 6, 8, 6)
        header_layout.setSpacing(2)

        title = QLabel("Explorer")
        title.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 12px; font-weight: 500;")
        header_layout.addWidget(title)
        header_layout.addStretch()

        new_btn = QPushButton("+")
        new_btn.setFixedSize(24, 22)
        new_btn.setToolTip("New File")
        new_btn.clicked.connect(lambda: self._create_new_file(self.workspace_root))
        header_layout.addWidget(new_btn)

        folder_btn = QPushButton("📁")
        folder_btn.setFixedSize(24, 22)
        folder_btn.setToolTip("New Folder")
        folder_btn.clicked.connect(lambda: self._create_new_folder(self.workspace_root))
        header_layout.addWidget(folder_btn)

        refresh_btn = QPushButton("↻")
        refresh_btn.setFixedSize(24, 22)
        refresh_btn.setToolTip("Refresh Explorer")
        refresh_btn.clicked.connect(self.refresh)
        header_layout.addWidget(refresh_btn)

        layout.addWidget(header)

        # Workspace banner row ("▾ AGENT")
        ws_strip = QFrame()
        ws_strip.setStyleSheet(
            f"QFrame {{ background-color: {BG_BASE}; border-bottom: 1px solid {BORDER}; }}"
        )
        ws_layout = QHBoxLayout(ws_strip)
        ws_layout.setContentsMargins(8, 4, 8, 4)
        self.ws_title = QLabel("▾  AGENT")
        self.ws_title.setStyleSheet(
            f"color: {TEXT_BRIGHT}; font-size: 11px; font-weight: 700; letter-spacing: 0.5px;"
        )
        ws_layout.addWidget(self.ws_title)
        ws_layout.addStretch()
        layout.addWidget(ws_strip)

        self.model = QFileSystemModel(self)
        self.model.setIconProvider(_DevFileIconProvider())
        self.model.setFilter(
            QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot
        )

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(True)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.setAnimated(True)
        self.tree.setIndentation(14)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.doubleClicked.connect(self._on_double_click)
        self.tree.clicked.connect(self._on_single_click)
        layout.addWidget(self.tree, 1)

        self.set_workspace(self.workspace_root)

    def set_workspace(self, workspace_root: str) -> None:
        resolved = Path(workspace_root).resolve()
        self.workspace_root = str(resolved)
        name = (resolved.name or str(resolved)).upper()
        self.ws_title.setText(f"▾  {name}")
        idx = self.model.setRootPath(self.workspace_root)
        self.tree.setRootIndex(idx)

    def refresh(self) -> None:
        """Force the QFileSystemModel to re-read the workspace."""
        self.model.setRootPath("")
        idx = self.model.setRootPath(self.workspace_root)
        self.tree.setRootIndex(idx)

    def _on_single_click(self, index: QModelIndex) -> None:
        path = self.model.filePath(index)
        if path and Path(path).is_file():
            self.file_opened.emit(path)

    def _on_double_click(self, index: QModelIndex) -> None:
        path = self.model.filePath(index)
        if path and Path(path).is_file():
            self.file_opened.emit(path)

    def _selected_dir_or_root(self, index: QModelIndex) -> str:
        if not index.isValid():
            return self.workspace_root
        path = Path(self.model.filePath(index))
        return str(path if path.is_dir() else path.parent)

    def _create_new_file(self, base_dir: str) -> None:
        name, ok = QInputDialog.getText(self, "New File", "File name (or relative path):")
        if not ok or not name.strip():
            return
        target = (Path(base_dir) / name.strip()).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_text("", encoding="utf-8")
        self.refresh()
        self.file_opened.emit(str(target))

    def _create_new_folder(self, base_dir: str) -> None:
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if not ok or not name.strip():
            return
        target = (Path(base_dir) / name.strip()).resolve()
        target.mkdir(parents=True, exist_ok=True)
        self.refresh()

    def _delete_path(self, target_str: str) -> None:
        target = Path(target_str)
        if not target.exists():
            return
        reply = QMessageBox.question(
            self,
            "Delete",
            f"Delete '{target.name}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if target.is_dir():
            shutil.rmtree(target)
        else:
            target.unlink()
        self.file_deleted.emit(str(target))
        self.refresh()

    def _show_context_menu(self, pos) -> None:
        index = self.tree.indexAt(pos)
        menu = QMenu(self)
        target_path = self.model.filePath(index) if index.isValid() else self.workspace_root
        base_dir = self._selected_dir_or_root(index)

        if index.isValid() and Path(target_path).is_file():
            open_act = QAction("Open in Editor", self)
            open_act.triggered.connect(lambda: self.file_opened.emit(target_path))
            menu.addAction(open_act)

        new_file_act = QAction("New File...", self)
        new_file_act.triggered.connect(lambda: self._create_new_file(base_dir))
        menu.addAction(new_file_act)

        new_dir_act = QAction("New Folder...", self)
        new_dir_act.triggered.connect(lambda: self._create_new_folder(base_dir))
        menu.addAction(new_dir_act)

        if index.isValid():
            copy_act = QAction("Copy Full Path", self)
            copy_act.triggered.connect(
                lambda: QApplication.clipboard().setText(str(Path(target_path).resolve()))
            )
            menu.addAction(copy_act)

            del_act = QAction("Delete", self)
            del_act.triggered.connect(lambda: self._delete_path(target_path))
            menu.addAction(del_act)

        menu.addSeparator()
        refresh_act = QAction("Refresh", self)
        refresh_act.triggered.connect(self.refresh)
        menu.addAction(refresh_act)

        menu.exec(self.tree.viewport().mapToGlobal(pos))
