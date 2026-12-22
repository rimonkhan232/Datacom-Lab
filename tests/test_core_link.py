import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dcs.core import linecode as lc, framing as fr, errorctl as ec  # noqa: E402


def rnd_bits(n, seed=1, p1=0.5):
    r = random.Random(seed)
    return [1 if r.random() < p1 else 0 for _ in range(n)]


class LineCodeTests(unittest.TestCase):
    def sym(self, scheme, bits):
        return lc.encode(scheme, bits)[0::2]

    def test_known_vectors(self):
        b = [1, 0, 1, 1, 0, 0, 1]
        self.assertEqual(self.sym("NRZ-L", b), [1, -1, 1, 1, -1, -1, 1])
        self.assertEqual(self.sym("NRZ-I", b), [1, 1, -1, 1, 1, 1, -1])
        self.assertEqual(self.sym("AMI", b), [1, 0, -1, 1, 0, 0, -1])
        self.assertEqual(self.sym("Pseudo-ternary", b), [0, 1, 0, 0, -1, 1, 0])
        self.assertEqual(lc.encode("Manchester", [1, 0]), [-1, 1, 1, -1])

    def test_b8zs_pattern(self):
        # after a + pulse: 8 zeros -> 000 + - 0 - +
        s = self.sym("B8ZS", [1] + [0] * 8)
        self.assertEqual(s, [1, 0, 0, 0, 1, -1, 0, -1, 1])
        # after a - pulse the pattern is mirrored
        s = self.sym("B8ZS", [1, 1] + [0] * 8)
        self.assertEqual(s, [1, -1, 0, 0, 0, -1, 1, 0, 1, -1])

    def test_hdb3_pattern(self):
        # 1 then 0000: pulses since V = 1 (odd) -> 000V ; V has the same sign as the last pulse
        s = self.sym("HDB3", [1, 0, 0, 0, 0])
        self.assertEqual(s, [1, 0, 0, 0, 1])
        # 1 1 then 0000: even -> B00V, B opposite to last pulse, V same as B
        s = self.sym("HDB3", [1, 1, 0, 0, 0, 0])
        self.assertEqual(s, [1, -1, 1, 0, 0, 1])

    def test_roundtrip_all_schemes_random(self):
        for scheme in lc.SCHEMES:
            for seed in range(25):
                bits = rnd_bits(60, seed, p1=0.2 if seed % 2 else 0.5)
                lev = lc.encode(scheme, bits)
                out, bad = lc.decode(scheme, lev)
                self.assertEqual(out, bits, (scheme, seed))
                self.assertEqual(bad, [], (scheme, seed))

    def test_roundtrip_long_zero_runs(self):
        for scheme in ("B8ZS", "HDB3", "AMI", "NRZ-I"):
            bits = [1] + [0] * 37 + [1, 1] + [0] * 16 + [1] + [0] * 8
            out, bad = lc.decode(scheme, lc.encode(scheme, bits))
            self.assertEqual(out, bits, scheme)

    def test_invert(self):
        b = rnd_bits(20)
        for s in lc.SCHEMES:
            lev = lc.encode(s, b, invert=True)
            self.assertEqual(lc.decode(s, lev, invert=True)[0], b, s)

    def test_violation_detection(self):
        lev = lc.encode("AMI", [1, 0, 1, 0])
        lev[4] = lev[4 - 4 + 0]                  # make 2nd pulse same sign as first -> violation
        lev[5] = lev[0]
        bits, bad = lc.decode("AMI", lev)
        self.assertTrue(bad)
        lev = lc.encode("Manchester", [1, 1, 0])
        lev[2] = lev[3]                          # kill a mid-bit transition
        self.assertTrue(lc.decode("Manchester", lev)[1])

    def test_dc_and_bandwidth_properties(self):
        ones = [1] * 40
        self.assertGreater(lc.dc_component(lc.encode("NRZ-L", ones)), 0.9)
        self.assertEqual(lc.dc_component(lc.encode("Manchester", ones)), 0)
        self.assertAlmostEqual(lc.dc_component(lc.encode("AMI", ones)), 0, delta=0.03)


class FramingTests(unittest.TestCase):
    def test_bit_stuffing_roundtrip(self):
        for seed in range(30):
            bits = rnd_bits(97, seed, p1=0.8)
            st, pos = fr.bit_stuff(bits)
            self.assertNotIn([1] * 6, [st[i:i + 6] for i in range(len(st) - 5)])
            back, removed, ok = fr.bit_destuff(st)
            self.assertEqual(back, bits)
            self.assertTrue(ok)
            self.assertEqual(len(pos), len(removed))

    def test_bit_frame_stream(self):
        payloads = [rnd_bits(40, s, 0.9) for s in range(4)]
        stream = list(fr.FLAG_BITS)
        for p in payloads:
            f, _ = fr.bit_frame(p)
            stream += f[8:]                      # shared flags
        got = [d for d, ok in fr.bit_deframe(stream)]
        self.assertEqual(got, payloads)

    def test_char_stuffing(self):
        data = bytes([1, fr.FLAG, 2, fr.ESC, fr.FLAG, fr.FLAG, 9])
        st, pos = fr.char_stuff(data)
        self.assertEqual(len(st), len(data) + 4)
        self.assertEqual(fr.char_destuff(st)[0], data)
        stream = fr.char_frame(data)[0] + fr.char_frame(b"hello")[0][1:]
        got = [d for d, ok in fr.char_deframe(stream)]
        self.assertEqual(got, [data, b"hello"])

    def test_count_framing(self):
        s = fr.count_frame(b"abc") + fr.count_frame(b"hello")
        self.assertEqual([d for d, ok in fr.count_deframe(s)], [b"abc", b"hello"])
        bad = bytearray(s)
        bad[0] = 9                               # corrupt the count -> desync
        self.assertNotEqual([d for d, ok in fr.count_deframe(bytes(bad))], [b"abc", b"hello"])

    def test_bits_bytes(self):
        self.assertEqual(fr.bits_to_bytes(fr.bytes_to_bits(b"Hi!")), b"Hi!")


class ErrorControlTests(unittest.TestCase):
    def test_parity(self):
        d = [1, 0, 1, 1, 0, 1, 0]
        for even in (True, False):
            c = ec.parity_encode(d, even)
            self.assertTrue(ec.parity_check(c, even))
            c[2] ^= 1
            self.assertFalse(ec.parity_check(c, even))
            c[4] ^= 1                              # two errors slip through
            self.assertTrue(ec.parity_check(c, even))

    def test_parity2d_corrects_single(self):
        data = rnd_bits(40, 3)
        enc = ec.parity2d_encode(data)
        rows = -(-40 // 8)
        for pos in (0, 7, 13, 44, len(enc) - 1):
            bad = list(enc)
            bad[pos] ^= 1
            out, status, _ = ec.parity2d_decode(bad, rows)
            self.assertEqual(out[:40], data, pos)
            self.assertIn(status, ("corrected",))
        out, status, _ = ec.parity2d_decode(enc, rows)
        self.assertEqual(status, "ok")

    def test_checksum(self):
        d = rnd_bits(100, 5)
        c = d + ec.checksum16(d)
        c += [0] * 0
        padded = d + [0] * (-len(d) % 16)
        self.assertTrue(ec.checksum16_ok(padded + ec.checksum16(padded)))
        bad = list(padded + ec.checksum16(padded))
        bad[10] ^= 1
        self.assertFalse(ec.checksum16_ok(bad))

    def test_crc_textbook_example(self):
        # Forouzan: data 100100, generator 1101 -> CRC 001
        self.assertEqual(ec.crc_remainder([1, 0, 0, 1, 0, 0], [1, 1, 0, 1]), [0, 0, 1])
        self.assertEqual(ec.crc_encode([1, 0, 0, 1, 0, 0], [1, 1, 0, 1]), [1, 0, 0, 1, 0, 0, 0, 0, 1])
        # Tanenbaum: 1101011011 with x^4+x+1 -> 1110
        g = ec.generator_bits(*ec.CRC_POLYS["CRC-4-ITU (x^4+x+1)"])
        self.assertEqual(ec.crc_remainder([1, 1, 0, 1, 0, 1, 1, 0, 1, 1], g), [1, 1, 1, 0])

    def test_crc_burst_detection_guarantee(self):
        for name, (w, p) in ec.CRC_POLYS.items():
            g = ec.generator_bits(w, p)
            data = rnd_bits(120, w)
            cw = ec.crc_encode(data, g)
            self.assertTrue(ec.crc_check(cw, g))
            rr = random.Random(w)
            for _ in range(60):
                blen = rr.randint(1, w)
                start = rr.randint(0, len(cw) - blen)
                bad = list(cw)
                bad[start] ^= 1
                bad[start + blen - 1] ^= 1 if blen > 1 else 0
                if blen > 2:
                    for k in range(start + 1, start + blen - 1):
                        bad[k] ^= rr.randint(0, 1)
                self.assertFalse(ec.crc_check(bad, g), (name, blen))

    def test_crc_steps_text(self):
        t = ec.crc_steps([1, 0, 0, 1, 0, 0], [1, 1, 0, 1])
        self.assertIn("Remainder (CRC): 001", t)

    def test_custom_generator(self):
        self.assertEqual(ec.custom_generator("1101"), [1, 1, 0, 1])
        with self.assertRaises(ValueError):
            ec.custom_generator("1100")

    def test_hamming_74_all_single_errors(self):
        for k in (4, 8, 11, 26):
            for seed in range(5):
                data = rnd_bits(k, seed + k)
                code, info = ec.hamming_encode(data)
                self.assertEqual(len(code), info["n"])
                out, st, pos = ec.hamming_decode(code, k)
                self.assertEqual((out, st), (data, "ok"))
                for i in range(len(code)):
                    bad = list(code)
                    bad[i] ^= 1
                    out, st, pos = ec.hamming_decode(bad, k)
                    self.assertEqual(out, data, (k, i))
                    self.assertEqual((st, pos), ("corrected", i + 1))

    def test_hamming_74_known_codeword(self):
        # data 1011 -> positions p1 p2 d1 p4 d2 d3 d4 = 0 1 1 0 0 1 1
        code, _ = ec.hamming_encode([1, 0, 1, 1])
        self.assertEqual(code, [0, 1, 1, 0, 0, 1, 1])

    def test_secded(self):
        data = rnd_bits(11, 9)
        code, info = ec.hamming_encode(data, extended=True)
        out, st, _ = ec.hamming_decode(code, 11, extended=True)
        self.assertEqual((out, st), (data, "ok"))
        for i in range(len(code)):
            bad = list(code)
            bad[i] ^= 1
            out, st, _ = ec.hamming_decode(bad, 11, extended=True)
            self.assertEqual(out, data, i)
            self.assertIn(st, ("corrected", "corrected_parity"))
        bad = list(code)
        bad[0] ^= 1
        bad[5] ^= 1
        self.assertEqual(ec.hamming_decode(bad, 11, extended=True)[1], "double")

    def test_hamming_table_text(self):
        self.assertIn("covers positions", ec.hamming_table([1, 0, 1, 1]))


if __name__ == "__main__":
    unittest.main(verbosity=1)
