"""Real-world frame formats built byte-for-byte: Ethernet II (+802.1Q), IPv4, UDP, ICMP echo, HDLC.

Everything here is pure logic.  The CRC-32 FCS, IPv4 header checksum, UDP/ICMP checksums and the
HDLC FCS-16 are the real algorithms, so a frame built here is valid on a real wire (and in Wireshark).
"""
import struct
import zlib

from . import framing

PREAMBLE = bytes([0x55] * 7) + bytes([0xD5])        # on the wire (LSB first): 7 x 10101010 + SFD 10101011
IFG_BYTES = 12                                      # inter-frame gap, 96 bit times
LAYER_COLORS = {"Ethernet": "#0e8fb3", "802.1Q": "#8e4fe0", "IPv4": "#d97706", "UDP": "#12a06c",
                "ICMP": "#d4479b", "Data": "#475569", "Pad": "#8a96ad", "FCS": "#e03e52",
                "HDLC": "#0e8fb3", "Flag": "#6d4fe0"}


class Field:
    def __init__(self, layer, name, off, length, value, note=""):
        self.layer, self.name, self.off, self.len, self.value, self.note = layer, name, off, length, value, note


class Frame:
    def __init__(self, data, fields, kind):
        self.data, self.fields, self.kind = bytes(data), fields, kind

    def field_at(self, i):
        for f in self.fields:
            if f.off <= i < f.off + f.len:
                return f
        return None


# ------------------------------------------------------------------ helpers
def mac_bytes(s):
    parts = s.replace("-", ":").split(":")
    if len(parts) != 6:
        raise ValueError(f"Bad MAC address '{s}' (expected aa:bb:cc:dd:ee:ff)")
    try:
        return bytes(int(p, 16) for p in parts)
    except ValueError:
        raise ValueError(f"Bad MAC address '{s}'")


def ip_bytes(s):
    parts = s.strip().split(".")
    try:
        b = bytes(int(p) for p in parts)
    except ValueError:
        raise ValueError(f"Bad IPv4 address '{s}'")
    if len(parts) != 4:
        raise ValueError(f"Bad IPv4 address '{s}'")
    return b


def mac_str(b):
    return ":".join(f"{x:02x}" for x in b)


def ip_str(b):
    return ".".join(str(x) for x in b)


def inet_checksum(data):
    """RFC 1071 one's-complement checksum of bytes (returns the 16-bit complement)."""
    if len(data) % 2:
        data += b"\x00"
    s = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF


def crc32_fcs(data):
    return zlib.crc32(data) & 0xFFFFFFFF


def crc16_x25(data):
    """CRC-16/X-25 (HDLC / PPP FCS-16): reflected 0x1021, init 0xFFFF, xorout 0xFFFF."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc ^ 0xFFFF


# ---------------------------------------------------------------- Ethernet stack
def build_ethernet(dst_mac, src_mac, src_ip, dst_ip, l4="udp", payload=b"", sport=40000, dport=5000,
                   ttl=64, ident=0x1C46, vlan=None, pcp=0, icmp_id=1, icmp_seq=1, dscp=0, df=True):
    dst_mac, src_mac, src_ip, dst_ip = mac_bytes(dst_mac), mac_bytes(src_mac), ip_bytes(src_ip), ip_bytes(dst_ip)
    data, F = bytearray(), []

    def put(layer, name, raw, value, note=""):
        F.append(Field(layer, name, len(data), len(raw), value, note))
        data.extend(raw)

    # ----- L4 first (we need its length and checksum for the IP header)
    if l4 == "udp":
        ulen = 8 + len(payload)
        hdr0 = struct.pack("!HHHH", sport, dport, ulen, 0)
        pseudo = src_ip + dst_ip + struct.pack("!BBH", 0, 17, ulen)
        ck = inet_checksum(pseudo + hdr0 + payload) or 0xFFFF
        l4_bytes = struct.pack("!HHHH", sport, dport, ulen, ck) + payload
        proto = 17
    elif l4 == "icmp":
        hdr0 = struct.pack("!BBHHH", 8, 0, 0, icmp_id, icmp_seq)
        ck = inet_checksum(hdr0 + payload)
        l4_bytes = struct.pack("!BBHHH", 8, 0, ck, icmp_id, icmp_seq) + payload
        proto = 1
    else:
        raise ValueError("l4 must be 'udp' or 'icmp'")
    total = 20 + len(l4_bytes)
    if total > 1500:
        raise ValueError(f"IP packet would be {total} bytes - larger than the 1500-byte Ethernet MTU")
    flags_frag = 0x4000 if df else 0
    ip0 = struct.pack("!BBHHHBBH4s4s", 0x45, dscp << 2, total, ident, flags_frag, ttl, proto, 0, src_ip, dst_ip)
    ipck = inet_checksum(ip0)
    ip_hdr = ip0[:10] + struct.pack("!H", ipck) + ip0[12:]

    # ----- Ethernet header
    put("Ethernet", "Destination MAC", dst_mac, mac_str(dst_mac), "broadcast" if dst_mac == b"\xff" * 6 else "unicast")
    put("Ethernet", "Source MAC", src_mac, mac_str(src_mac), "first 3 bytes = vendor OUI")
    if vlan is not None:
        put("802.1Q", "TPID", b"\x81\x00", "0x8100", "tag protocol identifier")
        tci = (pcp << 13) | (vlan & 0x0FFF)
        put("802.1Q", "TCI", struct.pack("!H", tci), f"PCP {pcp} · VLAN {vlan}", "priority (3b) + DEI (1b) + VLAN ID (12b)")
    put("Ethernet", "EtherType", b"\x08\x00", "0x0800", "payload is IPv4")
    # ----- IPv4
    o = len(data)
    put("IPv4", "Version / IHL", ip_hdr[0:1], "4 / 5 words", "20-byte header, no options")
    put("IPv4", "DSCP / ECN", ip_hdr[1:2], f"DSCP {dscp}", "type of service")
    put("IPv4", "Total length", ip_hdr[2:4], str(total), "IP header + L4 + data")
    put("IPv4", "Identification", ip_hdr[4:6], f"0x{ident:04X}", "groups fragments of one datagram")
    put("IPv4", "Flags / Frag offset", ip_hdr[6:8], "DF" if df else "none", "Don't-Fragment set" if df else "")
    put("IPv4", "TTL", ip_hdr[8:9], str(ttl), "decremented by every router")
    put("IPv4", "Protocol", ip_hdr[9:10], f"{proto} ({'UDP' if proto == 17 else 'ICMP'})", "")
    put("IPv4", "Header checksum", ip_hdr[10:12], f"0x{ipck:04X}", "one's-complement of the header sum")
    put("IPv4", "Source IP", ip_hdr[12:16], ip_str(src_ip))
    put("IPv4", "Destination IP", ip_hdr[16:20], ip_str(dst_ip))
    # ----- L4
    if l4 == "udp":
        put("UDP", "Source port", l4_bytes[0:2], str(sport), "ephemeral port")
        put("UDP", "Destination port", l4_bytes[2:4], str(dport))
        put("UDP", "Length", l4_bytes[4:6], str(ulen), "UDP header + data")
        put("UDP", "Checksum", l4_bytes[6:8], f"0x{ck:04X}", "covers pseudo-header + UDP header + data")
    else:
        put("ICMP", "Type / Code", l4_bytes[0:2], "8 / 0", "echo request")
        put("ICMP", "Checksum", l4_bytes[2:4], f"0x{ck:04X}")
        put("ICMP", "Identifier", l4_bytes[4:6], str(icmp_id))
        put("ICMP", "Sequence", l4_bytes[6:8], str(icmp_seq))
    if payload:
        put("Data", "Payload", payload, repr(payload.decode("latin-1"))[:40], f"{len(payload)} bytes")
    # ----- padding to the 64-byte minimum frame (60 bytes before FCS; 64 with 802.1Q untagged equivalent)
    min_pre_fcs = 60
    if len(data) < min_pre_fcs:
        pad = min_pre_fcs - len(data)
        put("Pad", "Padding", bytes(pad), f"{pad} zero bytes", "frame must be at least 64 bytes incl. FCS")
    fcs = crc32_fcs(bytes(data))
    put("FCS", "Frame check sequence", struct.pack("<I", fcs), f"0x{fcs:08X}", "CRC-32 (IEEE 802.3), sent LSB first")
    return Frame(data, F, "ethernet")


def wire_bits(data, with_preamble=True):
    """Bit sequence clocked onto an Ethernet cable: preamble + SFD + frame, every octet LSB first."""
    raw = (PREAMBLE if with_preamble else b"") + bytes(data)
    return [(b >> i) & 1 for b in raw for i in range(8)]


def timing(frame, rate_bps, distance_m=100.0, velocity=0.66):
    """Serialisation / propagation maths for one frame."""
    on_wire = len(PREAMBLE) + len(frame.data)
    ser = on_wire * 8 / rate_bps
    prop = distance_m / (299_792_458 * velocity)
    payload = next((f.len for f in frame.fields if f.layer == "Data"), 0)
    return {"frame_bytes": len(frame.data), "wire_bytes": on_wire, "with_gap": on_wire + IFG_BYTES,
            "serialisation_s": ser, "propagation_s": prop, "total_s": ser + prop,
            "efficiency": payload / (on_wire + IFG_BYTES) if payload else 0.0,
            "max_frames_per_s": rate_bps / ((on_wire + IFG_BYTES) * 8)}


def verify_ethernet(data):
    """Run the checks a receiver would.  Returns list of (check, ok, detail); stops after a bad FCS
    (a real NIC silently discards the frame, higher layers never see the damage)."""
    out = []
    if len(data) < 64 - 0 and len(data) < 18:
        return [("Frame length", False, f"{len(data)} bytes - runt frame")]
    body, fcs = data[:-4], struct.unpack("<I", data[-4:])[0]
    calc = crc32_fcs(body)
    ok = calc == fcs
    out.append(("Ethernet FCS (CRC-32)", ok, f"received 0x{fcs:08X}, computed 0x{calc:08X}"
                + ("" if ok else "  → NIC drops the frame")))
    if not ok:
        return out
    off = 12
    et = struct.unpack("!H", body[off:off + 2])[0]
    if et == 0x8100:
        off += 4
        et = struct.unpack("!H", body[off:off + 2])[0]
    off += 2
    if et != 0x0800:
        out.append(("EtherType", True, f"0x{et:04X} (not IPv4 - no further checks)"))
        return out
    ip = body[off:]
    ihl = (ip[0] & 15) * 4
    if ip[0] >> 4 != 4 or ihl < 20:
        out.append(("IPv4 header", False, "bad version / IHL"))
        return out
    s = inet_checksum(ip[:ihl])
    out.append(("IPv4 header checksum", s == 0, "sum over header = 0xFFFF" if s == 0 else f"checksum residue 0x{s:04X} → router drops"))
    total = struct.unpack("!H", ip[2:4])[0]
    out.append(("IPv4 total length", 20 <= total <= len(ip), f"{total} bytes (frame carries {len(ip)} incl. padding)"))
    proto, l4 = ip[9], ip[ihl:total]
    if proto == 17:
        ulen = struct.unpack("!H", l4[4:6])[0]
        ck = struct.unpack("!H", l4[6:8])[0]
        pseudo = ip[12:20] + struct.pack("!BBH", 0, 17, ulen)
        okc = ck == 0 or inet_checksum(pseudo + l4[:ulen]) == 0
        out.append(("UDP checksum", okc, "valid (pseudo-header + segment)" if okc else "mismatch → datagram discarded"))
    elif proto == 1:
        okc = inet_checksum(l4) == 0
        out.append(("ICMP checksum", okc, "valid" if okc else "mismatch → message discarded"))
    return out


def flip_bit(data, byte_idx, bit_idx):
    b = bytearray(data)
    b[byte_idx] ^= 1 << (7 - bit_idx)
    return bytes(b)


# ------------------------------------------------------------------------- HDLC
def build_hdlc(info, address=0xFF, control=0x03):
    """HDLC / PPP-style frame.  Returns (Frame, stuffed_bit_list_including_flags).
    Octets are sent least-significant-bit first, FCS-16 (X.25) is sent low byte first."""
    body = bytes([address, control]) + info
    fcs = crc16_x25(body)
    raw = body + struct.pack("<H", fcs)
    F, off = [], 0
    for layer, name, n, val, note in (("HDLC", "Address", 1, f"0x{address:02X}", "0xFF = all stations"),
                                      ("HDLC", "Control", 1, f"0x{control:02X}", "0x03 = unnumbered information")):
        F.append(Field(layer, name, off, n, val, note))
        off += n
    if info:
        F.append(Field("Data", "Information", off, len(info), repr(info.decode("latin-1"))[:40], f"{len(info)} bytes"))
        off += len(info)
    F.append(Field("FCS", "FCS-16 (X.25)", off, 2, f"0x{fcs:04X}", "CRC-16, init 0xFFFF, complemented, LSB first"))
    bits = []
    for byte in raw:
        bits += [(byte >> i) & 1 for i in range(8)]         # LSB first
    stuffed, pos = framing.bit_stuff(bits)
    stream = list(framing.FLAG_BITS) + stuffed + list(framing.FLAG_BITS)
    fr = Frame(raw, F, "hdlc")
    fr.stuffed_positions = [p + 8 for p in pos]             # offsets inside `stream`
    fr.bits_unstuffed = bits
    return fr, stream


def verify_hdlc(stream):
    out = []
    flag = list(framing.FLAG_BITS)
    if stream[:8] != flag or stream[-8:] != flag:
        return [("Flags 01111110", False, "opening or closing flag damaged → receiver cannot delimit the frame")]
    out.append(("Flags 01111110", True, "both delimiters intact"))
    data, removed, ok = framing.bit_destuff(stream[8:-8])
    out.append(("Bit stuffing", ok, f"{len(removed)} stuffed 0 removed" if ok else "six 1s in a row inside the frame → abort"))
    if len(data) % 8 or len(data) < 32:
        out.append(("Octet alignment", False, f"{len(data)} bits after de-stuffing is not a whole number of octets"))
        return out
    raw = bytes(sum(data[i + j] << j for j in range(8)) for i in range(0, len(data), 8))
    res = crc16_x25(raw[:-2])
    got = struct.unpack("<H", raw[-2:])[0]
    out.append(("FCS-16", res == got, f"received 0x{got:04X}, computed 0x{res:04X}" + ("" if res == got else "  → frame discarded")))
    return out
