"""Topology: gaps and overlaps between polygons, dangles and undershoots in lines."""

from qgis.core import QgsProject, QgsWkbTypes
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from ..core.jobs import geometry_kind, topology_job
from .page_base import ToolPage, add_features, fill_table, make_table, memory_layer, \
    zoom_to_geometry

ROLE = Qt.ItemDataRole.UserRole


def _poly_or_line(lyr):
    return lyr.isSpatial() and geometry_kind(lyr) in ("polygon", "line")


class TopologyPage(ToolPage):
    TITLE = "Topology"
    DESCRIPTION = ("Find gaps and overlaps between polygons, and dangling or undershooting "
                   "line ends. Errors are listed here and added to the map as a layer.")
    OPERATION = "topology"

    def build(self):
        self.errors = []
        self._crs = None
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form, layer_filter=_poly_or_line)
        self.layer_cb.layerChanged.connect(self._on_layer)

        oform = self.group("Checks", QFormLayout())
        row = QHBoxLayout()
        self.ov_chk = QCheckBox("Overlaps")
        self.gap_chk = QCheckBox("Gaps")
        self.dan_chk = QCheckBox("Dangles / undershoots")
        for cb in (self.ov_chk, self.gap_chk, self.dan_chk):
            cb.setChecked(True)
            row.addWidget(cb)
        row.addStretch(1)
        oform.addRow("Find:", row)
        self.tol = self._spin(0.0, "Ignore overlaps / gaps smaller than this area, and treat "
                              "line ends closer than this distance as connected")
        oform.addRow("Tolerance:", self.tol)
        self.max_gap = self._spin(0.0, "Gaps larger than this area are ignored "
                                  "(0 = report all holes)")
        oform.addRow("Max gap area:", self.max_gap)
        self.search = self._spin(0.0, "A dangle closer than this to another line is "
                                 "reported as an undershoot")
        oform.addRow("Undershoot search distance:", self.search)
        self.units_lbl = QLabel()
        self.units_lbl.setStyleSheet("color:#666")
        oform.addRow("", self.units_lbl)

        res = self.group("Errors", stretch=1)
        self.summary_lbl = QLabel("")
        res.addWidget(self.summary_lbl)
        self.table = make_table(["Error", "Feature ids", "Note"])
        self.table.cellDoubleClicked.connect(self._zoom)
        res.addWidget(self.table, 1)
        brow = QHBoxLayout()
        self.zoom_btn = QPushButton("Zoom to error")
        self.zoom_btn.clicked.connect(lambda: self._zoom(self.table.currentRow()))
        self.sel_btn = QPushButton("Select features")
        self.sel_btn.clicked.connect(self._select)
        brow.addWidget(self.zoom_btn)
        brow.addWidget(self.sel_btn)
        brow.addStretch(1)
        res.addLayout(brow)
        self.footer.addStretch(1)
        self.add_run("Check topology", self.run_check)

    def _spin(self, value, tip):
        sp = QDoubleSpinBox()
        sp.setRange(0, 1e12)
        sp.setDecimals(6)
        sp.setValue(value)
        sp.setToolTip(tip)
        return sp

    def _on_layer(self, layer):
        kind = geometry_kind(layer) if layer else "none"
        self.ov_chk.setEnabled(kind == "polygon")
        self.gap_chk.setEnabled(kind == "polygon")
        self.max_gap.setEnabled(kind == "polygon")
        self.dan_chk.setEnabled(kind == "line")
        self.search.setEnabled(kind == "line")
        if layer is not None:
            from qgis.core import QgsUnitTypes
            try:
                u = QgsUnitTypes.toString(layer.crs().mapUnits())
            except Exception:  # noqa: BLE001
                u = "layer units"
            self.units_lbl.setText(f"Distances and areas are in layer units ({u}).")

    def run_check(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk, True):
            return
        kind = geometry_kind(layer)
        checks = set()
        if kind == "polygon":
            if self.ov_chk.isChecked():
                checks.add("overlaps")
            if self.gap_chk.isChecked():
                checks.add("gaps")
        elif kind == "line" and self.dan_chk.isChecked():
            checks.add("dangles")
        if not checks:
            self.dlg.show_error(self.TITLE, "Tick at least one check for this layer type.")
            return
        self._layer_id = layer.id()
        self._crs = layer.crs()
        self._kind = kind
        fn = topology_job(layer, checks, self.tol.value(), self.max_gap.value(),
                          self.search.value(), self.selected(self.sel_chk))
        self.dlg.run_callable(fn, f"Checking topology of {layer.name()}", self.OPERATION,
                              {"layer": layer.name(), "checks": sorted(checks)},
                              on_success=lambda errs: self._show(errs, layer.name()))

    def _show(self, errors, name):
        if errors is None:
            return
        self.errors = errors
        fill_table(self.table, [(e[0], ", ".join(str(f) for f in e[1][:10]), e[3])
                                for e in errors], data=list(range(len(errors))))
        counts = {}
        for e in errors:
            counts[e[0]] = counts.get(e[0], 0) + 1
        if errors:
            self.summary_lbl.setText("Found: " + ", ".join(f"{n:,} {k}(s)" for k, n in
                                                          sorted(counts.items())))
            gtype = "Point" if self._kind == "line" else "MultiPolygon"
            lyr = memory_layer(f"{name}_topology_errors", gtype, self._crs,
                               [("error", "string"), ("features", "string"),
                                ("note", "string")])
            rows = []
            for kind, fids, geom, note in errors:
                g = geom
                if gtype == "MultiPolygon":
                    conv = geom.convertToType(_poly(), True)
                    g = conv if conv is not None and not conv.isNull() else geom
                rows.append((g, [kind, ",".join(str(f) for f in fids), note]))
            add_features(lyr, rows)
            QgsProject.instance().addMapLayer(lyr)
            self.dlg.notify(f"{len(errors):,} topology error(s); added layer '{lyr.name()}'.",
                            "Warning")
        else:
            self.summary_lbl.setText("<span style='color:#5cb85c'><b>✔ No topology errors "
                                     "found.</b></span>")

    def _zoom(self, row, _col=0):
        if 0 <= row < len(self.errors):
            zoom_to_geometry(self.dlg.iface, self.errors[row][2], self._crs)

    def _select(self):
        row = self.table.currentRow()
        layer = self.project_layer(getattr(self, "_layer_id", None))
        if 0 <= row < len(self.errors) and layer is not None:
            self.select_features(layer, self.errors[row][1])


def _poly():
    from qgis.core import Qgis
    enum = getattr(Qgis, "GeometryType", None)
    return enum.Polygon if enum is not None else QgsWkbTypes.PolygonGeometry
