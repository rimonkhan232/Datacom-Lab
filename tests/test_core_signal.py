import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dcs.core import analog as an, modulation as md, mux  # noqa: E402


class AnalogTests(unittest.TestCase):
    def test_sqnr_matches_theory(self):
        t = np.linspace(0, 1, 200000, endpoint=False)
        x = an.make_signal("Sine", 7.3, 1.0, t)
        for n in (4, 6, 8, 10):
            _, xq, _ = an.quantize(x, n, -1, 1)
            self.assertAlmostEqual(an.sqnr_db(x, xq), an.sqnr_theory(n), delta=0.6)

    def test_pcm_roundtrip(self):
        x = np.array([-0.9, -0.1, 0.0, 0.33, 0.95])
        for g in (False, True):
            idx, xq, d = an.quantize(x, 5, -1, 1)
            words = an.pcm_bits(idx, 5, g)
            self.assertTrue(all(len(w) == 5 for w in words))
            np.testing.assert_allclose(an.pcm_decode(words, 5, -1, 1, g), xq)

    def test_gray_property(self):
        for i in range(31):
            self.assertEqual(bin(an.gray(i) ^ an.gray(i + 1)).count("1"), 1)

    def test_alias_frequency(self):
        self.assertAlmostEqual(an.alias_frequency(9, 10), 1)
        self.assertAlmostEqual(an.alias_frequency(3, 10), 3)
        self.assertAlmostEqual(an.alias_frequency(14, 10), 4)

    def test_sinc_reconstruction_beats_zoh(self):
        fs, f = 20.0, 3.0
        ts = np.arange(0, 3, 1 / fs)
        xs = an.make_signal("Sine", f, 1, ts)
        tf = np.linspace(0.5, 2.5, 400)
        ref = an.make_signal("Sine", f, 1, tf)
        e_sinc = np.mean((an.reconstruct(tf, ts, xs, "Sinc (ideal)") - ref) ** 2)
        e_zoh = np.mean((an.reconstruct(tf, ts, xs, "Zero-order hold") - ref) ** 2)
        self.assertLess(e_sinc, e_zoh / 10)

    def test_aliasing_destroys_reconstruction(self):
        f, fs = 9.0, 10.0                         # below Nyquist
        ts = np.arange(0, 4, 1 / fs)
        xs = an.make_signal("Sine", f, 1, ts)
        tf = np.linspace(1, 3, 500)
        rec = an.reconstruct(tf, ts, xs, "Sinc (ideal)")
        self.assertGreater(np.mean((rec - an.make_signal("Sine", f, 1, tf)) ** 2), 0.2)

    def test_delta_modulation(self):
        t = np.linspace(0, 1, 400)
        x = an.make_signal("Sine", 2, 1, t)
        bits, stair = an.delta_modulate(x, 0.05)
        np.testing.assert_allclose(an.delta_demodulate(bits, 0.05), stair)
        self.assertLess(np.max(np.abs(x[40:] - stair[40:])), 0.2)
        # slope overload: too small a step cannot follow the signal
        _, stair2 = an.delta_modulate(x, 0.002)
        self.assertGreater(np.max(np.abs(x - stair2)), 0.5)

    def test_pulse_modulations_shapes(self):
        t = np.linspace(0, 1, 4000, endpoint=False)
        msg = lambda tt: an.make_signal("Sine", 2, 1, tt)  # noqa: E731
        self.assertEqual(an.pam(msg, t, 20).shape, t.shape)
        w = an.pwm(msg, t, 20, -1, 1)
        self.assertTrue(set(np.unique(w)) <= {0.0, 1.0})
        self.assertGreater(w.mean(), 0.2)
        self.assertTrue(an.ppm(msg, t, 20, -1, 1).any())


class ModulationTests(unittest.TestCase):
    def test_noise_free_roundtrip(self):
        rng = np.random.default_rng(3)
        for sch in md.SCHEMES:
            bits = [int(b) for b in rng.integers(0, 2, 48)]
            t, s, syms = md.modulate(sch, bits, fc=8, rb=4, sps=64)
            soft, out = md.demodulate(sch, s, fc=8, rb=4, sps=64)
            self.assertEqual(out[:48], bits, sch)

    def test_roundtrip_moderate_noise(self):
        rng = np.random.default_rng(5)
        bits = [int(b) for b in rng.integers(0, 2, 400)]
        t, s, _ = md.modulate("QPSK", bits, fc=8, rb=4, sps=64)
        r = md.add_awgn(s, 12, rng)
        _, out = md.demodulate("QPSK", r, fc=8, rb=4, sps=64)
        err = np.mean(np.array(out[:400]) != np.array(bits))
        self.assertLess(err, 0.05)

    def test_unit_average_energy(self):
        for sch in md.SCHEMES:
            pts = np.array(list(md.constellation(sch).values()))
            self.assertAlmostEqual(float(np.mean(np.abs(pts) ** 2)), 1.0, places=6, msg=sch)

    def test_gray_mapping_neighbours_differ_by_one_bit(self):
        for sch in ("QPSK", "8-PSK"):
            pts = md.constellation(sch)
            items = sorted(pts.items(), key=lambda kv: np.angle(kv[1]) % (2 * np.pi))
            for (a, _), (b, _) in zip(items, items[1:] + items[:1]):
                self.assertEqual(sum(x != y for x, y in zip(a, b)), 1, sch)

    def test_ber_simulation_tracks_theory(self):
        for sch, db in (("BPSK", 4), ("QPSK", 4), ("16-QAM", 8), ("8-PSK", 8), ("BFSK", 6), ("ASK (OOK)", 6)):
            sim = md.ber_simulate(sch, db, 200000, seed=2)
            th = float(md.ber_theory(sch, db))
            self.assertLess(abs(np.log10(sim) - np.log10(th)), 0.2, (sch, sim, th))

    def test_ber_decreases_with_snr(self):
        a = md.ber_simulate("QPSK", 0, 50000)
        b = md.ber_simulate("QPSK", 8, 50000)
        self.assertLess(b, a / 10)


class MuxTests(unittest.TestCase):
    def test_sync_tdm_roundtrip_and_efficiency(self):
        ch = [[1, 0, 1, 1], [0, 0, 1], [1, 1, 1, 1], [0]]
        r = mux.sync_tdm(ch, slot_bits=1, sync_bits=1)
        out = mux.tdm_demux(r["stream"], 4, 1, 1)
        self.assertEqual(out, ch)
        self.assertLess(r["efficiency"], 1.0)
        r2 = mux.sync_tdm(ch, slot_bits=2)
        self.assertEqual(mux.tdm_demux(r2["stream"], 4, 2), ch)

    def test_tdm_rates(self):
        r = mux.tdm_rates(4, 1000, 1, 0)
        self.assertAlmostEqual(r["link_rate_bps"], 4000)
        r = mux.tdm_rates(24, 64000, 8, 1)       # T1-like
        self.assertAlmostEqual(r["link_rate_bps"], 64000 * (24 * 8 + 1) / 8)

    def test_stat_tdm_beats_sync_when_sparse(self):
        ch = [[1] * 20, [1], [], [1, 0], [], [], [], []]
        s = mux.stat_tdm(ch, slots_per_frame=3)
        self.assertLess(s["bits_sent"], s["sync_bits"])

    def test_fdm_roundtrip(self):
        fs, dur = 4000.0, 1.0
        plan, total = mux.fdm_plan(3, 100, 20, start_freq=500)
        carriers = [p[2] for p in plan]
        self.assertAlmostEqual(total, 3 * 100 + 2 * 20)
        msgs = [(10, 1.0), (20, 0.8), (30, 0.5)]
        t, sig, _ = mux.fdm_multiplex(msgs, carriers, fs, dur, 100)
        for (fm, am), fc in zip(msgs, carriers):
            rec = mux.fdm_demultiplex(t, sig, fc, 100, fs)
            ref = am * np.sin(2 * np.pi * fm * t)
            c = np.corrcoef(rec[200:-200], ref[200:-200])[0, 1]
            self.assertGreater(c, 0.98, (fm, c))


if __name__ == "__main__":
    unittest.main()


class NoiseCalibrationTests(unittest.TestCase):
    def test_waveform_noise_matches_symbol_noise(self):
        rng = np.random.default_rng(11)
        for sch, db in (("QPSK", 6), ("BPSK", 4), ("16-QAM", 8)):
            bits = [int(b) for b in rng.integers(0, 2, 6000)]
            t, s, syms = md.modulate(sch, bits, fc=8, rb=8, sps=32)
            r = md.add_noise_ebn0(s, sch, db, 32, rng)
            soft, out = md.demodulate(sch, r, fc=8, rb=8, sps=32)
            wave_ber = np.mean(np.array(out[:len(bits)]) != np.array(bits))
            th = float(md.ber_theory(sch, db))
            self.assertLess(abs(np.log10(wave_ber) - np.log10(th)), 0.25, (sch, wave_ber, th))

    def test_required_ebn0(self):
        self.assertAlmostEqual(md.required_ebn0("BPSK", 1e-5), 9.6, delta=0.1)
        self.assertGreater(md.required_ebn0("16-QAM"), md.required_ebn0("QPSK"))
