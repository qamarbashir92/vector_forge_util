"""Attribute Editor: bulk field changes (rename / type / order / delete) and
queued value operations (fill NULLs, replace, trim, case, IDs, area, X/Y)."""

from qgis.core import QgsVectorLayer
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core import attrs
from ..core.jobs import add_missing_fields, apply_changes, value_changes_job
from ..core.qgis_utils import field_definitions
from ..core.steps import copy_steps, refactor_steps
from .page_base import ToolPage

C_NAME, C_TYPE, C_LEN, C_PREC, C_DEL = range(5)
ROLE = Qt.ItemDataRole.UserRole


class AttributeEditorPage(ToolPage):
    TITLE = "Attribute Editor"
    RUN_ICON = "mActionSaveEdits.svg"
    DESCRIPTION = ("Rename, retype, reorder or delete fields, and queue value operations "
                   "(fill NULLs, find & replace, trim, case, auto-ID, area/length, X/Y). "
                   "Apply them in place or to a new layer.")
    OPERATION = "attributes"

    def build(self):
        self.queue = []
        self._defs = {}
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form)
        self.layer_cb.layerChanged.connect(self._load_fields)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        fbox = QGroupBox("Fields (edit name / type, tick Delete, reorder with ↑ ↓)")
        fl = QVBoxLayout(fbox)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Name", "Type", "Length", "Precision", "Delete"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        self.table.itemChanged.connect(lambda _i: self._refresh_field_choices())
        fl.addWidget(self.table, 1)
        brow = QHBoxLayout()
        for text, fn in (("↑", lambda: self._move(-1)), ("↓", lambda: self._move(1)),
                         ("Reset", self._load_fields)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            brow.addWidget(b)
        brow.addStretch(1)
        self.schema_lbl = QLabel()
        brow.addWidget(self.schema_lbl)
        fl.addLayout(brow)
        mid.addWidget(fbox, 3)

        obox = QGroupBox("Value operation")
        ol = QVBoxLayout(obox)
        self.op_cb = QComboBox()
        for key, label in attrs.OPERATIONS:
            self.op_cb.addItem(label.replace("&&", "&"), key)
        ol.addWidget(self.op_cb)
        self.op_stack = QStackedWidget()
        self._op_widgets = {}
        for key, _label in attrs.OPERATIONS:
            w = self._build_op(key)
            self._op_widgets[key] = w
            self.op_stack.addWidget(w)
        self.op_cb.currentIndexChanged.connect(
            lambda i: self.op_stack.setCurrentWidget(self._op_widgets[self.op_cb.itemData(i)]))
        ol.addWidget(self.op_stack)
        add = QPushButton("+ Queue operation")
        add.clicked.connect(self._queue_op)
        ol.addWidget(add)
        ol.addStretch(1)
        mid.addWidget(obox, 2)

        qbox = self.group("Queued operations (run top to bottom)")
        self.queue_list = QListWidget()
        self.queue_list.setMaximumHeight(110)
        qbox.addWidget(self.queue_list)
        qrow = QHBoxLayout()
        for text, fn in (("Remove", self._remove_op), ("Clear", self._clear_ops)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            qrow.addWidget(b)
        qrow.addStretch(1)
        self.inplace_rb = QRadioButton("Edit layer in place")
        self.new_rb = QRadioButton("Write a new layer")
        self.new_rb.setChecked(True)
        self.new_rb.toggled.connect(lambda on: self.output.setEnabled(on))
        qrow.addWidget(QLabel("Mode:"))
        qrow.addWidget(self.inplace_rb)
        qrow.addWidget(self.new_rb)
        qbox.addLayout(qrow)

        self.add_output("attrs_output")
        self.add_run("Apply", self.apply)

    # ---------------------------------------------------------- op widgets
    def _field_combo(self):
        cb = QComboBox()
        cb.setMinimumContentsLength(14)
        return cb

    def _build_op(self, key):
        w = QWidget()
        f = QFormLayout(w)
        f.setContentsMargins(0, 0, 0, 0)
        c = {}
        if key in attrs.TEXT_OPS:
            c["field"] = self._field_combo()
            f.addRow("Field:", c["field"])
        if key == attrs.FILL_NULL:
            c["value"] = QLineEdit()
            c["blank"] = QCheckBox("Also fill empty / blank text")
            f.addRow("Value:", c["value"])
            f.addRow("", c["blank"])
        elif key == attrs.REPLACE:
            c["find"], c["rep"] = QLineEdit(), QLineEdit()
            c["regex"], c["case"] = QCheckBox("Regular expression"), QCheckBox("Match case")
            f.addRow("Find:", c["find"])
            f.addRow("Replace with:", c["rep"])
            f.addRow("", c["regex"])
            f.addRow("", c["case"])
        elif key == attrs.TRIM:
            c["inner"] = QCheckBox("Also collapse double spaces inside")
            f.addRow("", c["inner"])
        elif key == attrs.CASE:
            c["mode"] = QComboBox()
            for m in ("upper", "lower", "title", "sentence"):
                c["mode"].addItem(m.title() + " case", m)
            f.addRow("Case:", c["mode"])
        elif key == attrs.AUTO_ID:
            c["field"] = QComboBox()
            c["field"].setEditable(True)
            c["field"].setEditText("id")
            c["start"], c["step"] = QSpinBox(), QSpinBox()
            c["start"].setRange(-10**9, 10**9)
            c["start"].setValue(1)
            c["step"].setRange(1, 10**6)
            c["step"].setValue(1)
            f.addRow("Field (new or existing):", c["field"])
            f.addRow("Start at:", c["start"])
            f.addRow("Step:", c["step"])
        elif key == attrs.MEASURE:
            c["what"] = QComboBox()
            for wv in ("area", "length", "perimeter"):
                c["what"].addItem(wv.title(), wv)
            c["unit"] = QComboBox()
            c["field_name"] = QLineEdit("area_m2")
            c["ell"] = QRadioButton("Ellipsoidal (true size)")
            c["plan"] = QRadioButton("Planar (in layer CRS)")
            c["ell"].setChecked(True)

            def _units(*_a, c=c):
                what = c["what"].currentData()
                c["unit"].blockSignals(True)
                c["unit"].clear()
                c["unit"].addItems(attrs.units_for("area" if what == "area" else "length"))
                c["unit"].blockSignals(False)
                _name()

            def _name(*_a, c=c):
                u = c["unit"].currentText().replace("²", "2")
                c["field_name"].setText(f"{c['what'].currentData()}_{u}")

            c["what"].currentIndexChanged.connect(_units)
            c["unit"].currentIndexChanged.connect(_name)
            _units()
            f.addRow("Measure:", c["what"])
            f.addRow("Unit:", c["unit"])
            f.addRow("Method:", c["ell"])
            f.addRow("", c["plan"])
            f.addRow("Field name:", c["field_name"])
        elif key == attrs.XY:
            c["x"], c["y"] = QLineEdit("x"), QLineEdit("y")
            c["wgs"] = QCheckBox("Longitude / latitude (WGS 84) instead of layer CRS")
            c["wgs"].toggled.connect(lambda on, c=c: (c["x"].setText("lon" if on else "x"),
                                                      c["y"].setText("lat" if on else "y")))
            f.addRow("X field:", c["x"])
            f.addRow("Y field:", c["y"])
            f.addRow("", c["wgs"])
        w.controls = c
        return w

    def _op_from_ui(self):
        key = self.op_cb.currentData()
        c = self._op_widgets[key].controls
        op = {"op": key}
        if key in attrs.TEXT_OPS:
            op["field"] = c["field"].currentText()
        if key == attrs.FILL_NULL:
            op["value"] = self._typed(op["field"], c["value"].text())
            op["blank_too"] = c["blank"].isChecked()
        elif key == attrs.REPLACE:
            op.update(find=c["find"].text(), replace=c["rep"].text(),
                      regex=c["regex"].isChecked(), case=c["case"].isChecked())
        elif key == attrs.TRIM:
            op["inner"] = c["inner"].isChecked()
        elif key == attrs.CASE:
            op["mode"] = c["mode"].currentData()
        elif key == attrs.AUTO_ID:
            op.update(field=c["field"].currentText().strip(), start=c["start"].value(),
                      step=c["step"].value())
        elif key == attrs.MEASURE:
            op.update(what=c["what"].currentData(), unit=c["unit"].currentText(),
                      field=c["field_name"].text().strip(),
                      method="ellipsoid" if c["ell"].isChecked() else "planar")
        elif key == attrs.XY:
            op.update(x_field=c["x"].text().strip(), y_field=c["y"].text().strip(),
                      wgs84=c["wgs"].isChecked())
        return op

    def _typed(self, field, text):
        """Convert a typed value to the target field's type."""
        row = next((r for r in self.rows() if r.name == field and not r.delete), None)
        key = row.type_key if row else "Text"
        try:
            if key in ("Integer", "Integer64"):
                return int(text)
            if key == "Decimal":
                return float(text)
            if key == "Boolean":
                return text.strip().lower() in ("1", "true", "yes", "y")
        except ValueError:
            pass
        return text

    # ----------------------------------------------------------- fields grid
    def _load_fields(self, *_):
        layer = self.layer_cb.current_layer()
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        self._defs = field_definitions(layer) if layer is not None else {}
        for r in attrs.rows_from_defs(self._defs):
            self._append_row(r)
        self.table.blockSignals(False)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(C_NAME, max(self.table.columnWidth(C_NAME), 160))
        self._refresh_field_choices()

    def _append_row(self, r: attrs.FieldRow):
        i = self.table.rowCount()
        self.table.insertRow(i)
        name = QTableWidgetItem(r.name)
        name.setData(ROLE, r.source)
        name.setToolTip(f"Original name: {r.source}")
        self.table.setItem(i, C_NAME, name)
        tcb = QComboBox()
        tcb.addItems(list(attrs.FIELD_TYPES))
        tcb.setCurrentText(r.type_key)
        tcb.currentIndexChanged.connect(lambda _i: self._refresh_field_choices())
        self.table.setCellWidget(i, C_TYPE, tcb)
        for col, val in ((C_LEN, r.length), (C_PREC, r.precision)):
            sp = QSpinBox()
            sp.setRange(0, 100000)
            sp.setValue(val)
            sp.valueChanged.connect(lambda _v: self._refresh_field_choices())
            self.table.setCellWidget(i, col, sp)
        d = QTableWidgetItem()
        d.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled)
        d.setCheckState(Qt.CheckState.Checked if r.delete else Qt.CheckState.Unchecked)
        self.table.setItem(i, C_DEL, d)

    def rows(self):
        out = []
        for i in range(self.table.rowCount()):
            name = self.table.item(i, C_NAME)
            if name is None:
                continue
            out.append(attrs.FieldRow(
                name.data(ROLE), name.text(), self.table.cellWidget(i, C_TYPE).currentText(),
                self.table.cellWidget(i, C_LEN).value(),
                self.table.cellWidget(i, C_PREC).value(),
                self.table.item(i, C_DEL).checkState() == Qt.CheckState.Checked))
        return out

    def _move(self, delta):
        i = self.table.currentRow()
        j = i + delta
        if i < 0 or not 0 <= j < self.table.rowCount():
            return
        rows = self.rows()
        rows[i], rows[j] = rows[j], rows[i]
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        for r in rows:
            self._append_row(r)
        self.table.blockSignals(False)
        self.table.selectRow(j)
        self._refresh_field_choices()

    def _kept_names(self):
        return [r.name for r in self.rows() if not r.delete]

    def _refresh_field_choices(self):
        names = self._kept_names()
        for key, w in self._op_widgets.items():
            cb = w.controls.get("field")
            if cb is None:
                continue
            cur = cb.currentText()
            cb.blockSignals(True)
            cb.clear()
            cb.addItems(names)
            if cur in names or cb.isEditable():
                cb.setEditText(cur) if cb.isEditable() else cb.setCurrentText(cur)
            cb.blockSignals(False)
        changed = bool(self._defs) and attrs.schema_changed(self.rows(), self._defs)
        self.schema_lbl.setText("<span style='color:#d4932c'>Field changes pending "
                                "(needs a new layer)</span>" if changed else "")

    # ---------------------------------------------------------------- queue
    def _queue_op(self):
        op = self._op_from_ui()
        existing = self._kept_names() + [n for n, _k in attrs.new_fields(
            self.queue, self._kept_names())]
        err = attrs.validate_op(op, existing)
        if err:
            self.dlg.show_error(self.TITLE, err)
            return
        self.queue.append(op)
        self.queue_list.addItem(f"{len(self.queue)}. {attrs.describe(op)}")

    def _remove_op(self):
        i = self.queue_list.currentRow()
        if i < 0:
            return
        self.queue.pop(i)
        self._redraw_queue()

    def _clear_ops(self):
        self.queue = []
        self._redraw_queue()

    def _redraw_queue(self):
        self.queue_list.clear()
        for i, op in enumerate(self.queue, 1):
            self.queue_list.addItem(f"{i}. {attrs.describe(op)}")

    # ---------------------------------------------------------------- apply
    def apply(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        rows = self.rows()
        schema = attrs.schema_changed(rows, self._defs)
        ops = list(self.queue)
        if not schema and not ops:
            self.dlg.show_error(self.TITLE, "Nothing to do: change a field or queue an "
                                "operation first.")
            return
        geom_ops = [o for o in ops if o["op"] in (attrs.MEASURE, attrs.XY)]
        if geom_ops and not layer.isSpatial():
            self.dlg.show_error(self.TITLE, "Area / length / X-Y need a layer with geometry.")
            return
        if self.inplace_rb.isChecked():
            if schema:
                self.dlg.show_error(self.TITLE, "Renaming, retyping, reordering or deleting "
                                    "fields needs 'Write a new layer'. Choose that mode, or "
                                    "press Reset to undo the field changes.")
                return
            self._apply_in_place(layer, ops)
            return
        ext = "." + (self.output.path().rsplit(".", 1)[-1].lower()
                     if self.output.path() else "gpkg")
        errs = attrs.validate_schema(rows, ext) if schema else []
        if errs:
            self.dlg.show_error(self.TITLE, "Please fix:\n\n• " + "\n• ".join(errs))
            return
        out = self.resolve_output(f"{layer.name()}_edited")
        if not out:
            return
        name = self.output_name(out, f"{layer.name()}_edited")
        sel = self.selected(self.sel_chk)
        steps = refactor_steps(layer, sel, attrs.refactor_mapping(rows), out) if schema \
            else copy_steps(layer, sel, out)
        temp = self.output.is_temp()

        def _after_copy(_res):
            if not ops:
                self.dlg.handle_output(out, name, force=temp)
                return
            target = QgsVectorLayer(out, name, "ogr")
            if not target.isValid():
                self.dlg.show_error(self.TITLE, f"Could not open the new layer {out}.")
                return
            self._run_ops(target, ops, False,
                          lambda: self.dlg.handle_output(out, name, force=temp))

        self.dlg.run_steps(steps, "Writing fields", self.OPERATION,
                           {"layer": layer.name(), "output": out, "schema": schema,
                            "ops": [attrs.describe(o) for o in ops]},
                           on_success=_after_copy)

    def _apply_in_place(self, layer, ops):
        if layer.isEditable():
            self.dlg.show_error(self.TITLE, f"'{layer.name()}' is in edit mode. Save or "
                                "discard its edits first.")
            return
        prov = layer.dataProvider()
        caps = prov.capabilities()
        from qgis.core import QgsVectorDataProvider
        change = getattr(QgsVectorDataProvider, "ChangeAttributeValues", None)
        addf = getattr(QgsVectorDataProvider, "AddAttributes", None)
        if change is not None and not (caps & change):
            self.dlg.show_error(self.TITLE, f"'{layer.name()}' cannot be edited "
                                "(read-only format). Use 'Write a new layer'.")
            return
        new = attrs.new_fields(ops, layer.fields().names())
        if new and addf is not None and not (caps & addf):
            self.dlg.show_error(self.TITLE, f"'{layer.name()}' cannot get new fields. "
                                "Use 'Write a new layer'.")
            return
        scope = f"{layer.selectedFeatureCount():,} selected" if self.selected(self.sel_chk) \
            else "all"
        if not self.dlg.ask("Edit in place",
                            f"Apply {len(ops)} operation(s) to {scope} feature(s) of "
                            f"'{layer.name()}'?\n\nThis writes to the data source directly "
                            "and cannot be undone."):
            return
        try:
            add_missing_fields(layer, new)
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error(self.TITLE, str(exc))
            return
        self._run_ops(layer, ops, self.selected(self.sel_chk), self._load_fields)

    def _run_ops(self, layer, ops, selected_only, then):
        try:
            add_missing_fields(layer, attrs.new_fields(ops, layer.fields().names()))
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error(self.TITLE, str(exc))
            return
        fn = value_changes_job(layer, ops, selected_only)

        def _apply(changes):
            if changes is None:
                return
            n = apply_changes(layer, changes)
            self.dlg.notify(f"Updated {n:,} feature(s) in '{layer.name()}'.", "Success")
            then()

        self.dlg.run_callable(fn, "Calculating values", self.OPERATION,
                              {"layer": layer.name(), "ops": [attrs.describe(o) for o in ops]},
                              on_success=_apply)
