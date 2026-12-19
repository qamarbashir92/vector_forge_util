"""Coords → Points: paste or load coordinates (decimal, DMS, UTM, projected) and
create a point layer."""

import os

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
)
from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QBrush, QColor
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core import coords
from ..core.paths import safe_file_name
from ..core.steps import save_step
from .page_base import ToolPage, add_features, make_table, memory_layer

EXAMPLE = ("# One point per line, for example:\n"
           "33.6844, 73.0479 Islamabad\n"
           "31°32'59\"N 74°20'37\"E Lahore\n"
           "43S 312345 3723456 site A\n"
           "# or a table with a header: name,lat,lon")


class CoordsPage(ToolPage):
    TITLE = "Coords → Points"
    RUN_ICON = "mActionCapturePoint.svg"
    DESCRIPTION = ("Paste coordinates (decimal degrees, DMS, UTM or projected X Y) or load a "
                   "text/CSV file, check the preview, and create a point layer.")
    OPERATION = "coords"

    def build(self):
        self.result = coords.ParseResult()
        top = QHBoxLayout()
        self.body.addLayout(top, 1)
        ibox = QGroupBox("Coordinates")
        il = QVBoxLayout(ibox)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(EXAMPLE)
        il.addWidget(self.text, 1)
        lrow = QHBoxLayout()
        load = QPushButton("Load file...")
        load.clicked.connect(self.load_file)
        clear = QPushButton("Clear")
        clear.clicked.connect(self.text.clear)
        lrow.addWidget(load)
        lrow.addWidget(clear)
        lrow.addStretch(1)
        il.addLayout(lrow)
        top.addWidget(ibox, 1)

        obox = QGroupBox("How to read them")
        of = QFormLayout(obox)
        self.mode_cb = QComboBox()
        for k, label in coords.MODES:
            self.mode_cb.addItem(label, k)
        of.addRow("Format:", self.mode_cb)
        self.order_cb = QComboBox()
        for k, label in coords.ORDERS:
            self.order_cb.addItem(label, k)
        of.addRow("Order:", self.order_cb)
        self.crs_w = QgsProjectionSelectionWidget()
        self.crs_w.setCrs(QgsProject.instance().crs())
        of.addRow("CRS (projected):", self.crs_w)
        hint = QLabel("UTM band letters follow MGRS: C–M south, N–X north (e.g. 43S is "
                      "north of the equator).")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#666")
        of.addRow("", hint)
        top.addWidget(obox, 1)

        pbox = self.group("Preview", stretch=1)
        self.summary_lbl = QLabel("")
        pbox.addWidget(self.summary_lbl)
        self.table = make_table(["Line", "X / Lon", "Y / Lat", "CRS", "Note"])
        pbox.addWidget(self.table, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.parse)
        self.text.textChanged.connect(self._timer.start)
        self.mode_cb.currentIndexChanged.connect(self.parse)
        self.order_cb.currentIndexChanged.connect(self.parse)
        self.mode_cb.currentIndexChanged.connect(
            lambda _i: self.crs_w.setEnabled(self.mode_cb.currentData() == "projected"))
        self.crs_w.setEnabled(False)
        self.crs_w.crsChanged.connect(lambda _c: self.parse())

        self.add_output("coords_output")
        self.add_run("Create points", self.create)

    def load_file(self):
        start = self.db.get_setting("last_dir", "") or os.path.expanduser("~")
        path, _f = QFileDialog.getOpenFileName(self, "Load coordinates", start,
                                               "Text / CSV (*.txt *.csv *.tsv);;All (*.*)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8-sig", errors="replace") as fh:
                data = fh.read()
        except OSError as exc:
            self.dlg.show_error(self.TITLE, str(exc))
            return
        if len(data) > 20_000_000:
            self.dlg.show_error(self.TITLE, "File is too large for this tool (20 MB max). "
                                "Use Layer > Add Delimited Text Layer instead.")
            return
        self.text.setPlainText(data)
        self.db.set_setting("last_dir", os.path.dirname(path))

    def parse(self):
        self.result = coords.parse_text(self.text.toPlainText(), self.mode_cb.currentData(),
                                        self.order_cb.currentData())
        rows = self.result.rows[:2000]
        cols = ["Line", "X / Lon", "Y / Lat", "CRS", "Note"] + self.result.columns
        self.table.setColumnCount(len(cols))
        self.table.setHorizontalHeaderLabels(cols)
        self.table.setRowCount(len(rows))
        red = QBrush(QColor("#d9534f"))
        chosen = self.crs_w.crs().authid() or "chosen CRS"
        for r, row in enumerate(rows):
            vals = [row.line_no, "" if row.x is None else f"{row.x:.8g}",
                    "" if row.y is None else f"{row.y:.8g}", row.crs or chosen,
                    row.error or row.note] + list(row.attrs)
            for c, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                if row.error:
                    it.setForeground(red)
                    it.setToolTip(row.text)
                self.table.setItem(r, c, it)
        self.table.resizeColumnsToContents()
        good, bad = len(self.result.good), len(self.result.bad)
        swapped = sum(1 for r in self.result.good if r.note == "swapped")
        text = f"✔ {good:,} point(s)"
        if bad:
            text += f"   <span style='color:#d9534f'>✖ {bad:,} line(s) not understood</span>"
        if swapped:
            text += f"   <span style='color:#d4932c'>⇄ {swapped:,} swapped to lat/lon</span>"
        self.summary_lbl.setText(text if self.result.rows else "")

    def _target_crs(self):
        crs_ids = {r.crs or "" for r in self.result.good}
        if crs_ids == {""}:
            return self.crs_w.crs()
        if len(crs_ids) == 1:
            return QgsCoordinateReferenceSystem(next(iter(crs_ids)))
        return QgsCoordinateReferenceSystem("EPSG:4326")

    def create(self):
        if self.busy():
            return
        self._timer.stop()
        self.parse()
        good = self.result.good
        if not good:
            self.dlg.show_error(self.TITLE, "No coordinates could be read.")
            return
        if self.result.bad and not self.dlg.ask(
                "Skip lines", f"{len(self.result.bad):,} line(s) could not be read and will "
                "be skipped. Continue?"):
            return
        target = self._target_crs()
        if not target.isValid():
            self.dlg.show_error(self.TITLE, "Choose a valid CRS.")
            return
        names = [safe_file_name(c, f"col{i + 1}") for i, c in enumerate(self.result.columns)]
        seen = set()
        for i, n in enumerate(names):
            while n.lower() in seen or n.lower() in ("x", "y", "line"):
                n += "_"
            names[i] = n
            seen.add(n.lower())
        lyr = memory_layer("points", "Point", target,
                           [("line", "integer"), ("x", "double"), ("y", "double")]
                           + [(n, "string") for n in names])
        xforms = {}
        rows = []
        proj = QgsProject.instance()
        for r in good:
            src = r.crs or self.crs_w.crs().authid()
            g = QgsGeometry.fromPointXY(QgsPointXY(r.x, r.y))
            src_crs = QgsCoordinateReferenceSystem(src) if r.crs else self.crs_w.crs()
            if src_crs != target:
                key = src_crs.authid() or src_crs.toWkt()
                if key not in xforms:
                    xforms[key] = QgsCoordinateTransform(src_crs, target, proj)
                g.transform(xforms[key])
            attrs = list(r.attrs) + [""] * (len(names) - len(r.attrs))
            rows.append((g, [r.line_no, r.x, r.y] + attrs[:len(names)]))
        add_features(lyr, rows)
        if self.output.is_temp():
            lyr.setName("points")
            QgsProject.instance().addMapLayer(lyr)
            self.dlg.notify(f"Created {len(rows):,} point(s) (temporary layer).", "Success")
            self.db.info(f"Created {len(rows)} points", self.OPERATION)
            return
        out = self.resolve_output("points")
        if not out:
            return
        self._mem = lyr  # keep alive while the export runs
        self.run_steps([save_step("save", lyr, out, "Write points")], "Writing points",
                       {"points": len(rows), "crs": target.authid()}, out,
                       self.output_name(out, "points"))
