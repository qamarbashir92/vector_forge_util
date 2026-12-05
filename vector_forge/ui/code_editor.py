"""SQL code editor: line numbers, current-line highlight, syntax colours,
font zoom, comment toggle and auto-indent (built on QPlainTextEdit)."""

import re

from qgis.PyQt.QtCore import QRect, QRegularExpression, QSize, Qt, pyqtSignal
from qgis.PyQt.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextFormat,
)
from qgis.PyQt.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from ..core.sql_helpers import SQL_KEYWORDS, toggle_sql_comment

MIN_FONT_SIZE = 7
MAX_FONT_SIZE = 32

# Light editor theme, set explicitly so text stays readable with a dark QGIS theme.
EDITOR_BG = "#ffffff"
EDITOR_TEXT = "#1f1f1f"
CURRENT_LINE_BG = "#fff8dc"
GUTTER_BG = "#f0f0f0"
KEYWORD_COLOR = "#0033b3"   # SELECT, FROM, WHERE ...
FUNCTION_COLOR = "#7a3e9d"  # ST_Area(, count( ...
TABLE_COLOR = "#b35900"     # table names and alias prefixes
COLUMN_COLOR = "#00627a"    # column / field names
OPERATOR_COLOR = "#c2185b"  # * = < > + - / ||
NUMBER_COLOR = "#1750eb"
STRING_COLOR = "#067d17"
COMMENT_COLOR = "#8c8c8c"


def _fmt(color, bold=False, italic=False):
    f = QTextCharFormat()
    f.setForeground(QColor(color))
    if bold:
        f.setFontWeight(QFont.Weight.Bold)
    f.setFontItalic(italic)
    return f


class SqlHighlighter(QSyntaxHighlighter):
    """Colours keywords, functions, table names, columns, operators (incl. *),
    numbers, strings and comments."""

    def __init__(self, document):
        super().__init__(document)
        kw = "|".join(sorted(SQL_KEYWORDS, key=len, reverse=True))
        ci = QRegularExpression.PatternOption.CaseInsensitiveOption
        table = _fmt(TABLE_COLOR, bold=True)
        # (regex, format, capture group); later rules override earlier ones
        self._rules = [
            # every other word: column / field names
            (QRegularExpression(r"\b[A-Za-z_]\w*\b"), _fmt(COLUMN_COLOR), 0),
            (QRegularExpression(r'"(?:[^"]|"")*"'), _fmt(COLUMN_COLOR), 0),
            # table alias prefix: the "p" in p.geometry
            (QRegularExpression(r'(?:\b\w+|"(?:[^"]|"")*")(?=\.)'), _fmt(TABLE_COLOR), 0),
            # functions before keywords so IN (, EXISTS (, CAST ( stay keywords
            (QRegularExpression(r"\b\w+(?=\s*\()"), _fmt(FUNCTION_COLOR), 0),
            (QRegularExpression(rf"\b(?:{kw})\b", ci), _fmt(KEYWORD_COLOR, bold=True), 0),
            (QRegularExpression(r"\b\d+(?:\.\d+)?\b"), _fmt(NUMBER_COLOR), 0),
            # table names after FROM / JOIN / INTO / UPDATE
            (QRegularExpression(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+("(?:[^"]|"")*"|\w+)', ci),
             table, 1),
            # *, comparison and arithmetic operators
            (QRegularExpression(r"\*|<>|[!<>=]=?|\|\||[+\-/%]"),
             _fmt(OPERATOR_COLOR, bold=True), 0),
            (QRegularExpression(r"'(?:[^']|'')*'"), _fmt(STRING_COLOR), 0),
            (QRegularExpression(r"--[^\n]*"), _fmt(COMMENT_COLOR, italic=True), 0),
        ]
        self._comment = _fmt(COMMENT_COLOR, italic=True)
        self._c_start = QRegularExpression(r"/\*")
        self._c_end = QRegularExpression(r"\*/")

    def highlightBlock(self, text):
        for rx, fmt, group in self._rules:
            it = rx.globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(group), m.capturedLength(group), fmt)
        # multi-line /* ... */ comments
        self.setCurrentBlockState(0)
        start = 0
        if self.previousBlockState() != 1:
            m = self._c_start.match(text)
            start = m.capturedStart() if m.hasMatch() else -1
        while start >= 0:
            m = self._c_end.match(text, start)
            if m.hasMatch():
                length = m.capturedEnd() - start
            else:
                self.setCurrentBlockState(1)
                length = len(text) - start
            self.setFormat(start, length, self._comment)
            m = self._c_start.match(text, start + length)
            start = m.capturedStart() if m.hasMatch() else -1


class _LineNumberArea(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_line_numbers(event)


class CodeEditor(QPlainTextEdit):
    fontSizeChanged = pyqtSignal(int)
    cursorInfoChanged = pyqtSignal(int, int, int)  # line, column, selected chars

    def __init__(self, parent=None, font_size=None):
        super().__init__(parent)
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        if font_size:
            font.setPointSize(int(font_size))
        self.setFont(font)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setStyleSheet(
            f"QPlainTextEdit {{ background-color: {EDITOR_BG}; color: {EDITOR_TEXT}; "
            "selection-background-color: #add6ff; selection-color: #000000; }")
        self._gutter = _LineNumberArea(self)
        self.highlighter = SqlHighlighter(self.document())
        self.blockCountChanged.connect(self._update_gutter_width)
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_current_line)
        self.cursorPositionChanged.connect(self._emit_cursor_info)
        self.selectionChanged.connect(self._emit_cursor_info)
        self._update_gutter_width()
        self._highlight_current_line()

    # ------------------------------------------------------------- font size
    def font_size(self) -> int:
        return self.font().pointSize()

    def set_font_size(self, size: int):
        size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, int(size)))
        if size == self.font_size():
            return
        f = self.font()
        f.setPointSize(size)
        self.setFont(f)
        self._apply_tab_width()
        self._update_gutter_width()
        self.fontSizeChanged.emit(size)

    def zoom(self, step: int):
        self.set_font_size(self.font_size() + step)

    def setFont(self, font):  # noqa: N802 (Qt name)
        super().setFont(font)
        self._apply_tab_width()

    def _apply_tab_width(self):
        self.setTabStopDistance(4 * self.fontMetrics().horizontalAdvance(" "))

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            dy = event.angleDelta().y()
            if dy:
                self.zoom(1 if dy > 0 else -1)
            event.accept()
            return
        super().wheelEvent(event)

    # ----------------------------------------------------------- line numbers
    def line_number_width(self) -> int:
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 10 + self.fontMetrics().horizontalAdvance("9") * digits

    def _update_gutter_width(self, *_):
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)

    def _update_gutter(self, rect, dy):
        if dy:
            self._gutter.scroll(0, dy)
        else:
            self._gutter.update(0, rect.y(), self._gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self._update_gutter_width()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cr = self.contentsRect()
        self._gutter.setGeometry(QRect(cr.left(), cr.top(),
                                       self.line_number_width(), cr.height()))

    def paint_line_numbers(self, event):
        painter = QPainter(self._gutter)
        painter.fillRect(event.rect(), QColor(GUTTER_BG))
        current = self.textCursor().blockNumber()
        block = self.firstVisibleBlock()
        num = block.blockNumber()
        top = round(self.blockBoundingGeometry(block)
                    .translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        h = self.fontMetrics().height()
        w = self._gutter.width() - 5
        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(QColor("#000000" if num == current else "#999999"))
                painter.drawText(0, top, w, h, Qt.AlignmentFlag.AlignRight, str(num + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            num += 1
        painter.end()

    def _highlight_current_line(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor(CURRENT_LINE_BG))
        sel.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        self.setExtraSelections([sel])
        self._gutter.update()

    def _emit_cursor_info(self):
        cur = self.textCursor()
        self.cursorInfoChanged.emit(cur.blockNumber() + 1, cur.positionInBlock() + 1,
                                    abs(cur.selectionEnd() - cur.selectionStart()))

    # --------------------------------------------------------------- editing
    def clear_text(self):
        """Clear everything as one undoable step (Ctrl+Z brings it back)."""
        cur = self.textCursor()
        cur.select(QTextCursor.SelectionType.Document)
        cur.removeSelectedText()
        self.setTextCursor(cur)
        self.setFocus()

    def toggle_comment(self):
        """Add or remove ``-- `` on the current line or the selected lines."""
        cur = self.textCursor()
        doc = self.document()
        first = doc.findBlock(cur.selectionStart()).blockNumber()
        last_pos = cur.selectionEnd()
        if cur.hasSelection() and last_pos > cur.selectionStart():
            last_block = doc.findBlock(last_pos)
            if last_block.position() == last_pos:  # selection ends at line start
                last_pos -= 1
        last = doc.findBlock(last_pos).blockNumber()
        lines = [doc.findBlockByNumber(i).text() for i in range(first, last + 1)]
        new_lines = toggle_sql_comment(lines)
        start = doc.findBlockByNumber(first).position()
        end_block = doc.findBlockByNumber(last)
        edit = QTextCursor(doc)
        edit.beginEditBlock()
        edit.setPosition(start)
        edit.setPosition(end_block.position() + len(end_block.text()),
                         QTextCursor.MoveMode.KeepAnchor)
        edit.insertText("\n".join(new_lines))
        edit.endEditBlock()
        sel = QTextCursor(doc)
        sel.setPosition(start)
        sel.setPosition(start + len("\n".join(new_lines)), QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(sel)

    def keyPressEvent(self, event):
        key, mods = event.key(), event.modifiers()
        if key == Qt.Key.Key_Slash and mods & Qt.KeyboardModifier.ControlModifier:
            self.toggle_comment()
            return
        if mods & Qt.KeyboardModifier.ControlModifier and key in (Qt.Key.Key_Plus,
                                                                  Qt.Key.Key_Equal):
            self.zoom(1)
            return
        if mods & Qt.KeyboardModifier.ControlModifier and key == Qt.Key.Key_Minus:
            self.zoom(-1)
            return
        if key == Qt.Key.Key_Tab and not self.textCursor().hasSelection():
            self.insertPlainText("    ")
            return
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                mods & Qt.KeyboardModifier.ControlModifier):
            indent = re.match(r"[ \t]*", self.textCursor().block().text()).group(0)
            super().keyPressEvent(event)
            if indent:
                self.insertPlainText(indent)
            return
        super().keyPressEvent(event)
