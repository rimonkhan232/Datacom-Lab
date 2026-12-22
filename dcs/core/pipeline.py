"""End-to-end data-link simulation:
text -> bytes -> frames -> error-control coding -> framing -> line coding -> noisy channel
-> line decoding -> deframing -> error-control decoding -> text.
Every stage keeps the data the GUI/report needs."""
from dataclasses import dataclass, field
import numpy as np

from . import linecode as lc, framing as fr, errorctl as ec

FRAMINGS = ["Bit stuffing", "Character stuffing", "Byte count"]
NOISE_MODES = ["None", "Random bit errors (BER)", "Burst error", "Manual bit flips", "AWGN on waveform"]
MAX_TEXT_BYTES = 400


@dataclass
class LinkConfig:
    text: str = "Hello, DataComm!"
    frame_bytes: int = 4
    framing: str = "Bit stuffing"
    ecc: str = "CRC"
    crc_name: str = "CRC-8 (x^8+x^2+x+1)"
    crc_custom: str = ""
    hamming_k: int = 4
    linecode: str = "Manchester"
    invert: bool = False
    noise: str = "None"
    ber: float = 0.01
    burst_len: int = 6
    burst_pos: int = -1
    manual: list = field(default_factory=list)
    snr_db: float = 8.0
    spb: int = 8
    seed: int = 1


@dataclass
class FrameInfo:
    index: int
    payload: bytes
    payload_bits: list
    coded: list
    framed: list
    stuffed_pos: list
    start: int = 0                  # offset of this frame's bits inside tx stream
    end: int = 0
    # receive side
    rx_payload_bits: list = None
    status: str = "lost"
    detail: str = ""
    bit_errors: int = 0             # transmitted-stream errors that fell inside this frame
    rx_bytes: bytes = b""


# ===================================================================== ECC layer
def crc_generator(cfg):
    if cfg.crc_custom.strip():
        return ec.custom_generator(cfg.crc_custom)
    w, p = ec.CRC_POLYS[cfg.crc_name]
    return ec.generator_bits(w, p)


def _pad16(bits):
    return list(bits) + [0] * (-len(bits) % 16)


def ecc_encode(cfg, bits):
    s = cfg.ecc
    if s == "None":
        return list(bits)
    if s == "Even parity":
        return ec.parity_encode(bits, True)
    if s == "Odd parity":
        return ec.parity_encode(bits, False)
    if s == "2-D parity":
        return ec.parity2d_encode(bits, 8, True)
    if s == "Checksum-16":
        return list(bits) + ec.checksum16(_pad16(bits))
    if s == "CRC":
        return ec.crc_encode(bits, crc_generator(cfg))
    if s in ("Hamming", "Hamming SEC-DED"):
        k = cfg.hamming_k
        padded = list(bits) + [0] * (-len(bits) % k)
        out = []
        for i in range(0, len(padded), k):
            out += ec.hamming_encode(padded[i:i + k], s == "Hamming SEC-DED")[0]
        return out
    raise ValueError(s)


def ecc_decode(cfg, coded, nbits):
    """-> (data_bits, status, detail). status: ok | corrected | detected."""
    s = cfg.ecc
    if s == "None":
        return list(coded[:nbits]), "ok", ""
    if s in ("Even parity", "Odd parity"):
        good = ec.parity_check(coded, s == "Even parity")
        return list(coded[:nbits]), ("ok" if good else "detected"), "" if good else "parity check failed"
    if s == "2-D parity":
        data, st, info = ec.parity2d_decode(coded, -(-nbits // 8), 8, True)
        d = ""
        if st == "corrected" and "row" in info:
            d = f"single-bit error located at row {info['row']}, column {info['col']} and fixed"
        elif st == "detected":
            d = "inconsistent row/column parities (multi-bit error)"
        return data[:nbits], st, d
    if s == "Checksum-16":
        body, chk = list(coded[:nbits]), coded[nbits:nbits + 16]
        good = ec.checksum16_ok(_pad16(body) + list(chk))
        return body, ("ok" if good else "detected"), "" if good else "checksum mismatch"
    if s == "CRC":
        gen = crc_generator(cfg)
        good = ec.crc_check(coded, gen)
        return list(coded[:nbits]), ("ok" if good else "detected"), "" if good else "non-zero CRC remainder"
    k = cfg.hamming_k
    ext = s == "Hamming SEC-DED"
    r, n = ec.hamming_params(k)
    bl = n + (1 if ext else 0)
    out, sts, notes = [], [], []
    for b in range(0, len(coded) - bl + 1, bl):
        d, st, pos = ec.hamming_decode(coded[b:b + bl], k, ext)
        out += d
        sts.append(st)
        if st.startswith("corrected") and pos:
            notes.append(f"block {b // bl}: bit {pos} corrected")
    if "double" in sts:
        return out[:nbits], "detected", "double-bit error detected (SEC-DED)"
    if any(x.startswith("corrected") for x in sts):
        return out[:nbits], "corrected", "; ".join(notes[:4])
    return out[:nbits], "ok", ""


# ================================================================== line layer
def waveform(levels, spb):
    return np.repeat(np.asarray(levels, dtype=float), spb)


def slice_levels(values, scheme):
    v = np.asarray(values, dtype=float)
    if scheme in lc.TERNARY:
        return [int(x) for x in np.where(v > 0.5, 1, np.where(v < -0.5, -1, 0))]
    return [1 if x >= 0 else -1 for x in v]


# ===================================================================== pipeline
@dataclass
class LinkResult:
    cfg: LinkConfig
    frames: list
    tx_bits: list
    rx_bits: list
    tx_levels: list
    rx_levels: list
    noisy_wave: np.ndarray
    error_positions: list
    violations: list
    text_out: str
    char_status: list
    stats: dict
    work: dict


def run_link(cfg: LinkConfig) -> LinkResult:
    rng = np.random.default_rng(cfg.seed)
    data = cfg.text.encode("utf-8")[:MAX_TEXT_BYTES]
    fb = max(1, int(cfg.frame_bytes))
    chunks = [data[i:i + fb] for i in range(0, len(data), fb)] or [b""]
    chunks = [c for c in chunks if c] or [b" "]

    # ---------------- transmitter
    frames, tx_bits = [], []
    for i, ch in enumerate(chunks):
        pb = fr.bytes_to_bits(ch)
        coded = ecc_encode(cfg, pb)
        if cfg.framing == "Bit stuffing":
            framed, sp = fr.bit_frame(coded)
        elif cfg.framing == "Character stuffing":
            fbytes, spb_ = fr.char_frame(fr.bits_to_bytes(coded))
            framed, sp = fr.bytes_to_bits(fbytes), [p * 8 for p in spb_]
        else:
            framed, sp = fr.bytes_to_bits(fr.count_frame(fr.bits_to_bytes(coded))), []
        fi = FrameInfo(i, ch, pb, coded, framed, sp)
        # shared flags: later frames drop their opening flag (as HDLC does)
        emit = framed[8:] if (i > 0 and cfg.framing == "Bit stuffing") else (
            framed[8:] if (i > 0 and cfg.framing == "Character stuffing") else framed)
        fi.start, fi.end = len(tx_bits), len(tx_bits) + len(emit)
        tx_bits += emit
        frames.append(fi)

    tx_levels = lc.encode(cfg.linecode, tx_bits, cfg.invert)

    # ---------------- channel
    noisy = waveform(tx_levels, cfg.spb)
    violations = []
    if cfg.noise == "AWGN on waveform":
        p = float(np.mean(waveform(tx_levels, 1) ** 2)) or 1.0
        sigma = (p / (10 ** (cfg.snr_db / 10))) ** 0.5
        noisy = noisy + rng.normal(0, sigma * np.sqrt(cfg.spb), len(noisy))
        half = noisy.reshape(-1, cfg.spb).mean(axis=1)
        rx_levels = slice_levels(half, cfg.linecode)
        rx_bits, violations = lc.decode(cfg.linecode, rx_levels, cfg.invert)
    else:
        rx_bits = list(tx_bits)
        flips = []
        n = len(rx_bits)
        if cfg.noise == "Random bit errors (BER)":
            flips = [i for i in range(n) if rng.random() < cfg.ber]
        elif cfg.noise == "Burst error" and n:
            L = max(1, min(cfg.burst_len, n))
            pos = cfg.burst_pos if cfg.burst_pos >= 0 else int(rng.integers(0, max(n - L, 0) + 1))
            pos = min(pos, n - L)
            flips = [pos, pos + L - 1] + [pos + j for j in range(1, L - 1) if rng.random() < 0.5]
            flips = sorted(set(flips))
        elif cfg.noise == "Manual bit flips":
            flips = sorted({int(i) for i in cfg.manual if 0 <= int(i) < n})
        for i in flips:
            rx_bits[i] ^= 1
        rx_levels = lc.encode(cfg.linecode, rx_bits, cfg.invert)
        noisy = waveform(rx_levels, cfg.spb)
        _, violations = lc.decode(cfg.linecode, rx_levels, cfg.invert)
    if len(rx_bits) != len(tx_bits):          # line decoding can't change length, but be safe
        rx_bits = (rx_bits + [0] * len(tx_bits))[:len(tx_bits)]
    err = [i for i, (a, b) in enumerate(zip(tx_bits, rx_bits)) if a != b]

    # ---------------- receiver
    if cfg.framing == "Bit stuffing":
        got = fr.bit_deframe(rx_bits)
        got = [(d, ok) for d, ok in got]
    elif cfg.framing == "Character stuffing":
        got = [(fr.bytes_to_bits(d), ok) for d, ok in fr.char_deframe(fr.bits_to_bytes(rx_bits))]
    else:
        got = [(fr.bytes_to_bits(d), ok) for d, ok in fr.count_deframe(fr.bits_to_bytes(rx_bits))]

    stats = {"frames": len(frames), "ok": 0, "corrected": 0, "detected": 0, "undetected": 0,
             "framing": 0, "bit_errors": len(err)}
    for fi in frames:
        fi.bit_errors = sum(1 for e in err if fi.start <= e < fi.end)
        j = fi.index
        if j >= len(got):
            fi.status, fi.detail = "framing", "frame never arrived (flag/count lost)"
            stats["framing"] += 1
            continue
        pay, ok_stuff = got[j]
        need = len(fi.coded)
        if cfg.framing != "Bit stuffing":
            pay = pay[:need] if len(pay) >= need and len(pay) - need < 8 else pay
        if not ok_stuff or len(pay) != need:
            fi.status = "framing"
            fi.detail = ("stuffing rule violated" if not ok_stuff else
                         f"length mismatch: expected {need} bits, got {len(pay)}")
            fi.rx_payload_bits = pay
            stats["framing"] += 1
            continue
        data_bits, st, det = ecc_decode(cfg, pay, len(fi.payload_bits))
        fi.rx_payload_bits = data_bits
        fi.rx_bytes = fr.bits_to_bytes(data_bits)[:len(fi.payload)]
        same = data_bits == fi.payload_bits
        if st == "detected":
            fi.status, fi.detail = "detected", det
        elif st == "corrected":
            fi.status = "corrected" if same else "undetected"
            fi.detail = det if same else det + " (mis-corrected!)"
        else:
            fi.status = "ok" if same else "undetected"
            fi.detail = "" if same else "ECC passed but data is wrong (undetected error)"
        stats[fi.status] += 1

    # reassemble text
    out_bytes, char_status = bytearray(), []
    for fi in frames:
        if fi.status in ("ok", "corrected", "undetected"):
            seg = fi.rx_bytes.ljust(len(fi.payload), b"?")
            for a, b in zip(seg, fi.payload):
                char_status.append("ok" if a == b else "bad")
            out_bytes += seg
        else:
            out_bytes += b"?" * len(fi.payload)
            char_status += ["lost"] * len(fi.payload)
    text_out = out_bytes.decode("utf-8", errors="replace")

    # statistics
    payload_bits = sum(len(f.payload_bits) for f in frames)
    stats.update({
        "payload_bits": payload_bits, "tx_bits": len(tx_bits),
        "efficiency": payload_bits / max(len(tx_bits), 1),
        "ber_line": len(err) / max(len(tx_bits), 1),
        "dc": lc.dc_component(tx_levels), "transitions": lc.transitions(tx_levels),
        "stuffed_bits": sum(len(f.stuffed_pos) for f in frames),
        "violations": len(violations),
        "delivered_ok": text_out == data.decode("utf-8", errors="replace"),
    })
    work = {}
    if frames:
        f0 = frames[0]
        if cfg.ecc == "CRC":
            work["crc"] = ec.crc_steps(f0.payload_bits, crc_generator(cfg))
        if cfg.ecc in ("Hamming", "Hamming SEC-DED"):
            work["hamming"] = ec.hamming_table(f0.payload_bits[:cfg.hamming_k], cfg.ecc == "Hamming SEC-DED")
    return LinkResult(cfg, frames, tx_bits, rx_bits, tx_levels, rx_levels, noisy, err, violations,
                      text_out, char_status, stats, work)


# ============================================================ Monte-Carlo showdown
def ecc_showdown(base: LinkConfig, error_model="random", n_errors=3, burst_len=8, trials=1500, seed=7):
    """Compare every error-control scheme under the same error model on random 8-byte payloads.
    error_model: 'random' (n_errors random single-bit flips) | 'burst' (burst of burst_len bits)."""
    rng = np.random.default_rng(seed)
    rows = []
    for scheme in ec.SCHEMES:
        cfg = LinkConfig(**{**base.__dict__, "ecc": scheme})
        tally = {"clean": 0, "corrected": 0, "detected": 0, "undetected": 0}
        oh = 0
        for _ in range(trials):
            data = [int(b) for b in rng.integers(0, 2, 64)]
            coded = ecc_encode(cfg, data)
            oh = len(coded) - len(data)
            bad = list(coded)
            n = len(bad)
            if error_model == "burst":
                L = min(burst_len, n)
                s = int(rng.integers(0, n - L + 1))
                idx = {s, s + L - 1} | {s + j for j in range(1, L - 1) if rng.random() < 0.5}
            else:
                idx = set(int(i) for i in rng.choice(n, size=min(n_errors, n), replace=False))
            for i in idx:
                bad[i] ^= 1
            d, st, _ = ecc_decode(cfg, bad, 64)
            if st == "detected":
                tally["detected"] += 1
            elif d == data:
                tally["corrected" if st == "corrected" else "clean"] += 1
            else:
                tally["undetected"] += 1
        rows.append({"scheme": scheme, "overhead_bits": oh, "overhead_pct": 100 * oh / 64,
                     **{k: 100 * v / trials for k, v in tally.items()}})
    return rows
