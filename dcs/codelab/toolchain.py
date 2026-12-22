"""Compiler / interpreter discovery and command building for the Code Lab (no GUI imports).

C compilers are searched in this order: gcc, clang, tcc, cc, zig cc, `python -m ziglang cc`
(the last one can be installed with a single `pip install ziglang`, no admin rights needed).
"""
import os
import re
import shutil
import subprocess
import sys

WIN = os.name == "nt"
EXE = ".exe" if WIN else ""

_WIN_DIRS = [
    r"C:\msys64\ucrt64\bin", r"C:\msys64\mingw64\bin", r"C:\mingw64\bin", r"C:\MinGW\bin",
    r"C:\Program Files\CodeBlocks\MinGW\bin", r"C:\TDM-GCC-64\bin", r"C:\Program Files\LLVM\bin",
]


class Compiler:
    def __init__(self, name, argv, kind):
        self.name, self.argv, self.kind = name, list(argv), kind   # kind: gcc | clang | tcc | zig

    def __repr__(self):
        return f"Compiler({self.name!r}, {self.argv!r})"


def _which(name):
    p = shutil.which(name)
    if p:
        return p
    if WIN:
        for d in _WIN_DIRS:
            c = os.path.join(d, name + ".exe")
            if os.path.isfile(c):
                return c
    return None


def find_python():
    """A real Python interpreter (never the frozen .exe itself)."""
    if not getattr(sys, "frozen", False) and sys.executable:
        return sys.executable
    for n in ("python", "python3", "py"):
        p = shutil.which(n)
        if p:
            return p
    return None


def _zig_via_python():
    py = find_python()
    if not py:
        return None
    try:
        r = subprocess.run([py, "-c", "import ziglang"], capture_output=True, timeout=15)
        if r.returncode == 0:
            return [py, "-m", "ziglang", "cc"]
    except Exception:
        pass
    return None


def detect_compilers():
    found = []
    for n, kind in (("gcc", "gcc"), ("clang", "clang"), ("tcc", "tcc"), ("cc", "gcc")):
        p = _which(n)
        if p and not any(c.argv[0] == p for c in found):
            found.append(Compiler(n, [p], kind))
    z = _which("zig")
    if z:
        found.append(Compiler("zig cc", [z, "cc"], "zig"))
    zp = _zig_via_python()
    if zp:
        found.append(Compiler("zig cc (pip)", zp, "zig"))
    return found


def version_of(comp):
    try:
        r = subprocess.run(comp.argv + ["--version"], capture_output=True, text=True, timeout=20)
        out = (r.stdout or r.stderr).strip().splitlines()
        return out[0] if out else comp.name
    except Exception:
        return comp.name


def compile_cmd(comp, src, out, std="c11", opt="-O0", warnings=True, extra="", asm=False):
    """Full argv to compile `src` into `out` (or into assembly text when asm=True)."""
    a = list(comp.argv)
    if comp.kind != "tcc":
        a.append(f"-std={std}")
        a.append(opt)
        if warnings:
            a += ["-Wall", "-Wextra"]
    elif warnings:
        a.append("-Wall")
    if asm:
        if comp.kind == "gcc" and not sys.platform.startswith("darwin"):
            a.insert(len(comp.argv), "-masm=intel")       # Intel syntax is easier to read for students
        a += ["-S", "-o", out, src]
    else:
        a += ["-o", out, src]
    a += [x for x in extra.split() if x]
    if not asm:
        a.append("-lm")
    return a


_DIAG = re.compile(r"^(?P<file>.*?):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<sev>fatal error|error|warning|note):\s*(?P<msg>.*)$")


def parse_diagnostics(text):
    """gcc/clang/tcc style 'file:line:col: error: message' -> list of dicts."""
    out = []
    for ln in text.splitlines():
        m = _DIAG.match(ln.strip())
        if not m:
            m2 = re.match(r"^(?P<file>.*?):(?P<line>\d+):\s*(?P<sev>error|warning):\s*(?P<msg>.*)$", ln.strip())  # tcc
            if not m2:
                continue
            m = m2
        d = m.groupdict()
        sev = d["sev"].replace("fatal ", "")
        out.append({"file": os.path.basename(d["file"]), "line": int(d["line"]),
                    "col": int(d.get("col") or 1), "sev": sev, "msg": d["msg"]})
    return out


def run_python_cmd(py, script):
    return [py, "-u", script]


def project_root():
    """Folder that contains the `dcs` package (PYTHONPATH for user scripts)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def pip_install_zig_cmd():
    py = find_python()
    return [py, "-m", "pip", "install", "--upgrade", "ziglang"] if py else None
