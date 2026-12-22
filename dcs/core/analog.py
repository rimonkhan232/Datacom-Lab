"""Analog-to-digital conversion: sampling, quantization, PCM, delta modulation, pulse modulation."""
import numpy as np

SIGNALS = ["Sine", "Square", "Triangle", "Sawtooth", "Two tones", "Voice-like (harmonics)"]


def make_signal(kind, f, amp, t, f2=None):
    w = 2 * np.pi * f * t
    if kind == "Sine":
        return amp * np.sin(w)
    if kind == "Square":
        return amp * np.sign(np.sin(w) + 1e-12)
    if kind == "Triangle":
        return amp * (2 / np.pi) * np.arcsin(np.sin(w))
    if kind == "Sawtooth":
        return amp * (2 * ((f * t) % 1.0) - 1)
    if kind == "Two tones":
        f2 = f2 if f2 else 2.5 * f
        return amp * 0.6 * np.sin(w) + amp * 0.4 * np.sin(2 * np.pi * f2 * t)
    if kind == "Voice-like (harmonics)":
        s = sum((1.0 / k) * np.sin(k * w + 0.4 * k) for k in range(1, 6))
        return amp * s / max(np.max(np.abs(s)), 1e-9) if np.ndim(s) else s
    raise ValueError(kind)


def highest_frequency(kind, f, f2=None):
    if kind == "Two tones":
        return max(f, f2 if f2 else 2.5 * f)
    if kind == "Voice-like (harmonics)":
        return 5 * f
    if kind in ("Square", "Sawtooth", "Triangle"):
        return 9 * f           # practical bandwidth: ~9th harmonic carries >99% of the power
    return f


def nyquist_rate(f_max):
    return 2 * f_max


def alias_frequency(f, fs):
    """Apparent frequency of a tone f sampled at fs."""
    return abs(f - round(f / fs) * fs)


# ------------------------------------------------------------------ quantization
def quantize(x, n_bits, vmin, vmax):
    """Uniform mid-rise quantizer. Returns (levels_index, x_q, delta)."""
    L = 2 ** n_bits
    delta = (vmax - vmin) / L
    idx = np.clip(np.floor((np.asarray(x) - vmin) / delta), 0, L - 1).astype(int)
    xq = vmin + (idx + 0.5) * delta
    return idx, xq, delta


def sqnr_db(x, xq):
    x, xq = np.asarray(x), np.asarray(xq)
    noise = np.mean((x - xq) ** 2)
    sig = np.mean(x ** 2)
    return float("inf") if noise == 0 else 10 * np.log10(sig / noise)


def sqnr_theory(n_bits):
    """Full-scale sine wave."""
    return 6.02 * n_bits + 1.76


def gray(i):
    return i ^ (i >> 1)


def pcm_bits(idx, n_bits, use_gray=False):
    out = []
    for v in idx:
        v = int(gray(int(v)) if use_gray else int(v))
        out.append(format(v, f"0{n_bits}b"))
    return out


def pcm_decode(code_words, n_bits, vmin, vmax, use_gray=False):
    L = 2 ** n_bits
    delta = (vmax - vmin) / L
    vals = []
    for w in code_words:
        v = int(w, 2)
        if use_gray:
            m = v
            s = v >> 1
            while s:
                m ^= s
                s >>= 1
            v = m
        vals.append(vmin + (v + 0.5) * delta)
    return np.array(vals)


def reconstruct(t_fine, ts, xs, method="Sinc (ideal)"):
    ts, xs = np.asarray(ts), np.asarray(xs)
    if method == "Zero-order hold":
        idx = np.clip(np.searchsorted(ts, t_fine, side="right") - 1, 0, len(ts) - 1)
        return xs[idx]
    if method == "Linear":
        return np.interp(t_fine, ts, xs)
    fs = 1.0 / (ts[1] - ts[0])
    return np.array([np.sum(xs * np.sinc(fs * (tt - ts))) for tt in t_fine])


# ----------------------------------------------------------------------- delta modulation
def delta_modulate(x, delta, x0=0.0):
    """Linear delta modulation. Returns (bits, staircase)."""
    bits, stair, cur = [], [], x0
    for v in x:
        b = 1 if v >= cur else 0
        cur += delta if b else -delta
        bits.append(b)
        stair.append(cur)
    return np.array(bits), np.array(stair)


def delta_demodulate(bits, delta, x0=0.0):
    out, cur = [], x0
    for b in bits:
        cur += delta if b else -delta
        out.append(cur)
    return np.array(out)


def adaptive_delta_modulate(x, delta0, x0=0.0, k=1.5, dmin=None, dmax=None):
    """Adaptive DM: step grows by k on repeated same-sign bits, shrinks on sign change."""
    dmin = dmin or delta0 / 4
    dmax = dmax or delta0 * 16
    bits, stair, cur, step, prev = [], [], x0, delta0, None
    for v in x:
        b = 1 if v >= cur else 0
        if prev is not None:
            step = min(step * k, dmax) if b == prev else max(step / k, dmin)
        cur += step if b else -step
        bits.append(b)
        stair.append(cur)
        prev = b
    return np.array(bits), np.array(stair)


def slope_overload_limit(delta, fs):
    """Max signal slope a DM can follow: delta * fs (amplitude units / second)."""
    return delta * fs


# ------------------------------------------------------------------- pulse modulation
def pam(msg_fn, t_fine, f_s, width_frac=0.3, flat_top=True):
    """Pulse Amplitude Modulation train."""
    Ts = 1.0 / f_s
    out = np.zeros_like(t_fine)
    k = np.floor(t_fine / Ts)
    ph = (t_fine - k * Ts) / Ts
    on = ph < width_frac
    sample_vals = msg_fn(k * Ts) if flat_top else msg_fn(t_fine)
    out[on] = sample_vals[on]
    return out


def pwm(msg_fn, t_fine, f_s, vmin, vmax, max_width=0.9):
    """Pulse Width Modulation: pulse width proportional to the sample value."""
    Ts = 1.0 / f_s
    k = np.floor(t_fine / Ts)
    ph = (t_fine - k * Ts) / Ts
    v = (msg_fn(k * Ts) - vmin) / (vmax - vmin)
    width = 0.1 + (max_width - 0.1) * np.clip(v, 0, 1)
    return (ph < width).astype(float)


def ppm(msg_fn, t_fine, f_s, vmin, vmax, pulse_w=0.08):
    """Pulse Position Modulation: pulse position proportional to the sample value."""
    Ts = 1.0 / f_s
    k = np.floor(t_fine / Ts)
    ph = (t_fine - k * Ts) / Ts
    v = np.clip((msg_fn(k * Ts) - vmin) / (vmax - vmin), 0, 1)
    pos = 0.05 + (0.9 - pulse_w) * v
    return ((ph >= pos) & (ph < pos + pulse_w)).astype(float)


def spectrum(x, fs):
    n = len(x)
    X = np.abs(np.fft.rfft(x * np.hanning(n))) * 2 / n
    return np.fft.rfftfreq(n, 1 / fs), X
