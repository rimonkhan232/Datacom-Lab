"""Real-world frame formats: checksums, FCS, corruption detection."""
import os, struct, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dcs.core import protocols as P

ARGS = ("aa:bb:cc:00:00:02", "aa:bb:cc:00:00:01", "192.168.1.10", "192.168.1.20")


class Checksums(unittest.TestCase):
    def test_known_vectors(self):
        self.assertEqual(P.crc32_fcs(b"123456789"), 0xCBF43926)
        self.assertEqual(P.crc16_x25(b"123456789"), 0x906E)
        hdr = bytes.fromhex("450000730000400040110000c0a80001c0a800c7")
        self.assertEqual(P.inet_checksum(hdr), 0xB861)

    def test_checksum_residue_is_zero(self):
        hdr = bytes.fromhex("450000730000400040110000c0a80001c0a800c7")
        ok = hdr[:10] + struct.pack("!H", 0xB861) + hdr[12:]
        self.assertEqual(P.inet_checksum(ok), 0)


class Ethernet(unittest.TestCase):
    def test_min_frame_and_fcs(self):
        f = P.build_ethernet(*ARGS, "udp", b"Hi")
        self.assertEqual(len(f.data), 64)
        self.assertTrue(all(ok for _, ok, _ in P.verify_ethernet(f.data)))

    def test_large_frame_not_padded(self):
        f = P.build_ethernet(*ARGS, "udp", b"x" * 500)
        self.assertEqual(len(f.data), 14 + 20 + 8 + 500 + 4)
        self.assertTrue(all(ok for _, ok, _ in P.verify_ethernet(f.data)))

    def test_vlan_adds_four_bytes(self):
        a = P.build_ethernet(*ARGS, "udp", b"x" * 100)
        b = P.build_ethernet(*ARGS, "udp", b"x" * 100, vlan=10, pcp=3)
        self.assertEqual(len(b.data), len(a.data) + 4)
        self.assertTrue(all(ok for _, ok, _ in P.verify_ethernet(b.data)))

    def test_icmp_valid(self):
        f = P.build_ethernet(*ARGS, "icmp", b"abcdefgh")
        res = P.verify_ethernet(f.data)
        self.assertIn("ICMP checksum", [n for n, _, _ in res])
        self.assertTrue(all(ok for _, ok, _ in res))

    def test_any_single_bit_flip_is_caught_by_fcs(self):
        f = P.build_ethernet(*ARGS, "udp", b"Hello")
        for byte in range(len(f.data)):
            bad = P.flip_bit(f.data, byte, byte % 8)
            self.assertFalse(P.verify_ethernet(bad)[0][1], byte)

    def test_recomputed_fcs_exposes_ip_and_udp_checksums(self):
        f = P.build_ethernet(*ARGS, "udp", b"Hello")
        hdr_off = 14 + 8                         # TTL field, inside the IP header
        d = bytearray(f.data[:-4]); d[hdr_off] ^= 1
        res = P.verify_ethernet(bytes(d) + struct.pack("<I", P.crc32_fcs(bytes(d))))
        self.assertTrue(res[0][1])
        self.assertFalse(dict((n, ok) for n, ok, _ in res)["IPv4 header checksum"])
        pay = [x for x in f.fields if x.layer == "Data"][0].off
        d = bytearray(f.data[:-4]); d[pay] ^= 1
        res = dict((n, ok) for n, ok, _ in P.verify_ethernet(bytes(d) + struct.pack("<I", P.crc32_fcs(bytes(d)))))
        self.assertTrue(res["IPv4 header checksum"])
        self.assertFalse(res["UDP checksum"])

    def test_mtu_and_bad_addresses(self):
        with self.assertRaises(ValueError):
            P.build_ethernet(*ARGS, "udp", b"x" * 1500)
        with self.assertRaises(ValueError):
            P.build_ethernet("zz", *ARGS[1:], "udp", b"")
        with self.assertRaises(ValueError):
            P.build_ethernet(ARGS[0], ARGS[1], "1.2.3", ARGS[3], "udp", b"")

    def test_fields_tile_the_frame(self):
        f = P.build_ethernet(*ARGS, "udp", b"Hello", vlan=5)
        pos = 0
        for fld in f.fields:
            self.assertEqual(fld.off, pos)
            pos += fld.len
        self.assertEqual(pos, len(f.data))

    def test_wire_bits_preamble_and_lsb_first(self):
        bits = P.wire_bits(b"\x01")
        self.assertEqual(bits[:8], [1, 0, 1, 0, 1, 0, 1, 0])
        self.assertEqual(bits[56:64], [1, 0, 1, 0, 1, 0, 1, 1])      # SFD ends in 11
        self.assertEqual(bits[64:72], [1, 0, 0, 0, 0, 0, 0, 0])      # 0x01 sent LSB first

    def test_timing(self):
        f = P.build_ethernet(*ARGS, "udp", b"Hi")
        t = P.timing(f, 100e6, 100)
        self.assertAlmostEqual(t["max_frames_per_s"], 148809.5, delta=1)    # classic 64-byte line rate


class HDLC(unittest.TestCase):
    def test_roundtrip(self):
        f, s = P.build_hdlc(b"Hello")
        self.assertTrue(all(ok for _, ok, _ in P.verify_hdlc(s)))

    def test_flag_never_inside_body(self):
        f, s = P.build_hdlc(b"\x7e\x7e\xff\xff")
        body = "".join(map(str, s[8:-8]))
        self.assertNotIn("01111110", body)
        self.assertTrue(len(f.stuffed_positions) > 0)
        self.assertTrue(all(ok for _, ok, _ in P.verify_hdlc(s)))

    def test_every_single_bit_flip_is_detected(self):
        f, s = P.build_hdlc(b"DataComm")
        for i in range(len(s)):
            t = list(s); t[i] ^= 1
            self.assertFalse(all(ok for _, ok, _ in P.verify_hdlc(t)), i)


if __name__ == "__main__":
    unittest.main()
