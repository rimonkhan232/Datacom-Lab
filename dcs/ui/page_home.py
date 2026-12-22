"""Home page: big headline, live signal chain, animated counters, lab cards, fold-out course map and viva demo."""
import math

from PyQt6.QtCore import (Qt, QTimer, QRectF, QPointF, QEasingCurve, QVariantAnimation, QPropertyAnimation, pyqtSignal)
from PyQt6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QPainterPath
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton, QFrame,
                             QTableWidget, QTableWidgetItem, QHeaderView, QScrollArea, QSizePolicy)

from ..core import linecode, errorctl, modulation
from . import theme as T
from ..codelab import templates as _tp


def _font(px, bold=True):
    f = QFont()
    f.setFamilies([T.DISPLAY_FONT, "Segoe UI", "DejaVu Sans"])
    f.setPixelSize(int(px))
    f.setBold(bold)
    return f


# (nav index, big label, title, one-line tagline, fill colour, long tooltip)
LABS = [
    (1, "1", "A/D Conversion", "Sample, quantize and encode a signal.", T.ACCENT,
     "Sampling, Nyquist and aliasing, quantization with SQNR, PCM code words (binary/Gray), delta & adaptive delta "
     "modulation, PAM / PWM / PPM."),
    (2, "2", "Digital Link Lab", "Frame, protect and send bits down a noisy line.", T.GOOD,
     "Text -> framing (bit / character stuffing, byte count) -> CRC / Hamming / parity -> 8 line codes -> noisy "
     "channel -> decode. Errors injected on demand."),
    (3, "3", "Modulation Lab", "ASK to 16-QAM with constellations and BER curves.", T.PINK,
     "ASK, BFSK, BPSK, QPSK, 8-PSK and 16-QAM: carrier waveforms, constellations with noise, spectrum and Monte-Carlo "
     "BER curves checked against theory."),
    (4, "4", "Multiplexing Lab", "TDM and FDM, from frames to spectrum.", T.WARN,
     "Synchronous and statistical TDM with frame views and link-rate maths; FDM with carrier plan, spectrum and "
     "demultiplexing back to the original messages."),
    (5, "5", "Network Designer", "Subnet, wire, VLAN and ping a virtual network.", T.ACCENT2,
     "VLSM planner, drag-and-drop topology, cable rules, VLANs with 802.1Q trunks, router-on-a-stick, ARP / ICMP / "
     "traceroute, Wireshark-style capture and fault diagnosis."),
    (6, "6", "Protocol Lab", "Bit-exact Ethernet, IP and UDP frames.", T.VIOLET,
     "Ethernet II / 802.1Q / IPv4 / UDP / ICMP and HDLC frames with the real CRC-32, IP and UDP checksums. Flip bits "
     "and watch which layer detects the damage."),
    (7, "7", "Code Lab", "Write C or Python and check it against the engine.", "#0ea5e9",
     "A built-in editor that compiles and runs your C (gcc / clang / zig) and Python programs. Starter code for CRC, "
     "Hamming, stuffing, VLSM, BER - verified against the engine."),
    (-1, "Ctrl+K", "Quick jump", "Go to any lab, template or action.", "#64748b",
     "Opens the command palette: type to jump to a lab, open a code template or run an action."),
]

MAP = [
    ("Bit and character stuffing / de-stuffing", "Exp 1-2", "Digital Link Lab → Frames, Working"),
    ("Line encoding: NRZ-L, NRZ-I, Manchester, Differential Manchester, AMI, Pseudo-ternary", "Exp 2-6",
     "Digital Link Lab → Waveforms, Line codes (+ B8ZS, HDB3)"),
    ("Error detection and correction: CRC", "Exp 7", "Digital Link Lab → Working (long division), Showdown"),
    ("Error detection and correction: Hamming code and parity", "Exp 8", "Digital Link Lab → Hamming, parity, 2-D parity, checksum"),
    ("Packet capture and data-link protocol analysis (Wireshark)", "Exp 9", "Network Designer → Packet capture"),
    ("Network topology analysis and IPv4 subnetting (Packet Tracer)", "Exp 10-11", "Network Designer → Topology, VLSM Planner"),
    ("VLSM and VLAN configuration", "Exp 12", "Network Designer → VLSM Planner, switch & router dialogs"),
    ("Straight-through and crossover cables", "Exp 13", "Network Designer → Cable tool (wrong cable = link down)"),
    ("Ethernet frame format, IPv4 / UDP / ICMP headers, checksums, FCS", "Exp 9-11", "Protocol Lab → Frame anatomy, Corrupt and verify"),
    ("Implementing CRC, stuffing, Hamming, VLSM in C", "Programming", "Code Lab → templates + Verify against the engine"),
    ("Analog-to-digital conversion, sampling, quantization, pulse modulation", "CO1", "A/D Conversion Lab"),
    ("Digital modulation, multiplexing, OSI/TCP-IP, Ethernet", "Course description", "Modulation Lab, Multiplexing Lab, Network Designer"),
]




class SignalChain(QWidget):
    """Three scrolling lanes: bits -> Manchester line code -> BPSK carrier."""
    BITS = [1, 0, 1, 1, 0, 0, 1, 0, 1, 0, 0, 1, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0, 0]

    def __init__(self):
        super().__init__()
        self.setMinimumSize(380, 240)
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(25)
        self.timer.timeout.connect(self._tick)

    def showEvent(self, e):
        self.timer.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.stop()
        super().hideEvent(e)

    def _tick(self):
        self.phase += 1.6
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        n, bw = len(self.BITS), 38.0
        off = self.phase % (bw * n)
        x0 = 96.0
        first = int(off // bw) - 1
        count = int((w - x0) / bw) + 3
        lanes = ((h * 0.17, "bits", T.TEXT), (h * 0.50, "line code", T.ACCENT), (h * 0.83, "carrier", T.ACCENT2))
        p.setClipRect(QRectF(x0, 0, w - x0, h))
        # bit boundaries
        p.setPen(QPen(QColor(30, 60, 120, 22), 1))
        for k in range(first, first + count + 1):
            x = x0 + k * bw - off
            p.drawLine(QPointF(x, 6), QPointF(x, h - 6))
        # lane 1: bits as digits
        p.setFont(_font(20))
        p.setPen(QColor(T.TEXT))
        for k in range(first, first + count + 1):
            x = x0 + k * bw - off
            p.drawText(QRectF(x, lanes[0][0] - 16, bw, 32), Qt.AlignmentFlag.AlignCenter, str(self.BITS[k % n]))
        # lane 2: Manchester
        path = QPainterPath()
        hi, lo = lanes[1][0] - 15, lanes[1][0] + 15
        started = False
        for k in range(first, first + count + 1):
            b = self.BITS[k % n]
            xs = x0 + k * bw - off
            a, c = (lo, hi) if b else (hi, lo)
            for x, y in ((xs, a), (xs + bw / 2, a), (xs + bw / 2, c), (xs + bw, c)):
                if not started:
                    path.moveTo(x, y)
                    started = True
                else:
                    path.lineTo(x, y)
        # lane 3: BPSK
        car = QPainterPath()
        cy, amp = lanes[2][0], 15
        xx, first_pt = x0, True
        while xx < w:
            k = int((xx - x0 + off) // bw)
            sign = 1 if self.BITS[k % n] else -1
            y = cy - sign * amp * math.sin(2 * math.pi * (xx - x0 + off) / (bw / 3.0))
            if first_pt:
                car.moveTo(xx, y)
                first_pt = False
            else:
                car.lineTo(xx, y)
            xx += 2.0
        for pth, col in ((path, T.ACCENT), (car, T.ACCENT2)):
            for width, alpha in ((9, 36), (3, 255)):
                c = QColor(col)
                c.setAlpha(alpha)
                pen = QPen(c, width)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(pth)
        # lane labels (not clipped)
        p.setClipping(False)
        p.setFont(_font(12))
        for y, label, col in lanes:
            p.setBrush(QColor(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(10, y), 4, 4)
            p.setPen(QColor(T.MUTED))
            p.drawText(QPointF(22, y + 4), label)


class LabCard(QWidget):
    """Big clickable card. Hover floods it with the lab's colour; entrance is staggered by the page."""
    clicked = pyqtSignal()

    def __init__(self, big, title, tagline, color, tip):
        super().__init__()
        self.big, self.title, self.tagline, self.color = big, title, tagline, QColor(color)
        self.setToolTip(tip)
        self.setMinimumHeight(192)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.hover = 0.0
        self.reveal = 0.0
        self._ah = QVariantAnimation(self)
        self._ah.setDuration(230)
        self._ah.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._ah.valueChanged.connect(self._set_hover)
        self._ar = QVariantAnimation(self)
        self._ar.setDuration(520)
        self._ar.setStartValue(0.0)
        self._ar.setEndValue(1.0)
        self._ar.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._ar.valueChanged.connect(self._set_reveal)

    def play_entrance(self, delay_ms):
        self.reveal = 0.0
        self.update()
        QTimer.singleShot(delay_ms, self._ar.start)

    def _set_hover(self, v):
        self.hover = float(v)
        self.update()

    def _set_reveal(self, v):
        self.reveal = float(v)
        self.update()

    def _go(self, end):
        self._ah.stop()
        self._ah.setStartValue(float(self._ah.currentValue() or 0.0))
        self._ah.setEndValue(end)
        self._ah.start()

    def enterEvent(self, e):
        self._go(1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        if not self.hasFocus():
            self._go(0.0)
        super().leaveEvent(e)

    def focusInEvent(self, e):
        self._go(1.0)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._go(0.0)
        super().focusOutEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setOpacity(self.reveal)
        p.translate(0, (1.0 - self.reveal) * 26)
        r = QRectF(1, 1, w - 2, h - 2)
        shape = QPainterPath()
        shape.addRoundedRect(r, 10, 10)
        p.fillPath(shape, QColor(T.PANEL))
        p.save()
        p.setClipPath(shape)
        fill_h = h * self.hover
        p.fillRect(QRectF(0, h - fill_h, w, fill_h), self.color)          # colour floods up from the bottom
        p.fillRect(QRectF(0, 0, w, 5), self.color)                         # resting colour edge
        p.restore()
        p.setPen(QPen(self.color if self.hover > 0.01 else QColor(T.BORDER), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(shape)

        dark = QColor(T.ON_ACCENT)
        mix = self.hover
        def blend(a, b):
            return QColor(int(a.red() + (b.red() - a.red()) * mix), int(a.green() + (b.green() - a.green()) * mix),
                          int(a.blue() + (b.blue() - a.blue()) * mix))
        pad = 20
        # big label
        p.setFont(_font(44 if len(self.big) == 1 else 30))
        p.setPen(blend(self.color, dark))
        p.drawText(QPointF(pad, 66), self.big)
        # title
        p.setFont(_font(19))
        p.setPen(blend(QColor(T.TEXT), dark))
        p.drawText(QPointF(pad, 102), self.title)
        # tagline
        p.setFont(_font(13, bold=False))
        p.setPen(blend(QColor(T.MUTED), dark))
        p.drawText(QRectF(pad, 112, w - 2 * pad - 36, 56), Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   self.tagline)
        # arrow slides right on hover
        p.setFont(_font(26))
        p.setPen(blend(QColor(T.MUTED), dark))
        p.drawText(QPointF(w - 46 + 8 * self.hover, h - 18), "\u2192")


class Counter(QWidget):
    """Big number that counts up once, with a caption."""

    def __init__(self, target, caption, color):
        super().__init__()
        self.target, self.color, self.shown = target, QColor(color), 0
        self.caption = caption
        self.setFixedHeight(84)
        self.setMinimumWidth(140)
        self.anim = QVariantAnimation(self)
        self.anim.setDuration(1100)
        self.anim.setStartValue(0)
        self.anim.setEndValue(target)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.anim.valueChanged.connect(self._set)

    def _set(self, v):
        self.shown = int(v)
        self.update()

    def play(self, delay_ms=0):
        self.shown = 0
        QTimer.singleShot(delay_ms, self.anim.start)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(_font(46))
        p.setPen(self.color)
        p.drawText(QPointF(0, 50), str(self.shown))
        p.setFont(_font(12, bold=False))
        p.setPen(QColor(T.MUTED))
        p.drawText(QPointF(2, 74), self.caption)


class Fold(QWidget):
    """Section with a big toggle header; the body slides open and closed."""

    def __init__(self, title, body, hint=""):
        super().__init__()
        self.body = body
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.head = QPushButton()
        self.head.setObjectName("fold")
        self.head.setCheckable(True)
        self.head.setCursor(Qt.CursorShape.PointingHandCursor)
        self._title, self._hint = title, hint
        self.head.toggled.connect(self._toggle)
        self._label()
        lay.addWidget(self.head)
        self.holder = QWidget()
        hl = QVBoxLayout(self.holder)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(body)
        self.holder.setMaximumHeight(0)
        lay.addWidget(self.holder)
        self.anim = QPropertyAnimation(self.holder, b"maximumHeight", self)
        self.anim.setDuration(320)
        self.anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def _label(self):
        arrow = "\u25be" if self.head.isChecked() else "\u25b8"
        hint = "      " + self._hint if self._hint else ""
        self.head.setText(f"{arrow}   {self._title}{hint}")

    def _toggle(self, on):
        self._label()
        self.anim.stop()
        self.anim.setStartValue(self.holder.maximumHeight())
        self.anim.setEndValue(self.body.sizeHint().height() + 8 if on else 0)
        self.anim.start()


class HomePage(QWidget):
    TITLE = "DataComm Studio"

    def __init__(self):
        super().__init__()
        self.nav = lambda i: None
        self.open_palette = lambda: None
        self._played = False
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        outer.addWidget(sa)
        inner = QWidget()
        sa.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(40, 32, 40, 40)
        lay.setSpacing(28)

        # ------------------------------------------------------------ hero
        hero = QHBoxLayout()
        hero.setSpacing(30)
        left = QVBoxLayout()
        left.setSpacing(14)
        self.headline = QLabel("See every\nbit travel.")
        self.headline.setStyleSheet(f"font-family:'{T.DISPLAY_FONT}','Segoe UI'; font-size: 58px; font-weight: 800; "
                                    f"color: {T.TEXT};")
        self.sub = QLabel("Seven hands-on labs for CSE 312. Build a link, break it, and watch each layer react.")
        self.sub.setWordWrap(True)
        self.sub.setStyleSheet(f"font-size: 15px; color: {T.MUTED};")
        self.sub.setMaximumWidth(460)
        row = QHBoxLayout()
        row.setSpacing(12)
        start = QPushButton("Start with the Link Lab")
        start.setObjectName("enter")
        start.setCursor(Qt.CursorShape.PointingHandCursor)
        start.clicked.connect(lambda: self.nav(2))
        qj = QPushButton("Quick jump   Ctrl+K")
        qj.setCursor(Qt.CursorShape.PointingHandCursor)
        qj.clicked.connect(lambda: self.open_palette())
        row.addWidget(start)
        row.addWidget(qj)
        row.addStretch(1)
        left.addStretch(1)
        left.addWidget(self.headline)
        left.addWidget(self.sub)
        left.addSpacing(6)
        left.addLayout(row)
        left.addStretch(1)
        hero.addLayout(left, 5)
        self.chain = SignalChain()
        hero.addWidget(self.chain, 6)
        lay.addLayout(hero)

        # -------------------------------------------------------- counters
        self.counters = []
        crow = QHBoxLayout()
        crow.setSpacing(28)
        for target, cap, col in ((len(linecode.SCHEMES), "line codes", T.ACCENT),
                                 (len(errorctl.SCHEMES) - 1, "error-control schemes", T.GOOD),
                                 (len(modulation.SCHEMES), "modulation schemes", T.PINK),
                                 (7, "interactive labs", T.ACCENT2),
                                 (len(_tp.TEMPLATES), "C / Python templates", T.WARN)):
            c = Counter(target, cap, col)
            self.counters.append(c)
            crow.addWidget(c)
        crow.addStretch(1)
        lay.addLayout(crow)

        # ----------------------------------------------------------- cards
        grid = QGridLayout()
        grid.setSpacing(16)
        self.cards = []
        for i, (idx, big, title, tag, col, tip) in enumerate(LABS):
            c = LabCard(big, title, tag, col, tip)
            if idx >= 0:
                c.clicked.connect(lambda k=idx: self.nav(k))
            else:
                c.clicked.connect(lambda: self.open_palette())
            self.cards.append(c)
            grid.addWidget(c, i // 4, i % 4)
        for col_i in range(4):
            grid.setColumnStretch(col_i, 1)
        lay.addLayout(grid)

        # -------------------------------------------------------- fold-outs
        lay.addWidget(Fold("Course map", self._map_table(), "where each lab experiment lives"))
        lay.addWidget(Fold("8-minute viva demo", self._demo_steps(), "a suggested running order"))
        lay.addWidget(Fold("Keyboard shortcuts", self._keys()))
        lay.addStretch(1)

    # ------------------------------------------------------------ builders
    def _map_table(self):
        t = QTableWidget(len(MAP), 3)
        t.setHorizontalHeaderLabels(["Course topic (from the lab outline)", "Reference", "In DataComm Studio"])
        hh = t.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        t.verticalHeader().setVisible(False)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        t.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        t.setWordWrap(True)
        for r, row in enumerate(MAP):
            for c, v in enumerate(row):
                it = QTableWidgetItem(v)
                if c == 2:
                    it.setForeground(QColor(T.ACCENT))
                t.setItem(r, c, it)
        t.resizeRowsToContents()
        t.setFixedHeight(sum(t.rowHeight(i) for i in range(t.rowCount())) + t.horizontalHeader().height() + 6)
        return t

    def _demo_steps(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        steps = [
            "Link Lab: send \u201cHello~}!\u201d with bit stuffing + CRC-8 + Manchester. Show flags and stuffed bits on the waveform.",
            "Inject one bit error (preset \u201c1-bit error\u201d): CRC detects it. Switch to Hamming: the same error is corrected.",
            "Switch to AMI, then B8ZS/HDB3 with a long run of zeros (Line codes tab) to show why scrambling exists.",
            "Showdown tab: burst error vs every scheme - parity misses bursts, CRC does not.",
            "Modulation Lab: QPSK constellation at low Eb/N0, then the BER curves against theory.",
            "Network Designer: build a topology from a VLSM plan, ping across VLANs, break a cable and read the diagnosis.",
            "Protocol Lab: build a UDP frame, flip one bit and see the CRC-32 FCS reject it; then let a \u201cfaulty switch\u201d recompute the FCS and watch the IP checksum catch it.",
            "Code Lab: open the CRC-8 template, press F5, and show the green PASS when your C output matches the engine.",
        ]
        for i, s in enumerate(steps, 1):
            lab = QLabel(f"<b style='color:{T.ACCENT}'>{i}</b>&nbsp;&nbsp;{s}")
            lab.setWordWrap(True)
            l.addWidget(lab)
        return w

    def _keys(self):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(0, 0, 0, 0)
        keys = [("Ctrl+K", "quick jump to any lab, template or action"), ("Ctrl+0 \u2026 7", "switch labs"),
                ("F5", "compile and run in the Code Lab"), ("Shift+F5", "stop a running program"),
                ("Ctrl+/", "comment / uncomment in the editor")]
        for k, d in keys:
            lab = QLabel(f"<b style='color:{T.ACCENT}'>{k}</b>&nbsp;&nbsp;<span style='color:{T.MUTED}'>{d}</span>")
            l.addWidget(lab)
        return w

    # --------------------------------------------------------------- hooks
    def showEvent(self, e):
        super().showEvent(e)
        if not self._played:
            self._played = True
            for i, c in enumerate(self.cards):
                c.play_entrance(120 + i * 70)
            for i, c in enumerate(self.counters):
                c.play(250 + i * 90)

    def set_navigator(self, fn):
        self.nav = fn

    def set_palette_opener(self, fn):
        self.open_palette = fn
