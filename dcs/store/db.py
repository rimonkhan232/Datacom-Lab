"""Local backend: one SQLite file that keeps everything the user saves.

Tables
  docs       saved items (kind = 'code' | 'network'), one row per (kind, name)
  revisions  older versions of each doc (last REV_KEEP are kept)
  runs       Code Lab run history
  settings   small JSON values (open tabs, last network, VLSM inputs, ...)

Location: %APPDATA%\\DataCommStudio\\datacomm.db on Windows, ~/.local/share/DataCommStudio on Linux,
~/Library/Application Support/DataCommStudio on macOS. Set DCS_DB to use another file.
If the folder is not writable the store falls back to memory, so the program still runs.
"""
import json
import os
import sqlite3
import sys
import threading
import time
from pathlib import Path

REV_KEEP = 25
RUN_KEEP = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL, name TEXT NOT NULL, lang TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL, meta TEXT NOT NULL DEFAULT '{}',
    created_at REAL NOT NULL, updated_at REAL NOT NULL,
    UNIQUE(kind, name)
);
CREATE TABLE IF NOT EXISTS revisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
    content TEXT NOT NULL, saved_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL, program TEXT NOT NULL, lang TEXT NOT NULL,
    status TEXT NOT NULL, exit_code INTEGER, duration_ms REAL, verify TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_rev_doc ON revisions(doc_id, saved_at);
"""


def default_path():
    env = os.environ.get("DCS_DB")
    if env:
        return Path(env)
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "DataCommStudio" / "datacomm.db"


class Store:
    def __init__(self, path=None):
        self.path = Path(path) if path else default_path()
        self.persistent = True
        self._lock = threading.RLock()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(self.path), check_same_thread=False)
        except (OSError, sqlite3.Error):
            self.db = sqlite3.connect(":memory:", check_same_thread=False)
            self.persistent = False
        self.db.row_factory = sqlite3.Row
        with self._lock:
            self.db.execute("PRAGMA foreign_keys = ON")
            if self.persistent:
                self.db.execute("PRAGMA journal_mode = WAL")
            self.db.executescript(SCHEMA)
            self.db.commit()

    def close(self):
        with self._lock:
            self.db.close()

    # ------------------------------------------------------------------ docs
    def save_doc(self, kind, name, content, lang="", meta=None):
        """Insert or update a saved item. A revision is kept whenever the content actually changed."""
        now = time.time()
        meta_s = json.dumps(meta or {})
        with self._lock:
            row = self.db.execute("SELECT id, content FROM docs WHERE kind=? AND name=?", (kind, name)).fetchone()
            if row is None:
                cur = self.db.execute("INSERT INTO docs(kind,name,lang,content,meta,created_at,updated_at) "
                                      "VALUES(?,?,?,?,?,?,?)", (kind, name, lang, content, meta_s, now, now))
                doc_id = cur.lastrowid
                self._add_revision(doc_id, content, now)
            else:
                doc_id = row["id"]
                if row["content"] != content:
                    self._add_revision(doc_id, content, now)
                self.db.execute("UPDATE docs SET lang=?, content=?, meta=?, updated_at=? WHERE id=?",
                                (lang, content, meta_s, now, doc_id))
            self.db.commit()
        return doc_id

    def _add_revision(self, doc_id, content, ts):
        self.db.execute("INSERT INTO revisions(doc_id,content,saved_at) VALUES(?,?,?)", (doc_id, content, ts))
        self.db.execute("DELETE FROM revisions WHERE doc_id=? AND id NOT IN "
                        "(SELECT id FROM revisions WHERE doc_id=? ORDER BY id DESC LIMIT ?)", (doc_id, doc_id, REV_KEEP))

    def list_docs(self, kind):
        with self._lock:
            rows = self.db.execute("SELECT id,name,lang,updated_at,length(content) AS size FROM docs "
                                   "WHERE kind=? ORDER BY updated_at DESC", (kind,)).fetchall()
        return [dict(r) for r in rows]

    def get_doc(self, kind, name):
        with self._lock:
            r = self.db.execute("SELECT * FROM docs WHERE kind=? AND name=?", (kind, name)).fetchone()
        return self._doc(r)

    @staticmethod
    def _doc(r):
        if r is None:
            return None
        d = dict(r)
        d["meta"] = json.loads(d.get("meta") or "{}")
        return d

    def revisions(self, doc_id):
        with self._lock:
            rows = self.db.execute("SELECT id,saved_at,length(content) AS size FROM revisions "
                                   "WHERE doc_id=? ORDER BY id DESC", (doc_id,)).fetchall()
        return [dict(r) for r in rows]

    def get_revision(self, rev_id):
        with self._lock:
            r = self.db.execute("SELECT * FROM revisions WHERE id=?", (rev_id,)).fetchone()
        return dict(r) if r else None

    def delete_doc(self, kind, name):
        with self._lock:
            self.db.execute("DELETE FROM docs WHERE kind=? AND name=?", (kind, name))
            self.db.commit()

    def rename_doc(self, kind, old, new):
        with self._lock:
            if self.db.execute("SELECT 1 FROM docs WHERE kind=? AND name=?", (kind, new)).fetchone():
                return False
            self.db.execute("UPDATE docs SET name=? WHERE kind=? AND name=?", (new, kind, old))
            self.db.commit()
        return True

    # ------------------------------------------------------------------ runs
    def add_run(self, program, lang, status, exit_code=None, duration_ms=None, verify=""):
        with self._lock:
            self.db.execute("INSERT INTO runs(ts,program,lang,status,exit_code,duration_ms,verify) VALUES(?,?,?,?,?,?,?)",
                            (time.time(), program, lang, status, exit_code, duration_ms, verify))
            self.db.execute("DELETE FROM runs WHERE id NOT IN (SELECT id FROM runs ORDER BY id DESC LIMIT ?)", (RUN_KEEP,))
            self.db.commit()

    def recent_runs(self, limit=100):
        with self._lock:
            rows = self.db.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    def clear_runs(self):
        with self._lock:
            self.db.execute("DELETE FROM runs")
            self.db.commit()

    # -------------------------------------------------------------- settings
    def get(self, key, default=None):
        with self._lock:
            r = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if r is None:
            return default
        try:
            return json.loads(r["value"])
        except ValueError:
            return default

    def set(self, key, value):
        with self._lock:
            self.db.execute("INSERT INTO settings(key,value) VALUES(?,?) "
                            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))
            self.db.commit()

    # ---------------------------------------------------------- backup/restore
    def export_all(self):
        with self._lock:
            docs = [dict(r) for r in self.db.execute("SELECT kind,name,lang,content,meta,created_at,updated_at FROM docs")]
            runs = [dict(r) for r in self.db.execute("SELECT ts,program,lang,status,exit_code,duration_ms,verify FROM runs")]
            sets = {r["key"]: r["value"] for r in self.db.execute("SELECT key,value FROM settings")}
        return {"app": "DataCommStudio", "version": 1, "exported_at": time.time(),
                "docs": docs, "runs": runs, "settings": sets}

    def import_all(self, data):
        """Merge a backup into this database. Same-named docs are replaced (the old text stays as a revision)."""
        if not isinstance(data, dict) or data.get("app") != "DataCommStudio":
            raise ValueError("This is not a DataComm Studio backup file.")
        n = 0
        for d in data.get("docs", []):
            self.save_doc(d["kind"], d["name"], d["content"], d.get("lang", ""), json.loads(d.get("meta") or "{}"))
            n += 1
        with self._lock:
            for r in data.get("runs", []):
                self.db.execute("INSERT INTO runs(ts,program,lang,status,exit_code,duration_ms,verify) VALUES(?,?,?,?,?,?,?)",
                                (r["ts"], r["program"], r["lang"], r["status"], r.get("exit_code"),
                                 r.get("duration_ms"), r.get("verify", "")))
            for k, v in data.get("settings", {}).items():
                self.db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (k, v))
            self.db.commit()
        return n


_store = None


def get_store():
    global _store
    if _store is None:
        _store = Store()
    return _store


def set_store(s):
    global _store
    _store = s
