# DataComm Studio v2 — CSE 312 Data Communication Lab capstone

A Windows desktop suite (Python + PyQt6 + NumPy + Matplotlib) covering the whole lab syllabus in one program,
now with real protocol frames and a built-in C / Python code lab.

## Run
1. Install Python 3.10+ (tick "Add to PATH").
2. Double-click `run.bat` (or `pip install -r requirements.txt` then `python main.py`).
3. Standalone `.exe`: double-click `build_exe.bat` -> `dist\DataCommStudio.exe` (build on Windows).

## Modules -> course topics
| Page | Covers |
|---|---|
| A/D Conversion | Sampling, Nyquist, aliasing, quantization, SQNR, PCM, delta / adaptive delta, PAM/PWM/PPM |
| Digital Link Lab | TX -> channel -> RX: framing, parity / checksum / CRC / Hamming, 8 line codes, error injection, showdown, report |
| Modulation Lab | ASK, BFSK, BPSK, QPSK, 8-PSK, 16-QAM, constellations, Monte-Carlo BER vs theory |
| Multiplexing Lab | Synchronous & statistical TDM, FDM |
| Network Designer | VLSM, topology, cables, VLANs, router-on-a-stick, ARP/ICMP, packet capture, diagnosis |
| **Protocol Lab (new)** | Bit-exact Ethernet II / 802.1Q / IPv4 / UDP / ICMP and HDLC frames: real CRC-32 FCS, IPv4/UDP/ICMP checksums, FCS-16, bit stuffing, 64-byte minimum + padding, preamble/SFD, LSB-first wire order, line-rate / latency maths, Manchester (10BASE-T) waveform of the real bytes, flip bits and see which layer rejects the frame |
| **Code Lab (new)** | Editor with syntax colouring, error markers and auto-indent. Compiles and runs **C** (gcc / clang / tcc / zig) and **Python**; stdin box + live console input, time limit, compiler flags, assembly view, Problems list (click to jump). 17 course templates (CRC-8/16, bit stuffing, Hamming, line codes, checksum, VLSM, PCM, BER, Go-Back-N ...). **Verify** tab compares your program's output with the DataComm Studio engine (PASS / MISMATCH) |

## C compiler for the Code Lab
The Code Lab looks for `gcc`, `clang`, `tcc`, `cc`, `zig`, and MinGW / MSYS2 / LLVM in their usual Windows folders.
No compiler? Press **Install via pip** in the Code Lab: it runs `python -m pip install ziglang`, which gives a full C
compiler (`zig cc`) with no admin rights. Python scripts run with the project folder on `PYTHONPATH`, so
`from dcs.core import errorctl, framing, linecode` works in your own scripts.

## Interface
Light theme (blue accent). Code Lab: run/stop toolbar with live status pill and animated busy bar, template search,
bracket matching, cursor/line footer, `Ctrl`+wheel zoom. Network Designer: dot-grid canvas, packets flowing along live
cables, breathing status LEDs, marching dashes on wrong/crossover cables, hover glow, animated intro and ping packets with trails.

Sidebar with icons and groups, page header with compiler / Python chips, animated home banner, page fade, and a
**Ctrl+K quick-jump palette** (labs, templates, actions). `Ctrl+0..7` switch labs; in the Code Lab `F5` runs,
`F6` builds, `Shift+F5` stops, `Ctrl+/` comments.

## Saved data (backend)
Everything you save is kept in one local SQLite file (no server, no install, works offline, included in the .exe):
`%APPDATA%\DataCommStudio\datacomm.db` on Windows. Set the `DCS_DB` environment variable to use another file.
- **Code Lab**: `Ctrl+S` saves the program to *My saved programs* (and to its file if it has one); right-click a saved
  program to open an older version (last 25 kept) or delete it. Open tabs, edits and compiler options come back after a
  restart. The **History** tab lists every run with result, time and Verify PASS/MISMATCH.
- **Network Designer**: *Save to library* / *Library* (named networks with version history). Your working network is
  auto-saved and restored; the VLSM base network and requirements are remembered too.
- `Ctrl+K` -> *Saved data*: open the data folder, export a JSON backup, import a backup.

## Viva demo (8 min)
1. Digital Link Lab: CRC + bit stuffing + Manchester, press *Burst error*, show Working and Showdown.
2. Line codes tab: B8ZS / HDB3 on a long run of zeros.
3. Modulation Lab: QPSK, sweep Eb/N0, simulated BER vs theory.
4. Multiplexing Lab: TDM frame vs statistical TDM.
5. Network Designer: *Load demo network*, ping PC1 -> PC3, Diagnose, open the capture.
6. Protocol Lab: UDP frame -> flip one bit -> FCS rejects it; tick "faulty switch" -> IP checksum catches it.
7. Code Lab: open CRC-8, press F5, show the green PASS in Verify.

## Tests
`python -m unittest discover -s tests` (94 tests incl. the storage backend, offscreen GUI smoke, real compiler runs and protocol vectors:
CRC-32("123456789") = 0xCBF43926, CRC-16/X-25 = 0x906E, IPv4 header example = 0xB861).

## Limits
IPv4 only, static routing only, no STP/DHCP. The packaged .exe runs C through an installed compiler and Python
scripts through an installed Python. Tested on Linux (offscreen); build the .exe on Windows.
