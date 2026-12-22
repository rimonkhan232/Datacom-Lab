"""Line coding: digital data -> digital signal (and back).

Every bit is represented by TWO half-bit levels so that all schemes (NRZ,
Manchester, ...) share one representation.  Levels are -1, 0 or +1.

Conventions (Forouzan / Stallings, as used in most lab manuals):
  NRZ-L          1 -> +V, 0 -> -V   (polarity can be inverted)
  NRZ-I          1 -> invert level at start of bit, 0 -> keep level
  Manchester     1 -> low-to-high in mid-bit, 0 -> high-to-low
  Diff Manchester always a mid-bit transition; 0 -> extra transition at bit start, 1 -> none
  AMI            0 -> zero, 1 -> alternate +V / -V
  Pseudo-ternary 1 -> zero, 0 -> alternate +V / -V
  B8ZS           AMI, 8 zeros replaced by 000VB0VB
  HDB3           AMI, 4 zeros replaced by 000V or B00V (keeps pulse count between V's odd)
"""

SCHEMES = ["NRZ-L", "NRZ-I", "Manchester", "Differential Manchester",
           "AMI", "Pseudo-ternary", "B8ZS", "HDB3"]

TERNARY = {"AMI", "Pseudo-ternary", "B8ZS", "HDB3"}

DESCRIPTIONS = {
    "NRZ-L": "Level encodes the bit: 1 = +V, 0 = -V. Simple, but long runs of equal bits lose clock and "
             "it has a DC component.",
    "NRZ-I": "A 1 inverts the level at the start of the bit, a 0 keeps it. Differential, so polarity "
             "does not matter, but long runs of 0s still lose clock.",
    "Manchester": "Mid-bit transition carries data and clock: low-to-high = 1, high-to-low = 0. "
                  "Self-clocking, no DC, but needs twice the bandwidth.",
    "Differential Manchester": "Always a mid-bit transition (clock); a 0 adds a transition at the start of the "
                               "bit, a 1 does not. Self-clocking and polarity independent (Token Ring).",
    "AMI": "Bipolar: 0 = zero level, 1 alternates +V/-V. No DC, simple error detection (two same-sign "
           "pulses in a row is a violation), but long 0 runs lose clock.",
    "Pseudo-ternary": "Mirror of AMI: 1 = zero level, 0 alternates +V/-V.",
    "B8ZS": "AMI plus scrambling: eight 0s become 000VB0VB (V = deliberate violation). Keeps clock "
            "(T1 lines, North America).",
    "HDB3": "AMI plus scrambling: four 0s become 000V or B00V so the pulses between violations stay odd "
            "(E1 lines, Europe).",
}


def _pair(v):
    return (v, v)


def encode(scheme, bits, invert=False, initial_level=-1):
    """Return a list of half-bit levels (length 2*len(bits))."""
    bits = [int(b) for b in bits]
    out = []
    if scheme == "NRZ-L":
        for b in bits:
            out += _pair(1 if b else -1)
    elif scheme == "NRZ-I":
        lvl = initial_level
        for b in bits:
            if b:
                lvl = -lvl
            out += _pair(lvl)
    elif scheme == "Manchester":
        for b in bits:
            out += [-1, 1] if b else [1, -1]
    elif scheme == "Differential Manchester":
        lvl = initial_level            # level at end of previous bit
        for b in bits:
            if not b:                  # 0 -> transition at start of bit
                lvl = -lvl
            first = lvl
            lvl = -lvl                 # mandatory mid-bit transition
            out += [first, lvl]
    elif scheme == "AMI":
        out = _bipolar(bits, zero_means=0)
    elif scheme == "Pseudo-ternary":
        out = _bipolar(bits, zero_means=1)
    elif scheme == "B8ZS":
        out = _scramble(bits, 8)
    elif scheme == "HDB3":
        out = _scramble(bits, 4)
    else:
        raise ValueError(f"Unknown line code {scheme}")
    if invert and scheme not in ("Manchester", "Differential Manchester"):
        out = [-v for v in out]
    elif invert:
        out = [-v for v in out]
    return out


def _bipolar(bits, zero_means):
    """Bipolar: the bit value `zero_means`' opposite is mapped to alternating pulses."""
    out, pol = [], -1
    for b in bits:
        if b == zero_means:
            out += [0, 0]
        else:
            pol = -pol
            out += [pol, pol]
    return out


def _scramble(bits, zeros):
    """B8ZS (zeros=8) / HDB3 (zeros=4) on a per-bit symbol list, expanded to half-bits."""
    sym = []                  # one level per bit
    last = -1                 # polarity of the last pulse
    pulses_since_v = 0        # HDB3: pulses since last substitution
    i, n = 0, len(bits)
    while i < n:
        if bits[i] == 1:
            last = -last
            sym.append(last)
            pulses_since_v += 1
            i += 1
        elif i + zeros <= n and not any(bits[i:i + zeros]):
            if zeros == 8:     # 000VB0VB
                v1 = last
                b1 = -v1
                v2 = b1
                b2 = -v2
                sym += [0, 0, 0, v1, b1, 0, v2, b2]
                last = b2
            else:              # HDB3
                if pulses_since_v % 2 == 1:      # odd -> 000V
                    v = last
                    sym += [0, 0, 0, v]
                    last = v
                else:                            # even -> B00V
                    b = -last
                    sym += [b, 0, 0, b]
                    last = b
                pulses_since_v = 0
            i += zeros
        else:
            sym.append(0)
            i += 1
    return [v for s in sym for v in (s, s)]


def decode(scheme, levels, invert=False, initial_level=-1):
    """Decode half-bit levels -> (bits, violations).

    violations: list of bit indices where the code rules were broken
    (missing mid-bit transition, AMI pulse of the same sign twice, ...).
    """
    if invert:
        levels = [-v for v in levels]
    n = len(levels) // 2
    first = levels[0::2]
    second = levels[1::2]
    bits, bad = [], []
    if scheme == "NRZ-L":
        for k in range(n):
            if first[k] != second[k]:
                bad.append(k)
            bits.append(1 if (first[k] + second[k]) > 0 else 0)
    elif scheme == "NRZ-I":
        prev = initial_level
        for k in range(n):
            cur = second[k] if second[k] else first[k]
            if first[k] != second[k]:
                bad.append(k)
            bits.append(1 if cur != prev else 0)
            prev = cur
    elif scheme == "Manchester":
        for k in range(n):
            if first[k] == second[k]:
                bad.append(k)
                bits.append(1 if second[k] > 0 else 0)
            else:
                bits.append(1 if second[k] > first[k] else 0)
    elif scheme == "Differential Manchester":
        prev = initial_level
        for k in range(n):
            if first[k] == second[k]:
                bad.append(k)
            bits.append(0 if first[k] != prev else 1)
            prev = second[k]
    elif scheme in ("AMI", "Pseudo-ternary"):
        one_is_pulse = scheme == "AMI"
        last = 0
        for k in range(n):
            lv = first[k]
            if lv != 0:
                if lv == last:
                    bad.append(k)
                last = lv
            bits.append(1 if (lv != 0) == one_is_pulse else 0)
    elif scheme in ("B8ZS", "HDB3"):
        bits, bad = _unscramble(first, 8 if scheme == "B8ZS" else 4)
    else:
        raise ValueError(f"Unknown line code {scheme}")
    return bits, bad


def _unscramble(sym, zeros):
    n = len(sym)
    bits = [1 if s else 0 for s in sym]
    bad = []
    last = 0
    k = 0
    if zeros == 8:
        while k < n:
            if (k + 8 <= n and sym[k] == sym[k + 1] == sym[k + 2] == 0 and sym[k + 5] == 0
                    and sym[k + 3] != 0 and sym[k + 3] == last
                    and sym[k + 4] == -sym[k + 3] and sym[k + 6] == sym[k + 4]
                    and sym[k + 7] == -sym[k + 6]):
                for j in range(k, k + 8):
                    bits[j] = 0
                last = sym[k + 7]
                k += 8
                continue
            if sym[k]:
                if sym[k] == last:
                    bad.append(k)
                last = sym[k]
            k += 1
    else:
        while k < n:
            if sym[k]:
                if sym[k] == last:                     # violation => V of a substitution
                    for j in range(max(0, k - 3), k + 1):
                        bits[j] = 0
                last = sym[k]
            k += 1
    return bits, bad


def violation_positions(scheme, bits, **kw):
    """Convenience: bit positions that were produced by scrambling (B8ZS/HDB3 substitutions)."""
    if scheme not in ("B8ZS", "HDB3"):
        return []
    z = 8 if scheme == "B8ZS" else 4
    out, i = [], 0
    while i < len(bits):
        if i + z <= len(bits) and not any(bits[i:i + z]):
            out.append((i, i + z))
            i += z
        else:
            i += 1
    return out


def dc_component(levels):
    return sum(levels) / max(len(levels), 1)


def transitions(levels):
    return sum(1 for a, b in zip(levels, levels[1:]) if a != b)


def bandwidth_note(scheme):
    return {"Manchester": "2x NRZ", "Differential Manchester": "2x NRZ"}.get(scheme, "1x (baseline)")
