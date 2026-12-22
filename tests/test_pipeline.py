import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dcs.core.pipeline import LinkConfig, run_link, ecc_showdown, FRAMINGS  # noqa: E402
from dcs.core import linecode as lc, errorctl as ec  # noqa: E402


class PipelineTests(unittest.TestCase):
    def test_clean_channel_all_combinations(self):
        text = "Hi~}!\x7e DataComm 123"
        for framing in FRAMINGS:
            for eccs in ec.SCHEMES:
                for line in lc.SCHEMES:
                    r = run_link(LinkConfig(text=text, framing=framing, ecc=eccs, linecode=line, frame_bytes=5))
                    self.assertEqual(r.text_out, text, (framing, eccs, line))
                    self.assertEqual(r.stats["ok"], r.stats["frames"], (framing, eccs, line))

    def test_crc_detects_single_error(self):
        cfg = LinkConfig(text="Test message!", ecc="CRC", noise="Manual bit flips", manual=[30], frame_bytes=6)
        r = run_link(cfg)
        self.assertEqual(r.stats["bit_errors"], 1)
        self.assertGreaterEqual(r.stats["detected"] + r.stats["framing"], 1)
        self.assertEqual(r.stats["undetected"], 0)

    def test_hamming_corrects_single_error(self):
        cfg = LinkConfig(text="Hamming!", ecc="Hamming", hamming_k=4, framing="Character stuffing",
                         noise="Manual bit flips", manual=[20], frame_bytes=8)
        r = run_link(cfg)
        self.assertTrue(r.stats["delivered_ok"], r.text_out)
        self.assertEqual(r.stats["corrected"], 1)

    def test_no_ecc_lets_errors_through(self):
        cfg = LinkConfig(text="abcdefgh", ecc="None", framing="Byte count", noise="Manual bit flips",
                         manual=[12], frame_bytes=8)
        r = run_link(cfg)
        self.assertFalse(r.stats["delivered_ok"])
        self.assertEqual(r.stats["undetected"], 1)
        self.assertIn("bad", r.char_status)

    def test_flag_corruption_causes_framing_error(self):
        cfg = LinkConfig(text="abcdefgh", ecc="CRC", framing="Bit stuffing", noise="Manual bit flips",
                         manual=[2], frame_bytes=8)
        r = run_link(cfg)
        self.assertEqual(r.stats["framing"], 1)
        self.assertFalse(r.stats["delivered_ok"])

    def test_byte_count_desync(self):
        cfg = LinkConfig(text="abcdefghijklmnop", ecc="None", framing="Byte count", noise="Manual bit flips",
                         manual=[3], frame_bytes=4)
        r = run_link(cfg)
        self.assertGreaterEqual(r.stats["framing"], 1)

    def test_awgn_high_snr_clean_low_snr_dirty(self):
        base = dict(text="The quick brown fox jumps", ecc="CRC", linecode="Manchester", noise="AWGN on waveform")
        hi = run_link(LinkConfig(**base, snr_db=25))
        lo = run_link(LinkConfig(**base, snr_db=-2))
        self.assertTrue(hi.stats["delivered_ok"])
        self.assertGreater(lo.stats["bit_errors"], 5)
        self.assertEqual(lo.stats["undetected"], 0)

    def test_burst_and_ber_modes_inject_errors(self):
        r = run_link(LinkConfig(text="burst test!!", noise="Burst error", burst_len=7, burst_pos=40))
        self.assertTrue(2 <= r.stats["bit_errors"] <= 7)
        r = run_link(LinkConfig(text="random ber test " * 3, noise="Random bit errors (BER)", ber=0.05))
        self.assertGreater(r.stats["bit_errors"], 0)

    def test_work_outputs(self):
        r = run_link(LinkConfig(ecc="CRC"))
        self.assertIn("Remainder", r.work["crc"])
        r = run_link(LinkConfig(ecc="Hamming"))
        self.assertIn("covers", r.work["hamming"])

    def test_stats_sane(self):
        r = run_link(LinkConfig(text="aaaa~~~~", framing="Bit stuffing", ecc="None"))
        self.assertLess(r.stats["efficiency"], 1)
        self.assertEqual(r.stats["tx_bits"], len(r.tx_bits))

    def test_showdown_orders_schemes_sensibly(self):
        rows = {r["scheme"]: r for r in ecc_showdown(LinkConfig(), "burst", burst_len=8, trials=400)}
        self.assertEqual(rows["None"]["undetected"], 100.0)
        self.assertLess(rows["CRC"]["undetected"], 1.0)
        self.assertGreater(rows["Even parity"]["undetected"], 20)
        rows = {r["scheme"]: r for r in ecc_showdown(LinkConfig(), "random", n_errors=1, trials=300)}
        self.assertEqual(rows["Hamming"]["corrected"], 100.0)
        self.assertEqual(rows["Even parity"]["detected"], 100.0)


if __name__ == "__main__":
    unittest.main()
