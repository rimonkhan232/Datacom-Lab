"""Multiplexing: synchronous TDM, statistical TDM and FDM."""
import numpy as np


# ------------------------------------------------------------------------ TDM
def sync_tdm(channels, slot_bits=1, sync_bits=0):
    """channels: list of bit lists. Interleave `slot_bits` per channel per frame.
    Returns dict(frames, stream, idle_slots, efficiency)."""
    n = len(channels)
    longest = max((len(c) for c in channels), default=0)
    nframes = -(-longest // slot_bits)
    frames, stream, idle = [], [], 0
    for f in range(nframes):
        frame, row = [], []
        if sync_bits:
            row += [(f + i) % 2 for i in range(sync_bits)]
        for ch in channels:
            chunk = ch[f * slot_bits:(f + 1) * slot_bits]
            if len(chunk) < slot_bits:
                idle += slot_bits - len(chunk)
                chunk = list(chunk) + [None] * (slot_bits - len(chunk))
            frame.append(chunk)
            row += chunk
        frames.append(frame)
        stream += row
    used = sum(len(c) for c in channels)
    total = len([b for b in stream])
    return {"frames": frames, "stream": stream, "idle_slots": idle,
            "efficiency": used / total if total else 0.0, "sync_bits": sync_bits, "slot_bits": slot_bits}


def tdm_demux(stream, n_channels, slot_bits=1, sync_bits=0):
    frame_len = sync_bits + n_channels * slot_bits
    out = [[] for _ in range(n_channels)]
    for f in range(len(stream) // frame_len):
        base = f * frame_len + sync_bits
        for c in range(n_channels):
            chunk = stream[base + c * slot_bits: base + (c + 1) * slot_bits]
            out[c] += [b for b in chunk if b is not None]
    return out


def tdm_rates(n_channels, channel_rate_bps, slot_bits=1, sync_bits=0):
    """Output link rate, frame duration, slot duration."""
    frame_len = sync_bits + n_channels * slot_bits
    bit_time_in = 1.0 / channel_rate_bps
    frame_time = slot_bits * bit_time_in            # one slot per channel per frame period
    link_rate = frame_len / frame_time
    return {"frame_len_bits": frame_len, "frame_time_s": frame_time, "link_rate_bps": link_rate,
            "slot_time_s": frame_time / frame_len, "bit_time_out_s": frame_time / frame_len}


def stat_tdm(channels, slots_per_frame, addr_bits=None):
    """Statistical TDM: only channels with data get slots; each slot carries an address.
    channels: list of bit lists (one data unit per bit). Returns dict(frames, efficiency_vs_sync)."""
    n = len(channels)
    addr_bits = addr_bits or max(1, int(np.ceil(np.log2(max(n, 2)))))
    queues = [list(c) for c in channels]
    frames, sent = [], 0
    while any(queues):
        frame = []
        for c, q in enumerate(queues):
            if q and len(frame) < slots_per_frame:
                frame.append((c, q.pop(0)))
        frames.append(frame)
        sent += len(frame)
    stat_bits = sum(len(f) * (addr_bits + 1) for f in frames)
    sync = sync_tdm(channels, 1)
    return {"frames": frames, "addr_bits": addr_bits, "bits_sent": stat_bits,
            "sync_bits": len(sync["stream"]), "n_frames_stat": len(frames),
            "n_frames_sync": len(sync["frames"]), "data_units": sent}


# ------------------------------------------------------------------------ FDM
def fdm_plan(n, ch_bw, guard, start_freq=0.0):
    """Carrier plan: returns list of (f_low, f_high, f_carrier) and total bandwidth."""
    plan, f = [], start_freq
    for _ in range(n):
        plan.append((f, f + ch_bw, f + ch_bw / 2))
        f += ch_bw + guard
    total = n * ch_bw + (n - 1) * guard
    return plan, total


def fdm_multiplex(messages, carriers, fs, duration, ch_bw):
    """AM-DSB-SC FDM. messages: list of (freq_hz, amp). carriers: list of carrier freqs."""
    t = np.arange(0, duration, 1 / fs)
    comp, total = [], np.zeros_like(t)
    for (fm, am), fc in zip(messages, carriers):
        m = am * np.sin(2 * np.pi * fm * t)
        s = m * np.cos(2 * np.pi * fc * t)
        comp.append(s)
        total += s
    return t, total, comp


def fdm_demultiplex(t, total, fc, ch_bw, fs):
    """Band-pass (FFT mask) around fc, coherent mix back, low-pass. Returns recovered message."""
    n = len(total)
    X = np.fft.rfft(total)
    f = np.fft.rfftfreq(n, 1 / fs)
    mask = (np.abs(f - fc) <= ch_bw / 2)
    bp = np.fft.irfft(X * mask, n)
    mixed = bp * np.cos(2 * np.pi * fc * t) * 2
    M = np.fft.rfft(mixed)
    lp = np.fft.irfft(M * (f <= ch_bw / 2), n)
    return lp
