"""Lab 5 - Network designer: VLSM planner, topology canvas, VLAN/router simulation, packet capture."""
import csv
import json
import math
from PyQt6.QtCore import Qt, QTimer, QPointF, QRectF, QVariantAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QPen, QBrush, QPainterPath, QFont, QPainter, QTransform
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QPushButton, QLabel, QGraphicsView,
                             QGraphicsScene, QButtonGroup, QComboBox, QTableWidget, QTableWidgetItem, QHeaderView,
                             QSplitter, QPlainTextEdit, QLineEdit, QDialog, QFormLayout, QMessageBox, QFileDialog,
                             QMenu, QCheckBox, QSpinBox, QTextEdit, QInputDialog, QApplication)

from ..net.engine import Network, sample_network, topology_from_plan
from ..net.vlsm import vlsm_plan
from ..net.decode import decode_frame, proto_of
from ..net.report import build_report, device_config
from ..store import get_store
from . import theme as T
from .library import LibraryDialog
from .net_dialogs import open_config
from .widgets import LabeledSlider, h2, muted

KIND_COL = {"pc": (T.ACCENT, "#e8f0ff"), "switch": (T.GOOD, "#e4f7ee"), "router": (T.WARN, "#fff1e0")}
LED_POS = {"pc": (31, -23), "switch": (46, -17), "router": (30, -20)}
STEPS = 20                      # frames a packet takes to cross one cable
DELAYS = {1: 60, 2: 40, 3: 24, 4: 14, 5: 6}

GUIDE = """<b>Quick guide</b><br>
1. Choose PC / Switch / Router and click the canvas to place devices.<br>
2. Choose <b>Cable</b>, then click two devices. <i>Auto</i> picks the correct cable; pick Straight-through or
Crossover to practise the cable rules (wrong cable = red dashed link, link DOWN).<br>
3. Double-click a device to configure IPs, VLAN ports/trunks, router sub-interfaces and static routes.<br>
4. <b>Ping / Traceroute / Diagnose</b>: packets are animated and logged in the capture table; click a row for
decoded headers. Failed tests explain why.<br>
5. Right-click for more options; Delete removes the selection; drag to move devices."""


def _pen(color, w=2, dash=False):
    p = QPen(QColor(color), w)
    p.setCapStyle(Qt.PenCapStyle.RoundCap)
    if dash:
        p.setStyle(Qt.PenStyle.DashLine)
    return p


class TopoView(QGraphicsView):
    """Canvas with a dot grid, a soft hover glow and a 30 fps clock that drives the idle animations."""

    def __init__(self, page):
        super().__init__()
        self.page = page
        self.sc = QGraphicsScene(self)
        self.sc.setSceneRect(0, 0, 1000, 500)
        self.setScene(self.sc)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setBackgroundBrush(QBrush(QColor(T.FIELD)))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.drag = None
        self.phase = 0.0
        self.hover_dev = None
        self.hover_amt = 0.0
        self.clock = QTimer(self)
        self.clock.setInterval(33)
        self.clock.timeout.connect(self._tick)

    def showEvent(self, e):
        self.clock.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.clock.stop()
        super().hideEvent(e)

    def _tick(self):
        self.phase += 1.0
        target = 1.0 if self.hover_dev else 0.0
        self.hover_amt += (target - self.hover_amt) * 0.3
        self.page.fx_tick(self.phase)
        if self.hover_amt > 0.01:
            self.viewport().update()

    def drawBackground(self, p, rect):
        super().drawBackground(p, rect)
        p.setPen(QPen(QColor(100, 125, 180, 120), 1.8))
        step = 26
        x0 = int(rect.left() // step) * step
        y0 = int(rect.top() // step) * step
        y = y0
        while y < rect.bottom():
            x = x0
            while x < rect.right():
                p.drawPoint(QPointF(x, y))
                x += step
            y += step

    def drawForeground(self, p, rect):
        d = self.page.net.devices.get(self.hover_dev) if self.hover_dev else None
        if d is None or self.hover_amt < 0.02:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        glow = QColor(T.ACCENT)
        glow.setAlpha(int(34 * self.hover_amt))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        r = 52 + 4 * self.hover_amt
        p.drawEllipse(QPointF(d.x, d.y + 4), r, r * 0.82)
        ring = QColor(T.ACCENT)
        ring.setAlpha(int(110 * self.hover_amt))
        p.setPen(QPen(ring, 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(d.x, d.y + 4), r, r * 0.82)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w, h = self.viewport().width(), self.viewport().height()
        self.sc.setSceneRect(0, 0, max(w, 200), max(h, 200))

    # ---- hit testing
    def hit(self, pos):
        pt = self.mapToScene(pos)
        items = self.sc.items(QRectF(pt.x() - 3, pt.y() - 3, 6, 6))
        for kind in ("dev", "link"):
            for it in items:
                d = it.data(0)
                if d and d[0] == kind:
                    return d
        return None

    def mousePressEvent(self, e):
        self.setFocus()
        pt = self.mapToScene(e.position().toPoint())
        hit = self.hit(e.position().toPoint())
        if e.button() == Qt.MouseButton.RightButton:
            return self.page.context_menu(hit, e.globalPosition().toPoint())
        self.page.stop_anim()
        self.page.canvas_click(hit, pt)
        if self.page.mode == "select" and hit and hit[0] == "dev":
            d = self.page.net.devices[hit[1]]
            self.drag = (d, pt.x() - d.x, pt.y() - d.y)

    def mouseMoveEvent(self, e):
        if not self.drag:
            h = self.hit(e.position().toPoint())
            name = h[1] if (h and h[0] == "dev") else None
            if name != self.hover_dev:
                self.hover_dev = name
                if self.page.mode == "select":
                    self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
        if self.drag and self.page.mode == "select":
            d, ox, oy = self.drag
            pt = self.mapToScene(e.position().toPoint())
            d.x = max(45, min(self.sc.sceneRect().width() - 45, pt.x() - ox))
            d.y = max(45, min(self.sc.sceneRect().height() - 60, pt.y() - oy))
            self.page.draw()

    def mouseReleaseEvent(self, e):
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        hit = self.hit(e.position().toPoint())
        if self.page.mode == "select" and hit and hit[0] == "dev":
            open_config(self.page, self.page.net.devices[hit[1]])

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Delete:
            self.page.delete_selected()
        elif e.key() == Qt.Key.Key_Escape:
            self.page.set_mode("select")
        else:
            super().keyPressEvent(e)


class NetworkPage(QWidget):
    TITLE = "Network Designer - VLSM, VLAN, routing, ARP/ICMP, packet capture"

    def __init__(self):
        super().__init__()
        self.net = Network()
        self.mode = "select"
        self.link_from = None
        self.sel = None
        self.anim_q = []
        self.anim_item = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._tick)
        self.step_timer = QTimer(self)
        self.step_timer.setSingleShot(True)
        self.step_timer.timeout.connect(self._step)
        self.plan_rows, self.last_plan = [], None
        self.path = None
        self.fx_flow, self.fx_dash, self.fx_led = [], [], []
        self.dev_items, self.link_items = {}, {}
        self._intro_anim = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self._build_topology()
        self._build_vlsm()
        self.set_mode("select")
        self._last_saved = None
        if not self._restore_last():
            self.load_demo()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(10000)
        self.autosave_timer.timeout.connect(self._autosave)
        self.autosave_timer.start()
        app = QApplication.instance()
        if app:
            app.aboutToQuit.connect(self._autosave)

    # ================================================================== topology tab
    def _build_topology(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        bar2 = QHBoxLayout()
        bar2.setSpacing(6)
        self.group = QButtonGroup(self)
        self.tool = {}
        for key, text in (("select", "Select / Move"), ("pc", "+ PC"), ("switch", "+ Switch"), ("router", "+ Router"),
                          ("link", "Cable")):
            b = QPushButton(text)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, k=key: self.set_mode(k))
            self.group.addButton(b)
            self.tool[key] = b
            bar.addWidget(b)
        self.cable = QComboBox()
        self.cable.addItems(["Auto (correct)", "Straight-through", "Crossover"])
        bar.addWidget(self.cable)
        bar.addSpacing(14)
        for text, act in (("Ping", "ping"), ("Traceroute", "trace"), ("Diagnose", "diag")):
            b = QPushButton(text)
            b.setObjectName("primary")
            b.clicked.connect(lambda _, a=act: self.test_dialog(a))
            bar.addWidget(b)
        bar.addStretch(1)
        for text, fn in (("Load demo network", self.load_demo), ("Delete selected", self.delete_selected),
                         ("Clear all", self.new_project), ("Save to library", self.save_library),
                         ("Library", self.open_library), ("Save file", self.save_project),
                         ("Open file", self.open_project), ("Export report (HTML)", self.export_report),
                         ("Quick guide", self.show_guide)):
            b = QPushButton(text)
            b.clicked.connect(lambda _, f=fn: f())
            bar2.addWidget(b)
        bar2.addStretch(1)
        lay.addLayout(bar)
        lay.addLayout(bar2)

        split = QSplitter(Qt.Orientation.Vertical)
        self.view = TopoView(self)
        split.addWidget(self.view)
        bottom = QTabWidget()
        cap = QWidget()
        cl = QVBoxLayout(cap)
        cl.setContentsMargins(6, 6, 6, 6)
        fr = QHBoxLayout()
        self.fkind = QComboBox()
        self.fkind.addItems(["All", "ARP", "ICMP", "VLAN-tagged", "Drops only"])
        self.ftext = QLineEdit()
        self.ftext.setPlaceholderText("filter text (device, IP, MAC...)")
        self.fkind.currentIndexChanged.connect(self.refresh_capture)
        self.ftext.textChanged.connect(self.refresh_capture)
        clr = QPushButton("Clear capture")
        clr.clicked.connect(self.clear_capture)
        self.animate_on = QCheckBox("Animate")
        self.animate_on.setChecked(True)
        self.speed = LabeledSlider("Speed", 1, 5, 3, 1, "{:g}")
        self.speed.setMaximumWidth(150)
        stop = QPushButton("Stop")
        stop.clicked.connect(self.stop_anim)
        self.count = QLabel("")
        self.count.setObjectName("muted")
        for x in (QLabel("Filter"), self.fkind, self.ftext, clr, self.animate_on, self.speed, stop):
            fr.addWidget(x)
        fr.addStretch(1)
        fr.addWidget(self.count)
        cl.addLayout(fr)
        sp = QSplitter(Qt.Orientation.Horizontal)
        self.cap = QTableWidget(0, 6)
        self.cap.setHorizontalHeaderLabels(["#", "From", "To", "Proto", "VLAN", "Info"])
        hh = self.cap.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.cap.verticalHeader().setVisible(False)
        self.cap.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.cap.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.cap.itemSelectionChanged.connect(self.show_detail)
        sp.addWidget(self.cap)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setFont(QFont("Consolas", 10))
        sp.addWidget(self.detail)
        sp.setSizes([760, 420])
        cl.addWidget(sp, 1)
        bottom.addTab(cap, "Packet capture")
        self.console = QTextEdit()
        self.console.setReadOnly(True)
        self.console.setFont(QFont("Consolas", 10))
        bottom.addTab(self.console, "Console / diagnosis")
        self.bottom = bottom
        split.addWidget(bottom)
        split.setSizes([480, 250])
        lay.addWidget(split, 1)
        self.status = muted("")
        lay.addWidget(self.status)
        self.tabs.addTab(w, "Topology Simulator")

    def set_mode(self, m):
        self.mode = m
        self.link_from = None
        self.tool[m].setChecked(True)
        hints = {"select": "Select / Move: drag devices, double-click to configure, right-click for options.",
                 "pc": "Click on the canvas to place a PC.", "switch": "Click on the canvas to place a switch.",
                 "router": "Click on the canvas to place a router.",
                 "link": "Cable: click the first device, then the second device."}
        self.status.setText(hints[m])
        self.view.setCursor(Qt.CursorShape.ArrowCursor if m == "select" else Qt.CursorShape.CrossCursor)
        self.draw()

    # ----------------------------------------------------------------- drawing
    def refresh(self):
        self.draw()

    def _tag(self, it, data):
        it.setData(0, data)
        return it

    def _label(self, x, y, text, size=9, bold=False, color=T.TEXT, tag=None, left=False, record=True):
        t = self.view.sc.addText(text)
        f = QFont("Segoe UI", size)
        f.setBold(bold)
        t.setFont(f)
        t.setDefaultTextColor(QColor(color))
        r = t.boundingRect()
        t.setPos(x - (0 if left else r.width() / 2), y - r.height() / 2)
        bg = self.view.sc.addRect(t.sceneBoundingRect().adjusted(2, 2, -2, -2), QPen(Qt.PenStyle.NoPen), QBrush(QColor(T.FIELD)))
        bg.setZValue(4)
        t.setZValue(5)
        if record:
            self._rects.append(t.sceneBoundingRect().adjusted(-4, -2, 4, 2))
        if tag:
            t.setData(0, tag)
        return t

    def draw(self):
        sc = self.view.sc
        if self._intro_anim is not None:
            self._intro_anim.stop()
            self._intro_anim = None
        sc.clear()
        self.anim_item = []
        self._rects = []
        self.fx_flow, self.fx_dash, self.fx_led = [], [], []
        self.dev_items, self.link_items = {}, {}
        up_devs = set()
        for lk in self.net.links:
            if lk.ok:
                up_devs.add(lk.a.dev.name)
                up_devs.add(lk.b.dev.name)
        self._up_devs = up_devs
        for d in self.net.devices.values():
            self._draw_device(d)
        placed = []
        for k, lk in enumerate(self.net.links):
            a, b = lk.a.dev, lk.b.dev
            ok = lk.ok
            sel = self.sel == ("link", k)
            col = T.ACCENT2 if sel else (T.GOOD if ok else T.BAD)
            line = sc.addLine(a.x, a.y, b.x, b.y, _pen(col, 4 if sel else 3, dash=(lk.cable == "cross" or not ok)))
            line.setZValue(1)
            self._tag(line, ("link", k))
            self.link_items[k] = line
            length = max(((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5, 1)
            if not ok or lk.cable == "cross":
                self.fx_dash.append((line, ok))
            if ok:
                for j in range(2):                      # one packet each way, always moving
                    dot = sc.addEllipse(-3.6, -3.6, 7.2, 7.2, _pen(col, 1.8), QBrush(QColor("white")))
                    dot.setZValue(1.6)
                    dot.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                    self.fx_flow.append((dot, a if j == 0 else b, b if j == 0 else a, (k * 0.27 + j * 0.5) % 1.0, length))
            for src, dst, ifc in ((a, b, lk.a), (b, a, lk.b)):
                w = 6.4 * len(ifc.name) + 8
                best = None
                for dist in range(62, int(length * 0.78), 8):
                    t = dist / length
                    px, py = src.x + (dst.x - src.x) * t, src.y + (dst.y - src.y) * t
                    r = QRectF(px + 5, py - 20, w, 16)
                    if not any(r.intersects(o) for o in self._rects + placed):
                        best = (px, py, r)
                        break
                if best is None:
                    t = min(max(min(104 / length, 0.36), 70 / length), 0.44)
                    px, py = src.x + (dst.x - src.x) * t, src.y + (dst.y - src.y) * t
                    best = (px, py, QRectF(px + 5, py - 20, w, 16))
                px, py, r = best
                placed.append(r)
                dot = sc.addEllipse(px - 5, py - 5, 10, 10, QPen(QColor(T.FIELD), 2), QBrush(QColor(col)))
                dot.setZValue(2)
                self._label(px + 8, py - 12, ifc.name, 8, color=T.MUTED, left=True, record=False)
        if self.link_from and self.link_from in self.net.devices:
            d = self.net.devices[self.link_from]
            ring = sc.addEllipse(d.x - 48, d.y - 38, 96, 76, _pen(T.ACCENT, 2, True))
            self.fx_dash.append((ring, True))
        self.count.setText(f"{len(self.net.devices)} devices · {len(self.net.links)} cables")

    def _draw_device(self, d):
        sc = self.view.sc
        edge, fill = KIND_COL[d.kind]
        tag = ("dev", d.name)
        x, y = d.x, d.y
        if d.kind == "pc":
            path = QPainterPath()
            path.addRoundedRect(QRectF(x - 28, y - 22, 56, 38), 6, 6)
            it = sc.addPath(path, _pen(edge, 2), QBrush(QColor(fill)))
            scr = QPainterPath()
            scr.addRoundedRect(QRectF(x - 23, y - 17, 46, 28), 3, 3)
            it2 = sc.addPath(scr, QPen(Qt.PenStyle.NoPen), QBrush(QColor(edge).darker(300)))
            st = sc.addLine(x, y + 16, x, y + 24, _pen(edge, 3))
            bs = sc.addLine(x - 15, y + 25, x + 15, y + 25, _pen(edge, 4))
            parts = [it, it2, st, bs]
            sub = d.nic.ip or "no IP"
            bottom = y + 25
        elif d.kind == "switch":
            path = QPainterPath()
            path.addRoundedRect(QRectF(x - 44, y - 16, 88, 32), 7, 7)
            it = sc.addPath(path, _pen(edge, 2), QBrush(QColor(fill)))
            parts = [it]
            for k in range(8):
                parts.append(sc.addRect(x - 36 + k * 9.5, y - 5, 6, 10, QPen(Qt.PenStyle.NoPen), QBrush(QColor(edge))))
            sub = f"{len(d.vlans)} VLAN{'s' if len(d.vlans) != 1 else ''}"
            bottom = y + 16
        else:
            it = sc.addEllipse(x - 36, y - 24, 72, 48, _pen(edge, 2), QBrush(QColor(fill)))
            parts = [it]
            for dx, dy, ex, ey in ((-16, -6, 16, -6), (16, 6, -16, 6)):
                parts.append(sc.addLine(x + dx, y + dy, x + ex, y + ey, _pen(edge, 3)))
            for hx, hy, sgn in ((16, -6, 1), (-16, 6, -1)):
                p = QPainterPath()
                p.moveTo(x + hx, y + hy)
                p.lineTo(x + hx - 6 * sgn, y + hy - 5)
                p.lineTo(x + hx - 6 * sgn, y + hy + 5)
                p.closeSubpath()
                parts.append(sc.addPath(p, QPen(Qt.PenStyle.NoPen), QBrush(QColor(edge))))
            n = len(d.logical())
            sub = f"{n} IP interface{'s' if n != 1 else ''}"
            bottom = y + 24
        for p in parts:
            p.setZValue(3)
            self._tag(p, tag)
        if self.sel == ("dev", d.name):
            box = sc.addRect(x - 52, y - 40, 104, bottom - y + 80, _pen(T.ACCENT, 2, True))
            box.setZValue(2)
            self.fx_dash.append((box, True))
        # status LED with a breathing halo
        lx, ly = x + LED_POS[d.kind][0], y + LED_POS[d.kind][1]
        up = d.name in getattr(self, "_up_devs", ())
        has_link = any(lk.a.dev is d or lk.b.dev is d for lk in self.net.links)
        led_col = T.GOOD if up else (T.BAD if has_link else "#9aa6bd")
        halo = sc.addEllipse(lx - 8, ly - 8, 16, 16, QPen(Qt.PenStyle.NoPen), QBrush(QColor(led_col)))
        halo.setTransformOriginPoint(lx, ly)
        core = sc.addEllipse(lx - 4.5, ly - 4.5, 9, 9, QPen(QColor("white"), 1.8), QBrush(QColor(led_col)))
        for it in (halo, core):
            it.setZValue(6)
            self._tag(it, tag)
        self.fx_led.append((halo, d.x * 0.013 + d.y * 0.007))
        if d.kind == "switch":
            self._label(x - 82, y - 8, d.name, 10, True, T.TEXT, tag)
            self._label(x - 82, y + 8, sub, 8, False, T.MUTED, tag)
        else:
            self._label(x, bottom + 14, d.name, 10, True, T.TEXT, tag)
            if sub:
                self._label(x, bottom + 30, sub, 8, False, T.MUTED, tag)

    # ------------------------------------------------------------------ idle animation
    def fx_tick(self, ph):
        """Runs ~30x/s: moves the flowing packets, breathes the LEDs and marches the dashed lines."""
        try:
            for dot, a, b, off, length in self.fx_flow:
                t = (ph * 0.011 + off) % 1.0
                margin = min(40.0, length * 0.3)
                f = (margin + t * (length - 2 * margin)) / length
                dot.setPos(a.x + (b.x - a.x) * f, a.y + (b.y - a.y) * f)
                dot.setOpacity(math.sin(math.pi * t) ** 0.6)
            for halo, off in self.fx_led:
                u = ((ph * 0.022) + off) % 1.0
                halo.setScale(1.0 + 1.3 * u)
                halo.setOpacity(0.55 * (1.0 - u))
            for item, ok in self.fx_dash:
                pen = item.pen()
                pen.setDashOffset(-ph * 0.35)
                item.setPen(pen)
                if not ok:
                    item.setOpacity(0.55 + 0.45 * (0.5 + 0.5 * math.sin(ph * 0.18)))
        except RuntimeError:
            pass                                     # items were just replaced by a redraw

    def intro(self):
        """Devices drop in one after another and the cables fade up once both ends are there."""
        if self._intro_anim is not None:
            self._intro_anim.stop()
        groups = {}
        for it in self.view.sc.items():
            d = it.data(0)
            if d and d[0] == "dev":
                groups.setdefault(d[1], []).append(it)
        names = sorted(groups, key=lambda n: (self.net.devices[n].y, self.net.devices[n].x))
        order = {n: i for i, n in enumerate(names)}
        stagger, dur = 90.0, 420.0
        total = stagger * max(len(names) - 1, 0) + dur
        glow_items = [x for x, *_ in self.fx_flow] + [h for h, _ in self.fx_led]

        def prog(name, ms):
            return max(0.0, min(1.0, (ms - order[name] * stagger) / dur))

        def step(v):
            ms = float(v) * total
            try:
                for n, items in groups.items():
                    t = prog(n, ms)
                    e = 1 - (1 - t) ** 3
                    tr = QTransform().translate(0, -22 * (1 - e))
                    for it in items:
                        it.setTransform(tr)
                        if it not in glow_items:
                            it.setOpacity(e)
                for k, line in self.link_items.items():
                    lk = self.net.links[k]
                    line.setOpacity(min(prog(lk.a.dev.name, ms), prog(lk.b.dev.name, ms)))
            except (RuntimeError, KeyError, IndexError):
                pass

        step(0.0)
        anim = QVariantAnimation(self)
        anim.setDuration(int(total))
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.Type.Linear)
        anim.valueChanged.connect(step)
        anim.finished.connect(lambda: step(1.0))
        self._intro_anim = anim
        anim.start()

    # -------------------------------------------------------------- interaction
    def canvas_click(self, hit, pt):
        if self.mode in ("pc", "switch", "router"):
            if hit is None:
                d = self.net.add_device(self.mode, None, pt.x(), pt.y())
                self.sel = ("dev", d.name)
                self.status.setText(f"Added {d.name}. Double-click it to configure.")
                self.draw()
            return
        if self.mode == "link":
            if hit and hit[0] == "dev":
                if self.link_from is None:
                    self.link_from = hit[1]
                    self.status.setText(f"Cable from {hit[1]}: now click the second device.")
                else:
                    self.make_link(self.link_from, hit[1])
                    self.link_from = None
                self.draw()
            return
        self.sel = hit
        self.draw()

    def make_link(self, na, nb):
        a, b = self.net.devices[na], self.net.devices[nb]
        if a is b:
            return self.status.setText("Pick a different second device.")
        fa, fb = a.free_ifaces(), b.free_ifaces()
        if not fa or not fb:
            return QMessageBox.warning(self, "Cable", f"{na if not fa else nb} has no free interface.")
        cable = {"Auto (correct)": "auto", "Straight-through": "straight", "Crossover": "cross"}[self.cable.currentText()]
        lk = self.net.connect(fa[0], fb[0], cable)
        if lk.ok:
            self.status.setText(f"Connected {lk.a.fullname} <-> {lk.b.fullname} ({lk.cable}). Link is UP.")
        else:
            need = "crossover" if lk.needs_cross else "straight-through"
            self.status.setText(f"Wrong cable! {lk.a.fullname} <-> {lk.b.fullname} needs {need}. Link is DOWN.")
            self.say(f"Link {lk.a.fullname} <-> {lk.b.fullname}: {lk.cable} cable used, {need} required -> link DOWN "
                     "(right-click the cable to swap it).", T.BAD)

    def context_menu(self, hit, gpos):
        if not hit:
            return
        self.sel = hit
        self.draw()
        m = QMenu(self)
        if hit[0] == "dev":
            d = self.net.devices[hit[1]]
            m.addAction("Configure...", lambda: open_config(self, d))
            m.addAction("Show running config", lambda: self.show_config(d))
            if d.kind == "pc":
                m.addAction("Ping from here...", lambda: self.test_dialog("ping", d.name))
            m.addSeparator()
            m.addAction("Delete", self.delete_selected)
        else:
            lk = self.net.links[hit[1]]
            other = "straight-through" if lk.cable == "cross" else "crossover"
            m.addAction(f"Swap cable ({lk.cable} -> {other})", lambda: self.swap_cable(lk))
            m.addAction("Delete cable", self.delete_selected)
        m.exec(gpos)

    def swap_cable(self, lk):
        lk.cable = "straight" if lk.cable == "cross" else "cross"
        self.status.setText(f"Cable is now {lk.cable}: link is {'UP' if lk.ok else 'DOWN'}.")
        self.draw()

    def delete_selected(self):
        if not self.sel:
            return
        if self.sel[0] == "dev" and self.sel[1] in self.net.devices:
            self.net.remove_device(self.sel[1])
        elif self.sel[0] == "link" and self.sel[1] < len(self.net.links):
            self.net.disconnect(self.net.links[self.sel[1]])
        self.sel = None
        self.draw()

    def new_project(self):
        if self.net.devices and QMessageBox.question(self, "Clear", "Remove all devices and start over?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.net = Network()
        self.sel, self.path = None, None
        self.clear_capture()
        self.draw()

    def load_demo(self):
        self.stop_anim()
        self.net = sample_network()
        self.sel = None
        self.clear_capture()
        self.console.clear()
        self.draw()
        self.intro()
        self.say("Demo loaded: VLAN 10 (PC1, PC2) and VLAN 20 (PC3) on SW1, router-on-a-stick on R1, static routes to R2 "
                 "and a remote LAN (PC4).\nTry: Ping PC1 -> 192.168.20.10 (inter-VLAN), PC1 -> 172.16.0.10 (two routers), "
                 "or Traceroute.", T.ACCENT)
        self.status.setText("Demo loaded.")

    def show_guide(self):
        QMessageBox.information(self, "Quick guide", GUIDE)

    def show_config(self, d):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"Running config - {d.name}")
        dlg.resize(560, 480)
        l = QVBoxLayout(dlg)
        t = QPlainTextEdit(device_config(d))
        t.setReadOnly(True)
        t.setFont(QFont("Consolas", 10))
        l.addWidget(t)
        dlg.exec()

    # --------------------------------------------------------------------- tests
    def test_dialog(self, action, src=None):
        pcs = [d.name for d in self.net.devices.values() if d.kind == "pc"]
        if not pcs:
            return QMessageBox.information(self, "Test", "Add at least one PC first.")
        if src is None and self.sel and self.sel[0] == "dev" and self.sel[1] in pcs:
            src = self.sel[1]
        dlg = QDialog(self)
        dlg.setWindowTitle({"ping": "Ping", "trace": "Traceroute", "diag": "Diagnose connectivity"}[action])
        f = QFormLayout(dlg)
        f.setContentsMargins(18, 16, 18, 16)
        sv = QComboBox()
        sv.addItems(pcs)
        sv.setCurrentText(src or pcs[0])
        dv = QComboBox()
        dv.setEditable(True)
        ips = [d.nic.ip for d in self.net.devices.values() if d.kind == "pc" and d.nic.ip]
        ips += [ip for d in self.net.devices.values() if d.kind == "router" for ip in sorted(d.own_ips())]
        dv.addItems(ips)
        dv.setCurrentText("")
        f.addRow("From PC", sv)
        f.addRow("To IP address", dv)
        go = QPushButton("Run")
        go.setObjectName("accent")
        go.clicked.connect(dlg.accept)
        f.addRow(go)
        if dlg.exec() and dv.currentText().strip():
            self.run_test(action, sv.currentText(), dv.currentText().strip())

    def say(self, text, color=None):
        c = color or T.TEXT
        self.console.append(f'<pre style="margin:0;color:{c};font-family:Consolas,monospace">{text}</pre>')

    def run_test(self, action, src, dst):
        self.stop_anim()
        pc = self.net.devices[src]
        start = len(self.net.capture)
        if action == "diag":
            self.say(f"\n{src}&gt; diagnose {dst}", T.WARN)
            self.report_diag(pc, dst, start, True)
            self.bottom.setCurrentIndex(1)
            return
        if action == "ping":
            self.say(f"\n{src}&gt; ping {dst}", T.WARN)
            res = pc.ping(dst)
            for r in res:
                self.say("  " + r["text"], T.GOOD if r["ok"] else T.BAD)
            got = sum(r["ok"] for r in res)
            self.say(f"  Sent = {len(res)}, Received = {got}, Lost = {len(res) - got}", T.ACCENT)
            failed = got < len(res)
        else:
            self.say(f"\n{src}&gt; traceroute {dst}", T.WARN)
            lines = pc.traceroute(dst)
            for ln in lines:
                self.say("  " + ln, T.GOOD if "reached" in ln else T.TEXT)
            failed = not any("reached" in ln for ln in lines)
        self.refresh_capture()
        if failed:
            self.report_diag(pc, dst, start)
            self.bottom.setCurrentIndex(1)
        else:
            self.bottom.setCurrentIndex(0)
        if self.animate_on.isChecked():
            self.anim_q = list(self.net.capture[start:])
            self._tick()
        self.status.setText(f"{action} finished - {len(self.net.capture) - start} events captured.")

    def report_diag(self, pc, dst, start, force=False):
        notes = self.net.diagnose(pc, dst)
        drops = self.net.recent_drop_reasons(start)
        if not notes and not drops:
            if force:
                self.say("  No configuration problems found for this path.", T.GOOD)
            return
        self.say("  Diagnosis:", T.WARN)
        for n in notes:
            self.say("   * " + n, T.BAD)
        for d in drops:
            self.say("   - " + d, T.ACCENT)

    # ------------------------------------------------------------------- capture
    def clear_capture(self):
        self.net.clear_capture()
        self.refresh_capture()
        self.detail.setPlainText("")

    def _passes(self, r):
        k, t = self.fkind.currentText(), self.ftext.text().strip().lower()
        if k == "Drops only" and r["kind"] != "drop":
            return False
        if k in ("ARP", "ICMP") and (r["kind"] == "drop" or proto_of(r["frame"]) != k):
            return False
        if k == "VLAN-tagged" and (r["kind"] == "drop" or r["frame"]["vlan"] is None):
            return False
        if t:
            hay = r["reason"] if r["kind"] == "drop" else \
                f"{r['src_dev']} {r['dst_dev']} {r['info']} {r['frame']['src']} {r['frame']['dst']}"
            return t in hay.lower()
        return True

    def refresh_capture(self):
        rows = [r for r in self.net.capture if self._passes(r)]
        self.cap.blockSignals(True)
        self.cap.setRowCount(len(rows))
        self.row_of = {}
        for i, r in enumerate(rows):
            self.row_of[r["n"]] = i
            if r["kind"] == "drop":
                vals, col = [r["n"], r["dev"], "", "DROP", "", r["reason"]], T.BAD
            else:
                f = r["frame"]
                vals = [r["n"], f"{r['src_dev']}:{r['src_if']}", f"{r['dst_dev']}:{r['dst_if']}", proto_of(f),
                        f["vlan"] if f["vlan"] is not None else "-", r["info"]]
                col = T.VIOLET if f["vlan"] is not None else (T.WARN if f["type"] == "ARP" else T.TEXT)
            for c, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                it.setForeground(QColor(col))
                self.cap.setItem(i, c, it)
        self.cap.blockSignals(False)
        if rows:
            self.cap.scrollToBottom()
        self.status_count = len(rows)

    def show_detail(self):
        r = self.cap.currentRow()
        if r < 0:
            return
        n = int(self.cap.item(r, 0).text())
        rec = self.net.capture[n - 1]
        if rec["kind"] == "drop":
            self.detail.setPlainText(f"Event #{rec['n']}\n\nDevice : {rec['dev']}\nReason : {rec['reason']}")
        else:
            self.detail.setPlainText(decode_frame(rec["frame"], rec["n"], f"{rec['src_dev']}:{rec['src_if']}",
                                                  f"{rec['dst_dev']}:{rec['dst_if']}"))

    # ----------------------------------------------------------------- animation
    def stop_anim(self):
        self.timer.stop()
        self.step_timer.stop()
        self.anim_q = []
        self._clear_anim()

    def _clear_anim(self):
        for it in self.anim_item:
            try:
                self.view.sc.removeItem(it)
            except RuntimeError:
                pass
        self.anim_item = []

    def _tick(self):
        self._clear_anim()
        if not self.anim_q:
            return
        r = self.anim_q.pop(0)
        row = getattr(self, "row_of", {}).get(r["n"])
        if row is not None:
            self.cap.selectRow(row)
            self.cap.scrollToItem(self.cap.item(row, 0))
        delay = DELAYS[int(round(self.speed.value()))]
        if r["kind"] == "drop":
            d = self.net.devices.get(r["dev"])
            if d:
                t = self.view.sc.addText("✖ " + r["reason"][:70])
                t.setDefaultTextColor(QColor(T.BAD))
                f = QFont("Segoe UI", 9)
                f.setBold(True)
                t.setFont(f)
                t.setPos(d.x - t.boundingRect().width() / 2, d.y - 62)
                t.setZValue(9)
                self.anim_item.append(t)
            self.timer.start(delay * 16)
            return
        a, b = self.net.devices.get(r["src_dev"]), self.net.devices.get(r["dst_dev"])
        if not a or not b:
            self.timer.start(1)
            return
        f = r["frame"]
        col = T.WARN if f["type"] == "ARP" else T.ACCENT
        ring = T.VIOLET if f["vlan"] is not None else "#ffffff"
        label = ("ARP" if f["type"] == "ARP" else "ICMP") + (f" VLAN{f['vlan']}" if f["vlan"] is not None else "")
        self.step = (a, b, col, ring, label, 0)
        self._step()

    def _step(self):
        self._clear_anim()
        a, b, col, ring, label, k = self.step
        sc = self.view.sc
        t = k / float(STEPS)
        e = t * t * (3 - 2 * t)                              # ease in/out along the cable
        x, y = a.x + (b.x - a.x) * e, a.y + (b.y - a.y) * e
        items = []
        glow = QColor(col)
        glow.setAlpha(60)
        g = sc.addEllipse(x - 17, y - 17, 34, 34, QPen(Qt.PenStyle.NoPen), QBrush(glow))
        g.setZValue(9)
        items.append(g)
        for j in (1, 2, 3):                                  # fading comet tail
            tj = max(0.0, t - 0.05 * j)
            ej = tj * tj * (3 - 2 * tj)
            c = QColor(col)
            c.setAlpha(150 - j * 40)
            r = 7 - j * 1.4
            px, py = a.x + (b.x - a.x) * ej, a.y + (b.y - a.y) * ej
            tail = sc.addEllipse(px - r, py - r, 2 * r, 2 * r, QPen(Qt.PenStyle.NoPen), QBrush(c))
            tail.setZValue(9)
            items.append(tail)
        dot = sc.addEllipse(x - 8, y - 8, 16, 16, _pen(ring, 3), QBrush(QColor(col)))
        dot.setZValue(10)
        items.append(dot)
        tx = sc.addText(label)
        tx.setDefaultTextColor(QColor(col).darker(115))
        ff = QFont("Segoe UI", 8)
        ff.setBold(True)
        tx.setFont(ff)
        tx.setPos(x - tx.boundingRect().width() / 2, y - 32)
        tx.setZValue(10)
        items.append(tx)
        self.anim_item = items
        delay = max(1, DELAYS[int(round(self.speed.value()))] // 2)
        if k < STEPS:
            self.step = (a, b, col, ring, label, k + 1)
            self.step_timer.start(delay)
        else:
            self.timer.start(delay * 2)

    # ------------------------------------------------------------------ file ops
    def save_project(self):
        p, _ = QFileDialog.getSaveFileName(self, "Save project", self.path or "network.netsim", "NetSim project (*.netsim)")
        if p:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(self.net.to_dict(), fh, indent=1)
            self.path = p
            self.status.setText(f"Saved {p}")

    # ------------------------------------------------------------ saved data (backend)
    def _net_json(self):
        return json.dumps(self.net.to_dict(), sort_keys=True)

    def _autosave(self):
        """Keeps the working network so it is still here after you close and reopen the program."""
        try:
            if not self.net.devices:
                return
            cur = self._net_json()
            if cur != self._last_saved:
                get_store().set("net_autosave", self.net.to_dict())
                self._last_saved = cur
        except Exception:  # noqa: BLE001 - never let a storage problem interrupt the lab
            pass

    def _restore_last(self):
        try:
            data = get_store().get("net_autosave")
            if not data:
                return False
            self.net = Network.from_dict(data)
        except Exception:  # noqa: BLE001
            return False
        self.sel = None
        self.draw()
        self.intro()
        self._last_saved = self._net_json()
        self.say("Restored your last network. Use “Load demo network” to see the example again.", T.ACCENT)
        self.status.setText("Restored your last network.")
        return True

    def save_library(self):
        if not self.net.devices:
            return self.status.setText("Nothing to save yet - add some devices first.")
        import os
        default = os.path.splitext(os.path.basename(self.path))[0] if self.path else (getattr(self, "lib_name", None) or "my network")
        name, ok = QInputDialog.getText(self, "Save to library", "Name for this network:", text=default)
        name = name.strip()
        if not ok or not name:
            return
        get_store().save_doc("network", name, self._net_json(), "netsim")
        self.lib_name = name
        self.status.setText(f"Saved “{name}” to your library ({get_store().path}).")

    def open_library(self):
        dlg = LibraryDialog(self, "network", "Network library")
        if not dlg.exec() or dlg.content is None:
            return
        try:
            self.net = Network.from_dict(json.loads(dlg.content))
        except Exception as ex:  # noqa: BLE001
            return QMessageBox.warning(self, "Library", f"Could not open this item:\n{ex}")
        self.stop_anim()
        self.sel, self.path = None, None
        self.lib_name = dlg.name
        self.clear_capture()
        self.draw()
        self.intro()
        self.status.setText(f"Opened “{dlg.name}” from your library.")

    def open_project(self):
        p, _ = QFileDialog.getOpenFileName(self, "Open project", "", "NetSim project (*.netsim *.json)")
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as fh:
                self.net = Network.from_dict(json.load(fh))
        except Exception as ex:  # noqa: BLE001 - show any parse problem
            return QMessageBox.warning(self, "Open", f"Could not open project:\n{ex}")
        self.stop_anim()
        self.sel, self.path = None, p
        self.clear_capture()
        self.draw()
        self.intro()

    def export_report(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export report", "network_report.html", "HTML report (*.html)")
        if p:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(build_report(self.net, self.last_plan))
            self.status.setText(f"Report saved to {p} (open in a browser; Print -> Save as PDF).")

    # ================================================================== VLSM tab
    def _build_vlsm(self):
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(16)
        left = QVBoxLayout()
        left.addWidget(h2("Base network"))
        self.base = QLineEdit("192.168.1.0/24")
        left.addWidget(self.base)
        left.addWidget(h2("Subnet requirements"))
        self.req = QTableWidget(0, 2)
        self.req.setHorizontalHeaderLabels(["Name", "Hosts needed"])
        self.req.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.req.verticalHeader().setVisible(False)
        self.req.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        left.addWidget(self.req, 1)
        row = QHBoxLayout()
        self.rname = QLineEdit()
        self.rname.setPlaceholderText("name")
        self.rhosts = QSpinBox()
        self.rhosts.setRange(1, 1000000)
        self.rhosts.setValue(20)
        add = QPushButton("Add")
        add.clicked.connect(self.add_req)
        for x in (self.rname, self.rhosts, add):
            row.addWidget(x)
        left.addLayout(row)
        row = QHBoxLayout()
        rm = QPushButton("Remove selected")
        rm.clicked.connect(lambda: [self.req.removeRow(i.row()) for i in reversed(self.req.selectionModel().selectedRows())])
        ex = QPushButton("Load example")
        ex.clicked.connect(self.example_req)
        row.addWidget(rm)
        row.addWidget(ex)
        left.addLayout(row)
        calc = QPushButton("Calculate VLSM")
        calc.setObjectName("accent")
        calc.clicked.connect(self.calc_vlsm)
        left.addWidget(calc)
        lw = QWidget()
        lw.setLayout(left)
        lw.setFixedWidth(330)
        lay.addWidget(lw)

        right = QVBoxLayout()
        cols = ["Subnet", "Needed", "Network / CIDR", "Mask", "First host", "Last host", "Broadcast", "Usable", "Wasted"]
        self.res = QTableWidget(0, len(cols))
        self.res.setHorizontalHeaderLabels(cols)
        self.res.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.res.verticalHeader().setVisible(False)
        self.res.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.res.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.res.itemSelectionChanged.connect(self.show_bin)
        right.addWidget(self.res, 2)
        self.summary = QLabel("")
        self.summary.setObjectName("h2")
        right.addWidget(self.summary)
        self.bin = QPlainTextEdit()
        self.bin.setReadOnly(True)
        self.bin.setFont(QFont("Consolas", 11))
        self.bin.setMaximumHeight(130)
        right.addWidget(self.bin)
        row = QHBoxLayout()
        b1 = QPushButton("Export CSV")
        b1.clicked.connect(self.export_csv)
        b2 = QPushButton("Build topology from plan")
        b2.setObjectName("primary")
        b2.clicked.connect(self.plan_to_topology)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        right.addLayout(row)
        right.addWidget(muted("The generated topology has one router (802.1Q sub-interfaces), one switch and a PC per subnet - "
                              "all addressed from this plan and ready to ping."))
        lay.addLayout(right, 1)
        self.tabs.addTab(w, "VLSM Planner")
        if not self._restore_vlsm():
            self.example_req()
        self.calc_vlsm()

    def _save_vlsm(self, reqs):
        try:
            get_store().set("vlsm_inputs", {"base": self.base.text(), "reqs": reqs})
        except Exception:  # noqa: BLE001
            pass

    def _restore_vlsm(self):
        try:
            d = get_store().get("vlsm_inputs")
            if not d or not d.get("reqs"):
                return False
            self.base.setText(d["base"])
            self.req.setRowCount(0)
            for n, h in d["reqs"]:
                r = self.req.rowCount()
                self.req.insertRow(r)
                self.req.setItem(r, 0, QTableWidgetItem(str(n)))
                self.req.setItem(r, 1, QTableWidgetItem(str(h)))
            return True
        except Exception:  # noqa: BLE001
            return False

    def add_req(self):
        r = self.req.rowCount()
        self.req.insertRow(r)
        self.req.setItem(r, 0, QTableWidgetItem(self.rname.text().strip() or f"Subnet{r + 1}"))
        self.req.setItem(r, 1, QTableWidgetItem(str(self.rhosts.value())))
        self.rname.clear()

    def example_req(self):
        self.req.setRowCount(0)
        for n, h in (("Sales", 50), ("Engineering", 28), ("HR", 12), ("Servers", 6), ("WAN link", 2)):
            r = self.req.rowCount()
            self.req.insertRow(r)
            self.req.setItem(r, 0, QTableWidgetItem(n))
            self.req.setItem(r, 1, QTableWidgetItem(str(h)))

    def calc_vlsm(self):
        reqs = []
        for r in range(self.req.rowCount()):
            try:
                reqs.append((self.req.item(r, 0).text(), int(self.req.item(r, 1).text())))
            except (ValueError, AttributeError):
                return QMessageBox.warning(self, "VLSM", f"Row {r + 1}: hosts must be a whole number.")
        try:
            rows, s = vlsm_plan(self.base.text(), reqs)
        except ValueError as e:
            return QMessageBox.warning(self, "VLSM", str(e))
        self.plan_rows, self.last_plan = rows, (rows, s)
        self._save_vlsm(reqs)
        self.res.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for c, v in enumerate((r["name"], r["needed"], r["cidr"], r["mask"], r["first"], r["last"],
                                   r["broadcast"], r["usable"], r["wasted"])):
                it = QTableWidgetItem(str(v))
                if c == 2:
                    it.setForeground(QColor(T.ACCENT))
                self.res.setItem(i, c, it)
        self.summary.setText(f"{s['base']}: {s['allocated']} of {s['total_addresses']} addresses allocated "
                             f"({s['utilization_pct']}%), {s['free']} free")
        self.res.selectRow(0)

    def show_bin(self):
        r = self.res.currentRow()
        if r < 0 or r >= len(self.plan_rows):
            return
        x = self.plan_rows[r]
        self.bin.setPlainText(
            f"{x['name']}  {x['cidr']}\n\n"
            f"Network : {x['network']:<16} {x['network_bin']}\n"
            f"Mask    : {x['mask']:<16} {x['mask_bin']}\n"
            f"Hosts   : {x['first']} - {x['last']}   (2^{32 - x['prefix']} - 2 = {x['usable']} usable)")

    def export_csv(self):
        if not self.plan_rows:
            return
        p, _ = QFileDialog.getSaveFileName(self, "Export CSV", "vlsm_plan.csv", "CSV (*.csv)")
        if p:
            keys = ["name", "needed", "cidr", "network", "prefix", "mask", "first", "last", "broadcast", "usable", "wasted"]
            with open(p, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(keys)
                for r in self.plan_rows:
                    w.writerow([r[k] for k in keys])

    def plan_to_topology(self):
        if not self.plan_rows:
            self.calc_vlsm()
            if not self.plan_rows:
                return
        if self.net.devices and QMessageBox.question(self, "Build topology", "Replace the current topology with one "
                                                     "generated from this plan?") != QMessageBox.StandardButton.Yes:
            return
        usable = [r for r in self.plan_rows if r["usable"] >= 2]
        self.net = topology_from_plan(self.plan_rows)
        self.sel = None
        self.clear_capture()
        self.console.clear()
        self.draw()
        self.intro()
        self.tabs.setCurrentIndex(0)
        self.say("Topology generated from the VLSM plan: each subnet is its own VLAN (10, 20, ...) with the gateway on the "
                 "first usable address and one PC on the second.", T.ACCENT)
        skipped = len(self.plan_rows) - min(len(usable), 11)
        if skipped:
            self.say(f"{skipped} subnet(s) skipped (point-to-point/too small, or more than 11 subnets).", T.WARN)
