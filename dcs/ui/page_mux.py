"""Lab 4 - Multiplexing: synchronous / statistical TDM and FDM."""
import numpy as np
from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QTabWidget, QLineEdit, QLabel, QSpinBox)
from matplotlib.patches import Rectangle

from ..core import mux
from . import theme as T
from .widgets import PlotCanvas, Tile, LabeledSlider, combo, labeled, muted, Debounce


def _chan_color(i):
    return T.CYCLE[i % len(T.CYCLE)]


class MuxPage(QWidget):
    TITLE = "Multiplexing Lab - TDM and FDM"

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self._build_tdm()
        self._build_fdm()

    # =============================================================== TDM
    def _build_tdm(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        row = QHBoxLayout()
        self.ch_edits = []
        defaults = ["10110", "0111", "110010", "01"]
        for i, d in enumerate(defaults):
            e = QLineEdit(d)
            e.setStyleSheet(f"border-color: {_chan_color(i)};")
            self.ch_edits.append(e)
            row.addWidget(labeled(f"Channel {'ABCD'[i]} bits", e))
        self.slot = combo(["1 bit", "2 bits", "4 bits", "8 bits (character)"], "1 bit")
        self.sync = QSpinBox()
        self.sync.setRange(0, 2)
        self.sync.setValue(1)
        self.rate = QSpinBox()
        self.rate.setRange(1, 1000)
        self.rate.setValue(64)
        self.rate.setSuffix(" kbit/s")
        for lbl, wd in (("Slot size", self.slot), ("Sync bits", self.sync), ("Channel rate", self.rate)):
            row.addWidget(labeled(lbl, wd))
        lay.addLayout(row)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tt_link = Tile("Output link rate")
        self.tt_frame = Tile("Frame duration / length")
        self.tt_slot = Tile("Slot duration")
        self.tt_eff = Tile("Synchronous TDM efficiency")
        self.tt_stat = Tile("Statistical TDM bits vs synchronous")
        self.tt_ok = Tile("Demultiplexer check")
        for t in (self.tt_link, self.tt_frame, self.tt_slot, self.tt_eff, self.tt_stat, self.tt_ok):
            tiles.addWidget(t)
        lay.addLayout(tiles)
        self.p_tdm = PlotCanvas(min_h=380)
        lay.addWidget(self.p_tdm, 1)
        self.tdm_note = muted("")
        lay.addWidget(self.tdm_note)
        self.tabs.addTab(w, "Time-Division Multiplexing")
        self._tdm_upd = Debounce(self.update_tdm, 80)
        for e in self.ch_edits:
            e.textChanged.connect(self._tdm_upd)
        self.slot.currentIndexChanged.connect(self._tdm_upd)
        self.sync.valueChanged.connect(self._tdm_upd)
        self.rate.valueChanged.connect(self._tdm_upd)
        self.update_tdm()

    def update_tdm(self, *_):
        chans = [[int(c) for c in e.text() if c in "01"][:24] for e in self.ch_edits]
        chans = [c if c else [] for c in chans]
        slot_bits = {"1 bit": 1, "2 bits": 2, "4 bits": 4, "8 bits (character)": 8}[self.slot.currentText()]
        sync = self.sync.value()
        r = mux.sync_tdm(chans, slot_bits, sync)
        n = len(chans)
        rates = mux.tdm_rates(n, self.rate.value() * 1000, slot_bits, sync)
        back = mux.tdm_demux(r["stream"], n, slot_bits, sync)
        ok = back == chans
        st = mux.stat_tdm([[1] * len(c) for c in chans], slots_per_frame=max(1, n // 2 + 1))
        delta = 100 * (st["bits_sent"] / max(st["sync_bits"], 1) - 1) if st["sync_bits"] else 0
        self.tt_link.set(f"{rates['link_rate_bps'] / 1000:g} kbit/s", T.ACCENT)
        self.tt_frame.set(f"{rates['frame_time_s'] * 1e6:.1f} µs / {rates['frame_len_bits']} b")
        self.tt_slot.set(f"{rates['slot_time_s'] * 1e6:.2f} µs")
        self.tt_eff.set(f"{100 * r['efficiency']:.0f} %", T.WARN if r["efficiency"] < 0.9 else T.GOOD)
        self.tt_stat.set(f"{delta:+.0f} %", T.GOOD if delta < 0 else T.WARN)
        self.tt_ok.set("PERFECT" if ok else "MISMATCH", T.GOOD if ok else T.BAD)

        a1, a2, a3 = self.p_tdm.subplots(3, height_ratios=[1.0, 1.0, 1.0])
        # inputs
        for ci, ch in enumerate(chans):
            for bi, b in enumerate(ch):
                a1.add_patch(Rectangle((bi, -ci - 0.4), 0.92, 0.8, color=_chan_color(ci), alpha=0.85))
                a1.text(bi + 0.46, -ci, str(b), ha="center", va="center", color="#ffffff", fontsize=8, fontweight="bold")
        a1.set_xlim(0, max(len(c) for c in chans) + 0.5 if any(chans) else 6)
        a1.set_ylim(-len(chans) + 0.4, 0.6)
        a1.set_yticks([-i for i in range(len(chans))])
        a1.set_yticklabels(["ABCD"[i] for i in range(len(chans))])
        a1.grid(False)
        a1.set_title("Input channels (bit streams from four sources)")
        # multiplexed
        x = 0
        flen = sync + n * slot_bits
        for fi, frame in enumerate(r["frames"]):
            if sync:
                for s in range(sync):
                    a2.add_patch(Rectangle((x, -0.4), 0.92, 0.8, color=T.MUTED, alpha=0.6))
                    a2.text(x + 0.46, 0, str((fi + s) % 2), ha="center", va="center", color="#ffffff", fontsize=8)
                    x += 1
            for ci, slot in enumerate(frame):
                for b in slot:
                    if b is None:
                        a2.add_patch(Rectangle((x, -0.4), 0.92, 0.8, fill=False, ec=_chan_color(ci), ls="--", lw=1))
                        a2.text(x + 0.46, 0, "–", ha="center", va="center", color=_chan_color(ci), fontsize=8)
                    else:
                        a2.add_patch(Rectangle((x, -0.4), 0.92, 0.8, color=_chan_color(ci), alpha=0.85))
                        a2.text(x + 0.46, 0, str(b), ha="center", va="center", color="#ffffff", fontsize=8, fontweight="bold")
                    x += 1
            a2.axvline(x - 0.04, color="#ffffff", lw=1.6, alpha=1.0)
            a2.text(x - flen / 2, 0.62, f"frame {fi + 1}", ha="center", color=T.MUTED, fontsize=7.5)
        a2.set_xlim(0, max(x, 1))
        a2.set_ylim(-0.6, 0.9)
        a2.set_yticks([])
        a2.grid(False)
        a2.set_title(f"Synchronous TDM link  (grey = sync bit, dashed = idle slot wasted because the channel had no data)")
        # statistical
        x = 0
        for fi, frame in enumerate(st["frames"][:14]):
            for (ci, b) in frame:
                a3.add_patch(Rectangle((x, -0.4), 0.92, 0.8, color=T.MUTED, alpha=0.5))
                a3.text(x + 0.46, 0, "ABCD"[ci] if ci < 4 else str(ci), ha="center", va="center", color="#ffffff", fontsize=7.5)
                x += 1
                a3.add_patch(Rectangle((x, -0.4), 0.92, 0.8, color=_chan_color(ci), alpha=0.85))
                a3.text(x + 0.46, 0, "1", ha="center", va="center", color="#ffffff", fontsize=8, fontweight="bold")
                x += 1
            a3.axvline(x - 0.04, color="#ffffff", lw=1.6, alpha=1.0)
        a3.set_xlim(0, max(x, 1))
        a3.set_ylim(-0.6, 0.9)
        a3.set_yticks([])
        a3.grid(False)
        a3.set_title("Statistical TDM  (every slot carries an address (grey) + data; only channels with data are sent)")
        self.p_tdm.draw()
        self.tdm_note.setText(
            f"Frame = {sync} sync + {n} slots × {slot_bits} bit(s) = {flen} bits. Output rate = frame bits / frame time = "
            f"{rates['link_rate_bps'] / 1000:g} kbit/s (≥ sum of the inputs, because of sync overhead). "
            f"Statistical TDM here sends one address ({st['addr_bits']} bits) with every data bit: it only wins when channels are idle most of the time (try shortening channels B-D to one bit).")

    # =============================================================== FDM
    def _build_fdm(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        row = QHBoxLayout()
        self.n_ch = LabeledSlider("Channels", 2, 5, 4, 1, "{:g}")
        self.bw = LabeledSlider("Channel bandwidth", 60, 200, 100, 10, "{:g}", "Hz")
        self.guard = LabeledSlider("Guard band", 0, 80, 20, 5, "{:g}", "Hz")
        self.sel = combo(["Channel 1", "Channel 2", "Channel 3", "Channel 4", "Channel 5"], "Channel 1")
        row.setSpacing(28)
        for x in (self.n_ch, self.bw, self.guard):
            row.addWidget(x, 1)
        row.addWidget(labeled("Recover", self.sel))
        lay.addLayout(row)
        tiles = QHBoxLayout()
        tiles.setSpacing(10)
        self.tf_total = Tile("Total bandwidth needed")
        self.tf_car = Tile("Carriers")
        self.tf_rec = Tile("Recovered signal match")
        for t in (self.tf_total, self.tf_car, self.tf_rec):
            tiles.addWidget(t)
        lay.addLayout(tiles)
        self.p_fdm = PlotCanvas(min_h=380)
        lay.addWidget(self.p_fdm, 1)
        self.fdm_note = muted("")
        lay.addWidget(self.fdm_note)
        self.tabs.addTab(w, "Frequency-Division Multiplexing")
        self._fdm_upd = Debounce(self.update_fdm, 80)
        for x in (self.n_ch, self.bw, self.guard):
            x.valueChanged.connect(self._fdm_upd)
        self.sel.currentIndexChanged.connect(self._fdm_upd)
        self.update_fdm()

    def update_fdm(self, *_):
        n = int(self.n_ch.value())
        bw, guard = self.bw.value(), self.guard.value()
        fs, dur = 4000.0, 1.0
        plan, total = mux.fdm_plan(n, bw, guard, start_freq=300)
        carriers = [p[2] for p in plan]
        msgs = [(8 + 4 * i, 1.0 - 0.12 * i) for i in range(n)]
        t, sig, comp = mux.fdm_multiplex(msgs, carriers, fs, dur, bw)
        k = min(self.sel.currentIndex(), n - 1)
        rec = mux.fdm_demultiplex(t, sig, carriers[k], bw, fs)
        ref = msgs[k][1] * np.sin(2 * np.pi * msgs[k][0] * t)
        c = float(np.corrcoef(rec[300:-300], ref[300:-300])[0, 1])
        self.tf_total.set(f"{total:g} Hz", T.ACCENT)
        self.tf_car.set(", ".join(f"{x:g}" for x in carriers) + " Hz")
        self.tf_rec.set(f"{100 * c:.1f} %", T.GOOD if c > 0.95 else T.BAD)

        a1, a2, a3 = self.p_fdm.subplots(3, height_ratios=[1.3, 0.8, 0.9])
        X = np.abs(np.fft.rfft(sig * np.hanning(len(sig)))) * 2 / len(sig)
        f = np.fft.rfftfreq(len(sig), 1 / fs)
        m = f < plan[-1][1] + 250
        for i, (lo, hi, fc) in enumerate(plan):
            a1.axvspan(lo, hi, color=_chan_color(i), alpha=0.18, lw=0)
            a1.text(fc, X[m].max() * 1.04, f"ch{i + 1}", ha="center", color=_chan_color(i), fontsize=9, fontweight="bold")
        a1.plot(f[m], X[m], color=T.TEXT, lw=1.2)
        a1.set_xlim(0, plan[-1][1] + 250)
        a1.set_ylim(0, X[m].max() * 1.2)
        a1.set_title("Spectrum of the multiplexed signal (shaded = channel allocations, gaps = guard bands)")
        a1.set_xlabel("frequency (Hz)")
        s = slice(0, 400)
        a2.plot(t[s], sig[s], color=T.ACCENT, lw=0.9)
        a2.set_title("Composite signal on the line (first 0.1 s)")
        a3.plot(t[:1500], ref[:1500], color=T.ACCENT, label="original message", lw=2)
        a3.plot(t[:1500], rec[:1500], color=T.WARN, label="recovered (band-pass + coherent mix + low-pass)", lw=1.4, ls="--")
        a3.legend(loc="upper right")
        a3.set_title(f"Demultiplexing channel {k + 1}")
        a3.set_xlabel("time (s)")
        self.p_fdm.draw()
        bad = [i + 1 for i, (fm, _) in enumerate(msgs) if fm > bw / 2]
        self.fdm_note.setText(
            f"Each message is DSB-SC AM modulated onto its own carrier, so it needs 2·fm of bandwidth; the allocation of "
            f"{bw:g} Hz per channel + {guard:g} Hz guard bands gives a total of {n}×{bw:g} + {n - 1}×{guard:g} = {total:g} Hz."
            + (f"  Warning: message(s) on channel {bad} exceed half the channel bandwidth." if bad else ""))
