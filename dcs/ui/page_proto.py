"""Lab 6 - Protocol Lab: real Ethernet / IPv4 / UDP / ICMP / HDLC frames, bit-exact, with corruption tests."""
import html
import random
import struct

import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QLineEdit, QPushButton, QCheckBox, QSpinBox,
                             QTableWidget, QTableWidgetItem, QHeaderView, QSplitter, QTextBrowser, QLabel, QComboBox)
from PyQt6.QtGui import QColor

from ..core import protocols as P, linecode
from . import theme as T
from .widgets import PlotCanvas, Tile, LabeledSlider, ControlPanel, combo, labeled, section, muted, Debounce

MODES = ["Ethernet II + IPv4 + UDP", "Ethernet II + IPv4 + ICMP echo", "HDLC frame (bit-oriented, FCS-16)"]
RATES = {"10 Mbit/s (10BASE-T)": 10e6, "100 Mbit/s (Fast Ethernet)": 100e6, "1 Gbit/s": 1e9}


def _fmt_time(s):
    if s < 1e-6:
        return f"{s * 1e9:.0f} ns"
    if s < 1e-3:
        return f"{s * 1e6:.2f} µs"
    return f"{s * 1e3:.2f} ms"


class ProtocolPage(QWidget):
    TITLE = "Protocol Lab - real Ethernet / IPv4 / UDP / HDLC frames with live checksums"

    def __init__(self):
        super().__init__()
        self.frame = None
        self.stream = None            # HDLC bit stream
        self.flips = []               # corrupted positions (byte,bit) or bit index
        self.sel = None
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        root.addWidget(self._controls())
        root.addLayout(self._right(), 1)
        self._mode_changed()

    # ------------------------------------------------------------------ UI
    def _controls(self):
        cp = ControlPanel(320)
        self.deb = Debounce(self.rebuild, 120)
        cp.add(section("Protocol stack"))
        self.mode = combo(MODES)
        self.mode.currentIndexChanged.connect(lambda *_: self._mode_changed())
        cp.add(self.mode)
        self.eth_w = QWidget()
        el = QVBoxLayout(self.eth_w)
        el.setContentsMargins(0, 0, 0, 0)
        self.dmac = QLineEdit("aa:bb:cc:00:00:02")
        self.smac = QLineEdit("aa:bb:cc:00:00:01")
        self.sip = QLineEdit("192.168.1.10")
        self.dip = QLineEdit("192.168.1.20")
        for lab, w in (("Destination MAC", self.dmac), ("Source MAC", self.smac), ("Source IP", self.sip), ("Destination IP", self.dip)):
            el.addWidget(labeled(lab, w))
            w.textChanged.connect(self.deb)
        self.vlan_on = QCheckBox("802.1Q VLAN tag")
        self.vlan_on.setStyleSheet(f"QCheckBox {{ color: {T.TEXT}; }}")
        self.vlan_on.toggled.connect(self.deb)
        el.addWidget(self.vlan_on)
        r = QHBoxLayout()
        self.vid = QSpinBox()
        self.vid.setRange(1, 4094)
        self.vid.setValue(10)
        self.pcp = QSpinBox()
        self.pcp.setRange(0, 7)
        for w in (self.vid, self.pcp):
            w.valueChanged.connect(self.deb)
        r.addWidget(labeled("VLAN ID", self.vid))
        r.addWidget(labeled("Priority", self.pcp))
        el.addLayout(r)
        r = QHBoxLayout()
        self.sport = QSpinBox()
        self.sport.setRange(1, 65535)
        self.sport.setValue(40000)
        self.dport = QSpinBox()
        self.dport.setRange(1, 65535)
        self.dport.setValue(5000)
        self.ttl = QSpinBox()
        self.ttl.setRange(1, 255)
        self.ttl.setValue(64)
        for w in (self.sport, self.dport, self.ttl):
            w.valueChanged.connect(self.deb)
        r.addWidget(labeled("Src port", self.sport))
        r.addWidget(labeled("Dst port", self.dport))
        r.addWidget(labeled("TTL", self.ttl))
        el.addLayout(r)
        cp.add(self.eth_w)
        self.hdlc_w = QWidget()
        hl = QVBoxLayout(self.hdlc_w)
        hl.setContentsMargins(0, 0, 0, 0)
        self.haddr = QLineEdit("FF")
        self.hctrl = QLineEdit("03")
        for lab, w in (("Address (hex)", self.haddr), ("Control (hex)", self.hctrl)):
            hl.addWidget(labeled(lab, w))
            w.textChanged.connect(self.deb)
        cp.add(self.hdlc_w)
        self.payload = QLineEdit("Hello, DataComm!")
        self.payload.textChanged.connect(self.deb)
        cp.add(labeled("Payload text", self.payload))
        cp.add(section("Link"))
        self.rate = combo(list(RATES), "100 Mbit/s (Fast Ethernet)")
        self.rate.currentIndexChanged.connect(self.deb)
        cp.add(labeled("Line rate", self.rate))
        self.dist = cp.add(LabeledSlider("Cable length", 1, 10000, 100, 1, "{:g}", "m", log=True))
        self.dist.valueChanged.connect(self.deb)
        self.err = QLabel("")
        self.err.setWordWrap(True)
        self.err.setStyleSheet(f"color:{T.BAD};")
        cp.add(self.err)
        cp.add(muted("Checksums, CRC-32 FCS and the HDLC FCS-16 are the real algorithms - the bytes shown would be "
                     "valid on a real wire and in Wireshark."))
        return cp

    def _right(self):
        r = QVBoxLayout()
        r.setSpacing(10)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.t_size = Tile("Frame size")
        self.t_wire = Tile("On the wire (+preamble, +gap)")
        self.t_eff = Tile("Payload efficiency")
        self.t_ser = Tile("Serialisation time")
        self.t_lat = Tile("Latency (ser. + prop.)")
        for t in (self.t_size, self.t_wire, self.t_eff, self.t_ser, self.t_lat):
            tiles.addWidget(t)
        r.addLayout(tiles)
        self.tabs = QTabWidget()
        # --- anatomy
        sp = QSplitter(Qt.Orientation.Vertical)
        self.hexv = QTextBrowser()
        sp.addWidget(self.hexv)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Layer", "Offset", "Bytes", "Field", "Value", "Meaning"])
        hh = self.table.horizontalHeader()
        for i in range(5):
            hh.setSectionResizeMode(i, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.itemSelectionChanged.connect(self._row_selected)
        sp.addWidget(self.table)
        sp.setSizes([260, 380])
        self.tabs.addTab(sp, "Frame anatomy")
        # --- wire
        w = QWidget()
        wl = QVBoxLayout(w)
        wl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        self.wcode = combo(["Manchester", "Differential Manchester", "NRZ-L", "NRZ-I", "AMI"])
        self.wcode.currentIndexChanged.connect(self._plot_wire)
        self.wstart = QSpinBox()
        self.wstart.setRange(0, 5000)
        self.wstart.valueChanged.connect(self._plot_wire)
        self.wlen = combo(["8 bytes", "12 bytes", "16 bytes", "24 bytes"], "8 bytes")
        self.wlen.currentIndexChanged.connect(self._plot_wire)
        row.addWidget(labeled("Line code (10BASE-T uses Manchester)", self.wcode), 2)
        row.addWidget(labeled("Start at wire byte", self.wstart), 1)
        row.addWidget(labeled("Window", self.wlen), 1)
        wl.addLayout(row)
        self.p_wire = PlotCanvas()
        wl.addWidget(self.p_wire, 1)
        self.wnote = muted("")
        wl.addWidget(self.wnote)
        self.tabs.addTab(w, "On the wire")
        # --- corrupt & verify
        c = QWidget()
        cl = QVBoxLayout(c)
        cl.setContentsMargins(0, 4, 0, 0)
        row = QHBoxLayout()
        self.cbyte = QSpinBox()
        self.cbit = QSpinBox()
        self.cbit.setRange(0, 7)
        self.lab_byte = QLabel("Byte index")
        row.addWidget(labeled("Byte index (bit index for HDLC)", self.cbyte), 2)
        self.cbit_w = labeled("Bit (0 = MSB)", self.cbit)
        row.addWidget(self.cbit_w, 1)
        b = QPushButton("Flip this bit")
        b.setObjectName("accent")
        b.clicked.connect(self._flip_here)
        b2 = QPushButton("Random bit")
        b2.clicked.connect(self._flip_random)
        b3 = QPushButton("8-bit burst")
        b3.clicked.connect(self._flip_burst)
        b4 = QPushButton("Reset")
        b4.clicked.connect(self._reset_flips)
        for x in (b, b2, b3, b4):
            row.addWidget(x, 0, Qt.AlignmentFlag.AlignBottom)
        cl.addLayout(row)
        self.refcs = QCheckBox("A faulty switch corrupts the frame INSIDE the device and recomputes the FCS afterwards "
                               "(only the IP / UDP / ICMP checksums can catch this)")
        self.refcs.toggled.connect(self._verify)
        cl.addWidget(self.refcs)
        self.verdict = QLabel("")
        self.verdict.setWordWrap(True)
        cl.addWidget(self.verdict)
        self.vtable = QTableWidget(0, 3)
        self.vtable.setHorizontalHeaderLabels(["Receiver check", "Result", "Detail"])
        vh = self.vtable.horizontalHeader()
        vh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        vh.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        vh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.vtable.verticalHeader().setVisible(False)
        self.vtable.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        cl.addWidget(self.vtable)
        self.hex2 = QTextBrowser()
        cl.addWidget(self.hex2, 1)
        self.tabs.addTab(c, "Corrupt and verify")
        r.addWidget(self.tabs, 1)
        return r

    # -------------------------------------------------------------- building
    def _mode_changed(self):
        h = self.mode.currentIndex() == 2
        self.eth_w.setVisible(not h)
        self.hdlc_w.setVisible(h)
        self.cbit_w.setVisible(not h)
        self.wcode.setCurrentText("NRZ-I" if h else "Manchester")
        self.rebuild()

    def rebuild(self):
        if not hasattr(self, "tabs"):
            return
        try:
            data = self.payload.text().encode("utf-8")
            if self.mode.currentIndex() == 2:
                addr, ctl = int(self.haddr.text() or "0", 16), int(self.hctrl.text() or "0", 16)
                if not (0 <= addr < 256 and 0 <= ctl < 256):
                    raise ValueError("Address and control must be one byte (00-FF)")
                self.frame, self.stream = P.build_hdlc(data, addr, ctl)
            else:
                l4 = "udp" if self.mode.currentIndex() == 0 else "icmp"
                self.frame = P.build_ethernet(self.dmac.text(), self.smac.text(), self.sip.text(), self.dip.text(), l4,
                                              data, self.sport.value(), self.dport.value(), self.ttl.value(),
                                              vlan=self.vid.value() if self.vlan_on.isChecked() else None,
                                              pcp=self.pcp.value())
                self.stream = None
        except ValueError as e:
            self.err.setText(str(e))
            return
        self.err.setText("")
        self.flips = []
        self.sel = None
        n = self.stream and len(self.stream) or len(self.frame.data)
        self.cbyte.setRange(0, (len(self.stream) - 1) if self.stream else (len(self.frame.data) - 1))
        self.wstart.setMaximum(max(0, (len(P.wire_bits(self.frame.data)) if not self.stream else len(self.stream)) // 8 - 4))
        self._tiles()
        self._fill_table()
        self._render_hex()
        self._plot_wire()
        self._verify()

    def _tiles(self):
        f = self.frame
        rate = RATES[self.rate.currentText()]
        if f.kind == "ethernet":
            t = P.timing(f, rate, self.dist.value())
            self.t_size.set(f"{t['frame_bytes']} B", T.ACCENT)
            self.t_wire.set(f"{t['wire_bytes']} B / {t['with_gap']} B", T.TEXT)
            self.t_eff.set(f"{t['efficiency'] * 100:.1f} %", T.GOOD if t["efficiency"] > 0.5 else T.WARN)
            self.t_ser.set(_fmt_time(t["serialisation_s"]), T.TEXT)
            self.t_lat.set(_fmt_time(t["total_s"]), T.PINK)
        else:
            nbits = len(self.stream)
            payload = next((x.len for x in f.fields if x.layer == "Data"), 0)
            ser = nbits / rate
            prop = self.dist.value() / (299_792_458 * 0.66)
            self.t_size.set(f"{len(f.data)} B", T.ACCENT)
            self.t_wire.set(f"{nbits} bits (+{len(f.stuffed_positions)} stuffed)", T.TEXT)
            self.t_eff.set(f"{payload * 8 / nbits * 100:.1f} %", T.GOOD if payload * 8 / nbits > 0.5 else T.WARN)
            self.t_ser.set(_fmt_time(ser), T.TEXT)
            self.t_lat.set(_fmt_time(ser + prop), T.PINK)

    def _fill_table(self):
        fs = self.frame.fields
        self.table.setRowCount(len(fs))
        for r, f in enumerate(fs):
            raw = self.frame.data[f.off:f.off + f.len]
            vals = [f.layer, str(f.off), str(f.len), f.name, f.value, f.note]
            hexs = raw.hex(" ").upper()
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    it.setForeground(QColor(P.LAYER_COLORS.get(f.layer, T.TEXT)))
                if c == 4:
                    it.setToolTip(f"bytes: {hexs}")
                self.table.setItem(r, c, it)
        self.table.resizeRowsToContents()

    def _row_selected(self):
        rows = self.table.selectionModel().selectedRows()
        self.sel = self.frame.fields[rows[0].row()] if rows and self.frame else None
        self._render_hex()

    # ------------------------------------------------------------- hex dump
    def _hex_html(self, data, ref=None, sel=None):
        lines = []
        for base in range(0, len(data), 16):
            chunk = data[base:base + 16]
            hx, asc = [], []
            for i, b in enumerate(chunk):
                idx = base + i
                f = self.frame.field_at(idx)
                col = P.LAYER_COLORS.get(f.layer, T.TEXT) if f else T.TEXT
                style = f"color:{col};"
                if ref is not None and idx < len(ref) and ref[idx] != b:
                    style = f"color:#fff;background:{T.BAD};font-weight:700;"
                elif sel is not None and sel.off <= idx < sel.off + sel.len:
                    style = f"color:#ffffff;background:{col};font-weight:700;"
                ch = chr(b) if 32 <= b < 127 else "."
                hx.append(f'<span style="{style}">{b:02X}</span>')
                asc.append(f'<span style="{style}">{html.escape(ch)}</span>')
            pad = "&nbsp;&nbsp;&nbsp;" * (16 - len(chunk))
            lines.append(f'<span style="color:{T.MUTED}">{base:04X}</span>&nbsp;&nbsp;' + " ".join(hx) + pad +
                         f'&nbsp;&nbsp;<span style="color:{T.MUTED}">|</span>' + "".join(asc))
        legend = " &nbsp; ".join(f'<span style="color:{c}">■ {n}</span>' for n, c in P.LAYER_COLORS.items()
                                 if any(x.layer == n for x in self.frame.fields))
        return (f'<div style="font-family:Consolas,monospace;font-size:13px;line-height:150%">{"<br>".join(lines)}</div>'
                f'<div style="margin-top:8px;font-size:12px">{legend}</div>')

    def _render_hex(self):
        if self.frame:
            self.hexv.setHtml(self._hex_html(self.frame.data, sel=self.sel))

    # --------------------------------------------------------------- wire plot
    def _plot_wire(self):
        if not self.frame:
            return
        n = int(self.wlen.currentText().split()[0])
        scheme = self.wcode.currentText()
        if self.stream:
            bits = self.stream
            note = ("HDLC sends octets LSB first; the 0x7E flags delimit the frame and a 0 is stuffed after every five 1s "
                    f"({len(self.frame.stuffed_positions)} here). Showing bits {self.wstart.value() * 8}…")
        else:
            bits = P.wire_bits(self.frame.data)
            note = ("Ethernet sends every octet least-significant bit first. The first 8 bytes are the preamble + SFD "
                    "(0x55 ×7, 0xD5): an alternating 1010… clock-sync pattern ending in 11.")
        a = self.wstart.value() * 8
        seg = bits[a:a + n * 8]
        if not seg:
            return
        lv = linecode.encode(scheme, seg)
        ax = self.p_wire.subplots(1)[0]
        t = np.arange(len(lv) + 1) / 2.0
        y = np.array(lv + [lv[-1]])
        ax.step(t, y, where="post", color=T.ACCENT, lw=2)
        ax.set_ylim(-1.7, 1.9)
        ax.set_yticks([-1, 0, 1])
        for i, b in enumerate(seg):
            ax.text(i + 0.5, 1.55, str(b), ha="center", color=T.GOOD if b else T.MUTED, fontsize=10, fontweight="bold")
            if i % 8 == 0:
                ax.axvline(i, color=T.ACCENT2, lw=1.1, alpha=0.8)
        ax.set_xlim(0, len(seg))
        ax.set_xlabel(f"bit time  (wire bytes {self.wstart.value()}–{self.wstart.value() + n - 1}, vertical lines = byte boundaries)")
        ax.set_title(f"{scheme} signal on the cable")
        self.p_wire.draw()
        self.wnote.setText(note)

    # ------------------------------------------------------ corruption + verify
    def _flip_here(self):
        if self.stream:
            self._toggle(self.cbyte.value())
        else:
            self._toggle((self.cbyte.value(), self.cbit.value()))

    def _flip_random(self):
        if self.stream:
            self._toggle(random.randrange(len(self.stream)))
        else:
            self._toggle((random.randrange(len(self.frame.data)), random.randrange(8)))

    def _flip_burst(self):
        if self.stream:
            s = random.randrange(0, max(1, len(self.stream) - 8))
            for i in range(8):
                self._toggle(s + i, quiet=True)
        else:
            s = random.randrange(0, max(1, len(self.frame.data) - 1))
            for i in range(8):
                self._toggle((s, i), quiet=True)
        self._verify()

    def _toggle(self, pos, quiet=False):
        if pos in self.flips:
            self.flips.remove(pos)
        else:
            self.flips.append(pos)
        if not quiet:
            self._verify()

    def _reset_flips(self):
        self.flips = []
        self._verify()

    def _received(self):
        if self.stream:
            s = list(self.stream)
            for i in self.flips:
                s[i] ^= 1
            return s
        d = self.frame.data
        for byte, bit in self.flips:
            d = P.flip_bit(d, byte, bit)
        if self.refcs.isChecked() and self.flips:
            d = d[:-4] + struct.pack("<I", P.crc32_fcs(d[:-4]))
        return d

    def _verify(self):
        if not self.frame:
            return
        rx = self._received()
        res = P.verify_hdlc(rx) if self.stream else P.verify_ethernet(rx)
        self.vtable.setRowCount(len(res))
        for r, (name, ok, detail) in enumerate(res):
            self.vtable.setItem(r, 0, QTableWidgetItem(name))
            it = QTableWidgetItem("PASS" if ok else "FAIL")
            it.setForeground(QColor(T.GOOD if ok else T.BAD))
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            self.vtable.setItem(r, 1, it)
            self.vtable.setItem(r, 2, QTableWidgetItem(detail))
        failed = [n for n, ok, _ in res if not ok]
        if not self.flips:
            self.verdict.setText(f"<span style='color:{T.GOOD};font-weight:700'>Clean frame</span> "
                                 f"<span style='color:{T.MUTED}'>- flip bits to see which layer notices.</span>")
        elif failed:
            self.verdict.setText(f"<span style='color:{T.BAD};font-weight:700'>{len(self.flips)} bit(s) flipped - detected by: "
                                 f"{failed[0]}</span> <span style='color:{T.MUTED}'>(the frame is discarded; "
                                 f"upper layers never see it)</span>")
        else:
            self.verdict.setText(f"<span style='color:{T.WARN};font-weight:700'>{len(self.flips)} bit(s) flipped - "
                                 f"NOT DETECTED</span> <span style='color:{T.MUTED}'>(the damage slipped past every check)</span>")
        if self.stream:
            self.hex2.setHtml(self._bits_html(rx))
        else:
            self.hex2.setHtml(self._hex_html(rx, ref=self.frame.data))

    def _bits_html(self, rx):
        out = []
        for i, b in enumerate(rx):
            changed = b != self.stream[i]
            if changed:
                st = f"color:#fff;background:{T.BAD};font-weight:700;"
            elif i < 8 or i >= len(rx) - 8:
                st = f"color:{T.ACCENT2};font-weight:700;"
            elif i in getattr(self.frame, "stuffed_positions", []):
                st = f"color:{T.WARN};font-weight:700;"
            else:
                st = f"color:{T.TEXT if b else T.MUTED};"
            out.append(f'<span style="{st}">{b}</span>' + (" " if (i + 1) % 8 == 0 else ""))
        key = (f'<div style="font-size:12px;margin-top:8px"><span style="color:{T.ACCENT2}">■ flag</span> &nbsp; '
               f'<span style="color:{T.WARN}">■ stuffed 0</span> &nbsp; <span style="color:{T.BAD}">■ corrupted bit</span></div>')
        return f'<div style="font-family:Consolas,monospace;font-size:13px;line-height:160%">{"".join(out)}</div>' + key
