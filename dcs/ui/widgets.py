"""Reusable widgets: plot canvas, cards, stat tiles, labelled sliders, bit viewer."""
import html
from PyQt6.QtCore import Qt, pyqtSignal, QTimer
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame, QSlider, QScrollArea,
                             QTextBrowser, QSizePolicy, QPushButton, QComboBox, QLineEdit, QCheckBox,
                             QSpinBox, QDoubleSpinBox, QFileDialog)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure

from . import theme as T


class PlotCanvas(QWidget):
    """A matplotlib figure with a small toolbar (zoom / pan / save)."""

    def __init__(self, parent=None, toolbar=True, min_h=240):
        super().__init__(parent)
        self.fig = Figure(figsize=(8, 5), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(min_h)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        if toolbar:
            self.tb = NavigationToolbar2QT(self.canvas, self)
            self.tb.setStyleSheet("background: transparent; border: none;")
            lay.addWidget(self.tb)
        lay.addWidget(self.canvas, 1)

    def subplots(self, n=1, ncols=1, sharex=False, height_ratios=None, **kw):
        self.fig.clear()
        g = dict(hspace=0.55, wspace=0.28, left=0.07, right=0.985, top=0.93, bottom=0.09)
        g.update(kw)
        gs = self.fig.add_gridspec(-(-n // ncols), ncols, height_ratios=height_ratios, **g)
        axes = []
        for i in range(n):
            ax = self.fig.add_subplot(gs[i // ncols, i % ncols], sharex=axes[0] if (sharex and axes) else None)
            axes.append(ax)
        return axes

    def draw(self):
        self.canvas.draw_idle()

    def save_png(self, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(self, "Save figure", "figure.png", "PNG (*.png)")
        if path:
            self.fig.savefig(path, dpi=160)
        return path


def card(layout_cls=QVBoxLayout, margins=(14, 12, 14, 12), spacing=8):
    f = QFrame()
    f.setObjectName("card")
    lay = layout_cls(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def h1(text):
    l = QLabel(text)
    l.setObjectName("h1")
    return l


def h2(text):
    l = QLabel(text)
    l.setObjectName("h2")
    return l


def muted(text, wrap=True):
    l = QLabel(text)
    l.setObjectName("muted")
    l.setWordWrap(wrap)
    return l


def section(text):
    l = QLabel(text.upper())
    l.setObjectName("section")
    return l


class Tile(QFrame):
    """Small statistic tile: big value + caption."""

    def __init__(self, label, value="-", color=None):
        super().__init__()
        self.setObjectName("tile")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(0)
        self.v = QLabel(value)
        self.v.setObjectName("tileValue")
        self.c = QLabel(label)
        self.c.setObjectName("tileLabel")
        self.c.setWordWrap(True)
        lay.addWidget(self.v)
        lay.addWidget(self.c)
        self.set(value, color)

    def set(self, value, color=None):
        self.v.setText(str(value))
        self.v.setStyleSheet(f"color: {color or T.TEXT};")


class LabeledSlider(QWidget):
    """Slider that maps integer ticks to a float range and shows the value."""
    valueChanged = pyqtSignal(float)

    def __init__(self, label, lo, hi, value, step=1.0, fmt="{:g}", unit="", log=False):
        super().__init__()
        self.lo, self.hi, self.step, self.fmt, self.unit, self.log = lo, hi, step, fmt, unit, log
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(2)
        top = QHBoxLayout()
        self.lbl = QLabel(label)
        self.lbl.setObjectName("muted")
        self.val = QLabel()
        self.val.setStyleSheet(f"color: {T.ACCENT}; font-weight: 600;")
        top.addWidget(self.lbl)
        top.addStretch(1)
        top.addWidget(self.val)
        lay.addLayout(top)
        self.s = QSlider(Qt.Orientation.Horizontal)
        self.n = 1000 if log else int(round((hi - lo) / step))
        self.s.setRange(0, self.n)
        lay.addWidget(self.s)
        self.setValue(value)
        self.s.valueChanged.connect(self._changed)

    def _to_val(self, tick):
        if self.log:
            import math
            return 10 ** (math.log10(self.lo) + (math.log10(self.hi) - math.log10(self.lo)) * tick / self.n)
        return self.lo + tick * self.step

    def _to_tick(self, v):
        if self.log:
            import math
            return int(round(self.n * (math.log10(v) - math.log10(self.lo)) / (math.log10(self.hi) - math.log10(self.lo))))
        return int(round((v - self.lo) / self.step))

    def value(self):
        return self._to_val(self.s.value())

    def setValue(self, v):
        self.s.blockSignals(True)
        self.s.setValue(max(0, min(self.n, self._to_tick(v))))
        self.s.blockSignals(False)
        self._show()

    def _show(self):
        self.val.setText(self.fmt.format(self.value()) + (" " + self.unit if self.unit else ""))

    def _changed(self, _):
        self._show()
        self.valueChanged.emit(self.value())


class Debounce:
    """Call fn at most once shortly after the last trigger."""

    def __init__(self, fn, ms=90):
        self.t = QTimer()
        self.t.setSingleShot(True)
        self.t.setInterval(ms)
        self.t.timeout.connect(fn)

    def __call__(self, *a):
        self.t.start()


def labeled(label, widget):
    w = QWidget()
    l = QVBoxLayout(w)
    l.setContentsMargins(0, 2, 0, 2)
    l.setSpacing(3)
    t = QLabel(label)
    t.setObjectName("muted")
    l.addWidget(t)
    l.addWidget(widget)
    return w


def combo(items, current=None):
    c = QComboBox()
    c.addItems(items)
    if current is not None:
        c.setCurrentText(current)
    return c


class ControlPanel(QScrollArea):
    """Scrollable vertical column of controls."""

    def __init__(self, width=300):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFixedWidth(width)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(4, 4, 10, 10)
        self.lay.setSpacing(4)
        self.lay.addStretch(1)
        self.setWidget(inner)

    def add(self, w):
        self.lay.insertWidget(self.lay.count() - 1, w)
        return w


def bits_html(bits, marks=None, group=8, size=13):
    """Coloured bit string. marks: dict index -> css color (background-ish highlight)."""
    marks = marks or {}
    out = []
    for i, b in enumerate(bits):
        c = marks.get(i)
        style = f"color:{c};font-weight:700;" if c else f"color:{T.MUTED if b == 0 else T.TEXT};"
        out.append(f'<span style="{style}">{b}</span>')
        if group and (i + 1) % group == 0:
            out.append(" ")
    return f'<span style="font-family:Consolas,monospace;font-size:{size}px;">{"".join(out)}</span>'


def esc(s):
    return html.escape(str(s))
