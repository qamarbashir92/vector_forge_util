"""Tab 2 - SQL (QGIS Virtual Layers / SpatiaLite SQL).

The query editor has line numbers, SQL colours, font zoom, undo/redo,
comment toggle, copy, clear and a Run (preview) button.

Preview and Run & Export execute the selected text if there is a selection,
otherwise the whole editor content.
"""

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QKeySequence
from qgis.PyQt.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

try:  # Qt6 / QGIS 4
    from qgis.PyQt.QtGui import QShortcut
except ImportError:  # Qt5 / QGIS 3
    from qgis.PyQt.QtWidgets import QShortcut

from . import style
from ..core import sql_helpers
from ..core.processor import JobError, build_virtual_layer, preview_job, sql_export_steps
from .code_editor import CodeEditor
from .widgets import ROLE_ID, LayerCheckList, OutputPathWidget

DEFAULT_SQL = "-- Tick layers on the left; they are available as tables by their alias.\n"


class SqlTab(QWidget):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self._aliases = {}  # layer id -> alias
        self._vlayer = None  # keep virtual layer alive while tasks run
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        split = QSplitter(Qt.Orientation.Horizontal)

        # -------- left: layers
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(QLabel("<b>Layers</b> (alias ← name)"))
        self.layer_list = LayerCheckList()
        self.layer_list.setToolTip("Tick layers to use in the query. Double-click to "
                                   "insert the table alias.")
        self.layer_list.itemDoubleClicked.connect(
            lambda it: self._insert(sql_helpers.quote_identifier(
                self._aliases.get(it.data(ROLE_ID), ""))))
        ll.addWidget(self.layer_list, 1)
        split.addWidget(left)

        # -------- right: editor
        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        snip = QHBoxLayout()
        snip.addWidget(QLabel("Insert:"))
        for kind in sql_helpers.SNIPPET_KINDS:
            b = QPushButton(kind)
            b.clicked.connect(lambda _c=False, k=kind: self._insert_snippet(k))
            snip.addWidget(b)
        snip.addStretch(1)
        rl.addLayout(snip)

        rl.addLayout(self._build_editor_toolbar())
        size = self.dlg.db.get_setting("sql_font_size", "")
        self.editor = CodeEditor(font_size=int(size) if str(size).isdigit() else None)
        self.editor.setPlainText(self.dlg.db.get_setting("sql_last", DEFAULT_SQL))
        self.editor.setPlaceholderText("SELECT * FROM my_layer WHERE ...")
        self.editor.fontSizeChanged.connect(self._on_font_size)
        self.editor.cursorInfoChanged.connect(self._on_cursor_info)
        self.editor.undoAvailable.connect(self.undo_btn.setEnabled)
        self.editor.redoAvailable.connect(self.redo_btn.setEnabled)
        rl.addWidget(self.editor, 1)
        status = QHBoxLayout()
        self.scope_lbl = QLabel()
        self.pos_lbl = QLabel()
        self.pos_lbl.setStyleSheet("color:#666")
        status.addWidget(self.scope_lbl, 1)
        status.addWidget(self.pos_lbl)
        rl.addLayout(status)
        self.editor.selectionChanged.connect(self._update_scope)
        self._update_scope()
        self._on_font_size(self.editor.font_size(), save=False)
        self._on_cursor_info(1, 1, 0)
        for keys in ("Ctrl+Return", "Ctrl+Enter", "F5"):
            sc = QShortcut(QKeySequence(keys), self.editor)
            sc.activated.connect(self.preview)
        split.addWidget(right)
        split.setStretchFactor(1, 3)
        root.addWidget(split, 2)

        # -------- preview
        pv = QHBoxLayout()
        self.sample_spin = QSpinBox()
        self.sample_spin.setRange(1, 10000)
        self.sample_spin.setValue(50)
        self.count_lbl = QLabel("")
        pv.addWidget(QLabel("Preview sample rows:"))
        pv.addWidget(self.sample_spin)
        pv.addWidget(self.count_lbl, 1)
        root.addLayout(pv)
        self.result_table = QTableWidget(0, 0)
        self.result_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.result_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Interactive)
        root.addWidget(self.result_table, 1)

        # -------- export
        ex = QHBoxLayout()
        self.output = OutputPathWidget(self.dlg.db, "sql_output")
        self.run_btn = QPushButton("Run && Export")
        self.run_btn.setToolTip("Run the selected text, or the whole query if nothing "
                                "is selected, and save the result")
        style.set_role(self.run_btn, "primary", "mActionFileSave.svg")
        self.run_btn.clicked.connect(self.run_export)
        ex.addWidget(self.output, 1)
        ex.addWidget(self.run_btn)
        root.addLayout(ex)

    def _build_editor_toolbar(self):
        bar = QHBoxLayout()
        bar.setSpacing(4)

        def btn(text, tip, slot, width=None):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(slot)
            if width:
                b.setFixedWidth(width)
            bar.addWidget(b)
            return b

        def sep():
            line = QFrame()
            line.setFrameShape(QFrame.Shape.VLine)
            line.setFrameShadow(QFrame.Shadow.Sunken)
            bar.addWidget(line)

        self.preview_btn = btn("▶ Run", "Run the selected text, or the whole query if "
                               "nothing is selected, and preview the result "
                               "(Ctrl+Enter or F5)", self.preview)
        style.set_role(self.preview_btn, "secondary")
        sep()
        self.undo_btn = btn("↶", "Undo (Ctrl+Z)", lambda: self.editor.undo(), 30)
        self.redo_btn = btn("↷", "Redo (Ctrl+Y)", lambda: self.editor.redo(), 30)
        self.undo_btn.setEnabled(False)
        self.redo_btn.setEnabled(False)
        btn("--", "Comment / uncomment the current or selected lines (Ctrl+/)",
            lambda: (self.editor.toggle_comment(), self.editor.setFocus()), 30)
        btn("Copy", "Copy the whole query to the clipboard", self._copy_all)
        self.clear_btn = btn("Clear", "Clear the editor (Ctrl+Z to undo)",
                             lambda: self.editor.clear_text())
        sep()
        self.font_down_btn = btn("A−", "Smaller font (Ctrl+- or Ctrl+wheel)",
                                 lambda: self.editor.zoom(-1), 34)
        self.font_lbl = QLabel()
        self.font_lbl.setMinimumWidth(34)
        self.font_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bar.addWidget(self.font_lbl)
        self.font_up_btn = btn("A+", "Larger font (Ctrl++ or Ctrl+wheel)",
                               lambda: self.editor.zoom(1), 34)
        bar.addStretch(1)
        return bar

    def _on_font_size(self, size, save=True):
        self.font_lbl.setText(f"{size} pt")
        self.font_down_btn.setEnabled(size > 7)
        self.font_up_btn.setEnabled(size < 32)
        if save:
            self.dlg.db.set_setting("sql_font_size", str(size))

    def _on_cursor_info(self, line, col, selected):
        text = f"Ln {line}, Col {col}"
        if selected:
            text += f"  ({selected} selected)"
        self.pos_lbl.setText(text + f"  |  {self.editor.blockCount()} lines")

    def _copy_all(self):
        QApplication.clipboard().setText(self.editor.toPlainText())
        self.dlg.notify("Query copied to the clipboard.", "Info")

    # ---------------------------------------------------------------- layers
    def set_layers(self, layers):
        aliases = sql_helpers.assign_aliases([lyr.name() for lyr in layers])
        self._aliases = {lyr.id(): a for lyr, a in zip(layers, aliases)}
        labels = [f"{a}  ←  {lyr.name()}" for lyr, a in zip(layers, aliases)]
        self.layer_list.set_layers(layers, labels)

    def _sources(self):
        return [(self._aliases[lyr.id()], lyr) for lyr in self.layer_list.checked_layers()
                if lyr.id() in self._aliases]

    # ---------------------------------------------------------------- editor
    def _insert(self, text):
        self.editor.insertPlainText(text)
        self.editor.setFocus()

    def _insert_snippet(self, kind):
        srcs = self._sources()
        a = srcs[0][0] if srcs else "layer_a"
        b = srcs[1][0] if len(srcs) > 1 else a
        names = srcs[0][1].fields().names() if srcs else []
        text = sql_helpers.snippet(kind, a, b, group_field=names[0] if names else "field")
        cur = self.editor.toPlainText().strip()
        if not cur or cur == DEFAULT_SQL.strip():
            self.editor.setPlainText(text)
        else:
            self._insert("\n\n" + text)

    def _update_scope(self):
        if self.editor.textCursor().hasSelection():
            self.scope_lbl.setText("<i>Will run: <b>selected text</b></i>")
        else:
            self.scope_lbl.setText("<i>Will run: <b>whole query</b> "
                                   "(select text to run only part of it)</i>")

    def query_to_run(self) -> str:
        """Selected text if any, otherwise the whole editor content."""
        cur = self.editor.textCursor()
        if cur.hasSelection():
            # QTextCursor.selectedText() uses U+2029 / U+2028 as line separators
            return cur.selectedText().replace(" ", "\n").replace(" ", "\n")
        return self.editor.toPlainText()

    # ------------------------------------------------------------------- run
    def _make_vlayer(self, sql, name="vf_sql_result"):
        self.dlg.db.set_setting("sql_last", self.editor.toPlainText())
        return build_virtual_layer(self._sources(), sql, name)

    def preview(self):
        if self.dlg.is_busy():
            return
        sql = self.query_to_run()
        self.dlg.loader_start("Running SQL preview", "Preparing virtual layer...")
        try:
            vl = self._make_vlayer(sql)
        except JobError as exc:
            self.dlg.loader_stop()
            self.dlg.show_error("SQL Preview", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self.dlg.loader_stop()
            self.dlg.show_error("SQL Preview", f"Unexpected error: {exc}")
            return
        self._vlayer = vl
        self.dlg.run_callable(
            preview_job(vl, self.sample_spin.value()), "Running SQL preview",
            "sql_preview", {"sql": sql},
            on_success=self._show_preview, keep_loader=True,
            on_finally=lambda: setattr(self, "_vlayer", None))

    def _show_preview(self, data):
        if not data:
            return
        fields, rows = data["fields"], data["rows"]
        self.result_table.clear()
        self.result_table.setColumnCount(len(fields))
        self.result_table.setHorizontalHeaderLabels(fields)
        self.result_table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, v in enumerate(values):
                txt = "NULL" if v is None or (hasattr(v, "isNull") and v.isNull()) else str(v)
                self.result_table.setItem(r, c, QTableWidgetItem(txt))
        self.result_table.resizeColumnsToContents()
        self.count_lbl.setText(f"<b>{data['count']}</b> row(s) total — showing {len(rows)}")

    def run_export(self):
        if self.dlg.is_busy():
            return
        out = self.output.path()
        name = os.path.splitext(os.path.basename(out))[0] or "sql_result"
        sql = self.query_to_run()
        self.dlg.loader_start("Running SQL & export", "Preparing virtual layer...")
        try:
            vl = self._make_vlayer(sql, name)
            steps = sql_export_steps(vl, out)
        except JobError as exc:
            self.dlg.loader_stop()
            self.dlg.show_error("Run & Export", str(exc))
            return
        except Exception as exc:  # noqa: BLE001
            self.dlg.loader_stop()
            self.dlg.show_error("Run & Export", f"Unexpected error: {exc}")
            return
        self.output.remember()
        self._vlayer = vl

        def _done(_res):
            self._vlayer = None
            self.dlg.handle_output(out, name)

        self.dlg.run_steps(steps, "Running SQL & export", "sql_export",
                           {"sql": sql, "output": out},
                           on_success=_done, keep_loader=True,
                           on_finally=lambda: setattr(self, "_vlayer", None))
