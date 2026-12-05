"""Antigravity-inspired dark IDE theme and style constants."""

from __future__ import annotations

BG_CANVAS = "#0B0E14"
BG_PANEL = "#11161E"
BG_ELEVATED = "#161B22"
BG_CARD = "#1A2029"
BG_INPUT = "#0D1117"
BORDER = "#252C37"
BORDER_FOCUS = "#388BFD"

TEXT_PRIMARY = "#E6EDF3"
TEXT_SECONDARY = "#8B949E"
TEXT_MUTED = "#6E7681"

ACCENT_BLUE = "#58A6FF"
ACCENT_BLUE_BG = "#13233A"
ACCENT_GREEN = "#3FB950"
ACCENT_GREEN_BG = "#122B1B"
ACCENT_RED = "#F85149"
ACCENT_RED_BG = "#321518"
ACCENT_AMBER = "#D29922"
ACCENT_AMBER_BG = "#2E220D"

FONT_UI = '"Segoe UI", "Inter", sans-serif'
FONT_MONO = '"Cascadia Code", "Consolas", "Courier New", monospace'


DARK_QSS = f"""
QMainWindow, QWidget {{
    background-color: {BG_CANVAS};
    color: {TEXT_PRIMARY};
    font-family: {FONT_UI};
    font-size: 13px;
}}

QSplitter::handle {{
    background-color: {BORDER};
}}
QSplitter::handle:horizontal {{
    width: 1px;
}}
QSplitter::handle:vertical {{
    height: 1px;
}}

QFrame#TopBar {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER};
}}

QFrame#PaneHeader {{
    background-color: {BG_PANEL};
    border-bottom: 1px solid {BORDER};
}}

QLabel#SectionTitle {{
    color: {TEXT_SECONDARY};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.8px;
}}

QPushButton {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 5px 11px;
    font-weight: 500;
}}
QPushButton:hover {{
    background-color: #212833;
    border-color: #3B4454;
}}
QPushButton:pressed {{
    background-color: #293240;
}}
QPushButton:disabled {{
    color: {TEXT_MUTED};
    background-color: {BG_PANEL};
}}

QPushButton#PrimaryButton {{
    background-color: #1F6FEB;
    border-color: #388BFD;
    color: #FFFFFF;
    font-weight: 600;
}}
QPushButton#PrimaryButton:hover {{
    background-color: #388BFD;
}}

QPushButton#StopButton {{
    background-color: {ACCENT_RED_BG};
    border-color: {ACCENT_RED};
    color: {ACCENT_RED};
    font-weight: 600;
}}
QPushButton#StopButton:hover {{
    background-color: #461B1F;
}}

QPushButton#AdminButton {{
    background-color: {ACCENT_AMBER_BG};
    border-color: {ACCENT_AMBER};
    color: {ACCENT_AMBER};
    font-weight: 600;
}}
QPushButton#AdminButton:hover {{
    background-color: #3D2E10;
}}

QComboBox {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 6px;
    padding: 4px 10px;
    min-height: 24px;
}}
QComboBox:hover {{
    border-color: #3B4454;
}}
QComboBox::drop-down {{
    border: none;
    width: 22px;
}}
QComboBox QAbstractItemView {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    selection-background-color: {ACCENT_BLUE_BG};
    selection-color: {TEXT_PRIMARY};
}}

QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser {{
    background-color: {BG_INPUT};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    border-radius: 6px;
    selection-background-color: #264F78;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {BORDER_FOCUS};
}}

QTreeView {{
    background-color: {BG_PANEL};
    color: {TEXT_PRIMARY};
    border: none;
    outline: none;
    padding: 4px;
}}
QTreeView::item {{
    padding: 3px 4px;
    border-radius: 4px;
}}
QTreeView::item:hover {{
    background-color: {BG_ELEVATED};
}}
QTreeView::item:selected {{
    background-color: {ACCENT_BLUE_BG};
    color: {TEXT_PRIMARY};
}}

QTabWidget::pane {{
    border: none;
    background-color: {BG_CANVAS};
}}
QTabBar::tab {{
    background-color: {BG_PANEL};
    color: {TEXT_SECONDARY};
    border-right: 1px solid {BORDER};
    border-bottom: 1px solid {BORDER};
    padding: 7px 14px;
    min-width: 90px;
}}
QTabBar::tab:selected {{
    background-color: {BG_CANVAS};
    color: {TEXT_PRIMARY};
    border-bottom: 2px solid {ACCENT_BLUE};
}}
QTabBar::tab:hover:!selected {{
    background-color: {BG_ELEVATED};
}}

QMenu {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 18px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {ACCENT_BLUE_BG};
}}

QScrollArea {{
    border: none;
    background-color: {BG_PANEL};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 9px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: #2C3440;
    min-height: 28px;
    border-radius: 4px;
}}
QScrollBar::handle:vertical:hover {{
    background: #3F4A5A;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 9px;
}}
QScrollBar::handle:horizontal {{
    background: #2C3440;
    min-width: 28px;
    border-radius: 4px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""
