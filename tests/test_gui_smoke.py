"""Offscreen smoke test: every page builds, key actions run, dialogs open, project saves/loads."""
import os, sys, tempfile, unittest
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["DCS_DB"] = os.path.join(tempfile.mkdtemp(prefix="dcs_test_"), "test.db")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QTimer
from dcs.ui import theme
from dcs.ui.pages import build_pages
from dcs.ui.main_window import MainWindow
from dcs.ui import net_dialogs

app = QApplication.instance() or QApplication([])


class Smoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        theme.apply_palette(app)
        cls.win = MainWindow(build_pages())
        cls.win.show()

    def test_every_page_shows(self):
        for i in range(self.win.stack.count()):
            self.win.goto(i)
            app.processEvents()

    def test_link_showdown_and_gallery(self):
        page = self.win.stack.widget(2)
        page.run_showdown()
        page.plot_gallery()

    def test_network_dialogs_open(self):
        page = self.win.stack.widget(5)
        page.load_demo()
        for d in list(page.net.devices.values()):
            QTimer.singleShot(50, lambda: app.activeModalWidget() and app.activeModalWidget().close())
            net_dialogs.open_config(page, d)

    def test_new_pages_present(self):
        self.assertEqual(self.win.stack.count(), 8)
        self.assertEqual(len(self.win.buttons), 8)

    def test_protocol_lab_flow(self):
        page = self.win.stack.widget(6)
        self.win.goto(6)
        page.cbyte.setValue(30)
        page.cbit.setValue(2)
        page._flip_here()
        self.assertIn("Ethernet FCS", page.verdict.text())
        page.mode.setCurrentIndex(2)
        page._flip_burst()
        page.p_wire.draw()
        app.processEvents()

    def test_code_lab_compiles_and_verifies(self):
        import time
        page = self.win.stack.widget(7)
        if not page.compilers:
            self.skipTest("no C compiler")
        self.win.goto(7)
        page.open_template("c_crc8")
        page.run_active()
        end = time.time() + 30
        while time.time() < end and page._busy():
            app.processEvents()
            time.sleep(0.01)
        self.assertIn("Exit 0", page.status.text())
        self.assertEqual(page.bottom.tabText(4), "Verify ✔")
        page.shutdown()

    def test_cover_enter_and_back(self):
        from dcs.ui import fx
        fx.install_button_animations(app)
        win = MainWindow(build_pages(), cover=True)
        win.show()
        self.assertEqual(win.outer.currentIndex(), 0)
        win.cover_page.btn.click()
        end = __import__("time").time() + 3
        while win.outer.currentIndex() == 0 and __import__("time").time() < end:
            app.processEvents()
        self.assertEqual(win.outer.currentIndex(), 1)
        win.show_cover(animate=False)
        self.assertEqual(win.outer.currentIndex(), 0)

    def test_saved_data_backend(self):
        from dcs.store import get_store
        st = get_store()
        # Code Lab: save to library, history, reopen
        code = self.win.stack.widget(7)
        code.open_template("c_blank")
        ed = code.current_editor()
        ed.setProperty("lib", "unit_test.c")
        code._store_code(ed)
        self.assertIsNotNone(st.get_doc("code", "unit_test.c"))
        self.assertFalse(code.saved_group.isHidden())
        code.open_saved("unit_test.c")
        code._record_run(ed, "ok", 0, 12.0)
        self.assertGreaterEqual(code.history.rowCount(), 1)
        code._save_session()
        self.assertTrue(st.get("code_session")["tabs"])
        # Network: library round trip and autosave
        net = self.win.stack.widget(5)
        net.load_demo()
        n_dev = len(net.net.devices)
        net._autosave()
        self.assertTrue(st.get("net_autosave"))
        st.save_doc("network", "t1", net._net_json(), "netsim")
        net.net.devices.clear()
        net.net.links.clear()
        net._restore_last()
        self.assertEqual(len(net.net.devices), n_dev)

    def test_palette_commands(self):
        cmds = self.win.commands()
        self.assertGreater(len(cmds), 20)
        self.assertTrue(any("CRC-8" in c[0] for c in cmds))


if __name__ == "__main__":
    unittest.main()
