"""Dialog that lists saved items (networks, programs) with their version history."""
import time

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QLabel,
                             QMessageBox)

from ..store import get_store


def when(ts):
    return time.strftime("%d %b %Y  %H:%M", time.localtime(ts))


class LibraryDialog(QDialog):
    """Pick a saved item and, optionally, an older version of it. After exec(): .name and .content are set."""

    def __init__(self, parent, kind, title):
        super().__init__(parent)
        self.kind = kind
        self.store = get_store()
        self.name = None
        self.content = None
        self.setWindowTitle(title)
        self.resize(640, 400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        head = QLabel(f"Saved in: {self.store.path}" if self.store.persistent else
                      "Saved data folder is not writable - items are kept only until you close the program.")
        head.setObjectName("muted")
        head.setWordWrap(True)
        lay.addWidget(head)
        row = QHBoxLayout()
        left, right = QVBoxLayout(), QVBoxLayout()
        left.addWidget(QLabel("Saved items"))
        self.items = QListWidget()
        self.items.currentItemChanged.connect(self._fill_versions)
        self.items.itemDoubleClicked.connect(lambda *_: self._open())
        left.addWidget(self.items, 1)
        right.addWidget(QLabel("Versions (newest first)"))
        self.versions = QListWidget()
        self.versions.itemDoubleClicked.connect(lambda *_: self._open())
        right.addWidget(self.versions, 1)
        row.addLayout(left, 1)
        row.addLayout(right, 1)
        lay.addLayout(row, 1)
        btns = QHBoxLayout()
        self.b_open = QPushButton("Open")
        self.b_open.setObjectName("accent")
        self.b_open.clicked.connect(self._open)
        self.b_del = QPushButton("Delete")
        self.b_del.setObjectName("stop")
        self.b_del.clicked.connect(self._delete)
        close = QPushButton("Close")
        close.clicked.connect(self.reject)
        btns.addWidget(self.b_del)
        btns.addStretch(1)
        btns.addWidget(close)
        btns.addWidget(self.b_open)
        lay.addLayout(btns)
        self._reload()

    def _reload(self):
        self.items.clear()
        for d in self.store.list_docs(self.kind):
            it = QListWidgetItem(f"{d['name']}\n{when(d['updated_at'])}  ·  {d['size'] / 1024:.1f} KB")
            it.setData(Qt.ItemDataRole.UserRole, d)
            self.items.addItem(it)
        empty = self.items.count() == 0
        self.b_open.setEnabled(not empty)
        self.b_del.setEnabled(not empty)
        if empty:
            self.versions.clear()
            self.versions.addItem("Nothing saved yet.")
        else:
            self.items.setCurrentRow(0)

    def _fill_versions(self, cur, _prev=None):
        self.versions.clear()
        if cur is None:
            return
        d = cur.data(Qt.ItemDataRole.UserRole)
        for i, r in enumerate(self.store.revisions(d["id"])):
            it = QListWidgetItem(("Latest  ·  " if i == 0 else "") + when(r["saved_at"]))
            it.setData(Qt.ItemDataRole.UserRole, r["id"])
            self.versions.addItem(it)
        self.versions.setCurrentRow(0)

    def _open(self):
        cur = self.items.currentItem()
        if cur is None:
            return
        d = cur.data(Qt.ItemDataRole.UserRole)
        v = self.versions.currentItem()
        rev = self.store.get_revision(v.data(Qt.ItemDataRole.UserRole)) if v and v.data(Qt.ItemDataRole.UserRole) else None
        self.name = d["name"]
        self.content = rev["content"] if rev else self.store.get_doc(self.kind, d["name"])["content"]
        self.accept()

    def _delete(self):
        cur = self.items.currentItem()
        if cur is None:
            return
        name = cur.data(Qt.ItemDataRole.UserRole)["name"]
        if QMessageBox.question(self, "Delete", f"Delete “{name}” and all its versions?") == QMessageBox.StandardButton.Yes:
            self.store.delete_doc(self.kind, name)
            self._reload()
