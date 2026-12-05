"""Workspace File Explorer tree pane."""

from __future__ import annotations

from pathlib import Path
import shutil

from PySide6.QtCore import QDir, QModelIndex, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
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

from ui.theme import BG_PANEL


class FileExplorer(QWidget):
    """Left-pane live workspace explorer with quick file actions."""

    file_opened = Signal(str)
    file_deleted = Signal(str)

    def __init__(self, workspace_root: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.workspace_root = str(Path(workspace_root).resolve())

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("PaneHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 6, 8, 6)
        header_layout.setSpacing(6)

        title = QLabel("EXPLORER")
        title.setObjectName("SectionTitle")
        header_layout.addWidget(title)
        header_layout.addStretch()

        new_btn = QPushButton("+ File")
        new_btn.setToolTip("Create new file in workspace")
        new_btn.clicked.connect(lambda: self._create_new_file(self.workspace_root))
        header_layout.addWidget(new_btn)

        refresh_btn = QPushButton("↻")
        refresh_btn.setFixedWidth(28)
        refresh_btn.setToolTip("Refresh file tree")
        refresh_btn.clicked.connect(self.refresh)
        header_layout.addWidget(refresh_btn)

        layout.addWidget(header)

        self.model = QFileSystemModel(self)
        self.model.setFilter(QDir.Filter.AllDirs | QDir.Filter.Files | QDir.Filter.NoDotAndDotDot)

        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(True)
        for col in (1, 2, 3):
            self.tree.hideColumn(col)
        self.tree.setAnimated(True)
        self.tree.setIndentation(16)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self.tree.doubleClicked.connect(self._on_double_click)
        self.tree.setStyleSheet(f"QTreeView {{ background-color: {BG_PANEL}; }}")
        layout.addWidget(self.tree, 1)

        self.set_workspace(self.workspace_root)

    def set_workspace(self, workspace_root: str) -> None:
        resolved = str(Path(workspace_root).resolve())
        self.workspace_root = resolved
        idx = self.model.setRootPath(resolved)
        self.tree.setRootIndex(idx)

    def refresh(self) -> None:
        """Force the QFileSystemModel to re-read the workspace."""
        self.model.setRootPath("")
        idx = self.model.setRootPath(self.workspace_root)
        self.tree.setRootIndex(idx)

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
