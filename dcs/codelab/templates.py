"""Starter programs for the Code Lab. Each template may carry an `expected()` reference that is
computed by the DataComm Studio engine, so a student's C program can be verified against it."""
from ..core import errorctl, framing, linecode
from ..net import vlsm

# ---------------------------------------------------------------- reference outputs (DCS engine)
_MSG = "HELLO"
_BITS = "0111111011111101111100"


def _bits(s):
    return [int(c) for c in s]


def ref_crc8():
    gen = errorctl.generator_bits(8, 0x07)
    rem = errorctl.crc_remainder(framing.bytes_to_bits(_MSG.encode()), gen)
    return f"CRC-8 of \"{_MSG}\" = 0x{int(''.join(map(str, rem)), 2):02X}"


def ref_crc16():
    gen = errorctl.generator_bits(16, 0x1021)
    rem = errorctl.crc_remainder(framing.bytes_to_bits(b"123456789"), gen)
    return f"CRC-16/XMODEM of \"123456789\" = 0x{int(''.join(map(str, rem)), 2):04X}"


def ref_stuff():
    st, _ = framing.bit_stuff(_bits(_BITS))
    return f"in : {_BITS}\nout: {''.join(map(str, st))}\nlen: {len(_BITS)} -> {len(st)}"


def ref_hamming():
    lines = []
    for v in (0b1011, 0b0110, 0b1111):
        d = [int(c) for c in f"{v:04b}"]
        code, _ = errorctl.hamming_encode(d)
        lines.append(f"{''.join(map(str, d))} -> {''.join(map(str, code))}")
    return "\n".join(lines)


def ref_linecode():
    sym = {-1: "-", 0: "0", 1: "+"}
    out = []
    for s in ("NRZ-L", "NRZ-I", "Manchester", "AMI"):
        lv = linecode.encode(s, _bits("10110010"))
        out.append(f"{s:<10} " + "".join(sym[v] for v in lv))
    return "\n".join(out)


def ref_checksum():
    data = framing.bytes_to_bits(bytes([0x45, 0x00, 0x00, 0x73, 0x00, 0x00, 0x40, 0x00, 0x40, 0x11,
                                        0x00, 0x00, 0xC0, 0xA8, 0x00, 0x01, 0xC0, 0xA8, 0x00, 0xC7]))
    return f"checksum = 0x{int(''.join(map(str, errorctl.checksum16(data))), 2):04X}"


def ref_vlsm():
    rows, _ = vlsm.vlsm_plan("192.168.10.0/24", [("LAN-A", 100), ("LAN-B", 50), ("LAN-C", 20), ("LAN-D", 10)])
    return "\n".join(f"{r['name']:<6} {r['cidr']:<18} {r['first']:<15} {r['last']:<15} {r['broadcast']}" for r in rows)


def ref_adc():
    import math
    n, bits = 16, 3
    out = []
    levels = 2 ** bits
    for i in range(n):
        x = math.sin(2 * math.pi * i / n)
        q = int((x + 1) / 2 * (levels - 1) + 0.5)
        out.append(f"{i:2d} {x:+.4f} {q} {q:0{bits}b}")
    return "\n".join(out)


# ----------------------------------------------------------------------------- C sources
C_HELLO = r'''#include <stdio.h>
#include <stdint.h>

/* Print a byte as 8 bits - the building block of every data-link exercise. */
static void print_bits(uint8_t b) {
    for (int i = 7; i >= 0; i--) putchar((b >> i) & 1 ? '1' : '0');
}

int main(void) {
    const char *msg = "Hi!";
    for (const char *p = msg; *p; p++) {
        printf("'%c' = 0x%02X = ", *p, (unsigned char)*p);
        print_bits((uint8_t)*p);
        putchar('\n');
    }
    return 0;
}
'''

C_CRC8 = r'''#include <stdio.h>
#include <stdint.h>
#include <string.h>

/* Bit-by-bit CRC-8, generator x^8 + x^2 + x + 1 (0x07), init 0, no reflection.
   This is exactly the modulo-2 long division done in the Link Lab "Working" tab. */
static uint8_t crc8(const uint8_t *data, size_t n) {
    uint8_t crc = 0;
    for (size_t i = 0; i < n; i++) {
        crc ^= data[i];
        for (int b = 0; b < 8; b++)
            crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    }
    return crc;
}

int main(void) {
    const char *msg = "HELLO";
    printf("CRC-8 of \"%s\" = 0x%02X\n", msg, crc8((const uint8_t *)msg, strlen(msg)));
    return 0;
}
'''

C_CRC16 = r'''#include <stdio.h>
#include <stdint.h>
#include <string.h>

/* CRC-16/XMODEM: polynomial 0x1021 (x^16 + x^12 + x^5 + 1), init 0, MSB first. */
static uint16_t crc16(const uint8_t *d, size_t n) {
    uint16_t crc = 0;
    while (n--) {
        crc ^= (uint16_t)(*d++) << 8;
        for (int i = 0; i < 8; i++)
            crc = (crc & 0x8000) ? (uint16_t)((crc << 1) ^ 0x1021) : (uint16_t)(crc << 1);
    }
    return crc;
}

int main(void) {
    const char *s = "123456789";            /* the standard CRC check string */
    printf("CRC-16/XMODEM of \"%s\" = 0x%04X\n", s, crc16((const uint8_t *)s, strlen(s)));
    return 0;
}
'''

C_STUFF = r'''#include <stdio.h>
#include <string.h>

/* HDLC bit stuffing: after five consecutive 1s insert a 0, so the flag 01111110
   can never appear inside the payload. */
int main(void) {
    const char *in = "0111111011111101111100";
    char out[128];
    int n = 0, ones = 0;
    for (size_t i = 0; in[i]; i++) {
        out[n++] = in[i];
        ones = (in[i] == '1') ? ones + 1 : 0;
        if (ones == 5) { out[n++] = '0'; ones = 0; }
    }
    out[n] = '\0';
    printf("in : %s\nout: %s\nlen: %zu -> %d\n", in, out, strlen(in), n);
    return 0;
}
'''

C_HAMMING = r'''#include <stdio.h>

/* Hamming(7,4), even parity. Bit positions (1-indexed): p1 p2 d1 p4 d2 d3 d4.
   p1 covers 1,3,5,7   p2 covers 2,3,6,7   p4 covers 4,5,6,7 */
static void encode(int d[4], int c[7]) {
    c[2] = d[0]; c[4] = d[1]; c[5] = d[2]; c[6] = d[3];
    c[0] = c[2] ^ c[4] ^ c[6];
    c[1] = c[2] ^ c[5] ^ c[6];
    c[3] = c[4] ^ c[5] ^ c[6];
}

int main(void) {
    int values[] = {0xB, 0x6, 0xF};
    for (int k = 0; k < 3; k++) {
        int d[4], c[7];
        for (int i = 0; i < 4; i++) d[i] = (values[k] >> (3 - i)) & 1;
        encode(d, c);
        for (int i = 0; i < 4; i++) putchar('0' + d[i]);
        printf(" -> ");
        for (int i = 0; i < 7; i++) putchar('0' + c[i]);
        putchar('\n');
    }
    return 0;
}
'''

C_LINECODE = r'''#include <stdio.h>
#include <string.h>

/* Each bit becomes two half-bit levels: '+' high, '-' low, '0' zero. */
int main(void) {
    const char *bits = "10110010";
    size_t n = strlen(bits);
    char nrzl[40] = "", nrzi[40] = "", man[40] = "", ami[40] = "";
    int level = -1, pol = -1;                      /* NRZ-I level, AMI polarity */
    for (size_t i = 0; i < n; i++) {
        int b = bits[i] == '1';
        strcat(nrzl, b ? "++" : "--");
        if (b) level = -level;
        strcat(nrzi, level > 0 ? "++" : "--");
        strcat(man, b ? "-+" : "+-");              /* 1: low->high, 0: high->low */
        if (b) { pol = -pol; strcat(ami, pol > 0 ? "++" : "--"); }
        else strcat(ami, "00");
    }
    printf("%-10s %s\n", "NRZ-L", nrzl);
    printf("%-10s %s\n", "NRZ-I", nrzi);
    printf("%-10s %s\n", "Manchester", man);
    printf("%-10s %s\n", "AMI", ami);
    return 0;
}
'''

C_CHECKSUM = r'''#include <stdio.h>
#include <stdint.h>

/* Internet checksum (RFC 1071) over a real IPv4 header whose checksum field is 0. */
static uint16_t checksum(const uint8_t *p, int n) {
    uint32_t sum = 0;
    for (int i = 0; i + 1 < n; i += 2) sum += (uint32_t)(p[i] << 8 | p[i + 1]);
    while (sum >> 16) sum = (sum & 0xFFFF) + (sum >> 16);   /* end-around carry */
    return (uint16_t)~sum;
}

int main(void) {
    uint8_t hdr[20] = {0x45,0x00,0x00,0x73, 0x00,0x00,0x40,0x00, 0x40,0x11,0x00,0x00,
                       0xC0,0xA8,0x00,0x01, 0xC0,0xA8,0x00,0xC7};
    printf("checksum = 0x%04X\n", checksum(hdr, 20));
    return 0;
}
'''

C_VLSM = r'''#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>

typedef struct { const char *name; int hosts; } Req;

static int cmp(const void *a, const void *b) { return ((const Req *)b)->hosts - ((const Req *)a)->hosts; }
static void ip(uint32_t a, char *s) { sprintf(s, "%u.%u.%u.%u", a >> 24, (a >> 16) & 255, (a >> 8) & 255, a & 255); }

/* Variable-length subnet masking: biggest requirement first, each block aligned to its size. */
int main(void) {
    uint32_t base = (192u << 24) | (168u << 16) | (10u << 8);   /* 192.168.10.0/24 */
    Req r[] = {{"LAN-A", 100}, {"LAN-B", 50}, {"LAN-C", 20}, {"LAN-D", 10}};
    int n = 4;
    qsort(r, n, sizeof r[0], cmp);
    uint32_t cur = base;
    for (int i = 0; i < n; i++) {
        int h = 2; while ((1 << h) - 2 < r[i].hosts) h++;
        uint32_t size = 1u << h;
        char net[20], cidr[40], first[20], last[20], bc[20];
        ip(cur, net); sprintf(cidr, "%s/%d", net, 32 - h);
        ip(cur + 1, first); ip(cur + size - 2, last); ip(cur + size - 1, bc);
        printf("%-6s %-18s %-15s %-15s %s\n", r[i].name, cidr, first, last, bc);
        cur += size;
    }
    return 0;
}
'''

C_ADC = r'''#include <stdio.h>
#include <math.h>

/* Sample one period of a sine at 16 points, quantize to 3 bits (8 levels) -> PCM words. */
int main(void) {
    const int n = 16, bits = 3, levels = 1 << bits;
    const double PI = 3.14159265358979323846;
    for (int i = 0; i < n; i++) {
        double x = sin(2 * PI * i / n);
        int q = (int)((x + 1.0) / 2.0 * (levels - 1) + 0.5);
        printf("%2d %+.4f %d ", i, x, q);
        for (int b = bits - 1; b >= 0; b--) putchar((q >> b) & 1 ? '1' : '0');
        putchar('\n');
    }
    return 0;
}
'''

C_BER = r'''#include <stdio.h>
#include <stdlib.h>
#include <math.h>

/* Monte-Carlo BER of BPSK over AWGN, compared with theory  Pb = 0.5 * erfc(sqrt(Eb/N0)). */
static double gauss(void) {                                   /* Box-Muller */
    double u1 = (rand() + 1.0) / (RAND_MAX + 2.0), u2 = (rand() + 1.0) / (RAND_MAX + 2.0);
    return sqrt(-2.0 * log(u1)) * cos(2.0 * 3.14159265358979 * u2);
}

int main(void) {
    srand(1);
    const int N = 200000;
    printf("Eb/N0(dB)   simulated      theory\n");
    for (int db = 0; db <= 8; db += 2) {
        double ebn0 = pow(10.0, db / 10.0), sigma = sqrt(1.0 / (2.0 * ebn0));
        int err = 0;
        for (int i = 0; i < N; i++) {
            int bit = rand() & 1;
            double rx = (bit ? 1.0 : -1.0) + sigma * gauss();
            err += ((rx > 0) != bit);
        }
        printf("%6d     %.6f     %.6f\n", db, (double)err / N, 0.5 * erfc(sqrt(ebn0)));
    }
    return 0;
}
'''

C_GBN = r'''#include <stdio.h>
#include <stdlib.h>

/* Go-Back-N ARQ over a lossy link: window 4, 12 frames, 20% frame loss (fixed seed).
   The receiver only accepts in-order frames, so one loss forces the sender to resend the rest of the window. */
int main(void) {
    const int W = 4, TOTAL = 12;
    srand(7);
    int base = 0, tx = 0;
    while (base < TOTAL) {
        int upto = base;                       /* first frame NOT delivered in this round */
        int broken = 0;
        for (int f = base; f < base + W && f < TOTAL; f++) {
            int lost = (rand() % 100) < 20;
            printf("send  frame %2d %s\n", f, lost ? "(lost)" : "");
            tx++;
            if (lost) broken = 1;
            if (!broken) upto = f + 1;
        }
        if (upto > base) printf("ack   up to %d\n", upto - 1);
        if (broken) printf("timeout -> go back to %d\n", upto);
        base = upto;
    }
    printf("delivered %d frames with %d transmissions (efficiency %.0f%%)\n", TOTAL, tx, 100.0 * TOTAL / tx);
    return 0;
}
'''

C_ECHO = r'''#include <stdio.h>
#include <string.h>

/* Reads a line from the "stdin" box (or the console prompt) and prints its binary form + parity. */
int main(void) {
    char line[128];
    printf("Type a message: ");
    fflush(stdout);
    if (!fgets(line, sizeof line, stdin)) return 1;
    line[strcspn(line, "\n")] = 0;
    for (char *p = line; *p; p++) {
        int ones = 0;
        printf("%c  ", *p);
        for (int i = 7; i >= 0; i--) { int b = ((unsigned char)*p >> i) & 1; ones += b; putchar('0' + b); }
        printf("  even-parity bit = %d\n", ones & 1);
    }
    return 0;
}
'''

# ---------------------------------------------------------------------------- Python sources
PY_API = r'''"""Use the DataComm Studio engine directly: this folder is on PYTHONPATH."""
from dcs.core import errorctl, framing, linecode

msg = b"HELLO"
bits = framing.bytes_to_bits(msg)
gen = errorctl.generator_bits(8, 0x07)                      # CRC-8
code = errorctl.crc_encode(bits, gen)
print("message bits :", framing.bits_str(bits))
print("CRC-8 code   :", framing.bits_str(code))
print("check ok     :", errorctl.crc_check(code, gen))

code[10] ^= 1                                               # flip one bit
print("after 1-bit error, check ok:", errorctl.crc_check(code, gen))

stuffed, pos = framing.bit_stuff(framing.parse_bits("0111110111111"))
print("stuffed      :", framing.bits_str(stuffed), "at", pos)

lv = linecode.encode("Manchester", [1, 0, 1, 1, 0])
print("Manchester   :", lv)
'''

PY_BER = r'''"""BER of BPSK in plain NumPy - compare with the C version."""
import numpy as np
from math import erfc, sqrt

rng = np.random.default_rng(1)
N = 200_000
print("Eb/N0(dB)   simulated      theory")
for db in range(0, 9, 2):
    ebn0 = 10 ** (db / 10)
    bits = rng.integers(0, 2, N)
    rx = (2 * bits - 1) + np.sqrt(1 / (2 * ebn0)) * rng.standard_normal(N)
    ber = np.mean((rx > 0) != bits)
    print(f"{db:6d}     {ber:.6f}     {0.5 * erfc(sqrt(ebn0)):.6f}")
'''

PY_SUBNET = r'''"""Quick subnet calculator with the standard library."""
import ipaddress

net = ipaddress.ip_network("172.16.40.0/22")
print("network  :", net.network_address)
print("mask     :", net.netmask)
print("broadcast:", net.broadcast_address)
print("hosts    :", net.num_addresses - 2)
for s in net.subnets(new_prefix=24):
    print("  /24 ->", s)
'''

C_BLANK = r'''#include <stdio.h>

int main(void) {
    printf("Hello, DataComm Studio!\n");
    return 0;
}
'''

PY_BLANK = '''print("Hello, DataComm Studio!")\n'''


class Template:
    def __init__(self, key, group, title, lang, desc, code, expected=None):
        self.key, self.group, self.title, self.lang = key, group, title, lang
        self.desc, self.code, self.expected = desc, code, expected


TEMPLATES = [
    Template("c_blank", "Starter", "Blank C program", "c", "Minimal C program with main().", C_BLANK),
    Template("py_blank", "Starter", "Blank Python script", "py", "Minimal Python script.", PY_BLANK),
    Template("c_hello", "Starter", "Bytes to bits", "c", "Print every character as hex and 8 binary digits.", C_HELLO),
    Template("c_echo", "Starter", "Interactive: text to bits + parity", "c",
             "Reads a line from stdin. Use the Stdin box or type in the console while it runs.", C_ECHO),
    Template("c_stuff", "Framing", "HDLC bit stuffing", "c",
             "Insert a 0 after five 1s so the 0x7E flag never appears in the data. Lab: framing.", C_STUFF, ref_stuff),
    Template("c_crc8", "Error control", "CRC-8 (bitwise)", "c",
             "Same polynomial as the Link Lab CRC-8. Verify against the engine.", C_CRC8, ref_crc8),
    Template("c_crc16", "Error control", "CRC-16 / XMODEM", "c",
             "CRC-16 with the standard check string 123456789 (expect 0x31C3).", C_CRC16, ref_crc16),
    Template("c_hamming", "Error control", "Hamming(7,4) encoder", "c",
             "Place parity bits at positions 1, 2, 4 with even parity.", C_HAMMING, ref_hamming),
    Template("c_checksum", "Error control", "Internet checksum (IPv4 header)", "c",
             "One's-complement sum with end-around carry, as used by IPv4 / UDP / ICMP.", C_CHECKSUM, ref_checksum),
    Template("c_linecode", "Line coding", "NRZ-L, NRZ-I, Manchester, AMI", "c",
             "Half-bit level strings, identical to the Link Lab waveform data.", C_LINECODE, ref_linecode),
    Template("c_adc", "Signals", "Sampling + PCM quantizer", "c",
             "Sample a sine, quantize to 3 bits, print code words. Uses libm.", C_ADC, ref_adc),
    Template("c_ber", "Signals", "BPSK BER Monte-Carlo", "c",
             "Box-Muller noise and a BER table against erfc theory.", C_BER),
    Template("c_gbn", "Network", "Go-Back-N ARQ simulation", "c",
             "Sliding-window retransmission over a lossy link.", C_GBN),
    Template("c_vlsm", "Network", "VLSM subnet allocator", "c",
             "Same plan as the Network Designer VLSM page (192.168.10.0/24).", C_VLSM, ref_vlsm),
    Template("py_api", "Python + DCS", "Call the DCS engine", "py",
             "Import dcs.core directly: CRC, stuffing, line codes.", PY_API),
    Template("py_ber", "Python + DCS", "BPSK BER with NumPy", "py", "Vectorised version of the C simulation.", PY_BER),
    Template("py_subnet", "Python + DCS", "Subnet calculator (ipaddress)", "py", "Standard-library subnetting.", PY_SUBNET),
]
BY_KEY = {t.key: t for t in TEMPLATES}


def references():
    """key -> (title, function) for every template that has a reference output."""
    return {t.key: (t.title, t.expected) for t in TEMPLATES if t.expected}


def compare(actual, expected):
    """(ok, message) - whitespace at line ends and trailing blank lines are ignored."""
    norm = lambda s: [ln.rstrip() for ln in s.replace("\r\n", "\n").rstrip().split("\n")]
    a, e = norm(actual), norm(expected)
    if a == e:
        return True, f"Output matches the reference ({len(e)} line{'s' if len(e) != 1 else ''})."
    for i in range(max(len(a), len(e))):
        x = a[i] if i < len(a) else "<missing>"
        y = e[i] if i < len(e) else "<missing>"
        if x != y:
            return False, f"First difference on line {i + 1}:\n  yours    : {x}\n  expected : {y}"
    return False, "Outputs differ."
