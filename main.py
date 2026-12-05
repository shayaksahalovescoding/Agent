"""Entry point for the Antigravity-style Ollama coding agent desktop app."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from PySide6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import DARK_QSS


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Antigravity-style Ollama Coding Agent")
    parser.add_argument(
        "--workspace",
        default=str(Path(__file__).resolve().parent),
        help="Initial workspace directory to open.",
    )
    return parser.parse_args(argv)


def main() -> int:
    args = parse_args(sys.argv[1:])
    workspace = Path(args.workspace).expanduser().resolve()
    if not workspace.exists() or not workspace.is_dir():
        workspace = Path(__file__).resolve().parent

    app = QApplication(sys.argv)
    app.setApplicationName("Antigravity Ollama")
    app.setStyleSheet(DARK_QSS)

    window = MainWindow(
        initial_workspace=str(workspace),
        script_path=str(Path(__file__).resolve()),
    )
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
