"""Lab 1 - Analog-to-digital conversion."""
import numpy as np
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QTableWidget, QTableWidgetItem,
                             QCheckBox, QLabel, QHeaderView, QSplitter)
from PyQt6.QtGui import QColor

from ..core import analog as an
from . import theme as T
from .widgets import (PlotCanvas, Tile, LabeledSlider, ControlPanel, combo, labeled, section, h1, muted,
                      Debounce)

VMAX = 1.0


class ADCPage(QWidget):
    TITLE = "A/D Conversion Lab"

    def __init__(self):
        super().__init__()
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        cp = ControlPanel(310)
        self.sig = combo(an.SIGNALS, "Sine")
        cp.add(section("Analog source"))
        cp.add(labeled("Waveform", self.sig))
        self.f = cp.add(LabeledSlider("Frequency", 1, 40, 5, 0.5, "{:g}", "Hz"))
        self.f2 = cp.add(LabeledSlider("2nd tone (Two tones)", 2, 80, 12, 0.5, "{:g}", "Hz"))
        self.amp = cp.add(LabeledSlider("Amplitude (peak)", 0.1, 1.0, 0.9, 0.05, "{:.2f}", "V"))
        self.win = cp.add(LabeledSlider("Time window", 0.1, 2.0, 0.5, 0.05, "{:.2f}", "s"))
        cp.add(section("Sampling"))
        self.fs = cp.add(LabeledSlider("Sampling rate fs", 2, 200, 40, 1, "{:g}", "Hz"))
        cp.add(section("Quantization / PCM"))
        self.bits = cp.add(LabeledSlider("Bits per sample n", 1, 10, 3, 1, "{:g}", "bit"))
        self.gray = QCheckBox("Gray-coded PCM words")
        cp.add(self.gray)
        self.rec = combo(["Sinc (ideal)", "Zero-order hold", "Linear"], "Sinc (ideal)")
        cp.add(labeled("Reconstruction filter", self.rec))
        cp.add(section("Delta modulation"))
        self.dm_fs = cp.add(LabeledSlider("DM sampling rate", 20, 1000, 200, 10, "{:g}", "Hz"))
        self.dm_step = cp.add(LabeledSlider("Step size δ", 0.01, 0.5, 0.1, 0.01, "{:.2f}", "V"))
        self.dm_adapt = QCheckBox("Adaptive step (ADM)")
        cp.add(self.dm_adapt)
        root.addWidget(cp)

        right = QVBoxLayout()
        right.setSpacing(10)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.t_nyq = Tile("Nyquist rate 2·f_max")
        self.t_alias = Tile("Sampling check")
        self.t_sqnr = Tile("SQNR (measured / 6.02n+1.76)")
        self.t_rate = Tile("PCM bit rate  fs · n")
        self.t_step = Tile("Levels  /  step Δ")
        for t in (self.t_nyq, self.t_alias, self.t_sqnr, self.t_rate, self.t_step):
            tiles.addWidget(t)
        right.addLayout(tiles)

        self.tabs = QTabWidget()
        self.p_sq = PlotCanvas()
        self.p_rec = PlotCanvas()
        self.p_pcm = PlotCanvas(toolbar=False, min_h=160)
        self.p_dm = PlotCanvas()
        self.p_pm = PlotCanvas()
        self.tabs.addTab(self.p_sq, "Sampling && Quantization")
        self.tabs.addTab(self.p_rec, "Reconstruction && Aliasing")
        pcm = QSplitter(Qt.Orientation.Vertical)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["k", "t (ms)", "x(t) V", "Level", "PCM code word"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        pcm.addWidget(self.table)
        pcm.addWidget(self.p_pcm)
        pcm.setSizes([260, 240])
        self.tabs.addTab(pcm, "PCM Bit Stream")
        self.tabs.addTab(self.p_dm, "Delta Modulation")
        self.tabs.addTab(self.p_pm, "Pulse Modulation (PAM/PWM/PPM)")
        right.addWidget(self.tabs, 1)
        self.note = muted("")
        right.addWidget(self.note)
        root.addLayout(right, 1)

        self._upd = Debounce(self.update_all, 60)
        for w in (self.f, self.f2, self.amp, self.win, self.fs, self.bits, self.dm_fs, self.dm_step):
            w.valueChanged.connect(self._upd)
        for w in (self.sig, self.rec):
            w.currentIndexChanged.connect(self._upd)
        for w in (self.gray, self.dm_adapt):
            w.toggled.connect(self._upd)
        self.update_all()

    # ------------------------------------------------------------------
    def msg(self, t):
        return an.make_signal(self.sig.currentText(), self.f.value(), self.amp.value(), t, self.f2.value())

    def update_all(self, *_):
        kind, f, f2 = self.sig.currentText(), self.f.value(), self.f2.value()
        fs, n, win = self.fs.value(), int(self.bits.value()), self.win.value()
        fmax = an.highest_frequency(kind, f, f2)
        self.f2.setEnabled(kind == "Two tones")
        t = np.linspace(0, win, 2500)
        x = self.msg(t)
        ts = np.arange(0, win, 1 / fs)
        xs = self.msg(ts)
        idx, xq, delta = an.quantize(xs, n, -VMAX, VMAX)
        sq = an.sqnr_db(xs, xq) if len(xs) > 1 else 0.0
        words = an.pcm_bits(idx, n, self.gray.isChecked())

        # tiles
        self.t_nyq.set(f"{an.nyquist_rate(fmax):g} Hz")
        alias = fs < an.nyquist_rate(fmax)
        if alias:
            self.t_alias.set(f"ALIASING  → {an.alias_frequency(f, fs):.1f} Hz", T.BAD)
        else:
            self.t_alias.set("OK  (fs ≥ 2·f_max)", T.GOOD)
        self.t_sqnr.set(f"{sq:.1f} / {an.sqnr_theory(n):.1f} dB", T.ACCENT)
        self.t_rate.set(f"{fs * n:g} bit/s", T.WARN)
        self.t_step.set(f"{2 ** n}  /  {delta:.3f} V")

        self._plot_sq(t, x, ts, xs, xq, delta, n)
        self._plot_rec(t, x, ts, xq, fmax, fs, alias)
        self._table(ts, xs, idx, words)
        self._plot_pcm(words, n)
        self._plot_dm(win)
        self._plot_pm(t, win, fs)
        extra = ""
        if kind in ("Square", "Triangle", "Sawtooth"):
            extra = f"  Non-sinusoidal signals have harmonics: effective f_max taken as 9·f = {fmax:g} Hz."
        self.note.setText(f"Δ = 2·Vmax / 2^n = {2 * VMAX:g} / {2 ** n} = {delta:.4f} V.   "
                          f"Quantization error is bounded by ±Δ/2 = ±{delta / 2:.4f} V.{extra}")

    # ------------------------------------------------------------------
    def _plot_sq(self, t, x, ts, xs, xq, delta, n):
        a1, a2, a3 = self.p_sq.subplots(3, sharex=True)
        a1.plot(t, x, color=T.ACCENT, label="analog x(t)")
        a1.stem(ts, xs, linefmt=T.WARN, markerfmt="o", basefmt=" ")
        a1.step(ts, xs, where="post", color=T.WARN, alpha=0.35, lw=1)
        a1.set_title("1. Sampling  (Ts = %.2f ms)" % (1000 / self.fs.value()))
        a1.set_ylabel("V")
        a2.plot(t, x, color=T.ACCENT, alpha=0.5, lw=1.2)
        a2.step(ts, xq, where="post", color=T.GOOD, label="quantized")
        a2.plot(ts, xq, "o", color=T.GOOD, ms=4)
        if n <= 4:
            for k in range(2 ** n + 1):
                a2.axhline(-VMAX + k * delta, color=T.BORDER, lw=0.6, zorder=0)
        a2.set_title(f"2. Quantization  ({2 ** n} levels, {n} bit)")
        a2.set_ylabel("V")
        err = xq - xs
        a3.stem(ts, err, linefmt=T.PINK, markerfmt="o", basefmt=" ")
        a3.axhline(delta / 2, color=T.MUTED, ls="--", lw=0.8)
        a3.axhline(-delta / 2, color=T.MUTED, ls="--", lw=0.8)
        a3.set_title("3. Quantization error  (bounded by ±Δ/2)")
        a3.set_xlabel("time (s)")
        a3.set_ylabel("V")
        self.p_sq.draw()

    def _plot_rec(self, t, x, ts, xq, fmax, fs, alias):
        a1, a2 = self.p_rec.subplots(2, height_ratios=[1.3, 1])
        tr = np.linspace(ts[0] if len(ts) else 0, t[-1], 700)
        rec = an.reconstruct(tr, ts, xq, self.rec.currentText()) if len(ts) > 1 else np.zeros_like(tr)
        a1.plot(t, x, color=T.ACCENT, label="original", alpha=0.85)
        a1.plot(tr, rec, color=T.BAD if alias else T.GOOD, lw=2, label=f"reconstructed ({self.rec.currentText()})")
        a1.plot(ts, xq, "o", color=T.WARN, ms=3.5, label="PCM samples")
        a1.legend(loc="upper right", ncol=3)
        a1.set_title("Reconstruction at the receiver" + ("   - ALIASING: the original cannot be recovered" if alias else ""))
        a1.set_xlabel("time (s)")
        a1.set_ylabel("V")
        tt = np.arange(0, 4.0, 1 / 4000.0)
        xx = self.msg(tt)
        fr, X = an.spectrum(xx, 4000.0)
        top = min(max(fs, fmax) * 2.2, 400)
        m = fr <= top
        a2.fill_between(fr[m], X[m], color=T.ACCENT, alpha=0.35)
        a2.plot(fr[m], X[m], color=T.ACCENT, lw=1.2)
        a2.axvline(fs / 2, color=T.WARN, ls="--", lw=1.5, label=f"fs/2 = {fs / 2:g} Hz (folding frequency)")
        a2.axvline(fmax, color=T.PINK, ls=":", lw=1.5, label=f"f_max = {fmax:g} Hz")
        a2.set_title("Spectrum of the analog signal vs. the folding frequency")
        a2.set_xlabel("frequency (Hz)")
        a2.set_ylabel("|X(f)|")
        a2.legend(loc="upper right")
        self.p_rec.draw()

    def _table(self, ts, xs, idx, words):
        lim = min(len(ts), 80)
        self.table.setRowCount(lim)
        for i in range(lim):
            vals = [str(i), f"{ts[i] * 1000:.2f}", f"{xs[i]:+.3f}", str(int(idx[i])), words[i]]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(v)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if c == 4:
                    it.setForeground(QColor(T.ACCENT))
                self.table.setItem(i, c, it)

    def _plot_pcm(self, words, n):
        (ax,) = self.p_pcm.subplots(1)
        stream = "".join(words)[:96]
        bits = [int(c) for c in stream]
        xs = np.arange(len(bits) + 1)
        ax.step(xs, bits + [bits[-1] if bits else 0], where="post", color=T.ACCENT)
        for k in range(0, len(bits), n):
            ax.axvline(k, color=T.WARN, lw=0.8, alpha=0.7)
        for i, b in enumerate(bits):
            ax.text(i + 0.5, 0.5, str(b), ha="center", va="center", color=T.MUTED, fontsize=7)
        ax.set_ylim(-0.3, 1.4)
        ax.set_yticks([0, 1])
        ax.set_title(f"PCM bit stream (first {len(bits)} bits, one code word per {n} bits, orange lines = sample boundaries)")
        ax.set_xlabel("bit index")
        self.p_pcm.draw()

    def _plot_dm(self, win):
        fs = self.dm_fs.value()
        d = self.dm_step.value()
        td = np.arange(0, win, 1 / fs)
        xd = self.msg(td)
        if self.dm_adapt.isChecked():
            bits, stair = an.adaptive_delta_modulate(xd, d)
            kind = "Adaptive DM"
        else:
            bits, stair = an.delta_modulate(xd, d)
            kind = "Linear DM"
        a1, a2, a3 = self.p_dm.subplots(3, sharex=True, height_ratios=[2.2, 0.8, 1])
        tf = np.linspace(0, win, 2500)
        a1.plot(tf, self.msg(tf), color=T.ACCENT, alpha=0.8, label="x(t)")
        a1.step(td, stair, where="post", color=T.WARN, label=f"{kind} staircase")
        a1.legend(loc="upper right")
        a1.set_title(f"{kind}:  fs = {fs:g} Hz,  δ = {d:g} V")
        a2.step(td, bits, where="post", color=T.GOOD)
        a2.set_yticks([0, 1])
        a2.set_title("Transmitted bit stream (1 bit per sample)")
        err = xd - stair
        a3.plot(td, err, color=T.PINK)
        a3.set_title("Error  (granular noise + slope overload)")
        a3.set_xlabel("time (s)")
        self.p_dm.draw()
        slope = 2 * np.pi * self.f.value() * self.amp.value() if self.sig.currentText() == "Sine" else \
            float(np.max(np.abs(np.gradient(self.msg(tf), tf))))
        lim = an.slope_overload_limit(d, fs)
        verdict = "SLOPE OVERLOAD (staircase cannot keep up)" if slope > lim and not self.dm_adapt.isChecked() else "no overload"
        self.note2 = f"DM limit δ·fs = {lim:.1f} V/s vs. max signal slope {slope:.1f} V/s → {verdict}."

    def _plot_pm(self, t, win, fs):
        f_s = max(self.fs.value(), 5)
        tt = np.linspace(0, win, 6000, endpoint=False)
        a = self.p_pm.subplots(4, sharex=True)
        a[0].plot(tt, self.msg(tt), color=T.ACCENT)
        a[0].set_title(f"Message signal   (pulse train rate = {f_s:g} Hz)")
        a[1].plot(tt, an.pam(self.msg, tt, f_s, 0.35), color=T.WARN)
        a[1].set_title("PAM - pulse amplitude follows the message (flat-top)")
        a[2].plot(tt, an.pwm(self.msg, tt, f_s, -VMAX, VMAX), color=T.GOOD)
        a[2].set_title("PWM - pulse width follows the message")
        a[3].plot(tt, an.ppm(self.msg, tt, f_s, -VMAX, VMAX), color=T.PINK)
        a[3].set_title("PPM - pulse position follows the message")
        a[3].set_xlabel("time (s)")
        self.p_pm.draw()
        self.note.setText(self.note.text() + "   " + getattr(self, "note2", ""))
