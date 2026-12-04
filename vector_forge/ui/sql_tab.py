"""Tab 2 - Spatial SQL & Query Builder (QGIS Virtual Layers / SpatiaLite SQL)."""

import os

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QFontDatabase
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core import sql_helpers
from ..core.processor import JobError, build_virtual_layer, preview_job, sql_export_steps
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
        self.layer_list.checkedChanged.connect(self._refresh_filter_fields)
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

        self.editor = QPlainTextEdit()
        self.editor.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.editor.setPlainText(self.dlg.db.get_setting("sql_last", DEFAULT_SQL))
        self.editor.setPlaceholderText("SELECT * FROM my_layer WHERE ...")
        rl.addWidget(self.editor, 1)

        fbox = QGroupBox("Filter helper (adds a WHERE condition)")
        fl = QHBoxLayout(fbox)
        self.f_layer = QComboBox()
        self.f_layer.currentIndexChanged.connect(self._refresh_field_combo)
        self.f_field = QComboBox()
        self.f_op = QComboBox()
        self.f_op.addItems(sql_helpers.FILTER_OPERATORS)
        self.f_value = QLineEdit()
        self.f_value.setPlaceholderText("value (comma separated for IN)")
        add = QPushButton("Add WHERE")
        add.clicked.connect(self._add_filter)
        for w in (self.f_layer, self.f_field, self.f_op):
            fl.addWidget(w)
        fl.addWidget(self.f_value, 1)
        fl.addWidget(add)
        rl.addWidget(fbox)
        split.addWidget(right)
        split.setStretchFactor(1, 3)
        root.addWidget(split, 2)

        # -------- preview
        pv = QHBoxLayout()
        self.preview_btn = QPushButton("Preview")
        self.preview_btn.clicked.connect(self.preview)
        self.sample_spin = QSpinBox()
        self.sample_spin.setRange(1, 10000)
        self.sample_spin.setValue(50)
        self.count_lbl = QLabel("")
        pv.addWidget(self.preview_btn)
        pv.addWidget(QLabel("Sample rows:"))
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
        self.run_btn.setMinimumHeight(30)
        self.run_btn.clicked.connect(self.run_export)
        ex.addWidget(self.output, 1)
        ex.addWidget(self.run_btn)
        root.addLayout(ex)

    # ---------------------------------------------------------------- layers
    def set_layers(self, layers):
        aliases = sql_helpers.assign_aliases([lyr.name() for lyr in layers])
        self._aliases = {lyr.id(): a for lyr, a in zip(layers, aliases)}
        labels = [f"{a}  ←  {lyr.name()}" for lyr, a in zip(layers, aliases)]
        self.layer_list.set_layers(layers, labels)

    def _sources(self):
        return [(self._aliases[lyr.id()], lyr) for lyr in self.layer_list.checked_layers()
                if lyr.id() in self._aliases]

    def _refresh_filter_fields(self):
        current = self.f_layer.currentData()
        self.f_layer.blockSignals(True)
        self.f_layer.clear()
        for alias, lyr in self._sources():
            self.f_layer.addItem(alias, lyr.id())
        idx = self.f_layer.findData(current)
        self.f_layer.setCurrentIndex(idx if idx >= 0 else 0)
        self.f_layer.blockSignals(False)
        self._refresh_field_combo()

    def _refresh_field_combo(self):
        from qgis.core import QgsProject
        self.f_field.clear()
        lyr = QgsProject.instance().mapLayer(self.f_layer.currentData() or "")
        if lyr is not None:
            self.f_field.addItems(lyr.fields().names())

    # ---------------------------------------------------------------- editor
    def _insert(self, text):
        self.editor.insertPlainText(text)
        self.editor.setFocus()

    def _insert_snippet(self, kind):
        srcs = self._sources()
        a = srcs[0][0] if srcs else "layer_a"
        b = srcs[1][0] if len(srcs) > 1 else a
        group = self.f_field.currentText() or "field"
        text = sql_helpers.snippet(kind, a, b, group_field=group)
        cur = self.editor.toPlainText().strip()
        if not cur or cur == DEFAULT_SQL.strip():
            self.editor.setPlainText(text)
        else:
            self._insert("\n" + text)

    def _add_filter(self):
        field = self.f_field.currentText()
        if not field:
            self.dlg.notify("Tick a layer and choose a field first.", "Warning")
            return
        try:
            cond = sql_helpers.build_filter(field, self.f_op.currentText(), self.f_value.text())
        except ValueError as exc:
            self.dlg.notify(str(exc), "Warning")
            return
        sql = self.editor.toPlainText()
        if not sql_helpers.strip_sql(sql) or sql.strip() == DEFAULT_SQL.strip():
            alias = sql_helpers.quote_identifier(self.f_layer.currentText())
            sql = f"SELECT * FROM {alias}"
        self.editor.setPlainText(sql_helpers.append_where(sql, cond))

    # ------------------------------------------------------------------- run
    def _make_vlayer(self, name="vf_sql_result"):
        sql = self.editor.toPlainText()
        self.dlg.db.set_setting("sql_last", sql)
        return build_virtual_layer(self._sources(), sql, name)

    def preview(self):
        if self.dlg.is_busy():
            return
        self.dlg.loader_start("Running SQL preview", "Preparing virtual layer...")
        try:
            vl = self._make_vlayer()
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
            "sql_preview", {"sql": self.editor.toPlainText()},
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
        self.dlg.loader_start("Running SQL & export", "Preparing virtual layer...")
        try:
            vl = self._make_vlayer(name)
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
                           {"sql": self.editor.toPlainText(), "output": out},
                           on_success=_done, keep_loader=True,
                           on_finally=lambda: setattr(self, "_vlayer", None))
