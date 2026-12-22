"""Lab 3 - Digital modulation: ASK / FSK / PSK / QAM waveforms, constellations and BER."""
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QLineEdit, QPushButton, QCheckBox,
                             QTableWidget, QTableWidgetItem, QHeaderView, QApplication, QSplitter)

from ..core import modulation as md
from . import theme as T
from .widgets import (PlotCanvas, Tile, LabeledSlider, ControlPanel, combo, labeled, section, muted, Debounce)

SCHEME_COLORS = dict(zip(md.SCHEMES, [T.WARN, T.PINK, T.ACCENT, T.GOOD, T.ACCENT2, T.VIOLET]))


class ModulationPage(QWidget):
    TITLE = "Digital Modulation Lab - ASK, FSK, PSK, QAM"

    def __init__(self):
        super().__init__()
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        cp = ControlPanel(310)
        cp.add(section("Modulation"))
        self.scheme = combo(md.SCHEMES, "QPSK")
        cp.add(self.scheme)
        self.bits = QLineEdit("1011001001110100")
        cp.add(labeled("Bits to send (max 48)", self.bits))
        self.rb = cp.add(LabeledSlider("Bit rate Rb", 2, 12, 4, 1, "{:g}", "bit/s"))
        self.fc = cp.add(LabeledSlider("Carrier frequency fc", 4, 40, 12, 1, "{:g}", "Hz"))
        cp.add(section("Channel"))
        self.snr = cp.add(LabeledSlider("Eb/N0", -2, 24, 10, 0.5, "{:g}", "dB"))
        self.seed = cp.add(LabeledSlider("Noise seed", 1, 99, 7, 1, "{:g}"))
        cp.add(section("BER simulation"))
        self.checks = {}
        for s in md.SCHEMES:
            c = QCheckBox(s)
            c.setChecked(s in ("BPSK", "QPSK", "16-QAM"))
            self.checks[s] = c
            cp.add(c)
        self.nbits = combo(["20 000", "100 000", "400 000"], "100 000")
        cp.add(labeled("Bits per point", self.nbits))
        b = QPushButton("Run Monte-Carlo BER simulation")
        b.setObjectName("accent")
        b.clicked.connect(self.run_ber)
        cp.add(b)
        root.addWidget(cp)

        right = QVBoxLayout()
        right.setSpacing(10)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.t_bps = Tile("Bits per symbol")
        self.t_rs = Tile("Symbol rate")
        self.t_bw = Tile("Bandwidth ≈ (null-to-null)")
        self.t_ber = Tile("BER this run  (sent bits)")
        self.t_th = Tile("Theoretical BER")
        for t in (self.t_bps, self.t_rs, self.t_bw, self.t_ber, self.t_th):
            tiles.addWidget(t)
        right.addLayout(tiles)
        self.tabs = QTabWidget()
        self.p_wave = PlotCanvas()
        self.p_const = PlotCanvas()
        self.p_ber = PlotCanvas()
        self.p_spec = PlotCanvas()
        self.tabs.addTab(self.p_wave, "Waveforms")
        self.tabs.addTab(self.p_const, "Constellation")
        ber = QSplitter(Qt.Orientation.Vertical)
        ber.addWidget(self.p_ber)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Scheme", "Bits/symbol", "Points", "BW efficiency (bit/s/Hz)",
                                              "Eb/N0 for BER 1e-5", "Constant envelope?"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        ber.addWidget(self.table)
        ber.setSizes([430, 230])
        self.tabs.addTab(ber, "BER curves")
        self.tabs.addTab(self.p_spec, "Spectrum")
        right.addWidget(self.tabs, 1)
        self.note = muted("")
        right.addWidget(self.note)
        root.addLayout(right, 1)

        self._upd = Debounce(self.update_all, 70)
        for w in (self.rb, self.fc, self.snr, self.seed):
            w.valueChanged.connect(self._upd)
        self.scheme.currentIndexChanged.connect(self._upd)
        self.bits.textChanged.connect(self._upd)
        self.fill_table()
        self.update_all()
        self.run_ber()

    # ------------------------------------------------------------------
    def params(self):
        sch = self.scheme.currentText()
        k = md.BITS_PER_SYMBOL[sch]
        rb = self.rb.value()
        Ts = k / rb
        cycles = max(2, round(self.fc.value() * Ts))
        fc = cycles / Ts                                  # whole carrier cycles per symbol
        bits = [int(c) for c in self.bits.text() if c in "01"][:48] or [1, 0]
        return sch, k, rb, Ts, fc, bits

    def update_all(self, *_):
        sch, k, rb, Ts, fc, bits = self.params()
        sps = 48
        rng = np.random.default_rng(int(self.seed.value()))
        t, s, syms = md.modulate(sch, bits, fc, rb, sps)
        r = md.add_noise_ebn0(s, sch, self.snr.value(), sps, rng)
        soft, out = md.demodulate(sch, r, fc, rb, sps)
        out = out[:len(bits)]
        errs = [i for i, (a, b) in enumerate(zip(bits, out)) if a != b]
        ber = len(errs) / len(bits)
        th = float(md.ber_theory(sch, self.snr.value()))

        self.t_bps.set(f"{k}")
        self.t_rs.set(f"{rb / k:g} baud", T.ACCENT)
        bw = (2 * rb / k) if sch != "BFSK" else (2 * rb + 2 * rb)
        self.t_bw.set(f"{bw:g} Hz", T.WARN)
        self.t_ber.set(f"{ber:.3f}  ({len(errs)}/{len(bits)})", T.GOOD if not errs else T.BAD)
        self.t_th.set(f"{th:.2e}", T.TEXT)
        self._wave(t, s, r, bits, out, errs, sch, k, Ts, fc)
        self._const(sch, soft, syms)
        self._spec(sch, bits, fc, rb, sps)
        self.note.setText(f"Carrier snapped to {fc:g} Hz (whole cycles per symbol, so the correlator receiver is exact). "
                          f"Symbol duration Ts = {Ts:g} s, {sps} samples per symbol.")

    def _wave(self, t, s, r, bits, out, errs, sch, k, Ts, fc):
        a1, a2, a3, a4 = self.p_wave.subplots(4, sharex=True, height_ratios=[0.7, 1.2, 1.2, 0.7])
        nb = len(bits)
        Tb = 1.0 / self.rb.value()
        xb = np.arange(nb + 1) * Tb
        a1.step(xb, bits + [bits[-1]], where="post", color=T.TEXT)
        for i, b in enumerate(bits):
            a1.text((i + 0.5) * Tb, 0.5, str(b), ha="center", va="center", color=T.MUTED, fontsize=8)
        a1.set_yticks([0, 1])
        a1.set_ylim(-0.3, 1.3)
        a1.set_title("Data bits")
        n_sym = len(t) / 48
        for i in range(int(n_sym) + 1):
            for ax in (a2, a3):
                ax.axvline(i * Ts, color=T.BORDER, lw=0.6, ls=":")
        a2.plot(t, s, color=T.ACCENT, lw=1.3)
        a2.set_title(f"{sch} modulated carrier  (fc = {fc:g} Hz, symbol = {k} bit{'s' if k > 1 else ''}, dotted = symbol boundaries)")
        a3.plot(t, r, color=T.PINK, lw=1.0)
        a3.set_title(f"After the AWGN channel  (Eb/N0 = {self.snr.value():g} dB)")
        a4.step(xb, out + [out[-1]], where="post", color=T.GOOD)
        for e in errs:
            a4.axvspan(e * Tb, (e + 1) * Tb, color=T.BAD, alpha=0.35, lw=0)
        a4.set_yticks([0, 1])
        a4.set_ylim(-0.3, 1.3)
        a4.set_title("Recovered bits (red = bit error)")
        a4.set_xlabel("time (s)")
        self.p_wave.draw()

    def _const(self, sch, soft, syms):
        (ax,) = self.p_const.subplots(1)
        pts = md.constellation(sch)
        rng = np.random.default_rng(int(self.seed.value()) + 100)
        cloud_tx = np.array([list(pts.values())[i] for i in rng.integers(0, len(pts), 1500)])
        cloud = md.awgn_symbols(cloud_tx, self.snr.value(), sch, rng)
        ax.scatter(cloud.real, cloud.imag, s=6, color=T.ACCENT, alpha=0.35, label="1500 noisy symbols")
        ax.scatter(soft.real, soft.imag, s=26, color=T.PINK, edgecolor="white", lw=0.5, label="this transmission (from waveform)")
        for bits, c in pts.items():
            ax.scatter([c.real], [c.imag], s=90, color=T.WARN, edgecolor="white", zorder=5)
            ax.annotate("".join(map(str, bits)), (c.real, c.imag), textcoords="offset points", xytext=(8, 8),
                        color=T.WARN, fontsize=9, fontweight="bold")
        ax.axhline(0, color=T.BORDER, lw=0.8)
        ax.axvline(0, color=T.BORDER, lw=0.8)
        lim = max(1.7, float(np.max(np.abs(cloud))) * 1.05)
        lim = min(lim, 3.2)
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        ax.set_aspect("equal")
        ax.set_xlabel("In-phase" if sch != "BFSK" else "tone f0 correlator")
        ax.set_ylabel("Quadrature" if sch != "BFSK" else "tone f1 correlator")
        ax.set_title(f"{sch} constellation  (Gray-coded bit labels, Eb/N0 = {self.snr.value():g} dB)")
        ax.legend(loc="upper right")
        self.p_const.draw()

    def _spec(self, sch, bits, fc, rb, sps):
        axs = self.p_spec.subplots(2)
        bits_long = (bits * 40)[:256]
        t, s, _ = md.modulate(sch, bits_long, fc, rb, sps)
        fs = sps / (md.BITS_PER_SYMBOL[sch] / rb)
        n = len(s)
        S = np.abs(np.fft.rfft(s * np.hanning(n))) * 2 / n
        f = np.fft.rfftfreq(n, 1 / fs)
        m = f < fc * 2.5
        axs[0].fill_between(f[m], S[m], color=T.ACCENT, alpha=0.35)
        axs[0].plot(f[m], S[m], color=T.ACCENT, lw=1.2)
        axs[0].axvline(fc, color=T.WARN, ls="--", label=f"fc = {fc:g} Hz")
        axs[0].legend()
        axs[0].set_title(f"Spectrum of the {sch} signal")
        axs[0].set_xlabel("frequency (Hz)")
        axs[1].plot(f[m], 20 * np.log10(S[m] + 1e-6), color=T.PINK)
        axs[1].set_ylim(-80, 5)
        axs[1].set_title("Same spectrum in dB (shows side-lobes)")
        axs[1].set_xlabel("frequency (Hz)")
        axs[1].set_ylabel("dB")
        self.p_spec.draw()

    # ------------------------------------------------------------------ BER
    def run_ber(self):
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            nb = int(self.nbits.currentText().replace(" ", ""))
            (ax,) = self.p_ber.subplots(1)
            x = np.arange(0, 15, 1.0)
            xf = np.linspace(0, 14, 200)
            for sch, c in self.checks.items():
                if not c.isChecked():
                    continue
                col = SCHEME_COLORS[sch]
                th = md.ber_theory(sch, xf)
                ax.semilogy(xf, th, color=col, lw=1.4, alpha=0.9)
                sim = [md.ber_simulate(sch, d, nb, seed=3 + int(d)) for d in x]
                sim = [v if v > 0 else np.nan for v in sim]
                ax.semilogy(x, sim, "o", color=col, ms=5, label=sch)
            ax.set_ylim(1e-5, 0.7)
            ax.set_xlim(0, 14)
            ax.set_xlabel("Eb/N0 (dB)")
            ax.set_ylabel("bit error rate")
            ax.grid(True, which="both", alpha=0.35)
            ax.set_title("BER vs Eb/N0: dots = Monte-Carlo simulation, lines = theory")
            ax.legend(loc="lower left")
            self.p_ber.fig.subplots_adjust(bottom=0.16)
            self.p_ber.draw()
        finally:
            QApplication.restoreOverrideCursor()

    def fill_table(self):
        self.table.setRowCount(len(md.SCHEMES))
        for i, s in enumerate(md.SCHEMES):
            vals = [s, str(md.BITS_PER_SYMBOL[s]), str(len(md.constellation(s))), f"{md.bandwidth_efficiency(s):g}",
                    f"{md.required_ebn0(s):.1f} dB", "yes" if s in ("BFSK", "BPSK", "QPSK", "8-PSK") else "no"]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if c == 0:
                    from PyQt6.QtGui import QColor
                    it.setForeground(QColor(SCHEME_COLORS[s]))
                self.table.setItem(i, c, it)
