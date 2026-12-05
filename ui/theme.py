"""Antigravity IDE neutral charcoal dark theme and color tokens."""

from __future__ import annotations

BG_BASE = "#181818"         # Sidebar, activity bar, status bar, title bar, terminal
BG_EDITOR = "#1F1F1F"       # Active code editor & active tab surface
BG_ELEVATED = "#252526"     # Hover, user pills, dropdowns
BG_CARD = "#202022"         # Tool cards, composer box
BG_INPUT = "#181818"
BG_HOVER = "#2A2D2E"
BG_SELECTED = "#37373D"

BORDER = "#2B2B2B"
BORDER_SUBTLE = "#333336"
BORDER_FOCUS = "#3794FF"

TEXT_PRIMARY = "#CCCCCC"
TEXT_BRIGHT = "#E8E8E8"
TEXT_SECONDARY = "#9D9D9D"
TEXT_MUTED = "#6E7681"

ACCENT_BLUE = "#3794FF"
ACCENT_BLUE_BG = "#04395E"
ACCENT_GREEN = "#4EC9B0"
ACCENT_GREEN_SOLID = "#3FB950"
ACCENT_GREEN_BG = "#142B1E"
ACCENT_RED = "#F14C4C"
ACCENT_RED_BG = "#351718"
ACCENT_AMBER = "#CCA700"
ACCENT_AMBER_BG = "#2D250C"

FONT_UI = '"Segoe UI", "Inter", sans-serif'
FONT_MONO = '"Cascadia Code", "Consolas", "Courier New", monospace'


DARK_QSS = f"""
QMainWindow, QWidget {{
    background-color: {BG_BASE};
    color: {TEXT_PRIMARY};
    font-family: {FONT_UI};
    font-size: 13px;
}}

QMenuBar {{
    background-color: {BG_BASE};
    color: {TEXT_PRIMARY};
    border-bottom: 1px solid {BORDER};
    padding: 2px 6px;
    font-size: 12px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 4px 8px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {BG_HOVER};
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

QFrame#TitleStrip {{
    background-color: {BG_BASE};
    border-bottom: 1px solid {BORDER};
}}

QFrame#ActivityBar {{
    background-color: {BG_BASE};
    border-right: 1px solid {BORDER};
}}

QFrame#PaneHeader {{
    background-color: {BG_BASE};
    border-bottom: 1px solid {BORDER};
}}

QFrame#StatusBar {{
    background-color: {BG_BASE};
    border-top: 1px solid {BORDER};
}}

QLabel#SectionTitle {{
    color: {TEXT_PRIMARY};
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.4px;
}}

QPushButton {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}}
QPushButton:hover {{
    background-color: {BG_HOVER};
}}
QPushButton:pressed {{
    background-color: {BG_SELECTED};
}}
QPushButton:disabled {{
    color: {TEXT_MUTED};
}}

QPushButton#SubtleButton {{
    background-color: {BG_ELEVATED};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    padding: 4px 10px;
}}
QPushButton#SubtleButton:hover {{
    background-color: {BG_HOVER};
    border-color: #454549;
}}

QPushButton#SendCircle {{
    background-color: #3B3B40;
    color: {TEXT_BRIGHT};
    border: none;
    border-radius: 14px;
    font-size: 14px;
    font-weight: 700;
}}
QPushButton#SendCircle:hover {{
    background-color: {ACCENT_BLUE};
    color: #FFFFFF;
}}

QPushButton#StopCircle {{
    background-color: {ACCENT_RED_BG};
    color: {ACCENT_RED};
    border: 1px solid {ACCENT_RED};
    border-radius: 14px;
    font-size: 12px;
    font-weight: 700;
}}
QPushButton#StopCircle:hover {{
    background-color: #4A1E20;
}}

QPushButton#ActivityBtn {{
    background-color: transparent;
    color: {TEXT_SECONDARY};
    border: none;
    border-left: 2px solid transparent;
    border-radius: 0px;
    padding: 10px 0px;
    font-size: 16px;
}}
QPushButton#ActivityBtn:hover {{
    color: {TEXT_BRIGHT};
}}
QPushButton#ActivityBtn[active="true"] {{
    color: {TEXT_BRIGHT};
    border-left: 2px solid {TEXT_BRIGHT};
}}

QComboBox {{
    background-color: transparent;
    color: {TEXT_PRIMARY};
    border: 1px solid transparent;
    border-radius: 5px;
    padding: 2px 8px;
    font-size: 12px;
}}
QComboBox:hover {{
    background-color: {BG_HOVER};
}}
QComboBox::drop-down {{
    border: none;
    width: 18px;
}}
QComboBox QAbstractItemView {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    selection-background-color: {ACCENT_BLUE_BG};
    selection-color: {TEXT_BRIGHT};
    outline: none;
}}

QLineEdit, QPlainTextEdit, QTextEdit {{
    background-color: {BG_EDITOR};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    border-radius: 5px;
    selection-background-color: #264F78;
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {BORDER_FOCUS};
}}

QTreeView {{
    background-color: {BG_BASE};
    color: {TEXT_PRIMARY};
    border: none;
    outline: none;
    font-size: 13px;
}}
QTreeView::item {{
    height: 23px;
    padding-left: 2px;
}}
QTreeView::item:hover {{
    background-color: {BG_HOVER};
}}
QTreeView::item:selected {{
    background-color: {BG_SELECTED};
    color: {TEXT_BRIGHT};
}}

QTabWidget::pane {{
    border: none;
    background-color: {BG_EDITOR};
}}
QTabBar {{
    background-color: {BG_BASE};
}}
QTabBar::tab {{
    background-color: {BG_BASE};
    color: {TEXT_SECONDARY};
    border-right: 1px solid {BORDER};
    border-top: 2px solid transparent;
    padding: 7px 12px;
    min-width: 95px;
    font-size: 12px;
}}
QTabBar::tab:selected {{
    background-color: {BG_EDITOR};
    color: {TEXT_BRIGHT};
    border-top: 2px solid {ACCENT_BLUE};
}}
QTabBar::tab:hover:!selected {{
    background-color: {BG_HOVER};
}}

QMenu {{
    background-color: {BG_ELEVATED};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_SUBTLE};
    padding: 4px;
}}
QMenu::item {{
    padding: 5px 18px;
    border-radius: 4px;
    font-size: 12px;
}}
QMenu::item:selected {{
    background-color: {ACCENT_BLUE_BG};
    color: {TEXT_BRIGHT};
}}

QScrollArea {{
    border: none;
    background-color: {BG_BASE};
}}

QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: #38383C;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: #4E4E54;
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 10px;
}}
QScrollBar::handle:horizontal {{
    background: #38383C;
    min-width: 28px;
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
    width: 0px;
}}
"""
