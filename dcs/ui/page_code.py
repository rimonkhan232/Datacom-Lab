"""Lab 7 - Code Lab: write, compile and run C (and Python) programs for the data-communication exercises."""
import os
import re
import shutil
import tempfile
import time

from PyQt6.QtCore import Qt, QProcess, QProcessEnvironment, QTimer, QSize
from PyQt6.QtCore import QRectF, QPointF
from PyQt6.QtGui import (QColor, QKeySequence, QShortcut, QTextCharFormat, QFont, QFontDatabase, QPainter, QPixmap,
                         QIcon, QLinearGradient, QPainterPath)
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QSplitter, QTabWidget, QPushButton, QLabel, QFrame,
                             QTreeWidget, QTreeWidgetItem, QPlainTextEdit, QTableWidget, QTableWidgetItem, QHeaderView,
                             QComboBox, QCheckBox, QLineEdit, QSpinBox, QFileDialog, QMessageBox, QApplication, QInputDialog,
                             QMenu)

import json
import time as _time

from ..store import get_store
from ..codelab import toolchain as tc
from ..codelab import templates as tp
from . import theme as T
from .code_editor import CodeEditor
from .widgets import muted, section

MONO = "Cascadia Code, Consolas, DejaVu Sans Mono, monospace"
MAX_OUT = 400_000


def _mono_font(size=10):
    f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    for n in ("Cascadia Code", "Consolas", "JetBrains Mono", "DejaVu Sans Mono"):
        if n in QFontDatabase.families():
            f = QFont(n)
            break
    f.setPointSize(size)
    return f


class Console(QPlainTextEdit):
    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setFont(_mono_font(10))
        self.setMaximumBlockCount(5000)
        self.setStyleSheet("QPlainTextEdit { background: #fbfcff; border: none; border-radius: 0; padding: 6px; }")
        self.chars = 0

    def put(self, text, color=None, bold=False):
        if not text:
            return
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color or T.TEXT))
        if bold:
            fmt.setFontWeight(700)
        c = self.textCursor()
        c.movePosition(c.MoveOperation.End)
        c.insertText(text, fmt)
        self.setTextCursor(c)
        self.ensureCursorVisible()
        self.chars += len(text)

    def line(self, text, color=None, bold=False):
        self.put(text + "\n", color, bold)

    def reset(self):
        self.clear()
        self.chars = 0


def _badge_icon(lang):
    """Small rounded language badge used in the template tree."""
    s = 2
    pm = QPixmap(26 * s, 18 * s)
    pm.setDevicePixelRatio(s)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(T.ACCENT if lang == "c" else "#e8a317"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(0, 0, 26, 18), 5, 5)
    f = QFont()
    f.setPixelSize(11)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(QRectF(0, 0, 26, 18), Qt.AlignmentFlag.AlignCenter, "C" if lang == "c" else "Py")
    p.end()
    return QIcon(pm)


class BusyBar(QWidget):
    """Thin indeterminate progress bar: a gradient comet sweeps along the track while the lab is compiling or running."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(4)
        self.active = False
        self.t = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)

    def set_active(self, on):
        self.active = on
        if on:
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def _tick(self):
        self.t = (self.t + 0.018) % 1.0
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#e3eaf6"))
        p.drawRoundedRect(QRectF(0, 0, w, h), 2, 2)
        if not self.active:
            return
        e = self.t * self.t * (3 - 2 * self.t)               # smoothstep
        seg = w * 0.32
        x = -seg + (w + seg) * e
        g = QLinearGradient(x, 0, x + seg, 0)
        g.setColorAt(0, QColor(T.ACCENT2).lighter(130))
        g.setColorAt(1, QColor(T.ACCENT))
        p.setBrush(g)
        p.setClipRect(QRectF(0, 0, w, h))
        p.drawRoundedRect(QRectF(x, 0, seg, h), 2, 2)


class StatusPill(QLabel):
    """Status label that colours itself from its text: idle / busy / running / ok / bad."""

    def __init__(self, text="Ready"):
        super().__init__()
        self.setObjectName("pill")
        self.setText(text)

    @staticmethod
    def _state(t):
        if t.startswith(("Compiling", "Installing", "Generating")):
            return "busy"
        if t.startswith("Running"):
            return "run"
        if t.startswith(("Build failed", "Crashed", "Stopped", "Install failed", "Assembly failed", "Cancelled")):
            return "bad"
        if t.startswith("Exit"):
            return "ok" if t.startswith("Exit 0") else "bad"
        if t.startswith(("Build OK", "Compiler ready", "Assembly generated", "Saved")):
            return "ok"
        return "idle"

    def setText(self, t):
        super().setText(t)
        st = self._state(t)
        if self.property("state") != st:
            self.setProperty("state", st)
            self.style().unpolish(self)
            self.style().polish(self)


class CodePage(QWidget):
    TITLE = "Code Lab - compile and run C / Python for the course experiments"

    def __init__(self):
        super().__init__()
        self.ws = tempfile.mkdtemp(prefix="dcs_code_")
        self.compilers = []
        self.cp = None            # compile process
        self.rp = None            # run process
        self.pending_run = False
        self.t0 = 0.0
        self.last_stdout = ""
        self.last_tab = None
        self.counter = 0
        self.killed_reason = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._timeout)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        root.addWidget(self._build_left())
        root.addWidget(self._build_right(), 1)
        self._detect()
        self._last_verify = ""
        if not self._restore_session():
            self.open_template("c_crc8")
        self._refresh_saved()
        self._refresh_history()
        self.session_timer = QTimer(self)
        self.session_timer.setInterval(8000)
        self.session_timer.timeout.connect(self._save_session)
        self.session_timer.start()
        self._shortcuts()
        app = QApplication.instance()
        if app:
            app.aboutToQuit.connect(self.shutdown)

    # ============================================================= layout
    def _build_left(self):
        left = QWidget()
        left.setFixedWidth(290)
        lay = QVBoxLayout(left)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        lay.addWidget(section("Compiler"))
        self.comp_box = QFrame()
        self.comp_box.setObjectName("card")
        cl = QVBoxLayout(self.comp_box)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(6)
        self.comp_combo = QComboBox()
        self.comp_combo.currentIndexChanged.connect(self._comp_changed)
        cl.addWidget(self.comp_combo)
        self.comp_info = muted("")
        self.comp_info.setStyleSheet(f"color:{T.MUTED}; font-size:11px;")
        cl.addWidget(self.comp_info)
        row = QHBoxLayout()
        b = QPushButton("Re-detect")
        b.clicked.connect(self._detect)
        row.addWidget(b)
        self.btn_install = QPushButton("Install via pip")
        self.btn_install.setObjectName("accent")
        self.btn_install.setToolTip("Runs: python -m pip install ziglang  (gives you `zig cc`, a full C compiler, no admin needed)")
        self.btn_install.clicked.connect(self._install_zig)
        row.addWidget(self.btn_install)
        cl.addLayout(row)
        lay.addWidget(self.comp_box)

        lay.addWidget(section("Experiments & templates"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("⌕  Search templates (crc, hamming, vlsm ...)")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter_tree)
        lay.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIndentation(12)
        self.tree.setIconSize(QSize(26, 18))
        self.tree.setAnimated(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.saved_group = QTreeWidgetItem(["My saved programs"])
        self.saved_group.setForeground(0, QColor(T.GOOD))
        f = self.saved_group.font(0)
        f.setBold(True)
        self.saved_group.setFont(0, f)
        self.saved_group.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(self.saved_group)
        groups = {}
        for t in tp.TEMPLATES:
            g = groups.get(t.group)
            if g is None:
                g = QTreeWidgetItem([t.group])
                g.setForeground(0, QColor(T.ACCENT))
                f = g.font(0)
                f.setBold(True)
                g.setFont(0, f)
                g.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.tree.addTopLevelItem(g)
                groups[t.group] = g
            it = QTreeWidgetItem([t.title + ("   ✓" if t.expected else "")])
            it.setIcon(0, _badge_icon(t.lang))
            it.setData(0, Qt.ItemDataRole.UserRole, t.key)
            it.setData(0, Qt.ItemDataRole.UserRole + 1, f"{t.title} {t.group} {t.key} {t.lang}".lower())
            it.setForeground(0, QColor(T.TEXT))
            if t.expected:
                it.setToolTip(0, "Has a reference output from the DataComm Studio engine (Verify tab)")
            g.addChild(it)
        self.tree.expandAll()
        self.saved_group.setHidden(True)
        self.tree.itemDoubleClicked.connect(lambda it, _: self._open_item(it))
        self.tree.currentItemChanged.connect(self._tree_sel)
        lay.addWidget(self.tree, 1)
        self.t_desc = muted("Double-click a template to open it in a new tab.")
        self.t_desc.setStyleSheet(f"color:{T.MUTED}; font-size:11.5px;")
        lay.addWidget(self.t_desc)
        b = QPushButton("Open template in new tab")
        b.clicked.connect(lambda: self._open_item(self.tree.currentItem()))
        lay.addWidget(b)
        return left

    def _filter_tree(self, text):
        words = text.lower().split()
        for gi in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(gi)
            shown = 0
            for ci in range(g.childCount()):
                it = g.child(ci)
                hay = it.data(0, Qt.ItemDataRole.UserRole + 1)
                vis = all(w in hay for w in words)
                it.setHidden(not vis)
                shown += vis
            g.setHidden(shown == 0)
            if words and shown:
                g.setExpanded(True)

    def _build_right(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        bar = QFrame()
        bar.setObjectName("toolbar")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(12, 10, 12, 10)
        outer.setSpacing(8)
        bl = QHBoxLayout()
        bl.setSpacing(6)
        self.b_run = QPushButton("▶  Run")
        self.b_run.setObjectName("run")
        self.b_run.setToolTip("Compile and run  (F5 / Ctrl+Enter)")
        self.b_run.setCursor(Qt.CursorShape.PointingHandCursor)
        self.b_run.clicked.connect(lambda: self.run_active())
        self.b_build = QPushButton("Build")
        self.b_build.setToolTip("Compile only  (F6)")
        self.b_build.clicked.connect(lambda: self.run_active(build_only=True))
        self.b_stop = QPushButton("■  Stop")
        self.b_stop.setObjectName("stop")
        self.b_stop.setToolTip("Kill the running program  (Shift+F5)")
        self.b_stop.setEnabled(False)
        self.b_stop.clicked.connect(self.stop)
        self.b_asm = QPushButton("Assembly")
        self.b_asm.setToolTip("Show the compiler's assembly output for this C file")
        self.b_asm.clicked.connect(self.show_asm)
        for b in (self.b_run, self.b_build, self.b_stop, self.b_asm):
            bl.addWidget(b)
        bl.addSpacing(6)
        self.status = StatusPill("Ready")
        bl.addWidget(self.status)
        bl.addStretch(1)
        b = QPushButton("Open")
        b.setObjectName("ghost")
        b.setToolTip("Open a .c / .py file  (Ctrl+O)")
        b.clicked.connect(self.open_file)
        s_ = QPushButton("Save")
        s_.setObjectName("ghost")
        s_.setToolTip("Save  (Ctrl+S)")
        s_.setToolTip("Save to your library (and to the file, if this tab came from one)  (Ctrl+S)")
        s_.clicked.connect(self.save_all)
        sa = QPushButton("Save as")
        sa.setObjectName("ghost")
        sa.setToolTip("Save a copy as a .c / .py file (also added to your library)")
        sa.clicked.connect(lambda: self.save_file(True))
        zo = QPushButton("A−")
        zo.setObjectName("ghost")
        zo.setToolTip("Smaller editor text  (Ctrl+-, or Ctrl+mouse wheel)")
        zo.clicked.connect(lambda: self._zoom(-1))
        zi = QPushButton("A+")
        zi.setObjectName("ghost")
        zi.setToolTip("Larger editor text  (Ctrl++, or Ctrl+mouse wheel)")
        zi.clicked.connect(lambda: self._zoom(1))
        for x in (zo, zi, b, s_, sa):
            bl.addWidget(x)
        outer.addLayout(bl)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{T.BORDER}; border:none;")
        outer.addWidget(sep)
        ol = QHBoxLayout()
        ol.setSpacing(8)
        self.std = QComboBox()
        self.std.addItems(["c11", "c99", "c17", "gnu11", "c89"])
        self.opt = QComboBox()
        self.opt.addItems(["-O0", "-O1", "-O2", "-O3", "-Os"])
        self.warn = QCheckBox("Warnings")
        self.warn.setToolTip("-Wall -Wextra")
        self.warn.setChecked(True)
        self.extra = QLineEdit()
        self.extra.setPlaceholderText("extra compiler flags, e.g. -DDEBUG")
        self.tmo = QSpinBox()
        self.tmo.setRange(1, 300)
        self.tmo.setValue(10)
        self.tmo.setSuffix(" s")
        self.tmo.setToolTip("Programs running longer than this are killed (catches infinite loops)")
        for lbl, w_ in (("Standard", self.std), ("Optimise", self.opt)):
            l_ = QLabel(lbl)
            l_.setObjectName("muted")
            ol.addWidget(l_)
            ol.addWidget(w_)
        ol.addWidget(self.warn)
        ol.addWidget(self.extra, 1)
        l_ = QLabel("Time limit")
        l_.setObjectName("muted")
        ol.addWidget(l_)
        ol.addWidget(self.tmo)
        outer.addLayout(ol)
        lay.addWidget(bar)
        self.busy_bar = BusyBar()
        lay.addWidget(self.busy_bar)
        lay.setSpacing(6)

        split = QSplitter(Qt.Orientation.Vertical)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(lambda *_: self._update_cursor())
        ecard = QFrame()
        ecard.setObjectName("editorCard")
        el = QVBoxLayout(ecard)
        el.setContentsMargins(1, 4, 1, 0)
        el.setSpacing(0)
        el.addWidget(self.tabs, 1)
        foot = QFrame()
        foot.setStyleSheet("background:#f6f8fd; border:none; border-top:1px solid #e3e9f4; "
                           "border-bottom-left-radius:11px; border-bottom-right-radius:11px;")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(12, 3, 12, 3)
        self.foot_hint = QLabel("F5 run  ·  F6 build  ·  Ctrl+/ comment  ·  Ctrl+wheel zoom")
        self.foot_hint.setObjectName("statusbar")
        self.foot_pos = QLabel("Ln 1, Col 1")
        self.foot_pos.setObjectName("statusbar")
        self.foot_lang = QLabel("C")
        self.foot_lang.setObjectName("langBadge")
        fl.addWidget(self.foot_hint)
        fl.addStretch(1)
        fl.addWidget(self.foot_pos)
        fl.addWidget(QLabel("Spaces: 4"))
        fl.addWidget(self.foot_lang)
        el.addWidget(foot)
        split.addWidget(ecard)

        bottom = QTabWidget()
        self.bottom = bottom
        self.console = Console()
        cw = QWidget()
        cl = QVBoxLayout(cw)
        cl.setContentsMargins(0, 4, 0, 0)
        cl.setSpacing(4)
        cl.addWidget(self.console, 1)
        inrow = QHBoxLayout()
        self.prompt = QLineEdit()
        self.prompt.setPlaceholderText("type here and press Enter to send a line to the running program's stdin")
        self.prompt.returnPressed.connect(self._send_line)
        self.prompt.setFont(_mono_font(10))
        lbl = QLabel("stdin ›")
        lbl.setStyleSheet(f"color:{T.ACCENT}; font-weight:700;")
        inrow.addWidget(lbl)
        inrow.addWidget(self.prompt, 1)
        b = QPushButton("Clear")
        b.setObjectName("ghost")
        b.clicked.connect(self.console.reset)
        inrow.addWidget(b)
        b = QPushButton("Copy")
        b.setObjectName("ghost")
        b.setToolTip("Copy the console text to the clipboard")
        b.clicked.connect(lambda: QApplication.clipboard().setText(self.console.toPlainText()))
        inrow.addWidget(b)
        cl.addLayout(inrow)
        bottom.addTab(cw, "Console")

        self.problems = QTableWidget(0, 4)
        self.problems.setHorizontalHeaderLabels(["", "Line", "Col", "Message"])
        hh = self.problems.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.problems.verticalHeader().setVisible(False)
        self.problems.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.problems.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.problems.cellDoubleClicked.connect(self._problem_click)
        bottom.addTab(self.problems, "Problems")

        self.stdin_box = QPlainTextEdit()
        self.stdin_box.setFont(_mono_font(10))
        self.stdin_box.setPlaceholderText("Optional input fed to the program when it starts (then stdin is closed).\n"
                                          "Leave empty to type interactively in the Console tab.")
        bottom.addTab(self.stdin_box, "Stdin")

        self.asm_view = QPlainTextEdit()
        self.asm_view.setReadOnly(True)
        self.asm_view.setFont(_mono_font(10))
        self.asm_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        bottom.addTab(self.asm_view, "Assembly")

        bottom.addTab(self._build_verify(), "Verify")
        bottom.addTab(self._build_history(), "History")
        split.addWidget(bottom)
        split.setSizes([470, 300])
        lay.addWidget(split, 1)

        return w

    def _build_verify(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Compare program output with the DataComm Studio engine:"))
        self.ref_combo = QComboBox()
        self.ref_combo.addItem("(no reference)", None)
        for k, (title, _) in tp.references().items():
            self.ref_combo.addItem(title, k)
        self.ref_combo.currentIndexChanged.connect(self._ref_changed)
        row.addWidget(self.ref_combo, 1)
        b = QPushButton("Verify now")
        b.setObjectName("primary")
        b.clicked.connect(self.verify)
        row.addWidget(b)
        lay.addLayout(row)
        self.verdict = QLabel("Run a program that has a reference to see PASS / FAIL here.")
        self.verdict.setWordWrap(True)
        lay.addWidget(self.verdict)
        panes = QHBoxLayout()
        self.v_mine = QPlainTextEdit()
        self.v_ref = QPlainTextEdit()
        for p, name in ((self.v_mine, "Your program"), (self.v_ref, "Reference (DCS engine)")):
            p.setReadOnly(True)
            p.setFont(_mono_font(10))
            p.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            col = QVBoxLayout()
            col.addWidget(muted(name))
            col.addWidget(p, 1)
            panes.addLayout(col)
        lay.addLayout(panes, 1)
        return w

    def _shortcuts(self):
        def sc(keys, fn):
            s = QShortcut(QKeySequence(keys), self)
            s.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            s.activated.connect(fn)
        sc("F5", lambda: self.run_active())
        sc("Ctrl+Return", lambda: self.run_active())
        sc("F6", lambda: self.run_active(build_only=True))
        sc("Shift+F5", self.stop)
        sc("Ctrl+S", self.save_all)
        sc("Ctrl+O", self.open_file)

    # ========================================================== compilers
    def _detect(self):
        self.compilers = tc.detect_compilers()
        self.comp_combo.blockSignals(True)
        self.comp_combo.clear()
        for c in self.compilers:
            self.comp_combo.addItem(c.name)
        self.comp_combo.blockSignals(False)
        if self.compilers:
            self.comp_combo.setCurrentIndex(0)
            self._comp_changed()
            self.btn_install.setVisible(False)
        else:
            self.comp_info.setText("<span style='color:%s'><b>No C compiler found.</b></span><br>Click “Install via pip” "
                                   "(needs Python + internet), or install MinGW-w64 / MSYS2 / LLVM and click Re-detect. "
                                   "Python scripts still run." % T.WARN)
            self.comp_info.setTextFormat(Qt.TextFormat.RichText)
            self.btn_install.setVisible(bool(tc.pip_install_zig_cmd()))

    def _comp_changed(self, *_):
        c = self.current_compiler()
        if c:
            self.comp_info.setTextFormat(Qt.TextFormat.PlainText)
            self.comp_info.setText(tc.version_of(c) + "\n" + c.argv[0])

    def current_compiler(self):
        i = self.comp_combo.currentIndex()
        return self.compilers[i] if 0 <= i < len(self.compilers) else None

    def _install_zig(self):
        cmd = tc.pip_install_zig_cmd()
        if not cmd or self.cp:
            return
        self.bottom.setCurrentIndex(0)
        self.console.line("$ " + " ".join(cmd), T.MUTED)
        self.status.setText("Installing ziglang via pip …")
        p = QProcess(self)
        p.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        p.readyReadStandardOutput.connect(lambda: self.console.put(bytes(p.readAllStandardOutput()).decode("utf-8", "replace"), T.MUTED))
        p.finished.connect(lambda code, _s: self._installed(code))
        self.cp = p
        p.start(cmd[0], cmd[1:])

    def _installed(self, code):
        self.cp = None
        self._detect()
        if code == 0 and self.compilers:
            self.console.line("Compiler installed - you can now press Run.", T.GOOD, True)
            self.status.setText("Compiler ready")
        else:
            self.console.line("pip install failed (exit %s). Check your internet connection." % code, T.BAD)
            self.status.setText("Install failed")

    # =========================================================== tabs/files
    def _new_editor(self, lang, code, title, key=None, path=None):
        ed = CodeEditor(lang)
        ed.setPlainText(code)
        ed.setProperty("key", key)
        ed.setProperty("path", path)
        ed.document().setModified(False)
        i = self.tabs.addTab(ed, title)
        ed.document().modificationChanged.connect(lambda _m, e=ed: self._retitle(e))
        ed.cursorPositionChanged.connect(self._update_cursor)
        self.tabs.setCurrentIndex(i)
        ed.setFocus()
        return ed

    def _update_cursor(self):
        ed = self.current_editor()
        if ed is None:
            return
        ln, col, total = ed.cursor_info()
        self.foot_pos.setText(f"Ln {ln}, Col {col}   ({total} lines)")
        self.foot_lang.setText("C" if ed.lang == "c" else "Python")

    def _zoom(self, d):
        ed = self.current_editor()
        if ed:
            ed.zoom(d)

    def _retitle(self, ed):
        i = self.tabs.indexOf(ed)
        if i >= 0:
            base = ed.property("title") or "untitled"
            self.tabs.setTabText(i, base + (" •" if ed.document().isModified() else ""))

    def open_template(self, key):
        t = tp.BY_KEY[key]
        for i in range(self.tabs.count()):
            if self.tabs.widget(i).property("key") == key:
                self.tabs.setCurrentIndex(i)
                self._sync_ref(key)
                return
        self.counter += 1
        ext = "c" if t.lang == "c" else "py"
        name = f"{key.split('_', 1)[1]}.{ext}"
        ed = self._new_editor(t.lang, t.code, name, key)
        ed.setProperty("title", name)
        self._retitle(ed)
        self._sync_ref(key)

    def _open_item(self, it):
        key = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if not key:
            return
        if key.startswith("lib:"):
            self.open_saved(key[4:])
        else:
            self.open_template(key)

    def _tree_sel(self, it, _prev):
        k = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if k and k.startswith("lib:"):
            d = get_store().get_doc("code", k[4:])
            self.t_desc.setText(f"Saved program · last saved {_time.strftime('%d %b %H:%M', _time.localtime(d['updated_at']))}"
                                "\nRight-click for older versions or delete." if d else "")
        elif k:
            t = tp.BY_KEY[k]
            self.t_desc.setText(t.desc + ("\n✓ Verifiable against the DCS engine." if t.expected else ""))
        else:
            self.t_desc.setText("Double-click a template to open it in a new tab.")

    def _close_tab(self, i):
        ed = self.tabs.widget(i)
        if ed.document().isModified():
            r = QMessageBox.question(self, "Close tab", "This tab has unsaved changes. Close it anyway?")
            if r != QMessageBox.StandardButton.Yes:
                return
        self.tabs.removeTab(i)
        ed.deleteLater()
        if self.tabs.count() == 0:
            self.open_template("c_blank")

    def current_editor(self):
        return self.tabs.currentWidget()

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open source file", "", "Source (*.c *.h *.py *.txt);;All files (*)")
        if not path:
            return
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            code = f.read()
        lang = "py" if path.lower().endswith(".py") else "c"
        ed = self._new_editor(lang, code, os.path.basename(path), None, path)
        ed.setProperty("title", os.path.basename(path))

    # ---------------------------------------------------- saved data (backend)
    def _store_code(self, ed):
        name = ed.property("lib")
        get_store().save_doc("code", name, ed.toPlainText(), ed.lang)
        self._refresh_saved()

    def save_all(self):
        """Ctrl+S: keep the program in your library (asks for a name the first time) and in its file if it has one."""
        ed = self.current_editor()
        if not ed:
            return
        if not ed.property("lib"):
            ext = "py" if ed.lang == "py" else "c"
            default = ed.property("title") or f"program.{ext}"
            name, ok = QInputDialog.getText(self, "Save program", "Name (kept in your library):", text=default)
            name = name.strip()
            if not ok or not name:
                return
            if "." not in name:
                name += "." + ext
            ed.setProperty("lib", name)
            ed.setProperty("title", name)
        self._store_code(ed)
        path = ed.property("path")
        if path:
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(ed.toPlainText())
        ed.document().setModified(False)
        self._retitle(ed)
        self.status.setText(f"Saved “{ed.property('lib')}” to your library" + (" and file" if path else ""))

    def _refresh_saved(self):
        g = self.saved_group
        g.takeChildren()
        docs = get_store().list_docs("code")
        for d in docs:
            it = QTreeWidgetItem([d["name"]])
            it.setIcon(0, _badge_icon("py" if d["lang"] == "py" else "c"))
            it.setData(0, Qt.ItemDataRole.UserRole, "lib:" + d["name"])
            it.setData(0, Qt.ItemDataRole.UserRole + 1, f"{d['name']} saved my".lower())
            it.setForeground(0, QColor(T.TEXT))
            g.addChild(it)
        g.setHidden(not docs)
        g.setExpanded(True)

    def open_saved(self, name, rev_id=None):
        d = get_store().get_doc("code", name)
        if d is None:
            return
        code = d["content"]
        if rev_id:
            r = get_store().get_revision(rev_id)
            code = r["content"] if r else code
        else:
            for i in range(self.tabs.count()):
                if self.tabs.widget(i).property("lib") == name:
                    self.tabs.setCurrentIndex(i)
                    return
        ed = self._new_editor(d["lang"] or ("py" if name.endswith(".py") else "c"), code,
                              name + (" (old)" if rev_id else ""), None, None)
        ed.setProperty("title", name)
        if not rev_id:
            ed.setProperty("lib", name)
        else:
            ed.document().setModified(True)
        self._retitle(ed)

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        key = it.data(0, Qt.ItemDataRole.UserRole) if it else None
        if not key or not key.startswith("lib:"):
            return
        name = key[4:]
        m = QMenu(self)
        m.addAction("Open", lambda: self.open_saved(name))
        d = get_store().get_doc("code", name)
        revs = get_store().revisions(d["id"]) if d else []
        if len(revs) > 1:
            sub = m.addMenu("Open an older version")
            for r in revs[1:12]:
                sub.addAction(_time.strftime("%d %b %Y  %H:%M:%S", _time.localtime(r["saved_at"])),
                              lambda rid=r["id"]: self.open_saved(name, rid))
        m.addSeparator()
        m.addAction("Delete from library", lambda: self._delete_saved(name))
        m.exec(self.tree.viewport().mapToGlobal(pos))

    def _delete_saved(self, name):
        if QMessageBox.question(self, "Delete", f"Delete “{name}” and all its versions from your library?") \
                == QMessageBox.StandardButton.Yes:
            get_store().delete_doc("code", name)
            for i in range(self.tabs.count()):
                if self.tabs.widget(i).property("lib") == name:
                    self.tabs.widget(i).setProperty("lib", None)
            self._refresh_saved()

    # session: open tabs come back after a restart
    def _save_session(self):
        try:
            tabs = []
            for i in range(self.tabs.count()):
                e = self.tabs.widget(i)
                code = e.toPlainText()
                if len(code) > 300_000:
                    continue
                tabs.append({"lang": e.lang, "code": code, "title": e.property("title"), "key": e.property("key"),
                             "lib": e.property("lib"), "path": e.property("path"),
                             "modified": e.document().isModified()})
            get_store().set("code_session", {"tabs": tabs, "current": self.tabs.currentIndex()})
            get_store().set("code_options", {"std": self.std.currentText(), "opt": self.opt.currentText(),
                                             "warn": self.warn.isChecked(), "extra": self.extra.text(),
                                             "tmo": self.tmo.value()})
        except Exception:  # noqa: BLE001 - a storage problem must never interrupt the lab
            pass

    def _restore_session(self):
        try:
            st = get_store()
            o = st.get("code_options")
            if o:
                self.std.setCurrentText(o["std"])
                self.opt.setCurrentText(o["opt"])
                self.warn.setChecked(o["warn"])
                self.extra.setText(o["extra"])
                self.tmo.setValue(o["tmo"])
            data = st.get("code_session")
            if not data or not data.get("tabs"):
                return False
            for t in data["tabs"]:
                ed = self._new_editor(t["lang"], t["code"], t.get("title") or "untitled", t.get("key"), t.get("path"))
                ed.setProperty("title", t.get("title") or "untitled")
                ed.setProperty("lib", t.get("lib"))
                ed.document().setModified(bool(t.get("modified")))
                self._retitle(ed)
            self.tabs.setCurrentIndex(max(0, min(self.tabs.count() - 1, data.get("current", 0))))
            ed = self.current_editor()
            if ed is not None and ed.property("key"):
                self._sync_ref(ed.property("key"))
            return self.tabs.count() > 0
        except Exception:  # noqa: BLE001
            return False

    # run history
    def _build_history(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        row.addWidget(muted("Every run is remembered, even after you close the program."))
        row.addStretch(1)
        b = QPushButton("Clear history")
        b.setObjectName("ghost")
        b.clicked.connect(lambda: (get_store().clear_runs(), self._refresh_history()))
        row.addWidget(b)
        lay.addLayout(row)
        self.history = QTableWidget(0, 6)
        self.history.setHorizontalHeaderLabels(["When", "Program", "Language", "Result", "Time", "Verify"])
        hh = self.history.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.history.verticalHeader().setVisible(False)
        self.history.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        lay.addWidget(self.history, 1)
        return w

    def _refresh_history(self):
        runs = get_store().recent_runs(200)
        self.history.setRowCount(len(runs))
        for r, d in enumerate(runs):
            ok = d["status"] == "ok"
            vals = [_time.strftime("%d %b  %H:%M:%S", _time.localtime(d["ts"])), d["program"],
                    "C" if d["lang"] == "c" else "Python",
                    ("✔ " if ok else "✖ ") + d["status"] + (f" (exit {d['exit_code']})" if d["exit_code"] not in (None, 0) else ""),
                    f"{d['duration_ms']:.0f} ms" if d["duration_ms"] is not None else "-", d["verify"] or "-"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 3:
                    it.setForeground(QColor(T.GOOD if ok else T.BAD))
                if c == 5 and v in ("PASS", "MISMATCH"):
                    it.setForeground(QColor(T.GOOD if v == "PASS" else T.BAD))
                self.history.setItem(r, c, it)

    def _record_run(self, ed, status, code, ms):
        try:
            name = (ed.property("lib") or ed.property("title") or "untitled") if ed else "untitled"
            get_store().add_run(name, ed.lang if ed else "c", status, code, ms, self._last_verify)
            self._refresh_history()
        except Exception:  # noqa: BLE001
            pass

    def save_file(self, as_new):
        ed = self.current_editor()
        if not ed:
            return
        path = ed.property("path")
        if as_new or not path:
            ext = "py" if ed.lang == "py" else "c"
            path, _ = QFileDialog.getSaveFileName(self, "Save source file", ed.property("title") or f"program.{ext}",
                                                  "C source (*.c);;Python (*.py);;All files (*)")
            if not path:
                return
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(ed.toPlainText())
        ed.setProperty("path", path)
        ed.setProperty("title", os.path.basename(path))
        if not ed.property("lib"):
            ed.setProperty("lib", os.path.basename(path))
        self._store_code(ed)
        ed.document().setModified(False)
        self._retitle(ed)
        self.status.setText(f"Saved {path}")

    # ============================================================ running
    def _busy(self):
        return (self.cp is not None) or (self.rp is not None)

    def _set_busy(self, busy, text=None):
        for b in (self.b_run, self.b_build, self.b_asm):
            b.setEnabled(not busy)
        self.b_stop.setEnabled(busy)
        self.busy_bar.set_active(busy)
        if text:
            self.status.setText(text)

    def run_active(self, build_only=False):
        ed = self.current_editor()
        if ed is None or self._busy():
            return
        self.last_tab = ed
        self.console.reset()
        self.bottom.setCurrentIndex(0)
        self.problems.setRowCount(0)
        ed.set_diagnostics([])
        self.killed_reason = None
        if ed.lang == "py":
            if build_only:
                self.console.line("Python needs no build step.", T.MUTED)
                return
            self._start_python(ed)
            return
        comp = self.current_compiler()
        if not comp:
            self.console.line("No C compiler available.", T.BAD, True)
            self.console.line("Click “Install via pip” in the left panel, or install MinGW-w64 / MSYS2 / LLVM, "
                              "then press Re-detect.", T.WARN)
            return
        src = os.path.join(self.ws, "prog.c")
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(ed.toPlainText())
        exe = os.path.join(self.ws, "prog" + tc.EXE)
        if os.path.exists(exe):
            try:
                os.remove(exe)
            except OSError:
                pass
        cmd = tc.compile_cmd(comp, src, exe, self.std.currentText(), self.opt.currentText(), self.warn.isChecked(),
                             self.extra.text())
        self.console.line("$ " + " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd))
                          .replace(self.ws + os.sep, ""), T.MUTED)
        self.pending_run = not build_only
        self._set_busy(True, "Compiling …")
        self.t0 = time.perf_counter()
        p = QProcess(self)
        p.setWorkingDirectory(self.ws)
        p.finished.connect(lambda code, _s, e=ed: self._compiled(code, e, exe))
        p.errorOccurred.connect(lambda err: self._proc_error(err, "compiler"))
        self.cp = p
        p.start(cmd[0], cmd[1:])

    def _proc_error(self, err, what):
        if err == QProcess.ProcessError.FailedToStart:
            self.console.line(f"Could not start the {what}.", T.BAD, True)
            self.cp = None
            self.rp = None
            self._set_busy(False, "Ready")

    def _compiled(self, code, ed, exe):
        p = self.cp
        self.cp = None
        if p is None:
            return
        out = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
        err = bytes(p.readAllStandardError()).decode("utf-8", "replace")
        dt = (time.perf_counter() - self.t0) * 1000
        text = (err + out).replace(self.ws + os.sep, "").replace("prog.c", "main.c")
        diags = tc.parse_diagnostics(text)
        self._show_diags(ed, diags)
        if text.strip():
            for ln in text.splitlines():
                col = T.BAD if "error" in ln else T.WARN if "warning" in ln else T.MUTED
                self.console.line(ln, col)
        ne = sum(1 for d in diags if d["sev"] == "error")
        nw = sum(1 for d in diags if d["sev"] == "warning")
        if code != 0:
            self.console.line(f"Build failed - {ne} error(s), {nw} warning(s).", T.BAD, True)
            self._last_verify = ""
            self._record_run(ed, "build failed", code, dt)
            if diags:
                self.bottom.setCurrentIndex(1)
            self._set_busy(False, f"Build failed ({ne} errors)")
            return
        self.console.line(f"Build OK in {dt:.0f} ms" + (f" - {nw} warning(s)" if nw else ""), T.GOOD, True)
        if not self.pending_run:
            self._set_busy(False, f"Build OK ({dt:.0f} ms)")
            return
        self._start_program([exe], ed)

    def _show_diags(self, ed, diags):
        ed.set_diagnostics(diags)
        self.problems.setRowCount(len(diags))
        for r, d in enumerate(diags):
            mark = QTableWidgetItem("●")
            mark.setForeground(QColor(T.BAD if d["sev"] == "error" else T.WARN if d["sev"] == "warning" else T.MUTED))
            self.problems.setItem(r, 0, mark)
            self.problems.setItem(r, 1, QTableWidgetItem(str(d["line"])))
            self.problems.setItem(r, 2, QTableWidgetItem(str(d["col"])))
            self.problems.setItem(r, 3, QTableWidgetItem(f"{d['sev']}: {d['msg']}"))
        self.bottom.setTabText(1, f"Problems ({len(diags)})" if diags else "Problems")

    def _problem_click(self, row, _col):
        ed = self.last_tab or self.current_editor()
        if ed is not None:
            ed.goto_line(int(self.problems.item(row, 1).text()), int(self.problems.item(row, 2).text()))

    def _start_python(self, ed):
        py = tc.find_python()
        if not py:
            self.console.line("Python was not found on PATH (the packaged .exe cannot run scripts by itself).", T.BAD, True)
            self.console.line("Install Python 3 from python.org and tick “Add to PATH”.", T.WARN)
            return
        script = os.path.join(self.ws, "script.py")
        with open(script, "w", encoding="utf-8", newline="\n") as f:
            f.write(ed.toPlainText())
        self.pending_run = True
        self._start_program(tc.run_python_cmd(py, script), ed)

    def _start_program(self, argv, ed):
        self.last_stdout = ""
        self.console.line("─" * 48, T.BORDER)
        self.t0 = time.perf_counter()
        p = QProcess(self)
        p.setWorkingDirectory(self.ws)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", tc.project_root() + os.pathsep + env.value("PYTHONPATH", ""))
        env.insert("PYTHONUNBUFFERED", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        p.setProcessEnvironment(env)
        p.readyReadStandardOutput.connect(self._on_out)
        p.readyReadStandardError.connect(self._on_err)
        p.finished.connect(lambda code, st, e=ed: self._finished(code, st, e))
        p.errorOccurred.connect(lambda err: self._proc_error(err, "program"))
        self.rp = p
        self._set_busy(True, "Running …")
        p.start(argv[0], argv[1:])
        data = self.stdin_box.toPlainText()
        if data:
            p.write((data if data.endswith("\n") else data + "\n").encode("utf-8"))
            p.closeWriteChannel()
        self.timer.start(self.tmo.value() * 1000)
        if not data:
            self.prompt.setFocus()

    def _on_out(self):
        if not self.rp:
            return
        s = bytes(self.rp.readAllStandardOutput()).decode("utf-8", "replace")
        self.last_stdout += s
        self.console.put(s)
        self._limit()

    def _on_err(self):
        if not self.rp:
            return
        s = bytes(self.rp.readAllStandardError()).decode("utf-8", "replace")
        self.console.put(s, T.BAD)
        self._limit()
        if self.last_tab is not None and self.last_tab.lang == "py":
            self._py_traceback(s)

    def _py_traceback(self, text):
        hits = re.findall(r'File ".*?script\.py", line (\d+)', text)
        if hits and self.last_tab is not None:
            line = int(hits[-1])
            msg = [l for l in text.strip().splitlines() if l.strip()][-1]
            self._show_diags(self.last_tab, [{"file": "script.py", "line": line, "col": 1, "sev": "error", "msg": msg}])

    def _limit(self):
        if self.console.chars > MAX_OUT and self.rp:
            self.killed_reason = "output limit"
            self.rp.kill()

    def _timeout(self):
        if self.rp:
            self.killed_reason = f"time limit ({self.tmo.value()} s)"
            self.rp.kill()

    def _send_line(self):
        t = self.prompt.text()
        self.prompt.clear()
        if self.rp and self.rp.state() == QProcess.ProcessState.Running:
            self.console.line(t, T.ACCENT)
            self.rp.write((t + "\n").encode("utf-8"))

    def _finished(self, code, status, ed):
        self.timer.stop()
        self._last_verify = ""
        p = self.rp
        if p is not None:
            self.last_stdout += bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
        self.rp = None
        dt = (time.perf_counter() - self.t0) * 1000
        if self.killed_reason:
            self.console.line(f"\n■ Stopped: {self.killed_reason}", T.WARN, True)
            msg = f"Stopped - {self.killed_reason}"
        elif status == QProcess.ExitStatus.CrashExit:
            self.console.line(f"\n✖ Program crashed (exit code {code}) - check for out-of-range indexes or NULL pointers.", T.BAD, True)
            msg = "Crashed"
        else:
            col = T.GOOD if code == 0 else T.WARN
            self.console.line(f"\n● Exited with code {code} in {dt:.0f} ms", col, True)
            msg = f"Exit {code} · {dt:.0f} ms"
        self._set_busy(False, msg)
        key = ed.property("key") if ed else None
        if key and tp.BY_KEY.get(key) and tp.BY_KEY[key].expected:
            self._sync_ref(key)
        if self.ref_combo.currentData():
            self.verify(switch=bool(key and not self.killed_reason))
        if self.killed_reason:
            self._record_run(ed, "stopped", code, dt)
        elif status == QProcess.ExitStatus.CrashExit:
            self._record_run(ed, "crashed", code, dt)
        else:
            self._record_run(ed, "ok" if code == 0 else "failed", code, dt)

    def stop(self):
        if self.rp:
            self.killed_reason = "stopped by you"
            self.rp.kill()
        elif self.cp:
            self.cp.kill()
            self.cp = None
            self._set_busy(False, "Cancelled")

    # =========================================================== assembly
    def show_asm(self):
        ed = self.current_editor()
        comp = self.current_compiler()
        if not ed or ed.lang != "c" or not comp or self._busy():
            self.status.setText("Assembly view needs a C tab and a compiler")
            return
        src = os.path.join(self.ws, "prog.c")
        with open(src, "w", encoding="utf-8", newline="\n") as f:
            f.write(ed.toPlainText())
        out = os.path.join(self.ws, "prog.s")
        cmd = tc.compile_cmd(comp, src, out, self.std.currentText(), self.opt.currentText(), False, self.extra.text(), asm=True)
        p = QProcess(self)
        p.setWorkingDirectory(self.ws)
        self._set_busy(True, "Generating assembly …")

        def done(code, _s):
            self.cp = None
            err = bytes(p.readAllStandardError()).decode("utf-8", "replace")
            if code == 0 and os.path.exists(out):
                with open(out, "r", encoding="utf-8", errors="replace") as f:
                    txt = "\n".join(l for l in f.read().splitlines() if not l.strip().startswith((".ident", ".section\t.note")))
                self.asm_view.setPlainText(txt)
                self.bottom.setCurrentIndex(3)
                self._set_busy(False, f"Assembly generated ({self.opt.currentText()})")
            else:
                self.console.line(err, T.BAD)
                self.bottom.setCurrentIndex(0)
                self._set_busy(False, "Assembly failed - fix the build errors first")
        p.finished.connect(done)
        p.errorOccurred.connect(lambda e: self._proc_error(e, "compiler"))
        self.cp = p
        p.start(cmd[0], cmd[1:])

    # ============================================================ verify
    def _sync_ref(self, key):
        i = self.ref_combo.findData(key)
        self.ref_combo.setCurrentIndex(i if i >= 0 else 0)

    def _ref_changed(self, *_):
        k = self.ref_combo.currentData()
        if k:
            self.v_ref.setPlainText(tp.BY_KEY[k].expected())
        else:
            self.v_ref.clear()
            self.verdict.setText("Pick a reference to compare against.")

    def verify(self, switch=True):
        k = self.ref_combo.currentData()
        if not k:
            self.verdict.setText("Pick a reference to compare against.")
            return
        exp = tp.BY_KEY[k].expected()
        self.v_ref.setPlainText(exp)
        self.v_mine.setPlainText(self.last_stdout)
        if not self.last_stdout.strip():
            self.verdict.setText("<span style='color:%s'>Run your program first - there is no output to compare.</span>" % T.WARN)
            return
        ok, msg = tp.compare(self.last_stdout, exp)
        col = T.GOOD if ok else T.BAD
        head = "✔ PASS" if ok else "✖ MISMATCH"
        self._last_verify = "PASS" if ok else "MISMATCH"
        self.verdict.setText(f"<span style='color:{col}; font-size:16px; font-weight:700'>{head}</span> "
                             f"<span style='color:{T.MUTED}'>{msg.replace(chr(10), '<br>').replace('  ', '&nbsp;&nbsp;')}</span>")
        self.bottom.setTabText(4, "Verify ✔" if ok else "Verify ✖")
        if switch:
            self.bottom.setCurrentIndex(4)

    # ============================================================ cleanup
    def shutdown(self):
        self._save_session()
        for p in (self.rp, self.cp):
            if p is not None:
                try:
                    p.kill()
                    p.waitForFinished(500)
                except Exception:
                    pass
        shutil.rmtree(self.ws, ignore_errors=True)
