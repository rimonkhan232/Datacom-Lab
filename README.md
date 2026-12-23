# DataComm Studio

**Design and Implementation of an Integrated Data Communication Laboratory Suite**

DataComm Studio is an offline desktop application that brings the entire data communication lab syllabus into one integrated environment. Instead of juggling separate tools for signals, links, networks, and programming, students can follow a single bit on its complete journey — from analog sampling to frames on a wire, through noisy channels and routers, all the way to verified code.

Built with **Python · PyQt6 · NumPy · Matplotlib · SQLite**

---

## Why DataComm Studio?

Textbook diagrams are static, and most lab programs only print a final answer. Students can't *see* why an error was detected, why a signal aliased, or why a ping failed. DataComm Studio makes every intermediate step visible and adjustable:

- Change the sampling rate and watch aliasing appear in real time
- Flip a single bit and see which layer's checksum rejects the frame
- Remove a gateway and diagnose exactly why the ping stops
- Write your own C or Python solution and verify it against the built-in reference engine

---

## Seven Integrated Labs

| # | Lab | What it covers |
| --- | --- | --- |
| 1 | **A/D Conversion** | Sampling, quantization, PCM bit streams, delta modulation, slope overload & granular noise |
| 2 | **Digital Link Lab** | Framing (bit stuffing, character stuffing, byte count), error control (parity, CRC, Hamming/SEC-DED), 8 line codes (NRZ, Manchester, AMI, B8ZS, HDB3…), noisy channel with seeded randomness |
| 3 | **Modulation Lab** | ASK, BFSK, BPSK, QPSK, 8-PSK, 16-QAM — live constellations, spectrum, and Monte-Carlo BER curves vs. theory |
| 4 | **Multiplexing Lab** | Synchronous TDM, statistical TDM, FDM with guard bands and demultiplexing |
| 5 | **Network Designer** | Drag-and-drop topology with PCs, switches, routers; VLSM planner, VLANs (802.1Q), static routing, ARP, ICMP ping/traceroute, packet capture, and fault diagnosis |
| 6 | **Protocol Lab** | Byte-level Ethernet II, IPv4, UDP, ICMP and HDLC frames with real CRC-32/CRC-16 checksums — flip bits and watch each layer react |
| 7 | **Code Lab** | Built-in editor that compiles and runs C and Python, with 17 course templates (CRC, Hamming, bit stuffing, line codes, VLSM, BER, Go-Back-N…) and a **Verify tab** that compares student output against the reference engine |

---

## Key Features

- **GUI-free simulation engine** — every algorithm lives in `dcs/core`, `dcs/net`, importable from your own scripts:

```python
  from dcs.core import errorctl, framing, linecode
```

- **Verify mode** — students check their own code against the same engine the app uses
- **Seeded randomness** — repeat an experiment in front of a teacher and get identical results
- **Step-by-step working** — CRC long division laid out by hand, frame field anatomy, packet traces
- **Offline-first** — no server, no internet; all work saved to a local SQLite database with revision history
- **94 automated tests** — including known reference vectors (CRC-32 of "123456789" = `0xCBF43926`, CRC-16/X-25 = `0x906E`, IPv4 header checksum = `0xB861`)

---

## Getting Started

### Requirements

- Python 3.10+
- PyQt6 ≥ 6.5, Matplotlib ≥ 3.7, NumPy ≥ 1.24
- A C compiler (GCC, Clang, or TCC) — only needed for the Code Lab's C templates; the app can also install Zig via pip

### Run

```bash
pip install -r requirements.txt
python main.py
```

Or double-click `run.bat` on Windows. Use `build_exe.bat` to build a standalone executable.

### Test

```bash
python -m unittest discover -s tests
```

---

## Architecture

```javascript
dcs/ui       → PyQt6 pages, Matplotlib plots, topology canvas
dcs/core     → signals, coding, protocols (pure logic, no GUI)
dcs/net      → network engine, VLSM
dcs/codelab  → compiler toolchain, templates
dcs/store    → SQLite persistence
```

The calculation logic is fully separated from the interface — the same functions power the GUI, the test suite, and student scripts.

---

## Project Report

📄 [Full project report (PDF)](./DataComm_Studio_Report_Detailed.pdf) — motivation, design, implementation screenshots, and test results.

---

## Author

**MD. Miraz Khan** (ID: 232002091)
Department of Computer Science and Engineering
Green University of Bangladesh

**Supervisor:** Ms. Mayeesha Farjana, Lecturer, CSE

---

## License & Disclaimer

This is an educational simulator — results model protocol behavior and should not be read as measurements from real equipment. IPv6, dynamic routing, STP, and DHCP are intentionally out of scope.
