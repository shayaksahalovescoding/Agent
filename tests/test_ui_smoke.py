"""Headless PySide6 UI smoke tests."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import DARK_QSS


def test_main_window_initializes_and_loads_ollama_models(tmp_path: Path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(DARK_QSS)

    win = MainWindow(initial_workspace=str(tmp_path), script_path=str(Path("main.py").resolve()))
    assert win.model_combo.count() >= 1
    assert win.current_model_name() != ""

    # Verify opening a file updates tabs, breadcrumbs, and status bar language
    sub = tmp_path / "tests"
    sub.mkdir()
    sample = sub / "hello.py"
    sample.write_text("print('hello')\n", encoding="utf-8")
    win.code_editor.open_file(str(sample))
    assert win.code_editor.tabs.count() == 1
    assert "hello.py" in win.code_editor.breadcrumb_label.text()
    assert "Python" in win.lang_label.text()

    win.code_editor.open_diff(
        "hello.py",
        "--- a/hello.py\n+++ b/hello.py\n@@ -1 +1 @@\n-print('hello')\n+print('hi')\n",
    )
    assert win.code_editor.tabs.count() == 2

    win.close()
