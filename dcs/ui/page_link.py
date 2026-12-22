"""Lab 2 - Digital link: framing, error control, line coding and a noisy channel, end to end."""
import base64
import io
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem,
                             QCheckBox, QLabel, QHeaderView, QPlainTextEdit, QSpinBox, QPushButton, QLineEdit,
                             QTextBrowser, QSplitter, QFileDialog, QApplication, QGridLayout)

from ..core import linecode as lc, framing as fr, errorctl as ec
from ..core.pipeline import (LinkConfig, run_link, ecc_showdown, FRAMINGS, NOISE_MODES)
from . import theme as T
from .widgets import (PlotCanvas, Tile, LabeledSlider, ControlPanel, combo, labeled, section, muted, Debounce,
                      bits_html, esc)

STATUS_COLOR = {"ok": T.GOOD, "corrected": T.ACCENT, "detected": T.WARN, "undetected": T.BAD, "framing": T.PINK}
STATUS_TEXT = {"ok": "OK", "corrected": "CORRECTED", "detected": "ERROR DETECTED", "undetected": "UNDETECTED ERROR",
               "framing": "FRAME LOST"}


def stream_index(cfg, fi, j):
    """Position inside the transmitted stream of bit j of frame fi.framed."""
    if fi.index > 0 and cfg.framing != "Byte count":
        return fi.start + j - 8
    return fi.start + j


class LinkPage(QWidget):
    TITLE = "Digital Link Lab - framing, error control, line coding, channel"

    def __init__(self):
        super().__init__()
        self.res = None
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        # ----------------------------------------------------------- controls
        cp = ControlPanel(340)
        cp.add(section("Message"))
        self.text = QPlainTextEdit("Hello, DataComm!")
        self.text.setFixedHeight(62)
        cp.add(self.text)
        self.fbytes = QSpinBox()
        self.fbytes.setRange(1, 16)
        self.fbytes.setValue(4)
        self.fbytes.setSuffix("  bytes / frame")
        cp.add(self.fbytes)

        cp.add(section("1  Error control"))
        self.ecc = combo(ec.SCHEMES, "CRC")
        cp.add(self.ecc)
        self.crc_name = combo(list(ec.CRC_POLYS), "CRC-8 (x^8+x^2+x+1)")
        self.w_crc = labeled("CRC polynomial", self.crc_name)
        self.crc_custom = QLineEdit()
        self.crc_custom.setPlaceholderText("or custom generator, e.g. 1101")
        self.w_crc2 = labeled("Custom generator (overrides)", self.crc_custom)
        self.ham_k = combo(["4", "8", "11", "26"], "4")
        self.w_ham = labeled("Hamming data bits per block (k)", self.ham_k)
        for w in (self.w_crc, self.w_crc2, self.w_ham):
            cp.add(w)

        cp.add(section("2  Framing"))
        self.framing = combo(FRAMINGS, "Bit stuffing")
        cp.add(self.framing)

        cp.add(section("3  Line coding"))
        self.line = combo(lc.SCHEMES, "Manchester")
        cp.add(self.line)
        self.invert = QCheckBox("Alternate polarity convention")
        self.invert.setToolTip("Inverts all levels (Stallings NRZ-L: 0 = high; Thomas Manchester)")
        cp.add(self.invert)

        cp.add(section("4  Channel"))
        self.noise = combo(NOISE_MODES, "None")
        cp.add(self.noise)
        self.ber = LabeledSlider("Bit error rate", 1e-4, 0.2, 0.01, fmt="{:.4f}", log=True)
        self.burst = LabeledSlider("Burst length", 2, 32, 6, 1, "{:g}", "bits")
        self.burst_pos = QSpinBox()
        self.burst_pos.setRange(-1, 5000)
        self.burst_pos.setValue(-1)
        self.burst_pos.setSpecialValueText("random")
        self.w_bpos = labeled("Burst start bit", self.burst_pos)
        self.manual = QLineEdit("30")
        self.manual.setPlaceholderText("bit indexes, e.g. 12, 40, 41")
        self.w_manual = labeled("Flip these bits (0-based)", self.manual)
        self.snr = LabeledSlider("SNR per half-bit", -4, 24, 8, 0.5, "{:g}", "dB")
        for w in (self.ber, self.burst, self.w_bpos, self.w_manual, self.snr):
            cp.add(w)
        sr = QHBoxLayout()
        self.seed = QSpinBox()
        self.seed.setRange(0, 99999)
        self.seed.setValue(1)
        self.seed.setPrefix("seed ")
        nb = QPushButton("New random seed")
        nb.clicked.connect(self.new_seed)
        sr.addWidget(self.seed)
        sr.addWidget(nb)
        wr = QWidget()
        wr.setLayout(sr)
        cp.add(wr)
        cp.add(section("Presets"))
        g = QGridLayout()
        for i, (name, fn) in enumerate((("Clean link", self.p_clean), ("1-bit error", self.p_single),
                                        ("Burst error", self.p_burst), ("Noisy AWGN", self.p_awgn))):
            b = QPushButton(name)
            b.clicked.connect(fn)
            g.addWidget(b, i // 2, i % 2)
        wg = QWidget()
        wg.setLayout(g)
        cp.add(wg)
        root.addWidget(cp)

        # -------------------------------------------------------------- right
        right = QVBoxLayout()
        right.setSpacing(10)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.t_deliv = Tile("Delivery")
        self.t_frames = Tile("Frames  ok · fixed · detected · bad · lost")
        self.t_err = Tile("Bit errors on the line")
        self.t_eff = Tile("Efficiency  payload / sent")
        self.t_line = Tile("Line signal  DC · transitions")
        for t in (self.t_deliv, self.t_frames, self.t_err, self.t_eff, self.t_line):
            tiles.addWidget(t)
        right.addLayout(tiles)
        self.tabs = QTabWidget()
        right.addWidget(self.tabs, 1)
        root.addLayout(right, 1)

        # tab 1 waveforms
        wf = QWidget()
        wl = QVBoxLayout(wf)
        wl.setContentsMargins(6, 6, 6, 6)
        self.p_wave = PlotCanvas()
        wl.addWidget(self.p_wave, 1)
        ctl = QHBoxLayout()
        self.view_start = LabeledSlider("View starts at bit", 0, 100, 0, 1, "{:g}")
        self.view_len = LabeledSlider("Bits in view", 8, 96, 40, 1, "{:g}")
        ctl.setSpacing(28)
        ctl.addWidget(self.view_start)
        ctl.addWidget(self.view_len)
        wl.addLayout(ctl)
        self.tabs.addTab(wf, "Waveforms")

        # tab 2 frames
        fw = QSplitter(Qt.Orientation.Vertical)
        self.streams = QTextBrowser()
        self.streams.setMinimumHeight(150)
        fw.addWidget(self.streams)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels(["#", "Payload", "Check bits", "Bits on wire", "Stuffed", "Status", "Detail"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        fw.addWidget(self.table)
        fw.setSizes([240, 300])
        self.tabs.addTab(fw, "Frames")

        # tab 3 working
        self.work = QTextBrowser()
        self.tabs.addTab(self.work, "Working")

        # tab 4 result
        rw = QWidget()
        rl = QVBoxLayout(rw)
        rl.setContentsMargins(10, 10, 10, 10)
        self.result = QTextBrowser()
        rl.addWidget(self.result, 1)
        bt = QPushButton("Export lab report (HTML)...")
        bt.setObjectName("primary")
        bt.clicked.connect(self.export_report)
        rl.addWidget(bt, 0, Qt.AlignmentFlag.AlignRight)
        self.tabs.addTab(rw, "Result")

        # tab 5 showdown
        sd = QWidget()
        sl = QVBoxLayout(sd)
        sl.setContentsMargins(8, 8, 8, 8)
        row = QHBoxLayout()
        self.sd_model = combo(["Burst error", "Random bit errors"], "Burst error")
        self.sd_n = QSpinBox()
        self.sd_n.setRange(1, 40)
        self.sd_n.setValue(8)
        self.sd_n.setPrefix("burst length / error count  ")
        self.sd_trials = QSpinBox()
        self.sd_trials.setRange(100, 5000)
        self.sd_trials.setValue(1200)
        self.sd_trials.setSingleStep(100)
        self.sd_trials.setPrefix("trials  ")
        run = QPushButton("Run showdown")
        run.setObjectName("accent")
        run.clicked.connect(self.run_showdown)
        for w in (self.sd_model, self.sd_n, self.sd_trials, run):
            row.addWidget(w)
        row.addStretch(1)
        sl.addLayout(row)
        sl.addWidget(muted("Sends thousands of random 8-byte frames through every error-control scheme with the same "
                           "error pattern and records what each scheme does with them."))
        self.p_sd = PlotCanvas(min_h=330)
        sl.addWidget(self.p_sd, 1)
        self.sd_table = QTableWidget(0, 6)
        self.sd_table.setHorizontalHeaderLabels(["Scheme", "Overhead", "Clean", "Corrected", "Detected", "UNDETECTED"])
        self.sd_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.sd_table.verticalHeader().setVisible(False)
        self.sd_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.sd_table.setMaximumHeight(210)
        sl.addWidget(self.sd_table)
        self.tabs.addTab(sd, "Showdown")

        # tab 6 gallery
        gw = QWidget()
        gl = QVBoxLayout(gw)
        gl.setContentsMargins(8, 8, 8, 8)
        gr = QHBoxLayout()
        self.g_bits = QLineEdit("1100000000101100001")
        self.g_bits.setPlaceholderText("bit string")
        use = QPushButton("Use first bits of the current stream")
        use.clicked.connect(self.gallery_from_stream)
        gr.addWidget(QLabel("Bits:"))
        gr.addWidget(self.g_bits, 1)
        gr.addWidget(use)
        gl.addLayout(gr)
        self.p_gal = PlotCanvas(min_h=420)
        gl.addWidget(self.p_gal, 1)
        self.tabs.addTab(gw, "Line codes")

        # wiring
        self._run = Debounce(self.run, 80)
        for w in (self.fbytes, self.seed, self.burst_pos):
            w.valueChanged.connect(self._run)
        for w in (self.ecc, self.crc_name, self.ham_k, self.framing, self.line, self.noise):
            w.currentIndexChanged.connect(self._run)
            w.currentIndexChanged.connect(self._vis)
        for w in (self.ber, self.burst, self.snr):
            w.valueChanged.connect(self._run)
        for w in (self.crc_custom, self.manual):
            w.editingFinished.connect(self._run)
        self.text.textChanged.connect(self._run)
        self.invert.toggled.connect(self._run)
        for w in (self.view_start, self.view_len):
            w.valueChanged.connect(self.plot_wave)
        self.g_bits.textChanged.connect(self.plot_gallery)
        self._vis()
        self.run()
        self.plot_gallery()

    # ------------------------------------------------------------------ helpers
    def _vis(self, *_):
        ecc, mode = self.ecc.currentText(), self.noise.currentText()
        self.w_crc.setVisible(ecc == "CRC")
        self.w_crc2.setVisible(ecc == "CRC")
        self.w_ham.setVisible(ecc.startswith("Hamming"))
        self.ber.setVisible(mode == "Random bit errors (BER)")
        self.burst.setVisible(mode == "Burst error")
        self.w_bpos.setVisible(mode == "Burst error")
        self.w_manual.setVisible(mode == "Manual bit flips")
        self.snr.setVisible(mode == "AWGN on waveform")

    def new_seed(self):
        self.seed.setValue(int(np.random.randint(1, 99999)))

    def p_clean(self):
        self.noise.setCurrentText("None")

    def p_single(self):
        self.noise.setCurrentText("Manual bit flips")
        self.manual.setText("30")
        self._run()

    def p_burst(self):
        self.noise.setCurrentText("Burst error")
        self.burst.setValue(8)

    def p_awgn(self):
        self.noise.setCurrentText("AWGN on waveform")
        self.snr.setValue(4)

    def config(self):
        manual = []
        for tok in self.manual.text().replace(";", ",").split(","):
            tok = tok.strip()
            if tok.isdigit():
                manual.append(int(tok))
        return LinkConfig(
            text=self.text.toPlainText() or " ", frame_bytes=self.fbytes.value(), framing=self.framing.currentText(),
            ecc=self.ecc.currentText(), crc_name=self.crc_name.currentText(), crc_custom=self.crc_custom.text(),
            hamming_k=int(self.ham_k.currentText()), linecode=self.line.currentText(), invert=self.invert.isChecked(),
            noise=self.noise.currentText(), ber=self.ber.value(), burst_len=int(self.burst.value()),
            burst_pos=self.burst_pos.value(), manual=manual, snr_db=self.snr.value(), seed=self.seed.value())

    # --------------------------------------------------------------------- run
    def run(self, *_):
        try:
            cfg = self.config()
            self.res = run_link(cfg)
        except ValueError as e:                       # e.g. invalid custom CRC generator
            self.result.setHtml(f'<p style="color:{T.BAD}">{esc(e)}</p>')
            return
        r = self.res
        s = r.stats
        n = len(r.tx_bits)
        self.view_start.s.blockSignals(True)
        self.view_start.hi = max(n - 8, 1)
        self.view_start.n = int(max(n - 8, 1))
        self.view_start.s.setRange(0, self.view_start.n)
        self.view_start.s.blockSignals(False)
        self.view_start.setValue(min(self.view_start.value(), self.view_start.hi))

        self.t_deliv.set("INTACT" if s["delivered_ok"] else "CORRUPTED", T.GOOD if s["delivered_ok"] else T.BAD)
        self.t_frames.set(f"{s['ok']} · {s['corrected']} · {s['detected']} · {s['undetected']} · {s['framing']}",
                          T.TEXT)
        self.t_err.set(f"{s['bit_errors']}  ({s['ber_line']:.4f})", T.WARN if s["bit_errors"] else T.GOOD)
        self.t_eff.set(f"{100 * s['efficiency']:.0f} %   ({s['payload_bits']} / {s['tx_bits']} bits)", T.ACCENT)
        self.t_line.set(f"{s['dc']:+.2f} · {s['transitions']}", T.TEXT)

        self.plot_wave()
        self.fill_streams()
        self.fill_table()
        self.fill_work()
        self.fill_result()

    # ---------------------------------------------------------------- waveforms
    def plot_wave(self, *_):
        r = self.res
        if r is None:
            return
        cfg = r.cfg
        n = len(r.tx_bits)
        a = int(self.view_start.value())
        w = int(self.view_len.value())
        b = min(a + w, n)
        a1, a2, a3 = self.p_wave.subplots(3, sharex=True, height_ratios=[0.8, 1.3, 1.3])

        # frame structure shading on the bit axis
        for fi in r.frames:
            for j in range(len(fi.framed)):
                pass
            if cfg.framing != "Byte count":
                flags = [(stream_index(cfg, fi, 0), stream_index(cfg, fi, 8))] if fi.index == 0 else []
                flags.append((stream_index(cfg, fi, len(fi.framed) - 8), stream_index(cfg, fi, len(fi.framed))))
                for x0, x1 in flags:
                    for ax in (a1, a2, a3):
                        ax.axvspan(x0, x1, color=T.ACCENT2, alpha=0.18, lw=0)
            for p in fi.stuffed_pos:
                x = stream_index(cfg, fi, p)
                for ax in (a1, a2, a3):
                    ax.axvspan(x, x + 1, color=T.WARN, alpha=0.30, lw=0)
            chk = len(fi.coded) - len(fi.payload_bits)
            if cfg.ecc in ("CRC", "Even parity", "Odd parity", "Checksum-16") and chk > 0:
                off = 8 if cfg.framing != "Byte count" else 8
                x0 = stream_index(cfg, fi, off + len(fi.payload_bits)) if cfg.framing == "Bit stuffing" else None
                if x0 is not None:
                    for ax in (a1, a2, a3):
                        ax.axvspan(x0 + len(fi.stuffed_pos) * 0, x0 + chk, color=T.GOOD, alpha=0.14, lw=0)
        # tx bits
        xb = np.arange(n + 1)
        a1.step(xb, r.tx_bits + [r.tx_bits[-1]], where="post", color=T.TEXT, lw=1.4)
        for i in range(a, b):
            a1.text(i + 0.5, 0.5, str(r.tx_bits[i]), ha="center", va="center", color=T.MUTED, fontsize=8)
        a1.set_yticks([0, 1])
        a1.set_ylim(-0.35, 1.35)
        a1.set_title("Bits on the wire   (purple = flag · orange = stuffed bit · green = check bits)")
        # tx line
        xs = np.arange(len(r.tx_levels) + 1) * 0.5
        a2.step(xs, r.tx_levels + [r.tx_levels[-1]], where="post", color=T.ACCENT, lw=2)
        a2.axhline(0, color=T.BORDER, lw=0.8)
        a2.set_ylim(-1.5, 1.5)
        a2.set_yticks([-1, 0, 1])
        a2.set_yticklabels(["-V", "0", "+V"])
        a2.set_title(f"Transmitted signal - {cfg.linecode}")
        # rx
        if cfg.noise == "AWGN on waveform":
            x = np.arange(len(r.noisy_wave)) / (2.0 * cfg.spb)
            a3.plot(x, r.noisy_wave, color=T.PINK, lw=1.1)
            a3.step(xs, r.rx_levels + [r.rx_levels[-1]], where="post", color=T.GOOD, lw=1.6, alpha=0.9, label="after slicer")
            a3.legend(loc="upper right")
            a3.set_title(f"Received signal with noise (SNR {cfg.snr_db:g} dB) and sliced decision")
        else:
            a3.step(xs, r.rx_levels + [r.rx_levels[-1]], where="post", color=T.GOOD, lw=2)
            a3.set_title("Received signal")
        a3.axhline(0, color=T.BORDER, lw=0.8)
        a3.set_ylim(-2.0 if cfg.noise == "AWGN on waveform" else -1.5, 2.0 if cfg.noise == "AWGN on waveform" else 1.5)
        for e in r.error_positions:
            for ax in (a1, a2, a3):
                ax.axvspan(e, e + 1, color=T.BAD, alpha=0.30, lw=0)
        for v in r.violations:
            a3.plot([v + 0.5], [0], marker="v", color=T.WARN, ms=7)
        a3.set_xlabel("bit index   (red = bit received wrong, orange ▼ = line-code violation)")
        a1.set_xlim(a, b)
        self.p_wave.draw()

    # ------------------------------------------------------------------ streams
    def fill_streams(self):
        r = self.res
        cfg = r.cfg
        marks_tx = {}
        for fi in r.frames:
            if cfg.framing != "Byte count":
                for j in list(range(0, 8)) if fi.index == 0 else []:
                    marks_tx[stream_index(cfg, fi, j)] = T.ACCENT2
                for j in range(len(fi.framed) - 8, len(fi.framed)):
                    marks_tx[stream_index(cfg, fi, j)] = T.ACCENT2
            for p in fi.stuffed_pos:
                marks_tx[stream_index(cfg, fi, p)] = T.WARN
        marks_rx = {i: T.BAD for i in r.error_positions}
        for i, c in marks_tx.items():
            marks_rx.setdefault(i, c)
        h = [f'<p style="color:{T.MUTED}">Transmitted stream ({len(r.tx_bits)} bits)  '
             f'<span style="color:{T.ACCENT2}">■ flag</span>  <span style="color:{T.WARN}">■ stuffed bit</span></p>',
             bits_html(r.tx_bits, marks_tx),
             f'<p style="color:{T.MUTED}">Received stream  <span style="color:{T.BAD}">■ bit error</span></p>',
             bits_html(r.rx_bits, marks_rx)]
        if r.error_positions:
            h.append(f'<p style="color:{T.BAD}">Error positions: {", ".join(map(str, r.error_positions[:40]))}'
                     f'{" ..." if len(r.error_positions) > 40 else ""}</p>')
        self.streams.setHtml("".join(h))

    def fill_table(self):
        r = self.res
        cfg = r.cfg
        self.table.setRowCount(len(r.frames))
        for i, fi in enumerate(r.frames):
            chk = len(fi.coded) - len(fi.payload_bits)
            vals = [str(fi.index), repr(fi.payload.decode("utf-8", "replace"))[1:-1], f"{chk} bits",
                    f"{len(fi.framed)}", f"{len(fi.stuffed_pos)}", STATUS_TEXT[fi.status],
                    (fi.detail + (f"   [{fi.bit_errors} bit error(s) in this frame]" if fi.bit_errors else "")).strip()]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 5:
                    it.setForeground(QColor(STATUS_COLOR[fi.status]))
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                self.table.setItem(i, c, it)

    # ------------------------------------------------------------------ working
    def fill_work(self):
        r = self.res
        cfg = r.cfg
        parts = [f"<h3 style='color:{T.ACCENT}'>Line code: {esc(cfg.linecode)}</h3><p>{esc(lc.DESCRIPTIONS[cfg.linecode])}</p>",
                 f"<p>Required bandwidth vs NRZ: <b>{lc.bandwidth_note(cfg.linecode)}</b> · DC component of this signal: "
                 f"<b>{r.stats['dc']:+.3f}</b> · transitions: <b>{r.stats['transitions']}</b> over {len(r.tx_bits)} bits.</p>"]
        if "crc" in r.work:
            gen = ec.custom_generator(cfg.crc_custom) if cfg.crc_custom.strip() else ec.generator_bits(*ec.CRC_POLYS[cfg.crc_name])
            g = ec.crc_guarantees(gen)
            parts.append(f"<h3 style='color:{T.ACCENT}'>CRC long division (frame 0)</h3>")
            parts.append(f"<p>Generator {''.join(map(str, gen))} · {g['check_bits']} check bits · detects every burst up to "
                         f"{g['all_bursts_up_to']} bits · odd number of errors: <b>{'always' if g['odd_errors'] else 'not guaranteed'}</b> "
                         f"· longer bursts slip through with probability ≈ 2<sup>-{g['check_bits']}</sup> = {g['miss_probability_long_bursts']:.2e}.</p>")
            parts.append(f"<pre style='font-family:Consolas,monospace;color:{T.TEXT}'>{esc(r.work['crc'])}</pre>")
        elif "hamming" in r.work:
            parts.append(f"<h3 style='color:{T.ACCENT}'>Hamming code (first block of frame 0)</h3>"
                         f"<p>Parity bits sit at power-of-two positions; each covers the positions whose binary index contains "
                         f"its bit. The syndrome (failed checks added up) is the position of the wrong bit.</p>"
                         f"<pre style='font-family:Consolas,monospace;color:{T.TEXT}'>{esc(r.work['hamming'])}</pre>")
        elif cfg.ecc in ("Even parity", "Odd parity"):
            parts.append("<h3 style='color:%s'>Parity</h3><p>One extra bit makes the number of 1s even/odd. Detects any odd "
                         "number of bit errors, misses every even number (e.g. two flipped bits).</p>" % T.ACCENT)
        elif cfg.ecc == "2-D parity":
            parts.append("<h3 style='color:%s'>2-D parity</h3><p>Row parity per byte plus a column-parity byte. A single "
                         "error is located (failing row × failing column) and corrected; many double errors are detected.</p>" % T.ACCENT)
        elif cfg.ecc == "Checksum-16":
            parts.append("<h3 style='color:%s'>Internet checksum</h3><p>16-bit one's-complement sum of the data words, "
                         "complemented. Receiver sums everything including the checksum: result must be all ones.</p>" % T.ACCENT)
        if r.frames:
            f0 = r.frames[0]
            parts.append(f"<h3 style='color:{T.ACCENT}'>Frame 0 step by step</h3>")
            parts.append(f"<p>payload bytes: {esc(f0.payload.hex(' '))}</p>")
            parts.append(f"<p>payload bits  : {bits_html(f0.payload_bits)}</p>")
            parts.append(f"<p>after {esc(cfg.ecc)} : {bits_html(f0.coded)}</p>")
            if cfg.framing == "Bit stuffing":
                mk = {i: T.WARN for i in f0.stuffed_pos}
                mk.update({i: T.ACCENT2 for i in list(range(8)) + list(range(len(f0.framed) - 8, len(f0.framed)))})
                parts.append(f"<p>framed (flags purple, stuffed 0s orange): {bits_html(f0.framed, mk)}</p>")
            else:
                parts.append(f"<p>framed with {esc(cfg.framing)}: {bits_html(f0.framed)}</p>")
        self.work.setHtml("".join(parts))

    # ------------------------------------------------------------------- result
    def fill_result(self):
        r = self.res
        sent = r.cfg.text.encode("utf-8")[:400].decode("utf-8", "replace")
        out = []
        for ch, st in zip(r.text_out, r.char_status):
            c = {"ok": T.GOOD, "bad": T.BAD, "lost": T.WARN}[st]
            e = esc(ch if ch != " " else "·") if st != "ok" else esc(ch)
            out.append(f'<span style="color:{c}">{e}</span>')
        s = r.stats
        h = [f"<h3 style='color:{T.ACCENT}'>Sent</h3><p style='font-size:16px'>{esc(sent)}</p>",
             f"<h3 style='color:{T.ACCENT}'>Received</h3><p style='font-size:16px;font-family:Consolas,monospace'>{''.join(out)}</p>",
             f"<p style='color:{T.MUTED}'><span style='color:{T.GOOD}'>green</span> correct · "
             f"<span style='color:{T.BAD}'>red</span> wrong character accepted (undetected error) · "
             f"<span style='color:{T.WARN}'>orange ?</span> frame discarded or lost (a real link would request retransmission)</p>",
             f"<h3 style='color:{T.ACCENT}'>Summary</h3><ul>"
             f"<li>{s['frames']} frame(s): {s['ok']} clean · {s['corrected']} corrected by the code · {s['detected']} detected &amp; discarded · "
             f"<b style='color:{T.BAD}'>{s['undetected']} silently corrupted</b> · {s['framing']} lost to framing errors</li>"
             f"<li>{s['bit_errors']} bit error(s) on the line (line BER {s['ber_line']:.4f}); {s['violations']} line-code violation(s) flagged by the receiver</li>"
             f"<li>Overhead: {s['tx_bits'] - s['payload_bits']} extra bits ({s['stuffed_bits']} stuffed) → efficiency {100 * s['efficiency']:.1f} %</li></ul>"]
        self.result.setHtml("".join(h))

    # ----------------------------------------------------------------- showdown
    def run_showdown(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            model = "burst" if self.sd_model.currentText() == "Burst error" else "random"
            rows = ecc_showdown(self.config(), model, n_errors=self.sd_n.value(), burst_len=self.sd_n.value(),
                                trials=self.sd_trials.value())
        finally:
            QApplication.restoreOverrideCursor()
        (ax,) = self.p_sd.subplots(1, left=0.19, bottom=0.27, top=0.92, right=0.97)
        names = [r["scheme"] for r in rows]
        y = np.arange(len(rows))
        left = np.zeros(len(rows))
        for key, col, lab in (("clean", T.GOOD, "delivered correctly"), ("corrected", T.ACCENT, "corrected by code"),
                              ("detected", T.WARN, "detected (retransmit)"), ("undetected", T.BAD, "UNDETECTED (wrong data accepted)")):
            v = np.array([r[key] for r in rows])
            ax.barh(y, v, left=left, color=col, label=lab, height=0.62)
            left += v
        ax.set_yticks(y)
        ax.set_yticklabels(names)
        ax.invert_yaxis()
        ax.set_xlim(0, 100)
        ax.set_xlabel("% of frames")
        what = (f"burst of {self.sd_n.value()} bits" if model == "burst" else f"{self.sd_n.value()} random bit error(s)")
        ax.set_title(f"What each scheme does with {what}  ({self.sd_trials.value()} frames of 64 data bits)")
        ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=4, frameon=False)
        self.p_sd.draw()
        self.sd_table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [r["scheme"], f"{r['overhead_bits']} bits ({r['overhead_pct']:.0f}%)", f"{r['clean']:.1f}%",
                    f"{r['corrected']:.1f}%", f"{r['detected']:.1f}%", f"{r['undetected']:.1f}%"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 5 and r["undetected"] > 0.5:
                    it.setForeground(QColor(T.BAD))
                self.sd_table.setItem(i, c, it)

    # ------------------------------------------------------------------ gallery
    def gallery_from_stream(self):
        if self.res:
            self.g_bits.setText("".join(map(str, self.res.tx_bits[:32])))

    def plot_gallery(self, *_):
        bits = [int(c) for c in self.g_bits.text() if c in "01"][:40]
        if not bits:
            return
        axes = self.p_gal.subplots(len(lc.SCHEMES) + 1, sharex=True, hspace=0.18, left=0.2, top=0.98, bottom=0.08)
        n = len(bits)
        axes[0].step(np.arange(n + 1), bits + [bits[-1]], where="post", color=T.TEXT)
        for i, b in enumerate(bits):
            axes[0].text(i + 0.5, 0.5, str(b), ha="center", va="center", color=T.MUTED, fontsize=8)
        axes[0].set_yticks([])
        axes[0].set_ylim(-0.4, 1.4)
        axes[0].text(-0.012, 0.5, "data", transform=axes[0].transAxes, ha="right", va="center", color=T.MUTED, fontsize=9)
        for ax, sch in zip(axes[1:], lc.SCHEMES):
            lev = lc.encode(sch, bits, self.invert.isChecked())
            xs = np.arange(len(lev) + 1) * 0.5
            ax.step(xs, lev + [lev[-1]], where="post", color=T.ACCENT, lw=1.8)
            ax.axhline(0, color=T.BORDER, lw=0.6)
            for i in range(n + 1):
                ax.axvline(i, color=T.BORDER, lw=0.4, ls=":")
            ax.set_ylim(-1.7, 1.7)
            ax.set_yticks([])
            ax.text(-0.012, 0.5, {"Differential Manchester":"Diff. Manch.","Pseudo-ternary":"Pseudo-tern."}.get(sch, sch), transform=ax.transAxes, ha="right", va="center",
                    color=T.TEXT, fontsize=9)
        for ax in axes[:-1]:
            ax.tick_params(labelbottom=False)
        axes[-1].set_xlabel("bit index")
        self.p_gal.draw()

    # ------------------------------------------------------------------- report
    def export_report(self):
        if self.res is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save lab report", "link_lab_report.html", "HTML (*.html)")
        if not path:
            return
        r, cfg = self.res, self.res.cfg
        buf = io.BytesIO()
        self.p_wave.fig.savefig(buf, format="png", dpi=130)
        img = base64.b64encode(buf.getvalue()).decode()
        s = r.stats
        rows = "".join(
            f"<tr><td>{fi.index}</td><td>{esc(fi.payload.decode('utf-8', 'replace'))}</td><td>{len(fi.framed)}</td>"
            f"<td>{STATUS_TEXT[fi.status]}</td><td>{esc(fi.detail)}</td></tr>" for fi in r.frames)
        html = f"""<!doctype html><html><head><meta charset='utf-8'><title>Digital Link Lab Report</title>
<style>body{{font-family:Segoe UI,Arial,sans-serif;max-width:1000px;margin:24px auto;color:#222}}
h1{{color:#1f4e79}}h2{{border-bottom:2px solid #1f4e79;padding-bottom:3px}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #bbb;padding:4px 8px;text-align:left}}th{{background:#1f4e79;color:#fff}}
pre{{background:#f4f4f4;padding:10px;overflow:auto}}img{{max-width:100%}}</style></head><body>
<h1>Digital Link Lab - Report</h1>
<h2>Configuration</h2><ul><li>Message: {esc(cfg.text)}</li><li>Frame size: {cfg.frame_bytes} bytes · framing: {cfg.framing}</li>
<li>Error control: {cfg.ecc}{' (' + cfg.crc_name + ')' if cfg.ecc == 'CRC' else ''}</li><li>Line code: {cfg.linecode}</li>
<li>Channel: {cfg.noise}</li></ul>
<h2>Waveforms</h2><img src="data:image/png;base64,{img}">
<h2>Frames</h2><table><tr><th>#</th><th>Payload</th><th>Bits on wire</th><th>Status</th><th>Detail</th></tr>{rows}</table>
<h2>Result</h2><p>Sent: <b>{esc(cfg.text)}</b><br>Received: <b>{esc(r.text_out)}</b></p>
<p>{s['frames']} frames: {s['ok']} ok, {s['corrected']} corrected, {s['detected']} detected, {s['undetected']} undetected, {s['framing']} framing losses.
Bit errors: {s['bit_errors']}. Efficiency {100 * s['efficiency']:.1f}%.</p>
<h2>Working</h2><pre>{esc(r.work.get('crc', '') or r.work.get('hamming', ''))}</pre></body></html>"""
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(html)
