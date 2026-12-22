"""Digital modulation: ASK, FSK, BPSK, QPSK, 8-PSK, 16-QAM (waveforms, constellations, BER)."""
import math
import numpy as np

SCHEMES = ["ASK (OOK)", "BFSK", "BPSK", "QPSK", "8-PSK", "16-QAM"]
BITS_PER_SYMBOL = {"ASK (OOK)": 1, "BFSK": 1, "BPSK": 1, "QPSK": 2, "8-PSK": 3, "16-QAM": 4}


def _gray_seq(n):
    return [i ^ (i >> 1) for i in range(n)]


def constellation(scheme):
    """Dict: bit-tuple -> complex symbol, normalised to unit AVERAGE symbol energy."""
    pts = {}
    if scheme == "ASK (OOK)":
        pts = {(0,): 0 + 0j, (1,): math.sqrt(2) + 0j}
    elif scheme == "BFSK":
        pts = {(0,): 1 + 0j, (1,): 0 + 1j}                # orthogonal tones => two basis axes
    elif scheme == "BPSK":
        pts = {(0,): -1 + 0j, (1,): 1 + 0j}
    elif scheme == "QPSK":
        for b in range(4):
            bits = ((b >> 1) & 1, b & 1)
            ph = math.pi / 4 + 2 * math.pi * _gray_seq(4).index(b) / 4
            pts[bits] = complex(math.cos(ph), math.sin(ph))
    elif scheme == "8-PSK":
        g = _gray_seq(8)
        for b in range(8):
            bits = ((b >> 2) & 1, (b >> 1) & 1, b & 1)
            ph = 2 * math.pi * g.index(b) / 8
            pts[bits] = complex(math.cos(ph), math.sin(ph))
    elif scheme == "16-QAM":
        lv = [-3, -1, 1, 3]
        g2 = {0: 0, 1: 1, 3: 2, 2: 3}                      # gray -> level index
        for b in range(16):
            bi, bq = b >> 2, b & 3
            bits = tuple((b >> s) & 1 for s in (3, 2, 1, 0))
            pts[bits] = complex(lv[g2[bi]], lv[g2[bq]]) / math.sqrt(10)
    else:
        raise ValueError(scheme)
    return pts


def bits_to_symbols(scheme, bits):
    k = BITS_PER_SYMBOL[scheme]
    bits = list(bits) + [0] * (-len(bits) % k)
    pts = constellation(scheme)
    return np.array([pts[tuple(bits[i:i + k])] for i in range(0, len(bits), k)])


def symbols_to_bits(scheme, syms):
    pts = constellation(scheme)
    keys = list(pts.keys())
    arr = np.array([pts[k] for k in keys])
    out = []
    for s in syms:
        out += list(keys[int(np.argmin(np.abs(arr - s)))])
    return out


def modulate(scheme, bits, fc=8.0, rb=1.0, sps=64):
    """Passband waveform. fc in Hz, symbol rate = rb / bits_per_symbol, sps samples per symbol.
    Returns (t, s, syms)."""
    k = BITS_PER_SYMBOL[scheme]
    syms = bits_to_symbols(scheme, bits)
    Ts = k / rb
    fs = sps / Ts
    t = np.arange(len(syms) * sps) / fs
    idx = np.repeat(np.arange(len(syms)), sps)
    if scheme == "BFSK":
        f1 = fc + 1.0 / Ts
        bit = np.repeat((syms.imag > 0.5).astype(int), sps)
        s = np.where(bit == 1, np.cos(2 * np.pi * f1 * t), np.cos(2 * np.pi * fc * t))
    else:
        c = syms[idx]
        s = c.real * np.cos(2 * np.pi * fc * t) - c.imag * np.sin(2 * np.pi * fc * t)
    return t, s, syms


def demodulate(scheme, r, fc=8.0, rb=1.0, sps=64):
    """Coherent correlator receiver. Returns (soft_symbols, bits)."""
    k = BITS_PER_SYMBOL[scheme]
    Ts = k / rb
    fs = sps / Ts
    n = len(r) // sps
    t = np.arange(n * sps) / fs
    r = np.asarray(r[:n * sps])
    if scheme == "BFSK":
        f1 = fc + 1.0 / Ts
        c0 = (r * np.cos(2 * np.pi * fc * t)).reshape(n, sps).mean(axis=1)
        c1 = (r * np.cos(2 * np.pi * f1 * t)).reshape(n, sps).mean(axis=1)
        soft = c0 * 0 + (c0 + 1j * c1) * 2
        bits = [int(b) for b in (c1 > c0)]
        return soft, bits
    i = (r * np.cos(2 * np.pi * fc * t)).reshape(n, sps).mean(axis=1) * 2
    q = (-r * np.sin(2 * np.pi * fc * t)).reshape(n, sps).mean(axis=1) * 2
    soft = i + 1j * q
    return soft, symbols_to_bits(scheme, soft)


def add_awgn(x, snr_db, rng=None):
    rng = rng or np.random.default_rng()
    p = np.mean(np.asarray(x) ** 2)
    n0 = p / (10 ** (snr_db / 10))
    return np.asarray(x) + rng.normal(0, math.sqrt(n0), len(x))


def awgn_symbols(syms, ebn0_db, scheme, rng):
    """Complex AWGN on symbols for a given Eb/N0 (unit average symbol energy Es = 1)."""
    k = BITS_PER_SYMBOL[scheme]
    es = float(np.mean(np.abs(syms) ** 2))
    eb = es / k
    n0 = eb / (10 ** (ebn0_db / 10))
    sigma = math.sqrt(n0 / 2)
    noise = sigma * (rng.normal(size=len(syms)) + 1j * rng.normal(size=len(syms)))
    return syms + noise


def _qfunc(x):
    return 0.5 * math.erfc(x / math.sqrt(2))


def ber_theory(scheme, ebn0_db):
    g = 10 ** (np.asarray(ebn0_db, dtype=float) / 10)
    f = np.vectorize(_qfunc)
    if scheme in ("BPSK", "QPSK"):
        return f(np.sqrt(2 * g))
    if scheme in ("BFSK", "ASK (OOK)"):                    # coherent, equal Eb average energy
        return f(np.sqrt(g))
    if scheme == "8-PSK":
        return (2 / 3) * f(np.sqrt(6 * g) * math.sin(math.pi / 8))
    if scheme == "16-QAM":
        return (3 / 8) * np.vectorize(math.erfc)(np.sqrt(0.4 * g))
    raise ValueError(scheme)


def ber_simulate(scheme, ebn0_db, n_bits=60000, seed=1):
    rng = np.random.default_rng(seed)
    k = BITS_PER_SYMBOL[scheme]
    n_bits -= n_bits % k
    bits = rng.integers(0, 2, n_bits)
    pts = constellation(scheme)
    keys = list(pts.keys())
    arr = np.array([pts[x] for x in keys])
    # map bit groups to indices
    grp = bits.reshape(-1, k)
    weights = 2 ** np.arange(k - 1, -1, -1)
    key_idx = {kk: i for i, kk in enumerate(keys)}
    lookup = np.zeros(2 ** k, dtype=int)
    for kk, i in key_idx.items():
        lookup[int(sum(b * w for b, w in zip(kk, weights)))] = i
    sym_idx = lookup[grp @ weights]
    tx = arr[sym_idx]
    rx = awgn_symbols(tx, ebn0_db, scheme, rng)
    det = np.argmin(np.abs(rx[:, None] - arr[None, :]), axis=1)
    key_bits = np.array(keys)
    rx_bits = key_bits[det].reshape(-1)
    return float(np.mean(rx_bits != bits))


def bandwidth_efficiency(scheme):
    """Ideal spectral efficiency in bit/s/Hz (null-to-null bandwidth ~ 2*Rs for PSK/ASK)."""
    k = BITS_PER_SYMBOL[scheme]
    if scheme == "BFSK":
        return 0.5
    return k / 2.0


def add_noise_ebn0(s, scheme, ebn0_db, sps, rng):
    """AWGN on the passband waveform such that the correlator receiver sees exactly the
    symbol-level noise of awgn_symbols() for the same Eb/N0 (unit average symbol energy)."""
    k = BITS_PER_SYMBOL[scheme]
    gamma = 10 ** (ebn0_db / 10)
    sigma = math.sqrt(sps / (4.0 * k * gamma))
    return np.asarray(s) + rng.normal(0, sigma, len(s))


def required_ebn0(scheme, target=1e-5):
    """Eb/N0 [dB] at which the theoretical BER reaches `target` (bisection)."""
    lo, hi = -5.0, 30.0
    for _ in range(60):
        mid = (lo + hi) / 2
        if float(ber_theory(scheme, mid)) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2
