"""Visual polish: painted sidebar icons, animated hero banner, page fade, command palette."""
import math

from PyQt6.QtCore import (Qt, QTimer, QPointF, QRectF, QPropertyAnimation, QEasingCurve, QObject, QEvent,
                          QVariantAnimation)
from PyQt6.QtGui import (QPainter, QColor, QPen, QPixmap, QIcon, QPainterPath, QLinearGradient, QFont, QBrush,
                         QRadialGradient)
from PyQt6.QtWidgets import (QWidget, QGraphicsOpacityEffect, QDialog, QVBoxLayout, QLineEdit, QListWidget,
                             QListWidgetItem, QLabel, QPushButton, QToolButton)

from . import theme as T


# ------------------------------------------------------------------ icons
def _pen(color, w=1.7):
    p = QPen(QColor(color), w)
    p.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return p


def icon(key, color=T.MUTED, size=20):
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.setDevicePixelRatio(scale)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(_pen(color))
    p.setBrush(Qt.BrushStyle.NoBrush)
    s = size / 20.0
    p.scale(s, s)
    path = QPainterPath()
    if key == "home":
        path.moveTo(3, 10); path.lineTo(10, 3.5); path.lineTo(17, 10)
        path.moveTo(5, 9); path.lineTo(5, 16.5); path.lineTo(15, 16.5); path.lineTo(15, 9)
        path.moveTo(8.5, 16.5); path.lineTo(8.5, 12); path.lineTo(11.5, 12); path.lineTo(11.5, 16.5)
    elif key == "adc":                                   # sine into staircase
        path.moveTo(2, 10)
        path.cubicTo(4, 2, 7, 2, 9, 10)
        path.moveTo(11, 14); path.lineTo(11, 11); path.lineTo(13.5, 11); path.lineTo(13.5, 7)
        path.lineTo(16, 7); path.lineTo(16, 4); path.lineTo(18, 4)
    elif key == "link":                                  # TX -> RX
        path.addRoundedRect(QRectF(2, 6.5, 5, 7), 1.5, 1.5)
        path.addRoundedRect(QRectF(13, 6.5, 5, 7), 1.5, 1.5)
        path.moveTo(7.5, 10); path.lineTo(12.5, 10)
        path.moveTo(10.8, 8); path.lineTo(12.8, 10); path.lineTo(10.8, 12)
    elif key == "mod":                                   # carrier with growing frequency
        path.moveTo(2, 10)
        path.cubicTo(3.5, 3, 5, 3, 6, 10); path.cubicTo(6.8, 16, 8, 16, 8.8, 10)
        path.cubicTo(9.5, 4, 10.4, 4, 11, 10); path.cubicTo(11.6, 16, 12.3, 16, 12.9, 10)
        path.cubicTo(13.4, 5, 14, 5, 14.5, 10); path.cubicTo(15, 15, 15.6, 15, 16, 10)
    elif key == "mux":                                   # three lines merge
        for y in (4.5, 10, 15.5):
            path.moveTo(2, y); path.lineTo(8, y); path.lineTo(11, 10)
        path.moveTo(11, 10); path.lineTo(18, 10)
        path.moveTo(15.8, 8); path.lineTo(18, 10); path.lineTo(15.8, 12)
    elif key == "net":                                   # three nodes
        pts = [(10, 3.5), (3.8, 15.5), (16.2, 15.5)]
        path.moveTo(*pts[0]); path.lineTo(*pts[1]); path.lineTo(*pts[2]); path.closeSubpath()
        for x, y in pts:
            path.addEllipse(QPointF(x, y), 2.1, 2.1)
    elif key == "proto":                                 # stacked layers
        for i, y in enumerate((3, 8, 13)):
            path.addRoundedRect(QRectF(3 + i * 0.0, y, 14, 4), 1.2, 1.2)
    elif key == "code":                                  # </>
        path.moveTo(7, 5); path.lineTo(2.5, 10); path.lineTo(7, 15)
        path.moveTo(13, 5); path.lineTo(17.5, 10); path.lineTo(13, 15)
        path.moveTo(11.2, 3.5); path.lineTo(8.8, 16.5)
    p.drawPath(path)
    p.end()
    return QIcon(pm)


# ------------------------------------------------------------------ hero banner
class HeroBanner(QWidget):
    """Animated 'signal chain' header: bits -> Manchester line code -> BPSK carrier, scrolling past."""
    BITS = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 0]

    def __init__(self, title="DataComm Studio", subtitle=""):
        super().__init__()
        self.title, self.subtitle = title, subtitle
        self.setFixedHeight(168)
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, e):
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _tick(self):
        self.phase += 1.1
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        r = QRectF(0, 0, w, h)
        clip = QPainterPath()
        clip.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        p.setClipPath(clip)
        p.fillRect(r, QColor(T.PANEL))
        p.fillRect(QRectF(0, 0, 8, h), QColor(T.ACCENT))          # bold accent edge
        # faint grid
        p.setPen(QPen(QColor(30, 60, 120, 14), 1))
        for x in range(0, w, 28):
            p.drawLine(x, 0, x, h)
        for y in range(0, h, 28):
            p.drawLine(0, y, w, y)
        bw = 34.0                                     # pixels per bit
        x0 = w * 0.42
        off = self.phase % (bw * len(self.BITS))
        n = len(self.BITS)

        def bit_at(i):
            return self.BITS[i % n]

        first = int(off // bw) - 1
        count = int((w - x0) / bw) + 3
        # --- Manchester trace
        path = QPainterPath()
        hi, lo = h * 0.30, h * 0.52
        started = False
        for k in range(first, first + count + 1):
            b = bit_at(k)
            xs = x0 + k * bw - off
            a, c = (lo, hi) if b else (hi, lo)
            pts = [(xs, a), (xs + bw / 2, a), (xs + bw / 2, c), (xs + bw, c)]
            for j, (x, y) in enumerate(pts):
                if not started:
                    path.moveTo(x, y)
                    started = True
                else:
                    path.lineTo(x, y)
        # --- BPSK carrier trace
        car = QPainterPath()
        cy, amp = h * 0.80, h * 0.10
        step = 2.0
        x = max(x0, 0)
        first_pt = True
        xx = x0
        while xx < w:
            k = int((xx - x0 + off) // bw)
            sign = 1 if bit_at(k) else -1
            y = cy - sign * amp * math.sin(2 * math.pi * (xx + off) / (bw / 2.5))
            if first_pt:
                car.moveTo(xx, y)
                first_pt = False
            else:
                car.lineTo(xx, y)
            xx += step
        fade = QLinearGradient(x0, 0, w, 0)
        for path_, col, wid in ((path, QColor(T.ACCENT), 2.4), (car, QColor(T.ACCENT2), 2.0)):
            for width, alpha in ((wid * 3.2, 35), (wid, 255)):
                c = QColor(col)
                c.setAlpha(alpha)
                p.setPen(_pen(c, width))
                p.drawPath(path_)
        # left-to-right fade so traces emerge from the title area
        mask = QLinearGradient(x0 - 60, 0, x0 + 70, 0)
        base = QColor(T.PANEL)
        base.setAlpha(255)
        mask.setColorAt(0, base)
        c0 = QColor(base)
        c0.setAlpha(0)
        mask.setColorAt(1, c0)
        p.fillRect(QRectF(x0 - 60, 0, 130, h), mask)
        # labels
        p.setPen(QColor(T.MUTED))
        f = QFont(self.font())
        f.setPointSize(8)
        p.setFont(f)
        p.drawText(QPointF(x0 + 82, h * 0.18), "Manchester line code")
        p.setPen(QColor(T.ACCENT2))
        p.drawText(QPointF(x0 + 82, h * 0.66), "BPSK carrier")
        # title
        p.setPen(QColor(T.TEXT))
        f = QFont(self.font())
        f.setFamilies([T.DISPLAY_FONT, "Segoe UI", "DejaVu Sans"])
        f.setPointSize(26)
        f.setBold(True)
        p.setFont(f)
        p.drawText(QPointF(30, 62), self.title)
        f.setPointSize(10)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRectF(30, 76, w * 0.40 - 30, 80), Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, self.subtitle)
        # border
        p.setClipping(False)
        p.setPen(QPen(QColor(T.BORDER), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)


# ------------------------------------------------------------------ transitions
def fade_in(widget, ms=170):
    """Quick opacity fade; the effect is removed afterwards so normal painting stays fast."""
    eff = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.25)
    anim.setEndValue(1.0)
    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    anim.finished.connect(lambda: widget.setGraphicsEffect(None))
    anim.start()
    widget._fade_anim = anim


# ------------------------------------------------------------------ command palette
class CommandPalette(QDialog):
    """Ctrl+K quick jump: type to filter pages, templates and actions."""

    def __init__(self, parent, commands):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.commands = commands                      # list of (label, hint, callable)
        self.setModal(True)
        self.resize(560, 380)
        self.setStyleSheet(f"QDialog {{ background: {T.PANEL}; border: 1px solid {T.ACCENT}; border-radius: 12px; }}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 12)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Jump to a lab, open a template, run an action …")
        self.edit.textChanged.connect(self._filter)
        lay.addWidget(self.edit)
        self.lst = QListWidget()
        self.lst.itemActivated.connect(self._run)
        self.lst.itemClicked.connect(self._run)
        lay.addWidget(self.lst, 1)
        hint = QLabel("↑ ↓ select    Enter run    Esc close")
        hint.setObjectName("muted")
        lay.addWidget(hint)
        self._filter("")
        self.edit.setFocus()

    def _filter(self, text):
        self.lst.clear()
        t = text.lower().strip()
        for i, (label, hint, _fn) in enumerate(self.commands):
            if all(w in (label + " " + hint).lower() for w in t.split()):
                it = QListWidgetItem(f"{label}    ·    {hint}" if hint else label)
                it.setData(Qt.ItemDataRole.UserRole, i)
                self.lst.addItem(it)
        if self.lst.count():
            self.lst.setCurrentRow(0)

    def keyPressEvent(self, e):
        k = e.key()
        if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            r = self.lst.currentRow() + (1 if k == Qt.Key.Key_Down else -1)
            self.lst.setCurrentRow(max(0, min(self.lst.count() - 1, r)))
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.lst.currentItem():
                self._run(self.lst.currentItem())
        else:
            super().keyPressEvent(e)

    def _run(self, item):
        fn = self.commands[item.data(Qt.ItemDataRole.UserRole)][2]
        self.accept()
        fn()


# ------------------------------------------------------------------ animated buttons
_DARK_FILL = ("accent", "enter", "primary", "run", "seg")


class _ButtonFX(QWidget):
    """Transparent layer on top of a button: hover glow, press darkening and a click ripple.

    It never takes mouse input, so the button behaves exactly as before; it only paints.
    """

    def __init__(self, btn):
        super().__init__(btn)
        self.btn = btn
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.hover = 0.0
        self.down = 0.0
        self.ripple = 0.0
        self.origin = QPointF(0, 0)
        self._ah = QVariantAnimation(self)
        self._ah.setDuration(160)
        self._ah.valueChanged.connect(self._set_hover)
        self._ad = QVariantAnimation(self)
        self._ad.setDuration(90)
        self._ad.valueChanged.connect(self._set_down)
        self._ar = QVariantAnimation(self)
        self._ar.setDuration(520)
        self._ar.setStartValue(0.0)
        self._ar.setEndValue(1.0)
        self._ar.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._ar.valueChanged.connect(self._set_ripple)
        btn.installEventFilter(self)
        self.setGeometry(btn.rect())
        self.raise_()
        self.show()

    # -- state setters
    def _set_hover(self, v):
        self.hover = float(v)
        self.update()

    def _set_down(self, v):
        self.down = float(v)
        self.update()

    def _set_ripple(self, v):
        self.ripple = float(v)
        self.update()

    def _go(self, anim, end):
        anim.stop()
        anim.setStartValue(float(anim.currentValue() or 0.0))
        anim.setEndValue(end)
        anim.start()

    # -- follow the button
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.Type.Resize:
            self.setGeometry(self.btn.rect())
            self.raise_()
        elif t == QEvent.Type.Enter:
            self._go(self._ah, 1.0)
        elif t == QEvent.Type.Leave:
            self._go(self._ah, 0.0)
            self._go(self._ad, 0.0)
        elif t == QEvent.Type.MouseButtonPress and self.btn.isEnabled():
            self.origin = QPointF(ev.position())
            self._ar.stop()
            self._ar.start()
            self._go(self._ad, 1.0)
        elif t == QEvent.Type.MouseButtonRelease:
            self._go(self._ad, 0.0)
        elif t == QEvent.Type.EnabledChange and not self.btn.isEnabled():
            self.hover = self.down = self.ripple = 0.0
            self.update()
        return False

    def _radius(self):
        n = self.btn.objectName()
        return 9 if n == "nav" else 6 if n == "enter" else 6 if isinstance(self.btn, QToolButton) else 8

    def paintEvent(self, _):
        idle = self.hover <= 0.001 and self.down <= 0.001 and (self.ripple <= 0.001 or self.ripple >= 1.0)
        if not self.btn.isEnabled() or idle:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), self._radius(), self._radius())
        p.setClipPath(clip)
        name = self.btn.objectName()
        filled = name in _DARK_FILL or (name == "nav" and self.btn.isChecked()) or \
            (self.btn.isCheckable() and self.btn.isChecked())
        # hover glow: white sheen on filled buttons, soft blue tint on light ones
        c = QColor(255, 255, 255) if filled else QColor(T.ACCENT)
        c.setAlpha(int((34 if filled else 16) * self.hover))
        p.fillRect(QRectF(0, 0, w, h), c)
        # press darkening
        c = QColor(0, 0, 0)
        c.setAlpha(int(40 * self.down))
        p.fillRect(QRectF(0, 0, w, h), c)
        # ripple from the click point
        if 0.0 < self.ripple < 1.0:
            far = max(math.hypot(self.origin.x(), self.origin.y()), math.hypot(w - self.origin.x(), self.origin.y()),
                      math.hypot(self.origin.x(), h - self.origin.y()), math.hypot(w - self.origin.x(), h - self.origin.y()))
            rad = far * self.ripple
            rc = QColor(255, 255, 255) if filled else QColor(T.ACCENT)
            rc.setAlpha(int((120 if filled else 70) * (1.0 - self.ripple)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(rc)
            p.drawEllipse(self.origin, rad, rad)


class _ButtonInstaller(QObject):
    """Application-wide filter: the first time any push / tool button is shown it gets its animation layer."""

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.Show and isinstance(obj, (QPushButton, QToolButton)):
            if obj.findChild(_ButtonFX, options=Qt.FindChildOption.FindDirectChildrenOnly) is None:
                _ButtonFX(obj)
        return False


def install_button_animations(app):
    """Give every button in the program hover glow, press feedback and a click ripple."""
    inst = _ButtonInstaller(app)
    app.installEventFilter(inst)
    app._button_fx = inst
    return inst
