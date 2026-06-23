"""GUI theme for SBoM Checker Pro.

Goals:
- Consistent flat look (no native Windows bevel/gradients)
- VS Code-like dark palette
- Centralized styling (tabs may still override minor pieces)
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QStyleFactory


def apply_pro_theme(app) -> None:
    # 1) Force a consistent style engine (removes native bevel/"3D" look).
    app.setStyle(QStyleFactory.create("Fusion"))

    # 2) Dark palette for widgets that don't follow QSS fully.
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor("#1E1E1E"))
    pal.setColor(QPalette.WindowText, QColor("#E6E6E6"))
    pal.setColor(QPalette.Base, QColor("#1B1B1B"))
    pal.setColor(QPalette.AlternateBase, QColor("#252526"))
    pal.setColor(QPalette.ToolTipBase, QColor("#252526"))
    pal.setColor(QPalette.ToolTipText, QColor("#E6E6E6"))
    pal.setColor(QPalette.Text, QColor("#E6E6E6"))
    pal.setColor(QPalette.Button, QColor("#2D2D30"))
    pal.setColor(QPalette.ButtonText, QColor("#FFFFFF"))
    pal.setColor(QPalette.BrightText, QColor("#FFFFFF"))
    pal.setColor(QPalette.Highlight, QColor("#094771"))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)

    # 3) QSS: flat, matte, single border everywhere.
    qss = """
    /* ===== Base ===== */
    QMainWindow, QWidget {
        background-color: #1E1E1E;
        color: #E6E6E6;
        font-family: "Segoe UI", "Inter", "Roboto", sans-serif;
        font-size: 10pt;
    }

    /* ===== Header ===== */
    QFrame#Header {
        background-color: #252526;
        border-bottom: 1px solid #2D2D2D;
    }

    /* ===== Buttons ===== */
    QPushButton {
        background-color: #2D2D30;
        border: 1px solid #3C3C3C;
        border-radius: 6px;
        color: #FFFFFF;
        padding: 7px 14px;
        font-weight: 500;
    }
    QPushButton:hover {
        background-color: #34343A;
        border-color: #4A4A4A;
    }
    QPushButton:pressed {
        background-color: #232329;
        border-color: #4A4A4A;
    }
    QPushButton:focus {
        border-color: #007ACC;
    }
    QPushButton:disabled {
        background-color: #1E1E1E;
        border: 1px solid #2A2A2A;
        color: #6A6A6A;
    }

    /* Disabled buttons inside header should blend with the header surface */
    QFrame#Header QPushButton:disabled {
        background-color: #252526;
        border-color: #2D2D2D;
        color: #6A6A6A;
    }

    /* Primary action */
    QPushButton[class="primary"] {
        background-color: #0E639C;
        border-color: #0E639C;
        font-weight: 600;
    }
    QPushButton[class="primary"]:hover {
        background-color: #1177BB;
        border-color: #1177BB;
    }
    QPushButton[class="primary"]:pressed {
        background-color: #0B4F7A;
        border-color: #0B4F7A;
    }
    QPushButton[class="primary"]:disabled {
        background-color: #1E1E1E;
        border-color: #2A2A2A;
        color: #6A6A6A;
    }

    /* Destructive/attention action */
    QPushButton[class="danger"] {
        background-color: #3A1F22;
        border: 1px solid #5A2A2F;
        font-weight: 600;
    }
    QPushButton[class="danger"]:hover {
        background-color: #4B2328;
        border-color: #6A2A30;
    }
    QPushButton[class="danger"]:pressed {
        background-color: #2E1719;
        border-color: #6A2A30;
    }

    /* ===== Inputs ===== */
    QLineEdit {
        background-color: #1B1B1B;
        border: 1px solid #333333;
        border-radius: 6px;
        padding: 7px 10px;
        color: #FFFFFF;
        selection-background-color: #094771;
        selection-color: #FFFFFF;
    }
    QLineEdit:focus {
        border: 1px solid #007ACC;
        background-color: #141414;
    }

    /* ===== Tabs ===== */
    QTabWidget::pane {
        border: none;
        border-top: 1px solid #2D2D2D;
    }
    QTabBar::tab {
        background: transparent;
        color: #9A9A9A;
        padding: 9px 18px;
        margin-right: 6px;
        font-weight: 600;
        border-bottom: 2px solid transparent;
    }
    QTabBar::tab:selected {
        color: #FFFFFF;
        border-bottom: 2px solid #007ACC;
    }
    QTabBar::tab:hover {
        color: #D0D0D0;
    }

    /* ===== Tables ===== */
    QTableWidget {
        background-color: #1E1E1E;
        alternate-background-color: #252526;
        border: 1px solid #2D2D2D;
        gridline-color: #2D2D2D;
        selection-background-color: #094771;
        selection-color: #FFFFFF;
        outline: none;
    }
    QHeaderView::section {
        background-color: #252526;
        color: #CFCFCF;
        padding: 8px 10px;
        border: none;
        border-bottom: 1px solid #2D2D2D;
        font-weight: 600;
    }
    QTableWidget::item {
        padding: 6px 8px;
        border: none;
    }

    /* Check indicators inside table cells */
    QTableWidget::indicator {
        width: 16px;
        height: 16px;
    }
    QTableWidget::indicator:unchecked {
        border: 1px solid #4A4A4A;
        background: #1B1B1B;
        border-radius: 3px;
    }
    QTableWidget::indicator:checked {
        border: 1px solid #007ACC;
        background: #007ACC;
        border-radius: 3px;
    }

    /* ===== Logs (QTextEdit) ===== */
    QTextEdit {
        background-color: #0F0F0F;
        border: 1px solid #2D2D2D;
        border-radius: 6px;
        padding: 10px;
        font-family: "Cascadia Mono", "Consolas", "Menlo", monospace;
        font-size: 9.5pt;
        color: #E6E6E6;
    }

    /* ===== Scrollbars ===== */
    QScrollBar:vertical {
        background: transparent;
        width: 12px;
        margin: 0px;
    }
    QScrollBar::handle:vertical {
        background: #3C3C3C;
        min-height: 30px;
        border-radius: 6px;
    }
    QScrollBar::handle:vertical:hover {
        background: #4A4A4A;
    }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
        height: 0px;
    }
    QScrollBar:horizontal {
        background: transparent;
        height: 12px;
        margin: 0px;
    }
    QScrollBar::handle:horizontal {
        background: #3C3C3C;
        min-width: 30px;
        border-radius: 6px;
    }
    QScrollBar::handle:horizontal:hover {
        background: #4A4A4A;
    }
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
        width: 0px;
    }

    /* ===== Progress bar ===== */
    QProgressBar {
        background: transparent;
        border: none;
    }
    QProgressBar::chunk {
        background-color: #007ACC;
    }
        /* ===== Code editor (QPlainTextEdit) ===== */
    QPlainTextEdit {
        background-color: #0F0F0F;
        border: 1px solid #2D2D2D;
        border-radius: 6px;
        padding: 10px;
        font-family: "Cascadia Mono", "Consolas", "Menlo", monospace;
        font-size: 9.5pt;
        color: #E6E6E6;
        selection-background-color: #094771;
        selection-color: #FFFFFF;
    }
    """

    app.setStyleSheet(qss)
