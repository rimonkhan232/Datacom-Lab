"""Main window: grouped sidebar with icons, page header, quick-jump palette and a live status bar."""
import json
import sys

from PyQt6.QtCore import Qt, QSize, QUrl
from PyQt6.QtGui import QDesktopServices, QPixmap, QPainter, QColor, QLinearGradient, QPainterPath, QPen, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QLabel, QFrame,
                             QStackedWidget, QButtonGroup, QStatusBar, QFileDialog, QMessageBox)

from . import theme as T
from . import fx
from ..store import get_store
from .cover import CoverPage, WipeOverlay


def _logo(size=40):
    s = 2
    pm = QPixmap(size * s, size * s)
    pm.setDevicePixelRatio(s)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(T.ACCENT))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(0, 0, size, size, 9, 9)
    path = QPainterPath()
    k = size / 40.0
    path.moveTo(7 * k, 21 * k)
    path.lineTo(7 * k, 14 * k); path.lineTo(14 * k, 14 * k); path.lineTo(14 * k, 26 * k)
    path.lineTo(21 * k, 26 * k); path.lineTo(21 * k, 14 * k); path.lineTo(26 * k, 14 * k)
    path.cubicTo(28 * k, 14 * k, 29 * k, 26 * k, 33 * k, 26 * k)
    pen = QPen(QColor(T.ON_ACCENT), 3.0 * k)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    p.end()
    return pm


class MainWindow(QMainWindow):
    def __init__(self, pages, cover=False):
        """pages: list of (nav_label, widget[, icon_key[, group]]). cover=True starts on the DATA COM LAB cover."""
        super().__init__()
        self.setWindowTitle("DataComm Studio - Data Communication Lab Suite")
        self.resize(1560, 940)
        self.setMinimumSize(1200, 740)
        self.page_info = []
        root = QWidget()
        root.setObjectName("root")
        self.outer = QStackedWidget()                 # 0 = cover, 1 = program
        self.cover_page = CoverPage()
        self.cover_page.enterRequested.connect(self.enter_app)
        self.outer.addWidget(self.cover_page)
        self.outer.addWidget(root)
        self.setCentralWidget(self.outer)
        self.wipe = WipeOverlay(self.outer)
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # ------------------------------------------------------------- sidebar
        side = QWidget()
        side.setObjectName("sidebar")
        side.setFixedWidth(236)
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 0, 0, 12)
        sl.setSpacing(1)
        head = QWidget()
        hl = QHBoxLayout(head)
        hl.setContentsMargins(16, 18, 12, 14)
        hl.setSpacing(11)
        lg = QLabel()
        lg.setPixmap(_logo())
        lg.setFixedSize(40, 40)
        hl.addWidget(lg)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        b = QLabel("DataComm Studio")
        b.setObjectName("brand2")
        s = QLabel("CSE 312 · Lab Suite")
        s.setObjectName("brandSub2")
        tv.addWidget(b)
        tv.addWidget(s)
        hl.addLayout(tv)
        sl.addWidget(head)

        self.stack = QStackedWidget()
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = []
        last_group = None
        for i, item in enumerate(pages):
            label, w = item[0], item[1]
            key = item[2] if len(item) > 2 else None
            grp = item[3] if len(item) > 3 else None
            if grp and grp != last_group:
                cap = QLabel(grp.upper())
                cap.setObjectName("navGroup")
                sl.addWidget(cap)
                last_group = grp
            btn = QPushButton("  " + label.strip())
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(f"{label.strip()}   (Ctrl+{i})")
            if key:
                btn.setIcon(fx.icon(key, T.MUTED))
            btn.clicked.connect(lambda _, k=i: self.goto(k))
            self.group.addButton(btn)
            self.buttons.append(btn)
            self.page_info.append((label.strip(), key))
            sl.addWidget(btn)
            self.stack.addWidget(w)
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, activated=lambda k=i: self.goto(k)) if i < 10 else None
        sl.addStretch(1)
        kb = QPushButton("⌕   Quick jump      Ctrl+K")
        kb.setObjectName("quick")
        kb.setCursor(Qt.CursorShape.PointingHandCursor)
        kb.clicked.connect(self.open_palette)
        sl.addWidget(kb)
        cb = QPushButton("◂   Back to cover")
        cb.setObjectName("cover")
        cb.setCursor(Qt.CursorShape.PointingHandCursor)
        cb.setToolTip("Show the DATA COM LAB cover screen")
        cb.clicked.connect(self.show_cover)
        sl.addWidget(cb)
        v = QLabel("v2.0  ·  Python · PyQt6 · NumPy")
        v.setObjectName("brandSub2")
        v.setContentsMargins(16, 8, 0, 0)
        v.setToolTip(f"Your saved data lives in:\n{get_store().path}")
        sl.addWidget(v)
        lay.addWidget(side)

        # ---------------------------------------------------------------- main
        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        top = QFrame()
        top.setObjectName("topbar")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(22, 10, 18, 10)
        tv = QVBoxLayout()
        tv.setSpacing(0)
        self.page_title = QLabel("")
        self.page_title.setObjectName("pageTitle")
        self.page_sub = QLabel("")
        self.page_sub.setObjectName("muted")
        tv.addWidget(self.page_title)
        tv.addWidget(self.page_sub)
        tl.addLayout(tv, 1)
        self.chip_c = QLabel("")
        self.chip_c.setObjectName("chip")
        self.chip_py = QLabel(f"Python {sys.version_info.major}.{sys.version_info.minor}")
        self.chip_py.setObjectName("chip")
        tl.addWidget(self.chip_c)
        tl.addWidget(self.chip_py)
        right.addWidget(top)
        right.addWidget(self.stack, 1)
        lay.addLayout(right, 1)

        self.setStatusBar(QStatusBar())
        self.statusBar().showMessage("Ready")
        for it in pages:
            w = it[1]
            if hasattr(w, "set_navigator"):
                w.set_navigator(self.goto)
            if hasattr(w, "set_palette_opener"):
                w.set_palette_opener(self.open_palette)
        self.pages = [it[1] for it in pages]
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        self._compiler_chip()
        self.goto(0, animate=False)
        self._set_view(app_view=not cover)
        self._ready = True

    # ---------------------------------------------------------------- cover
    def _set_view(self, app_view):
        self.outer.setCurrentIndex(1 if app_view else 0)
        self.statusBar().setVisible(app_view)

    def enter_app(self, animate=True):
        if self.outer.currentIndex() == 1:
            return
        if animate and self.isVisible():
            self.wipe.start(lambda: self._set_view(True), "DATA COM LAB")
        else:
            self._set_view(True)

    def show_cover(self, animate=True):
        if self.outer.currentIndex() == 0:
            return
        if animate and self.isVisible():
            self.wipe.start(lambda: self._set_view(False))
        else:
            self._set_view(False)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "wipe"):
            self.wipe.setGeometry(self.outer.rect())

    # ------------------------------------------------------------------ nav
    def goto(self, i, animate=True):
        if getattr(self, "_ready", False) and self.outer.currentIndex() == 0:
            self._set_view(True)
        changed = self.stack.currentIndex() != i
        self.stack.setCurrentIndex(i)
        for k, btn in enumerate(self.buttons):
            key = self.page_info[k][1]
            if key:
                btn.setIcon(fx.icon(key, T.ON_ACCENT if k == i else T.MUTED))
        self.buttons[i].setChecked(True)
        w = self.stack.widget(i)
        title = getattr(w, "TITLE", "")
        self.page_title.setText(self.page_info[i][0])
        self.page_sub.setText(title)
        self.statusBar().showMessage(title)
        if animate and changed and self.isVisible():
            fx.fade_in(w)

    def _compiler_chip(self):
        for w in self.pages:
            if hasattr(w, "compilers"):
                if w.compilers:
                    self.chip_c.setText(f"C: {w.compilers[0].name} ✓")
                    self.chip_c.setProperty("ok", True)
                else:
                    self.chip_c.setText("C: no compiler")
                    self.chip_c.setProperty("ok", False)
                return
        self.chip_c.hide()

    # -------------------------------------------------------------- palette
    def commands(self):
        cmds = []
        for i, (label, _k) in enumerate(self.page_info):
            cmds.append((f"Go to {label}", f"Ctrl+{i}", lambda k=i: self.goto(k)))
        for i, w in enumerate(self.pages):
            name = self.page_info[i][0]
            if hasattr(w, "open_template"):
                from ..codelab import templates as tp
                for t in tp.TEMPLATES:
                    cmds.append((f"{name} · {t.title}", f"open {t.lang.upper()} template",
                                 lambda k=i, key=t.key, ww=w: (self.goto(k), ww.open_template(key))))
            if hasattr(w, "load_demo"):
                cmds.append((f"{name} · Load demo network", "action", lambda k=i, ww=w: (self.goto(k), ww.load_demo())))
            if hasattr(w, "run_showdown"):
                cmds.append((f"{name} · Error-control showdown", "action", lambda k=i, ww=w: (self.goto(k), ww.run_showdown())))
        st = get_store()
        cmds.append(("Saved data · Open data folder", str(st.path.parent), self.open_data_folder))
        cmds.append(("Saved data · Export backup (JSON)", "action", self.export_data))
        cmds.append(("Saved data · Import backup (JSON)", "action", self.import_data))
        return cmds

    # ------------------------------------------------------------ saved data
    def open_data_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(get_store().path.parent)))

    def export_data(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export saved data", "datacomm_backup.json", "JSON (*.json)")
        if p:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(get_store().export_all(), f, indent=1)
            self.statusBar().showMessage(f"Backup written to {p}", 6000)

    def import_data(self):
        p, _ = QFileDialog.getOpenFileName(self, "Import saved data", "", "JSON (*.json)")
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                n = get_store().import_all(json.load(f))
        except (OSError, ValueError, KeyError) as ex:
            return QMessageBox.warning(self, "Import", f"Could not import this file:\n{ex}")
        for w in self.pages:
            if hasattr(w, "_refresh_saved"):
                w._refresh_saved()
            if hasattr(w, "_refresh_history"):
                w._refresh_history()
        self.statusBar().showMessage(f"Imported {n} saved item(s).", 6000)

    def open_palette(self):
        fx.CommandPalette(self, self.commands()).exec()
