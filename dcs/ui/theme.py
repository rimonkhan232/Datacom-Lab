"""Light theme: palette, Qt stylesheet and matplotlib style."""
import matplotlib as mpl
from PyQt6.QtGui import QColor, QPalette

BG = "#f2f5fb"              # window background (soft blue-grey)
PANEL = "#ffffff"           # cards, sidebar, tabs
PANEL2 = "#eaf0fa"          # hover / header surfaces
FIELD = "#f7f9fd"           # inputs and canvases
BORDER = "#d8e0ee"
TEXT = "#1b2640"
MUTED = "#66728d"
ACCENT = "#2f6bff"          # the one bold colour: royal blue
ACCENT2 = "#0fa3c4"         # teal: secondary / primary actions
GOOD = "#12a06c"
WARN = "#e07b10"
BAD = "#e03e52"
PINK = "#d4479b"
VIOLET = "#7b5cf0"
ON_ACCENT = "#ffffff"       # text colour on top of ACCENT
ACCENT_SOFT = "#e8f0ff"     # very light tint of ACCENT (selection, hover)
ACCENT_DARK = "#2358d6"
DISPLAY_FONT = "Bahnschrift"

CYCLE = [ACCENT, WARN, GOOD, VIOLET, PINK, ACCENT2, "#64748b", "#c2410c"]


def apply_palette(app):
    p = QPalette()
    p.setColor(QPalette.ColorRole.Window, QColor(BG))
    p.setColor(QPalette.ColorRole.WindowText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Base, QColor(FIELD))
    p.setColor(QPalette.ColorRole.AlternateBase, QColor(PANEL))
    p.setColor(QPalette.ColorRole.Text, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Button, QColor(PANEL2))
    p.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT))
    p.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    p.setColor(QPalette.ColorRole.HighlightedText, QColor("white"))
    p.setColor(QPalette.ColorRole.ToolTipBase, QColor(TEXT))
    p.setColor(QPalette.ColorRole.ToolTipText, QColor("white"))
    p.setColor(QPalette.ColorRole.PlaceholderText, QColor("#9aa6bd"))
    app.setPalette(p)


def _font():
    from matplotlib import font_manager as fm
    have = {f.name for f in fm.fontManager.ttflist}
    for name in ("Segoe UI", "Inter", "Helvetica Neue", "Arial", "DejaVu Sans"):
        if name in have:
            return name
    return "sans-serif"


def mpl_style():
    mpl.rcParams.update({
        "figure.facecolor": PANEL, "axes.facecolor": "#fbfcfe", "savefig.facecolor": PANEL,
        "axes.edgecolor": BORDER, "axes.labelcolor": MUTED, "text.color": TEXT,
        "xtick.color": MUTED, "ytick.color": MUTED, "grid.color": "#e3e9f4", "grid.alpha": 1.0,
        "axes.grid": True, "axes.titlecolor": TEXT, "axes.titlesize": 10.5, "axes.titleweight": "bold",
        "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
        "legend.facecolor": PANEL, "legend.edgecolor": BORDER, "legend.labelcolor": TEXT,
        "axes.prop_cycle": mpl.cycler(color=CYCLE), "lines.linewidth": 1.8,
        "font.family": _font(), "axes.spines.top": False, "axes.spines.right": False,
        "figure.autolayout": False,
    })


QSS = f"""
* {{ font-family: "Segoe UI", "Inter", "DejaVu Sans"; font-size: 13px; color: {TEXT}; }}
QMainWindow, QWidget#root {{ background: {BG}; }}
QWidget {{ background: transparent; }}
QToolTip {{ background: {TEXT}; color: #ffffff; border: none; padding: 6px 9px; font-weight: 600; }}

/* ---------- sidebar ---------- */
#sidebar {{ background: {PANEL}; border-right: 1px solid {BORDER}; }}
#brand2 {{ font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 17px; font-weight: 800; color: {TEXT}; }}
#brandSub2 {{ color: {MUTED}; font-size: 10.5px; }}
#navGroup {{ color: #8b97b0; font-size: 10px; font-weight: 800; letter-spacing: 1.6px; padding: 16px 18px 4px 18px; }}
QPushButton#nav {{ text-align: left; padding: 10px 14px; margin: 1px 10px; border: none; border-radius: 10px;
    color: {MUTED}; background: transparent; font-size: 13.5px; font-weight: 600; }}
QPushButton#nav:hover {{ background: {PANEL2}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {ACCENT}; color: {ON_ACCENT}; font-weight: 800; }}
QPushButton#quick {{ margin: 8px 12px 0 12px; padding: 9px 10px; text-align: left; color: {MUTED}; background: {FIELD};
    border: 1px solid {BORDER}; border-radius: 10px; font-size: 12px; font-weight: 600; }}
QPushButton#quick:hover {{ color: {ACCENT}; background: {ACCENT_SOFT}; border-color: {ACCENT}; }}
QPushButton#cover {{ margin: 4px 12px 0 12px; padding: 8px 10px; text-align: left; color: {MUTED}; background: transparent;
    border: none; font-size: 12px; font-weight: 600; }}
QPushButton#cover:hover {{ color: {ACCENT}; }}

/* ---------- header ---------- */
#topbar {{ background: {PANEL}; border-bottom: 1px solid {BORDER}; }}
#pageTitle {{ font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 22px; font-weight: 800; }}
QLabel#chip {{ background: {FIELD}; border: 1px solid {BORDER}; border-radius: 11px; padding: 3px 11px; color: {MUTED};
    font-size: 11px; font-weight: 600; margin-left: 6px; }}
QLabel#chip[ok="true"] {{ color: {GOOD}; border-color: #a9e3cb; background: #eefaf4; }}
QLabel#chip[ok="false"] {{ color: {WARN}; border-color: #f4cf9f; background: #fff6ea; }}

/* ---------- surfaces and text ---------- */
QFrame#card {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#tile {{ background: {PANEL}; border: 1px solid {BORDER}; border-bottom: 3px solid {ACCENT}; border-radius: 10px; }}
QLabel#tileValue {{ font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 19px; font-weight: 800; }}
QLabel#tileLabel {{ color: {MUTED}; font-size: 11px; font-weight: 600; }}
QLabel#h1 {{ font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 28px; font-weight: 800; }}
QLabel#h2 {{ font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 16px; font-weight: 800; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#section {{ color: {ACCENT}; font-size: 11px; font-weight: 800; letter-spacing: 1.4px; padding-top: 8px; }}

/* ---------- buttons ---------- */
QPushButton {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 9px; padding: 6px 14px; font-weight: 600; }}
QPushButton:hover {{ border-color: {ACCENT}; background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
QPushButton:pressed {{ background: #dbe7ff; }}
QPushButton:disabled {{ color: #a9b4c9; border-color: #e6ebf4; background: #f6f8fc; }}
QPushButton#primary {{ background: {ACCENT2}; border: 1px solid {ACCENT2}; color: white; font-weight: 800; }}
QPushButton#primary:hover {{ background: #25b6d9; border-color: #25b6d9; color: white; }}
QPushButton#accent {{ background: {ACCENT}; border: 1px solid {ACCENT}; color: {ON_ACCENT}; font-weight: 800; }}
QPushButton#accent:hover {{ background: #4f82ff; border-color: #4f82ff; color: {ON_ACCENT}; }}
QPushButton#accent:disabled, QPushButton#primary:disabled {{ background: #cfd8ea; border-color: #cfd8ea; color: #f4f7fc; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; }}
QPushButton#enter {{ background: {ACCENT}; color: {ON_ACCENT}; border: none; border-radius: 10px; padding: 16px 40px;
    font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 20px; font-weight: 800; }}
QPushButton#enter:hover {{ background: {ACCENT_DARK}; color: {ON_ACCENT}; }}

/* Code Lab toolbar buttons */
QPushButton#run {{ background: {GOOD}; border: 1px solid {GOOD}; color: white; font-weight: 800; padding: 7px 18px; border-radius: 10px; }}
QPushButton#run:hover {{ background: #18b87c; border-color: #18b87c; color: white; }}
QPushButton#run:disabled {{ background: #bfe7d6; border-color: #bfe7d6; color: #f6fcf9; }}
QPushButton#stop {{ background: {PANEL}; border: 1px solid #f0b9c1; color: {BAD}; font-weight: 700; border-radius: 10px; }}
QPushButton#stop:hover {{ background: #fff0f2; border-color: {BAD}; color: {BAD}; }}
QPushButton#stop:disabled {{ color: #d9b3b8; border-color: #f1dde0; background: #fbf7f8; }}
QPushButton#ghost {{ background: transparent; border: 1px solid transparent; color: {MUTED}; padding: 6px 10px; }}
QPushButton#ghost:hover {{ background: {PANEL2}; border-color: transparent; color: {ACCENT_DARK}; }}
QPushButton#tool {{ padding: 6px 12px; }}

/* segmented toolbar buttons (network designer) */
QPushButton#seg {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 9px; padding: 6px 13px; font-weight: 600; }}
QPushButton#seg:hover {{ background: {ACCENT_SOFT}; border-color: {ACCENT}; color: {ACCENT_DARK}; }}
QPushButton#seg:checked {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 800; }}

QPushButton#fold {{ text-align: left; padding: 14px 18px; background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px;
    font-family: "{DISPLAY_FONT}", "Segoe UI"; font-size: 15px; font-weight: 800; color: {TEXT}; }}
QPushButton#fold:hover {{ border-color: {ACCENT}; background: {ACCENT_SOFT}; color: {TEXT}; }}
QPushButton#fold:checked {{ background: {PANEL}; border-color: {ACCENT}; color: {TEXT}; }}

/* ---------- inputs ---------- */
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px 8px;
    selection-background-color: #bcd2ff; selection-color: {TEXT}; }}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover {{ border-color: #b5c3de; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {ACCENT}; background: #ffffff; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER}; selection-background-color: {ACCENT_SOFT};
    selection-color: {ACCENT_DARK}; outline: 0; }}
QCheckBox {{ spacing: 8px; font-weight: 600; }}
QCheckBox::indicator {{ width: 17px; height: 17px; border-radius: 5px; border: 1px solid #b5c3de; background: {PANEL}; }}
QCheckBox::indicator:hover {{ border-color: {ACCENT}; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 16px; border: none; background: transparent; }}

QSlider::groove:horizontal {{ height: 6px; background: #dde5f2; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 3px; }}
QSlider::handle:horizontal {{ background: #ffffff; width: 14px; height: 14px; margin: -6px 0; border-radius: 9px; border: 3px solid {ACCENT}; }}
QSlider::handle:horizontal:hover {{ background: {ACCENT_SOFT}; }}

/* ---------- tabs, tables, lists ---------- */
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 12px; background: {PANEL}; top: -1px; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 9px 16px; margin-right: 2px; font-weight: 600;
    border-top-left-radius: 8px; border-top-right-radius: 8px; border-bottom: 3px solid transparent; }}
QTabBar::tab:selected {{ background: {PANEL}; color: {TEXT}; font-weight: 800; border-bottom: 3px solid {ACCENT}; }}
QTabBar::tab:hover:!selected {{ color: {ACCENT_DARK}; background: {PANEL2}; }}
QTabBar::close-button {{ subcontrol-position: right; margin: 2px; border-radius: 4px; background: transparent; image: none; }}
QTabBar::close-button:hover {{ background: #ffd5da; }}

QHeaderView::section {{ background: #f1f5fc; color: {MUTED}; border: none; border-bottom: 2px solid {ACCENT};
    padding: 7px 8px; font-weight: 800; }}
QTableWidget, QTreeWidget, QListWidget {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px;
    gridline-color: #e9eef7; alternate-background-color: #f8faff; }}
QTableWidget::item:selected, QTreeWidget::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
QTableWidget::item:hover, QTreeWidget::item:hover {{ background: #f3f7ff; }}
QListWidget::item {{ padding: 7px 10px; border-radius: 7px; }}
QListWidget::item:hover {{ background: {PANEL2}; }}
QListWidget::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; font-weight: 700; }}
QTreeWidget::item {{ padding: 4px 2px; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 11px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #cdd7e8; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {ACCENT}; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #cdd7e8; border-radius: 5px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: {ACCENT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollArea {{ border: none; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:hover {{ background: #cfdcf5; }}
QStatusBar {{ background: {PANEL}; color: {MUTED}; border-top: 1px solid {BORDER}; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 5px; border-radius: 8px; }}
QMenu::item {{ padding: 7px 22px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 8px; }}
QDialog, QMessageBox {{ background: {BG}; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 10px; margin-top: 14px; padding: 12px 8px 8px 8px; background: {PANEL}; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; color: {ACCENT}; font-weight: 800; padding: 0 6px; }}
QToolBar {{ background: transparent; border: none; spacing: 4px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 3px; }}
QToolButton:hover {{ background: {PANEL2}; border-color: {ACCENT}; }}
QTextBrowser {{ border-radius: 10px; }}

/* ---------- Code Lab ---------- */
QFrame#toolbar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; }}
QFrame#vsep {{ background: {BORDER}; border: none; max-width: 1px; min-width: 1px; }}
QFrame#editorCard {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#consoleHead {{ background: #f1f5fc; border: none; border-top-left-radius: 12px; border-top-right-radius: 12px;
    border-bottom: 1px solid {BORDER}; }}
QLabel#statusbar {{ color: {MUTED}; font-size: 11.5px; padding: 3px 6px; }}
QLabel#pill {{ border-radius: 11px; padding: 3px 12px; font-size: 11.5px; font-weight: 700;
    background: #eef2f9; color: {MUTED}; border: 1px solid {BORDER}; }}
QLabel#pill[state="busy"] {{ background: #fff4e3; color: {WARN}; border-color: #f5d3a1; }}
QLabel#pill[state="run"] {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; border-color: #b8cdfb; }}
QLabel#pill[state="ok"] {{ background: #e9f8f1; color: {GOOD}; border-color: #a9e3cb; }}
QLabel#pill[state="bad"] {{ background: #fff0f2; color: {BAD}; border-color: #f4b9c1; }}
QLabel#langBadge {{ background: {ACCENT_SOFT}; color: {ACCENT_DARK}; border-radius: 6px; padding: 1px 8px; font-weight: 800; font-size: 11px; }}
"""
