"""Error detection and correction: parity, 2-D parity, Internet checksum, CRC, Hamming/SEC-DED.

Bits are plain lists of 0/1.  Every function returns the detailed working that a lab
report needs (division steps, parity coverage tables, syndromes).
"""

# =============================================================== parity
def parity_bit(bits, even=True):
    p = sum(bits) % 2
    return p if even else p ^ 1


def parity_encode(bits, even=True):
    return list(bits) + [parity_bit(bits, even)]


def parity_check(bits_with_parity, even=True):
    return (sum(bits_with_parity) % 2 == 0) == even


def parity2d_encode(bits, cols=8, even=True):
    """Arrange bits in rows of `cols`, add a row-parity bit to each row and a column-parity row."""
    bits = list(bits) + [0] * (-len(bits) % cols)
    rows = [bits[i:i + cols] for i in range(0, len(bits), cols)]
    rows = [r + [parity_bit(r, even)] for r in rows]
    colp = [parity_bit([r[c] for r in rows], even) for c in range(cols + 1)]
    return [b for r in rows for b in r] + colp


def parity2d_decode(bits, nrows, cols=8, even=True):
    """Returns (data_bits, status, info). Corrects a single-bit error (row+column intersection)."""
    w = cols + 1
    rows = [list(bits[i * w:(i + 1) * w]) for i in range(nrows)]
    colp = list(bits[nrows * w:(nrows + 1) * w])
    bad_rows = [i for i, r in enumerate(rows) if not parity_check(r, even)]
    bad_cols = [c for c in range(w)
                if not parity_check([r[c] for r in rows] + [colp[c]], even)]
    if not bad_rows and not bad_cols:
        status, info = "ok", {}
    elif len(bad_rows) == 1 and len(bad_cols) == 1:
        rows[bad_rows[0]][bad_cols[0]] ^= 1
        status, info = "corrected", {"row": bad_rows[0], "col": bad_cols[0]}
    elif len(bad_rows) == 1 and not bad_cols or len(bad_cols) == 1 and not bad_rows:
        status, info = "corrected", {"parity_bit_only": True}   # error was in a parity bit
    else:
        status, info = "detected", {"rows": bad_rows, "cols": bad_cols}
    data = [b for r in rows for b in r[:cols]]
    return data, status, info


# ======================================================= Internet checksum
def checksum16(bits):
    """16-bit ones'-complement checksum of the bit list (zero padded). Returns 16 check bits."""
    bits = list(bits) + [0] * (-len(bits) % 16)
    s = 0
    for i in range(0, len(bits), 16):
        s += int("".join(map(str, bits[i:i + 16])), 2)
        s = (s & 0xFFFF) + (s >> 16)
    s = (~s) & 0xFFFF
    return [int(c) for c in f"{s:016b}"]


def checksum16_ok(bits_with_sum):
    bits = list(bits_with_sum)
    bits += [0] * (-len(bits) % 16)
    s = 0
    for i in range(0, len(bits), 16):
        s += int("".join(map(str, bits[i:i + 16])), 2)
        s = (s & 0xFFFF) + (s >> 16)
    return s == 0xFFFF


# ====================================================================== CRC
CRC_POLYS = {
    # name: (width, polynomial without the leading x^width term)
    "CRC-3 (x^3+x+1)": (3, 0b011),
    "CRC-4-ITU (x^4+x+1)": (4, 0b0011),
    "CRC-8 (x^8+x^2+x+1)": (8, 0x07),
    "CRC-12": (12, 0x80F),
    "CRC-16-CCITT": (16, 0x1021),
    "CRC-16-IBM": (16, 0x8005),
    "CRC-32 (IEEE 802.3)": (32, 0x04C11DB7),
}


def poly_to_string(width, poly):
    terms = [f"x^{width}"] + [f"x^{i}" if i > 1 else "x" for i in range(width - 1, 0, -1) if poly >> i & 1]
    if poly & 1:
        terms.append("1")
    return " + ".join(terms)


def generator_bits(width, poly):
    return [1] + [(poly >> i) & 1 for i in range(width - 1, -1, -1)]


def custom_generator(bitstr):
    g = [int(c) for c in bitstr if c in "01"]
    if len(g) < 2 or g[0] != 1 or g[-1] != 1:
        raise ValueError("Generator must start and end with 1 and have at least 2 bits (e.g. 1011)")
    return g


def crc_remainder(data_bits, gen):
    """Modulo-2 long division of data*x^r by the generator. Returns the r-bit remainder."""
    r = len(gen) - 1
    reg = list(data_bits) + [0] * r
    for i in range(len(data_bits)):
        if reg[i]:
            for j in range(len(gen)):
                reg[i + j] ^= gen[j]
    return reg[-r:]


def crc_encode(data_bits, gen):
    return list(data_bits) + crc_remainder(data_bits, gen)


def crc_check(codeword, gen):
    r = len(gen) - 1
    reg = list(codeword)
    for i in range(len(reg) - r):
        if reg[i]:
            for j in range(len(gen)):
                reg[i + j] ^= gen[j]
    return not any(reg[-r:])


def crc_steps(data_bits, gen, max_steps=40):
    """Human-readable long-division working (for the lab report / viva)."""
    r = len(gen) - 1
    g = "".join(map(str, gen))
    reg = list(data_bits) + [0] * r
    lines = [f"Dividend (data + {r} zeros): {''.join(map(str, reg))}", f"Generator              : {g}", ""]
    shown = 0
    for i in range(len(data_bits)):
        if reg[i]:
            window = "".join(map(str, reg[i:i + len(gen)]))
            for j in range(len(gen)):
                reg[i + j] ^= gen[j]
            result = "".join(map(str, reg[i:i + len(gen)]))
            if shown < max_steps:
                lines.append(f"{' ' * i}{window}")
                lines.append(f"{' ' * i}{g}  XOR")
                lines.append(f"{' ' * i}{'-' * len(gen)}")
                lines.append(f"{' ' * i}{result}")
            shown += 1
    if shown > max_steps:
        lines.append(f"... ({shown - max_steps} more XOR steps not shown)")
    lines += ["", f"Remainder (CRC): {''.join(map(str, reg[-r:]))}",
              f"Transmitted    : {''.join(map(str, list(data_bits) + reg[-r:]))}"]
    return "\n".join(lines)


def crc_guarantees(gen):
    """What this generator is guaranteed to catch (burst length = number of check bits)."""
    r = len(gen) - 1
    divisible_x1 = sum(gen) % 2 == 0          # (x+1) divides g(x) <=> even number of terms
    return {
        "check_bits": r,
        "all_bursts_up_to": r,
        "odd_errors": divisible_x1,
        "single_and_double": gen[-1] == 1,
        "miss_probability_long_bursts": 2.0 ** -r,
    }


# ================================================================== Hamming
def hamming_params(k):
    r = 2
    while 2 ** r < k + r + 1:
        r += 1
    return r, k + r


def hamming_encode(data, extended=False):
    """Even-parity Hamming code. Parity bits sit at power-of-two positions (1-indexed).
    Returns (codeword, info) where info has the coverage table."""
    k = len(data)
    r, n = hamming_params(k)
    word = [0] * (n + 1)                          # 1-indexed
    it = iter(data)
    for pos in range(1, n + 1):
        if pos & (pos - 1):                       # not a power of two
            word[pos] = next(it)
    cover = {}
    for p in range(r):
        pp = 1 << p
        covered = [i for i in range(1, n + 1) if i & pp]
        cover[pp] = covered
        word[pp] = sum(word[i] for i in covered if i != pp) % 2
    code = word[1:]
    if extended:
        code.append(sum(code) % 2)
    return code, {"r": r, "n": n, "cover": cover}


def hamming_decode(code, k, extended=False):
    """Returns (data, status, error_position). status: ok | corrected | double (SEC-DED) | corrected_parity"""
    r, n = hamming_params(k)
    word = [0] + list(code[:n])
    syndrome = 0
    for p in range(r):
        pp = 1 << p
        if sum(word[i] for i in range(1, n + 1) if i & pp) % 2:
            syndrome |= pp
    status, pos = "ok", 0
    overall_bad = False
    if extended:
        overall_bad = sum(code[:n + 1]) % 2 == 1
    if extended:
        if syndrome and overall_bad:
            status, pos = "corrected", syndrome
        elif syndrome and not overall_bad:
            status = "double"                        # two errors: detected, not correctable
        elif not syndrome and overall_bad:
            status, pos = "corrected_parity", n + 1  # the overall parity bit itself
    elif syndrome:
        status, pos = "corrected", syndrome
    if status == "corrected":
        if pos <= n:
            word[pos] ^= 1
        else:
            status = "double"                        # syndrome points outside the word
    data = [word[i] for i in range(1, n + 1) if i & (i - 1)]
    return data, status, pos


def hamming_table(data, extended=False):
    """Text table showing which parity bit covers which positions (for reports)."""
    code, info = hamming_encode(data, extended)
    n = info["n"]
    head = "pos   " + " ".join(f"{i:>2}" for i in range(1, n + 1))
    kinds = "      " + " ".join(" P" if not (i & (i - 1)) else " D" for i in range(1, n + 1))
    vals = "bit   " + " ".join(f"{b:>2}" for b in code[:n])
    lines = [head, kinds, vals, ""]
    for pp, cov in info["cover"].items():
        lines.append(f"p{pp:<3} covers positions {cov}")
    if extended:
        lines.append(f"overall parity bit (position {n + 1}) = {code[n]}")
    return "\n".join(lines)


def hamming_distance(a, b):
    return sum(x != y for x, y in zip(a, b))


# ============================================================ unified wrapper
SCHEMES = ["None", "Even parity", "Odd parity", "2-D parity", "Checksum-16", "CRC",
           "Hamming", "Hamming SEC-DED"]


def overhead_bits(scheme, k, crc_width=0, hamming_k=4):
    if scheme == "None":
        return 0
    if scheme in ("Even parity", "Odd parity"):
        return 1
    if scheme == "Checksum-16":
        return 16
    if scheme == "CRC":
        return crc_width
    if scheme == "2-D parity":
        rows = -(-k // 8)
        return rows + 9 + (-k % 8)
    r, n = hamming_params(hamming_k)
    blocks = -(-k // hamming_k)
    return blocks * (n - hamming_k + (1 if scheme == "Hamming SEC-DED" else 0)) + 0
