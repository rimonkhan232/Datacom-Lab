"""Backend: SQLite store for saved programs, networks, run history and settings."""
import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from dcs.store import Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "t.db")
        self.s = Store(self.path)

    def tearDown(self):
        self.s.close()
        self.dir.cleanup()

    def test_save_update_and_revisions(self):
        self.s.save_doc("code", "crc.c", "v1", "c")
        self.s.save_doc("code", "crc.c", "v1", "c")           # same text: no new revision
        self.s.save_doc("code", "crc.c", "v2", "c")
        d = self.s.get_doc("code", "crc.c")
        self.assertEqual(d["content"], "v2")
        revs = self.s.revisions(d["id"])
        self.assertEqual(len(revs), 2)
        self.assertEqual(self.s.get_revision(revs[-1]["id"])["content"], "v1")
        self.assertEqual(len(self.s.list_docs("code")), 1)
        self.assertEqual(self.s.list_docs("network"), [])

    def test_revision_limit_and_delete(self):
        for i in range(40):
            self.s.save_doc("code", "a.c", f"x{i}")
        d = self.s.get_doc("code", "a.c")
        self.assertEqual(len(self.s.revisions(d["id"])), 25)
        self.s.delete_doc("code", "a.c")
        self.assertIsNone(self.s.get_doc("code", "a.c"))
        self.assertEqual(self.s.db.execute("SELECT COUNT(*) FROM revisions").fetchone()[0], 0)

    def test_rename(self):
        self.s.save_doc("code", "a.c", "x")
        self.s.save_doc("code", "b.c", "y")
        self.assertFalse(self.s.rename_doc("code", "a.c", "b.c"))
        self.assertTrue(self.s.rename_doc("code", "a.c", "c.c"))
        self.assertIsNotNone(self.s.get_doc("code", "c.c"))

    def test_runs_and_settings(self):
        self.s.add_run("crc8.c", "c", "ok", 0, 41.0, "PASS")
        self.s.add_run("x.py", "py", "failed", 1, 5.0)
        r = self.s.recent_runs()
        self.assertEqual([x["program"] for x in r], ["x.py", "crc8.c"])
        self.s.clear_runs()
        self.assertEqual(self.s.recent_runs(), [])
        self.assertEqual(self.s.get("missing", 7), 7)
        self.s.set("k", {"a": [1, 2]})
        self.s.set("k", {"a": [3]})
        self.assertEqual(self.s.get("k"), {"a": [3]})

    def test_persists_between_opens(self):
        self.s.save_doc("network", "lab1", json.dumps({"devices": []}))
        self.s.set("tabs", [1])
        self.s.close()
        s2 = Store(self.path)
        self.assertEqual(s2.get_doc("network", "lab1")["content"], '{"devices": []}')
        self.assertEqual(s2.get("tabs"), [1])
        s2.close()
        self.s = Store(self.path)

    def test_backup_roundtrip(self):
        self.s.save_doc("code", "a.c", "hello", "c")
        self.s.add_run("a.c", "c", "ok", 0, 1.0)
        self.s.set("z", 1)
        data = json.loads(json.dumps(self.s.export_all()))
        other = Store(os.path.join(self.dir.name, "other.db"))
        self.assertEqual(other.import_all(data), 1)
        self.assertEqual(other.get_doc("code", "a.c")["content"], "hello")
        self.assertEqual(len(other.recent_runs()), 1)
        self.assertEqual(other.get("z"), 1)
        with self.assertRaises(ValueError):
            other.import_all({"nope": 1})
        other.close()

    def test_unwritable_location_falls_back_to_memory(self):
        s = Store("/proc/definitely/not/writable/x.db")
        self.assertFalse(s.persistent)
        s.save_doc("code", "a", "b")
        self.assertEqual(s.get_doc("code", "a")["content"], "b")


if __name__ == "__main__":
    unittest.main()
