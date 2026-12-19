"""Health Check: find and fix common data problems in a layer."""

from qgis.gui import QgsFieldComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QTableWidgetItem,
)

from . import style
from ..core import health
from ..core.jobs import health_scan_job
from ..core.steps import health_fix_steps
from .page_base import STATUS_COLORS, STATUS_ICONS, ToolPage, make_table, save_csv

CHECK_BOXES = (
    (health.INVALID, "Invalid geometry"),
    (health.EMPTY, "Null / empty"),
    (health.DUP_GEOM, "Duplicate geometry"),
    (health.MULTIPART, "Single / multi"),
    (health.CRS, "CRS sanity"),
    (health.NULL_FIELDS, "Empty fields"),
)
FIXABLE = {health.INVALID, health.EMPTY, health.DUP_GEOM, health.MULTIPART,
           health.NULL_FIELDS}


class HealthPage(ToolPage):
    TITLE = "Health Check"
    RUN_ICON = "mIconSuccess.svg"
    DESCRIPTION = ("Scan a layer for invalid, empty or duplicate geometries, CRS problems "
                   "and empty fields, then fix them in one click. Fixes write a new layer; "
                   "the source is never changed.")
    OPERATION = "health"

    def build(self):
        self.report = None
        self._report_layer_id = None
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form)
        self.key_cb = QgsFieldComboBox()
        self.key_cb.setAllowEmptyFieldName(True)
        self.key_cb.setToolTip("Optional: report values used more than once in this field")
        form.addRow("Unique key field:", self.key_cb)
        self.layer_cb.layerChanged.connect(self._on_layer)

        opts = self.group("Checks", QHBoxLayout())
        self.check_boxes = {}
        for key, label in CHECK_BOXES:
            cb = QCheckBox(label)
            cb.setChecked(True)
            self.check_boxes[key] = cb
            opts.addWidget(cb)
        opts.addStretch(1)
        self.scan_btn = QPushButton("Scan")
        style.set_role(self.scan_btn, "secondary", "search.svg",
                       "Check the layer with the ticked checks")
        self.scan_btn.clicked.connect(self.scan)
        opts.addWidget(self.scan_btn)

        res = self.group("Result", stretch=1)
        self.summary_lbl = self._label("Press <b>Scan</b> to check the layer.")
        res.addWidget(self.summary_lbl)
        self.table = make_table(["Check", "Count", "Status", "Action"], stretch_last=False)
        self.table.horizontalHeader().setStretchLastSection(False)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.cellDoubleClicked.connect(lambda *_: self.select_problems(zoom=True))
        res.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.sel_btn = QPushButton("Select problem features")
        self.sel_btn.clicked.connect(lambda: self.select_problems(False))
        self.zoom_btn = QPushButton("Zoom to")
        self.zoom_btn.clicked.connect(lambda: self.select_problems(True))
        self.csv_btn = QPushButton("Export report...")
        self.csv_btn.clicked.connect(self.export_report)
        for b in (self.sel_btn, self.zoom_btn, self.csv_btn):
            row.addWidget(b)
        row.addStretch(1)
        res.addLayout(row)

        self.add_output("health_output", label="Fixed layer:")
        self.add_run("Fix all", self.fix_all)
        self._update_buttons()

    @staticmethod
    def _label(text):
        from qgis.PyQt.QtWidgets import QLabel
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        return lbl

    def _on_layer(self, layer):
        self.key_cb.setLayer(layer)
        self.key_cb.setField("")
        self._clear()

    def _clear(self):
        self.report = None
        self.table.setRowCount(0)
        self.summary_lbl.setText("Press <b>Scan</b> to check the layer.")
        self._update_buttons()

    # ---------------------------------------------------------------- scan
    def scan(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        checks = {k for k, cb in self.check_boxes.items() if cb.isChecked()}
        key = self.key_cb.currentField()
        if key:
            checks.add(health.DUP_KEY)
        if not checks:
            self.dlg.show_error(self.TITLE, "Tick at least one check.")
            return
        fn = health_scan_job(layer, self.selected(self.sel_chk), key, checks)
        self._report_layer_id = layer.id()
        self.dlg.run_callable(fn, f"Checking {layer.name()}", self.OPERATION,
                              {"layer": layer.name(), "checks": sorted(checks)},
                              on_success=self._show_report)

    def _show_report(self, report):
        if report is None:
            return
        self.report = report
        self.table.setRowCount(len(report.rows))
        for r, row in enumerate(report.rows):
            name = QTableWidgetItem(row.label)
            name.setData(Qt.ItemDataRole.UserRole, row.key)
            self.table.setItem(r, 0, name)
            cnt = QTableWidgetItem("—" if row.count is None else f"{row.count:,}")
            cnt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.table.setItem(r, 1, cnt)
            st = QTableWidgetItem(f"{STATUS_ICONS.get(row.status, '')} {row.message}")
            st.setForeground(_color(STATUS_COLORS.get(row.status, "#000")))
            st.setToolTip(row.message)
            self.table.setItem(r, 2, st)
            if row.action:
                b = QPushButton(row.action)
                style.set_role(b, "secondary")
                b.clicked.connect(lambda _c=False, k=row.key: self.row_action(k))
                self.table.setCellWidget(r, 3, b)
            elif row.key == health.CRS and row.status in (health.WARN, health.ERROR):
                b = QPushButton("Info")
                style.set_role(b, "normal")
                b.clicked.connect(self._crs_info)
                self.table.setCellWidget(r, 3, b)
        self.table.resizeColumnsToContents()
        self.table.setColumnWidth(2, max(self.table.columnWidth(2), 360))
        probs = report.problems()
        n = report.feature_count
        if probs:
            self.summary_lbl.setText(
                f"<b>{report.layer_name}</b>: {n:,} feature(s) checked, "
                f"<span style='color:#d4932c'><b>{len(probs)} problem(s)</b></span> found.")
        else:
            self.summary_lbl.setText(
                f"<b>{report.layer_name}</b>: {n:,} feature(s) checked, "
                f"<span style='color:#5cb85c'><b>no problems found</b></span>.")
        self._update_buttons()

    def _update_buttons(self):
        row = self._current_row()
        has_fids = bool(row and row.fids)
        self.sel_btn.setEnabled(has_fids)
        self.zoom_btn.setEnabled(has_fids)
        self.csv_btn.setEnabled(self.report is not None)
        fixable = bool(self.report) and any(r.key in FIXABLE and r.action
                                            for r in self.report.rows)
        self.run_btn.setEnabled(fixable) if self.run_btn else None

    def _current_row(self):
        if self.report is None:
            return None
        r = self.table.currentRow()
        if r < 0:
            return None
        key = self.table.item(r, 0).data(Qt.ItemDataRole.UserRole)
        return self.report.row(key)

    def _scanned_layer(self):
        layer = self.project_layer(self._report_layer_id)
        if layer is None:
            self.dlg.show_error(self.TITLE, "The scanned layer is no longer in the project.")
        return layer

    def select_problems(self, zoom=False):
        row = self._current_row()
        layer = self._scanned_layer()
        if row and row.fids and layer is not None:
            self.select_features(layer, row.fids, zoom)

    def _crs_info(self):
        row = self.report.row(health.CRS) if self.report else None
        QMessageBox.information(
            self, "VectorForge — CRS",
            (row.message if row else "") + "\n\nIf the layer CRS is wrong, set the right one "
            "in Layer Properties > Source (this only relabels the data). Use Reproject only "
            "when the CRS is right and you need other coordinates.")

    # ----------------------------------------------------------------- fix
    def row_action(self, key):
        if key == health.DUP_KEY:
            self.table.selectRow(next(i for i in range(self.table.rowCount())
                                      if self.table.item(i, 0).data(
                                          Qt.ItemDataRole.UserRole) == key))
            self.select_problems(zoom=False)
            return
        self._fix([key])

    def fix_all(self):
        if not self.report:
            return
        keys = [r.key for r in self.report.rows if r.key in FIXABLE and r.action]
        if keys:
            self._fix(keys)

    def _fix(self, keys):
        if self.busy() or not self.report:
            return
        layer = self._scanned_layer()
        if layer is None:
            return
        out = self.resolve_output(f"{layer.name()}_fixed")
        if not out:
            return
        drop = self.report.row(health.NULL_FIELDS).extra \
            if self.report.row(health.NULL_FIELDS) else []
        steps = health_fix_steps(layer, self.selected(self.sel_chk), keys, drop, out,
                                 self.db.temp_path)
        labels = ", ".join(health.CHECK_LABELS[k].lower() for k in keys)
        self.run_steps(steps, f"Fixing {layer.name()}",
                       {"layer": layer.name(), "fixes": keys}, out,
                       self.output_name(out, f"{layer.name()}_fixed"),
                       on_success=lambda _r: self.dlg.notify(
                           f"Fixed: {labels}. Scan the new layer to confirm.", "Success"))

    def export_report(self):
        if not self.report:
            return
        path = save_csv(self, self.db, self.report.as_csv_rows(),
                        f"{self.report.layer_name}_health.csv")
        if path:
            self.dlg.notify(f"Report saved: {path}", "Success")


def _color(hex_color):
    from qgis.PyQt.QtGui import QBrush, QColor
    return QBrush(QColor(hex_color))
