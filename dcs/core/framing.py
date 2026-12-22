"""Data-link framing: bit stuffing, character (byte) stuffing and byte-count framing."""

FLAG_BITS = [0, 1, 1, 1, 1, 1, 1, 0]       # 0x7E
FLAG = 0x7E
ESC = 0x7D


def bytes_to_bits(data):
    return [(b >> (7 - i)) & 1 for b in data for i in range(8)]


def bits_to_bytes(bits):
    bits = list(bits) + [0] * (-len(bits) % 8)
    return bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))


def bits_str(bits):
    return "".join(str(b) for b in bits)


def parse_bits(s):
    return [int(c) for c in s if c in "01"]


# ------------------------------------------------------------------ bit stuffing
def bit_stuff(bits):
    """Insert a 0 after every five consecutive 1s. Returns (stuffed, stuffed_positions)."""
    out, ones, pos = [], 0, []
    for b in bits:
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 5:
            out.append(0)
            pos.append(len(out) - 1)
            ones = 0
    return out, pos


def bit_destuff(bits):
    """Remove the 0 that follows five 1s. Returns (data, removed_positions, ok).
    ok is False if a 1 follows five 1s (stuffing rule violated)."""
    out, ones, removed, ok, i = [], 0, [], True, 0
    while i < len(bits):
        b = bits[i]
        out.append(b)
        ones = ones + 1 if b else 0
        if ones == 5:
            i += 1
            if i < len(bits):
                if bits[i] == 0:
                    removed.append(i)
                else:
                    ok = False
            ones = 0
        i += 1
    return out, removed, ok


def bit_frame(payload_bits):
    stuffed, pos = bit_stuff(payload_bits)
    return FLAG_BITS + stuffed + FLAG_BITS, [p + 8 for p in pos]


def find_flags(bits):
    idx, i = [], 0
    while i + 8 <= len(bits):
        if bits[i:i + 8] == FLAG_BITS:
            idx.append(i)
            i += 8
        else:
            i += 1
    return idx


def bit_deframe(stream):
    """Split a received stream into frames delimited by flags -> list of (payload_bits, ok)."""
    flags = find_flags(stream)
    frames = []
    for a, b in zip(flags, flags[1:]):
        body = stream[a + 8:b]
        if body:
            data, _, ok = bit_destuff(body)
            frames.append((data, ok))
    return frames


# ---------------------------------------------------------------- character stuffing
def char_stuff(data):
    out, pos = bytearray(), []
    for b in data:
        if b in (FLAG, ESC):
            pos.append(len(out))
            out.append(ESC)
        out.append(b)
    return bytes(out), pos


def char_destuff(data):
    out, i, ok = bytearray(), 0, True
    while i < len(data):
        if data[i] == ESC:
            i += 1
            if i >= len(data):
                ok = False
                break
        out.append(data[i])
        i += 1
    return bytes(out), ok


def char_frame(payload):
    stuffed, pos = char_stuff(payload)
    return bytes([FLAG]) + stuffed + bytes([FLAG]), [p + 1 for p in pos]


def char_deframe(stream):
    """stream: bytes -> list of (payload, ok). A FLAG preceded by ESC is data, not a delimiter."""
    frames, cur, i, esc, started = [], bytearray(), 0, False, False
    for b in stream:
        if esc:
            cur.append(b)
            esc = False
        elif b == ESC:
            cur.append(b)
            esc = True
        elif b == FLAG:
            if started and cur:
                data, ok = char_destuff(bytes(cur))
                frames.append((data, ok))
            cur = bytearray()
            started = True
        elif started:
            cur.append(b)
    return frames


# ----------------------------------------------------------------- byte-count framing
def count_frame(payload):
    return bytes([len(payload) + 1]) + payload


def count_deframe(stream):
    """Trust the count byte. Returns list of (payload, ok); a corrupted count desynchronises
    every following frame - the classic weakness of this method."""
    frames, i = [], 0
    while i < len(stream):
        n = stream[i]
        if n < 1 or i + n > len(stream):
            frames.append((bytes(stream[i + 1:]), False))
            break
        frames.append((bytes(stream[i + 1:i + n]), True))
        i += n
    return frames
