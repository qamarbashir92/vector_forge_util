"""Statistics: per-field summary and group-by tables, export to CSV / Excel."""

import os

from qgis.core import QgsCoordinateTransformContext, QgsVectorFileWriter
from qgis.gui import QgsFieldComboBox
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..core import stats
from ..core.jobs import field_values_job
from .page_base import ToolPage, add_features, fill_table, make_table, memory_layer
from .widgets import FieldCheckList

GROUP_STATS = ("sum", "mean", "min", "max", "median", "stddev", "unique", "filled")


class StatsPage(ToolPage):
    TITLE = "Statistics"
    DESCRIPTION = ("Summary statistics per field (count, NULLs, unique, min, max, mean, sum, "
                   "std dev), or a group-by table. Export the result to CSV or Excel.")
    OPERATION = "statistics"

    def build(self):
        self.headers, self.rows = [], []
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form)
        self.group_cb = QgsFieldComboBox()
        self.group_cb.setAllowEmptyFieldName(True)
        self.group_cb.setToolTip("Optional: one row per value of this field")
        form.addRow("Group by:", self.group_cb)
        self.layer_cb.layerChanged.connect(self._on_layer)
        self.group_cb.fieldChanged.connect(self._update_mode)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        fbox = QGroupBox("Fields")
        fl = QVBoxLayout(fbox)
        self.fields = FieldCheckList()
        fl.addWidget(self.fields, 1)
        frow = QHBoxLayout()
        for text, st in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=st: self.fields.set_all(s))
            frow.addWidget(b)
        frow.addStretch(1)
        fl.addLayout(frow)
        self.stat_box = QWidget()
        sg = QGridLayout(self.stat_box)
        sg.setContentsMargins(0, 0, 0, 0)
        sg.addWidget(QLabel("Group statistics:"), 0, 0, 1, 4)
        self.stat_chk = {}
        for i, s in enumerate(GROUP_STATS):
            cb = QCheckBox(s)
            cb.setChecked(s in ("sum", "mean"))
            self.stat_chk[s] = cb
            sg.addWidget(cb, 1 + i // 4, i % 4)
        fl.addWidget(self.stat_box)
        mid.addWidget(fbox, 1)

        rbox = QGroupBox("Result")
        rl = QVBoxLayout(rbox)
        self.info_lbl = QLabel("")
        rl.addWidget(self.info_lbl)
        self.table = make_table(stats.TABLE_HEADERS, select_rows=False)
        rl.addWidget(self.table, 1)
        erow = QHBoxLayout()
        self.copy_btn = QPushButton("Copy")
        self.copy_btn.clicked.connect(self.copy)
        self.csv_btn = QPushButton("Export CSV / Excel...")
        self.csv_btn.clicked.connect(self.export)
        for b in (self.copy_btn, self.csv_btn):
            b.setEnabled(False)
            erow.addWidget(b)
        erow.addStretch(1)
        rl.addLayout(erow)
        mid.addWidget(rbox, 3)
        self.footer.addStretch(1)
        self.add_run("Calculate", self.calculate)
        self._update_mode()

    def _on_layer(self, layer):
        self.group_cb.setLayer(layer)
        self.group_cb.setField("")
        names = layer.fields().names() if layer else []
        self.fields.set_fields(names, checked=names, keep=False)

    def _update_mode(self, *_):
        self.stat_box.setVisible(bool(self.group_cb.currentField()))

    def calculate(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        fields = self.fields.checked()
        group = self.group_cb.currentField()
        if group in fields and group:
            fields = [f for f in fields if f != group]
        if not fields and not group:
            self.dlg.show_error(self.TITLE, "Tick at least one field.")
            return
        want = ([group] if group else []) + fields
        sts = [s for s, cb in self.stat_chk.items() if cb.isChecked()]
        if group and fields and not sts:
            self.dlg.show_error(self.TITLE, "Tick at least one group statistic.")
            return
        fn = field_values_job(layer, want, self.selected(self.sel_chk))
        self._name = layer.name()

        def _done(rows):
            if rows is None:
                return
            if group:
                self.headers, self.rows = stats.grouped_table(rows, [group], fields, sts)
            else:
                cols = {f: [r[i] for r in rows] for i, f in enumerate(fields)}
                self.headers, self.rows = stats.TABLE_HEADERS, stats.table(cols, fields)
            self.table.setColumnCount(len(self.headers))
            self.table.setHorizontalHeaderLabels(self.headers)
            fill_table(self.table, [[stats.fmt(v) for v in r] for r in self.rows])
            self.info_lbl.setText(f"{len(rows):,} feature(s) · {len(self.rows):,} row(s)")
            self.copy_btn.setEnabled(True)
            self.csv_btn.setEnabled(True)

        self.dlg.run_callable(fn, "Calculating statistics", self.OPERATION,
                              {"layer": layer.name(), "fields": fields, "group": group},
                              on_success=_done)

    def copy(self):
        lines = ["\t".join(self.headers)]
        lines += ["\t".join("" if v is None else str(v) for v in r) for r in self.rows]
        QApplication.clipboard().setText("\n".join(lines))
        self.dlg.notify("Statistics copied to the clipboard.", "Info", 3)

    def export(self):
        start = os.path.join(self.db.get_setting("last_dir", "") or os.path.expanduser("~"),
                             f"{self._name}_statistics.csv")
        path, flt = QFileDialog.getSaveFileName(self, "Export statistics", start,
                                                "CSV (*.csv);;Excel (*.xlsx)")
        if not path:
            return
        xlsx = "xlsx" in flt.lower() or path.lower().endswith(".xlsx")
        ext = ".xlsx" if xlsx else ".csv"
        if not path.lower().endswith(ext):
            path += ext
        try:
            if xlsx:
                self._write_xlsx(path)
            else:
                import csv
                with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                    w = csv.writer(fh)
                    w.writerow(self.headers)
                    w.writerows(self.rows)
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error(self.TITLE, f"Could not write {path}: {exc}")
            return
        self.db.set_setting("last_dir", os.path.dirname(path))
        self.dlg.notify(f"Statistics saved: {path}", "Success")

    def _write_xlsx(self, path):
        def kind(i):
            vals = [r[i] for r in self.rows if r[i] is not None]
            if vals and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                            for v in vals):
                return "double"
            return "string"

        names = [h.replace(" ", "_") for h in self.headers]
        lyr = memory_layer("statistics", "None", None,
                           [(n, kind(i)) for i, n in enumerate(names)])
        add_features(lyr, [(None, [v if not isinstance(v, (list, tuple)) else str(v)
                                   for v in r]) for r in self.rows])
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "XLSX"
        opts.fileEncoding = "UTF-8"
        res = QgsVectorFileWriter.writeAsVectorFormatV3(
            lyr, path, QgsCoordinateTransformContext(), opts)
        err = res[0] if isinstance(res, tuple) else res
        no_error = getattr(QgsVectorFileWriter, "NoError", 0)
        try:
            from qgis.core import QgsVectorFileWriter as W
            no_error = getattr(getattr(W, "WriterError", W), "NoError", no_error)
        except Exception:  # noqa: BLE001
            pass
        if err != no_error and err != 0:
            raise RuntimeError(res[1] if isinstance(res, tuple) and len(res) > 1 else str(err))
