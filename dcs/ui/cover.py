"""Cover screen ("DATA COM LAB") and the full-window wipe used to move between the cover and the program."""
import math

from PyQt6.QtCore import Qt, QTimer, QRectF, QPointF, QEasingCurve, QVariantAnimation, pyqtSignal
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QPainterPath, QKeySequence, QShortcut
from PyQt6.QtWidgets import QWidget, QPushButton

from . import theme as T

TITLE = "DATA COM LAB"
SUBTITLE = "CSE 312  ·  Data Communication Lab Suite"
BITS = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 1, 1, 0, 0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 1, 1]


def _display_font(px, bold=True):
    f = QFont()
    f.setFamilies([T.DISPLAY_FONT, "Segoe UI", "DejaVu Sans"])
    f.setPixelSize(max(8, int(px)))
    f.setBold(bold)
    return f


class CoverPage(QWidget):
    """Big type, one scrolling bit stream, one button."""
    enterRequested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setObjectName("coverPage")
        self.phase = 0.0
        self.intro = 0.0
        self.btn = QPushButton("Enter the lab", self)
        self.btn.setObjectName("enter")
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Enter  (or press Enter)")
        self.btn.clicked.connect(self.enterRequested.emit)
        self.btn.adjustSize()
        for key in ("Return", "Enter", "Space"):
            QShortcut(QKeySequence(key), self, activated=self.btn.click,
                      context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)
        self._intro = QVariantAnimation(self)
        self._intro.setDuration(900)
        self._intro.setStartValue(0.0)
        self._intro.setEndValue(1.0)
        self._intro.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._intro.valueChanged.connect(self._set_intro)

    def _set_intro(self, v):
        self.intro = float(v)

    def showEvent(self, e):
        self.timer.start()
        self._intro.stop()
        self._intro.start()
        self.btn.setFocus()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _tick(self):
        self.phase += 2.2
        self.update()

    def _left(self):
        return max(56, int(self.width() * 0.07))

    def resizeEvent(self, e):
        self.btn.adjustSize()
        self.btn.move(self._left(), int(self.height() * 0.60))
        super().resizeEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(T.BG))
        left = self._left()
        self._paint_wave(p, w, h)

        # title: shrink until it fits, then rise into place
        px = h * 0.22
        f = _display_font(px)
        while QFontMetrics(f).horizontalAdvance(TITLE) > w - 2 * left and px > 24:
            px -= 4
            f = _display_font(px)
        fm = QFontMetrics(f)
        tw = fm.horizontalAdvance(TITLE)
        base_y = h * 0.37
        p.save()
        p.setOpacity(min(1.0, self.intro * 1.4))
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QPointF(left, base_y + (1.0 - self.intro) * 36), TITLE)
        p.restore()

        # accent bar draws in under the title
        bar_h = max(8, int(px * 0.09))
        p.fillRect(QRectF(left, base_y + px * 0.12, tw * self.intro, bar_h), QColor(T.ACCENT))

        # subtitle
        p.save()
        p.setOpacity(max(0.0, (self.intro - 0.35) / 0.65))
        p.setFont(_display_font(max(13, h * 0.026), bold=False))
        p.setPen(QColor(T.MUTED))
        p.drawText(QPointF(left, base_y + px * 0.12 + bar_h + max(30, h * 0.06)), SUBTITLE)
        p.restore()

        # pulse ring behind the button
        b = self.btn.geometry()
        t = (self.phase % 90.0) / 90.0
        ring = QColor(T.ACCENT)
        ring.setAlpha(int(150 * (1.0 - t)))
        p.setPen(QPen(ring, 3))
        p.setBrush(Qt.BrushStyle.NoBrush)
        grow = 6 + 22 * t
        p.drawRoundedRect(QRectF(b).adjusted(-grow, -grow, grow, grow), 6 + grow, 6 + grow)
        # hint
        p.setFont(_display_font(13, bold=False))
        p.setPen(QColor(T.MUTED))
        p.drawText(QPointF(b.right() + 36, b.center().y() + 5), "or press Enter")

    def _paint_wave(self, p, w, h):
        """A bit stream scrolling right-to-left as an NRZ waveform, each bit labelled below."""
        bw = 72.0
        n = len(BITS)
        off = self.phase % (bw * n)
        hi, lo = h * 0.80, h * 0.90
        first = int(off // bw) - 1
        count = int(w / bw) + 3
        path = QPainterPath()
        started = False
        prev = None
        for k in range(first, first + count + 1):
            b = BITS[k % n]
            x = k * bw - off
            y = hi if b else lo
            if not started:
                path.moveTo(x, y)
                started = True
            elif prev != y:
                path.lineTo(x, prev)
                path.lineTo(x, y)
            path.lineTo(x + bw, y)
            prev = y
        # soft underlay then the sharp line
        for width, alpha in ((12, 40), (4, 255)):
            c = QColor(T.ACCENT)
            c.setAlpha(alpha)
            pen = QPen(c, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        # bit labels and boundaries
        p.setFont(_display_font(14, bold=True))
        for k in range(first, first + count + 1):
            x = k * bw - off
            p.setPen(QPen(QColor(30, 60, 120, 22), 1))
            p.drawLine(QPointF(x, h * 0.74), QPointF(x, h * 0.97))
            p.setPen(QColor(T.MUTED))
            p.drawText(QRectF(x, h * 0.925, bw, 24), Qt.AlignmentFlag.AlignCenter, str(BITS[k % n]))

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.btn.click()
        else:
            super().keyPressEvent(e)


class WipeOverlay(QWidget):
    """Accent-coloured curtain that sweeps across its parent. `switch` runs while the screen is fully covered."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.x0, self.x1 = 0.0, 0.0
        self.label = ""
        self._switch = None
        self._switched = False
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(720)
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.setEasingCurve(QEasingCurve.Type.Linear)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._done)
        self.hide()

    @staticmethod
    def _ease(t):
        t = max(0.0, min(1.0, t))
        return 4 * t * t * t if t < 0.5 else 1 - math.pow(-2 * t + 2, 3) / 2

    def start(self, switch, label=""):
        if self.anim.state() == QVariantAnimation.State.Running:
            return
        self._switch, self._switched, self.label = switch, False, label
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.x0 = self.x1 = 0.0
        self.show()
        self.anim.start()

    def _step(self, v):
        v = float(v)
        w = self.width()
        self.x1 = w * self._ease(v * 2.0)                 # leading edge covers the screen
        self.x0 = w * self._ease(v * 2.0 - 1.0)           # trailing edge uncovers the new screen
        if v >= 0.5 and not self._switched:
            self._switched = True
            if self._switch:
                self._switch()
        self.update()

    def _done(self):
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        h = self.height()
        p.fillRect(QRectF(self.x0, 0, self.x1 - self.x0, h), QColor(T.ACCENT))
        if self.label and self.x1 - self.x0 > 4:
            p.setClipRect(QRectF(self.x0, 0, self.x1 - self.x0, h))
            p.setPen(QColor(T.ON_ACCENT))
            p.setFont(_display_font(h * 0.12))
            p.drawText(QRectF(0, 0, self.width(), h), Qt.AlignmentFlag.AlignCenter, self.label)
