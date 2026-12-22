"""Code editor widget: line numbers, current-line highlight, C/Python syntax colouring, auto-indent."""
import re
from PyQt6.QtCore import Qt, QRect, QSize
from PyQt6.QtGui import (QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextFormat, QTextCursor,
                         QFontDatabase)
from PyQt6.QtWidgets import QPlainTextEdit, QWidget, QTextEdit

from . import theme as T

C_KW = ("auto break case char const continue default do double else enum extern float for goto if inline int long "
        "register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while "
        "bool true false NULL").split()
C_TYPES = "uint8_t uint16_t uint32_t uint64_t int8_t int16_t int32_t int64_t size_t FILE ssize_t".split()
PY_KW = ("False None True and as assert async await break class continue def del elif else except finally for from "
         "global if import in is lambda nonlocal not or pass raise return try while with yield").split()
PY_BUILTIN = "print range len int str float list dict set tuple bytes bytearray sum min max abs open enumerate zip map".split()


def _fmt(color, bold=False, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(700)
    f.setFontItalic(italic)
    return f


class Highlighter(QSyntaxHighlighter):
    def __init__(self, doc, lang="c"):
        super().__init__(doc)
        self.set_language(lang, rehighlight=False)

    def set_language(self, lang, rehighlight=True):
        self.lang = lang
        kws, types = (C_KW, C_TYPES) if lang == "c" else (PY_KW, PY_BUILTIN)
        self.rules = [
            (re.compile(r"\b\d+(\.\d+)?([eE][+-]?\d+)?[uUlLfF]*\b|\b0[xX][0-9a-fA-F]+[uUlL]*\b|\b0[bB][01]+\b"), _fmt("#c2410c")),
            (re.compile(r"\b(" + "|".join(kws) + r")\b"), _fmt("#6d4fe0", bold=True)),
            (re.compile(r"\b(" + "|".join(types) + r")\b"), _fmt("#0e8fb3")),
            (re.compile(r"\b[A-Za-z_]\w*(?=\()"), _fmt("#2358d6")),
        ]
        if lang == "c":
            self.rules.append((re.compile(r"^\s*#\s*\w+"), _fmt("#c0357f")))
            self.rules.append((re.compile(r"<[\w./]+>"), _fmt("#0f8a5f")))
        else:
            self.rules.append((re.compile(r"^\s*@\w+"), _fmt(T.PINK)))
        self.str_re = re.compile(r"\"(\\.|[^\"\\])*\"|'(\\.|[^'\\])*'")
        self.str_fmt = _fmt("#0f8a5f")
        self.com_fmt = _fmt("#8793ab", italic=True)
        self.line_com = re.compile(r"//.*" if lang == "c" else r"#.*")
        if rehighlight:
            self.rehighlight()

    def highlightBlock(self, text):
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)
        for m in self.str_re.finditer(text):
            self.setFormat(m.start(), m.end() - m.start(), self.str_fmt)
        if self.lang == "c":
            self._block_comments(text)
        for m in self.line_com.finditer(text):
            # ignore a '#' or '//' that sits inside a string literal
            if not any(s.start() < m.start() < s.end() for s in self.str_re.finditer(text)):
                self.setFormat(m.start(), len(text) - m.start(), self.com_fmt)

    def _block_comments(self, text):
        self.setCurrentBlockState(0)
        start = 0 if self.previousBlockState() == 1 else (text.find("/*") if "/*" in text else -1)
        while start >= 0:
            end = text.find("*/", start + (2 if self.previousBlockState() != 1 or start else 0))
            if end == -1:
                self.setCurrentBlockState(1)
                n = len(text) - start
            else:
                n = end - start + 2
            self.setFormat(start, n, self.com_fmt)
            start = text.find("/*", start + n)


class _Gutter(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def sizeHint(self):
        return QSize(self.ed.gutter_width(), 0)

    def paintEvent(self, e):
        self.ed.paint_gutter(e)


class CodeEditor(QPlainTextEdit):
    def __init__(self, lang="c"):
        super().__init__()
        self.lang = lang
        f = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        for name in ("Cascadia Code", "Consolas", "JetBrains Mono", "DejaVu Sans Mono"):
            if name in QFontDatabase.families():
                f = QFont(name)
                break
        f.setPointSize(11)
        self.setFont(f)
        self.setStyleSheet("QPlainTextEdit { background: #ffffff; border: none; border-radius: 0; padding: 4px; "
                           "selection-background-color: #bcd2ff; selection-color: #1b2640; }")
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.base_size = 11
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.hl = Highlighter(self.document(), lang)
        self.gutter = _Gutter(self)
        self.diag = {}          # line number (1-based) -> 'error' | 'warning'
        self.blockCountChanged.connect(self._update_margin)
        self.updateRequest.connect(self._scroll_gutter)
        self.cursorPositionChanged.connect(self._refresh_extra)
        self._update_margin()
        self._refresh_extra()

    def set_language(self, lang):
        self.lang = lang
        self.hl.set_language(lang)

    # ----------------------------------------------------------------- gutter
    def gutter_width(self):
        return 16 + self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))

    def _update_margin(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)

    def _scroll_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_margin()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, e):
        p = QPainter(self.gutter)
        p.fillRect(e.rect(), QColor("#f6f8fd"))
        p.setPen(QColor("#e3e9f4"))
        p.drawLine(self.gutter.width() - 1, e.rect().top(), self.gutter.width() - 1, e.rect().bottom())
        cur = self.textCursor().blockNumber()
        block = self.firstVisibleBlock()
        n = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        w = self.gutter.width()
        while block.isValid() and top <= e.rect().bottom():
            if block.isVisible() and bottom >= e.rect().top():
                sev = self.diag.get(n + 1)
                if sev:
                    p.setBrush(QColor(T.BAD if sev == "error" else T.WARN))
                    p.setPen(Qt.PenStyle.NoPen)
                    p.drawEllipse(4, top + (bottom - top) // 2 - 3, 6, 6)
                p.setPen(QColor(T.ACCENT if n == cur else "#a4afc5"))
                f = p.font()
                f.setBold(n == cur)
                p.setFont(f)
                p.drawText(0, top, w - 8, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(n + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            n += 1

    # ---------------------------------------------------------- highlighting
    def set_diagnostics(self, diags):
        self.diag = {}
        for d in diags:
            if self.diag.get(d["line"]) != "error":
                self.diag[d["line"]] = "error" if d["sev"] == "error" else "warning"
        self.gutter.update()
        self._refresh_extra()

    def _refresh_extra(self):
        sels = []
        s = QTextEdit.ExtraSelection()
        s.format.setBackground(QColor("#f1f6ff"))
        s.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        s.cursor = self.textCursor()
        s.cursor.clearSelection()
        sels.append(s)
        for pos in self._bracket_match():
            b = QTextEdit.ExtraSelection()
            b.format.setBackground(QColor(47, 107, 255, 50))
            b.format.setFontWeight(700)
            b.cursor = QTextCursor(self.document())
            b.cursor.setPosition(pos)
            b.cursor.setPosition(pos + 1, QTextCursor.MoveMode.KeepAnchor)
            sels.append(b)
        for line, sev in self.diag.items():
            blk = self.document().findBlockByLineNumber(line - 1)
            if not blk.isValid():
                continue
            e = QTextEdit.ExtraSelection()
            c = QColor(T.BAD if sev == "error" else T.WARN)
            c.setAlpha(45)
            e.format.setBackground(c)
            e.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            e.cursor = QTextCursor(blk)
            sels.append(e)
        self.setExtraSelections(sels)
        self.gutter.update()

    # ------------------------------------------------------ bracket matching
    PAIRS = {"(": ")", "[": "]", "{": "}"}
    CLOSERS = {v: k for k, v in PAIRS.items()}

    def _bracket_match(self):
        doc = self.document()
        text = doc.toPlainText()
        pos = self.textCursor().position()
        for at in (pos, pos - 1):
            if 0 <= at < len(text):
                ch = text[at]
                if ch in self.PAIRS:
                    other, step, depth = self.PAIRS[ch], 1, 0
                elif ch in self.CLOSERS:
                    other, step, depth = self.CLOSERS[ch], -1, 0
                else:
                    continue
                i = at
                limit = 20000
                while 0 <= i < len(text) and limit:
                    c = text[i]
                    if c == ch:
                        depth += 1
                    elif c == other:
                        depth -= 1
                        if depth == 0:
                            return [at, i]
                    i += step
                    limit -= 1
                return []
        return []

    def cursor_info(self):
        c = self.textCursor()
        return c.blockNumber() + 1, c.positionInBlock() + 1, self.blockCount()

    # ---------------------------------------------------------------- zoom
    def zoom(self, delta):
        size = max(8, min(26, self.font().pointSize() + delta)) if delta else self.base_size
        f = self.font()
        f.setPointSize(size)
        self.setFont(f)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self._update_margin()
        self.gutter.update()

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
        else:
            super().wheelEvent(e)

    def goto_line(self, line, col=1):
        blk = self.document().findBlockByLineNumber(max(0, line - 1))
        if blk.isValid():
            c = QTextCursor(blk)
            c.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, max(0, col - 1))
            self.setTextCursor(c)
            self.centerCursor()
            self.setFocus()

    # --------------------------------------------------------------- editing
    def keyPressEvent(self, e):
        k = e.key()
        cur = self.textCursor()
        if k == Qt.Key.Key_Tab and not cur.hasSelection():
            cur.insertText("    ")
            return
        if k == Qt.Key.Key_Backtab or (k == Qt.Key.Key_Tab and cur.hasSelection()):
            self._indent_selection(k == Qt.Key.Key_Backtab)
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            line = cur.block().text()
            before = line[:cur.positionInBlock()]
            indent = re.match(r"\s*", line).group(0)
            extra = ""
            stripped = before.rstrip()
            if (self.lang == "c" and stripped.endswith("{")) or (self.lang == "py" and stripped.endswith(":")):
                extra = "    "
            after = line[cur.positionInBlock():].lstrip()
            cur.insertText("\n" + indent + extra)
            if self.lang == "c" and stripped.endswith("{") and after.startswith("}"):
                pos = cur.position()
                cur.insertText("\n" + indent)
                cur.setPosition(pos)
                self.setTextCursor(cur)
            return
        if k == Qt.Key.Key_BraceRight and self.lang == "c":
            line = cur.block().text()[:cur.positionInBlock()]
            if line.strip() == "" and line.endswith("    "):
                cur.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, 4)
                cur.removeSelectedText()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier and k in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom(1)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier and k == Qt.Key.Key_Minus:
            self.zoom(-1)
            return
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier and k == Qt.Key.Key_0:
            self.zoom(0)
            return
        if k == Qt.Key.Key_Slash and e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self._toggle_comment()
            return
        super().keyPressEvent(e)

    def _selected_blocks(self):
        c = self.textCursor()
        a, b = sorted((c.selectionStart(), c.selectionEnd()))
        d = self.document()
        first = d.findBlock(a).blockNumber()
        last = d.findBlock(max(a, b - 1) if b > a else b).blockNumber()
        return first, last

    def _indent_selection(self, back):
        first, last = self._selected_blocks()
        c = self.textCursor()
        c.beginEditBlock()
        for n in range(first, last + 1):
            blk = self.document().findBlockByNumber(n)
            cc = QTextCursor(blk)
            if back:
                t = blk.text()
                k = min(4, len(t) - len(t.lstrip(" ")))
                cc.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, k)
                cc.removeSelectedText()
            else:
                cc.insertText("    ")
        c.endEditBlock()

    def _toggle_comment(self):
        mark = "// " if self.lang == "c" else "# "
        first, last = self._selected_blocks()
        blocks = [self.document().findBlockByNumber(n) for n in range(first, last + 1)]
        all_c = all(b.text().lstrip().startswith(mark.strip()) for b in blocks if b.text().strip())
        c = self.textCursor()
        c.beginEditBlock()
        for b in blocks:
            t = b.text()
            if not t.strip():
                continue
            cc = QTextCursor(b)
            ind = len(t) - len(t.lstrip())
            cc.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, ind)
            if all_c:
                n = len(mark) if t.lstrip().startswith(mark) else len(mark.strip())
                cc.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor, n)
                cc.removeSelectedText()
            else:
                cc.insertText(mark)
        c.endEditBlock()
