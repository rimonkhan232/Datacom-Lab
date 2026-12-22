"""Code Lab: compiler discovery, diagnostics parsing, templates against the engine."""
import os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dcs.codelab import toolchain as tc, templates as tp

COMPILERS = tc.detect_compilers()


def _w(path, text):
    with open(path, "w") as f:
        f.write(text)


class Parsing(unittest.TestCase):
    def test_gcc_diagnostics(self):
        d = tc.parse_diagnostics("main.c:5:13: error: expected ';' before '}' token\nmain.c:9:3: warning: unused variable 'x'")
        self.assertEqual([(x["line"], x["col"], x["sev"]) for x in d], [(5, 13, "error"), (9, 3, "warning")])

    def test_tcc_style(self):
        d = tc.parse_diagnostics("a.c:4: error: ';' expected (got \"}\")")
        self.assertEqual(d[0]["line"], 4)

    def test_compare(self):
        self.assertTrue(tp.compare("a \nb\n\n", "a\nb")[0])
        ok, msg = tp.compare("a\nX", "a\nb")
        self.assertFalse(ok)
        self.assertIn("line 2", msg)

    def test_templates_wellformed(self):
        keys = [t.key for t in tp.TEMPLATES]
        self.assertEqual(len(keys), len(set(keys)))
        for t in tp.TEMPLATES:
            self.assertIn(t.lang, ("c", "py"))
            self.assertTrue(t.code.strip())
            if t.expected:
                self.assertTrue(t.expected().strip())


@unittest.skipUnless(COMPILERS, "no C compiler installed")
class CompileAndVerify(unittest.TestCase):
    def test_every_reference_template_matches_the_engine(self):
        comp = COMPILERS[0]
        d = tempfile.mkdtemp()
        for t in tp.TEMPLATES:
            if t.lang != "c" or not t.expected:
                continue
            src, exe = os.path.join(d, t.key + ".c"), os.path.join(d, t.key + tc.EXE)
            _w(src, t.code)
            r = subprocess.run(tc.compile_cmd(comp, src, exe), capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{t.key}: {r.stderr}")
            self.assertEqual(r.stderr.strip(), "", f"{t.key} has compiler warnings: {r.stderr}")
            out = subprocess.run([exe], capture_output=True, text=True, timeout=20).stdout
            ok, msg = tp.compare(out, t.expected())
            self.assertTrue(ok, f"{t.key}: {msg}")

    def test_all_other_c_templates_build_cleanly(self):
        comp = COMPILERS[0]
        d = tempfile.mkdtemp()
        for t in tp.TEMPLATES:
            if t.lang == "c" and not t.expected:
                src, exe = os.path.join(d, t.key + ".c"), os.path.join(d, t.key + tc.EXE)
                _w(src, t.code)
                r = subprocess.run(tc.compile_cmd(comp, src, exe), capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, f"{t.key}: {r.stderr}")

    def test_syntax_error_is_reported_with_line(self):
        comp = COMPILERS[0]
        d = tempfile.mkdtemp()
        src = os.path.join(d, "bad.c")
        _w(src, "int main(void) {\n  return 0\n}\n")
        r = subprocess.run(tc.compile_cmd(comp, src, os.path.join(d, "bad")), capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        diags = tc.parse_diagnostics(r.stderr)
        self.assertTrue(any(x["sev"] == "error" and x["line"] in (2, 3) for x in diags))


class PythonTemplates(unittest.TestCase):
    def test_python_templates_run_with_dcs_on_path(self):
        env = dict(os.environ, PYTHONPATH=tc.project_root())
        for key in ("py_api", "py_subnet"):
            r = subprocess.run([sys.executable, "-c", tp.BY_KEY[key].code], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(r.stdout.strip())


if __name__ == "__main__":
    unittest.main()
