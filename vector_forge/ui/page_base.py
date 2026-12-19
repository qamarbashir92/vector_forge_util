"""Shared page template for the VectorForge tool pages.

Every tool page looks the same: a title + one-line description, an *Input*
group (layer + "Selected features only"), tool options, a result area and a
footer with the output path and the Run button.
"""

import csv
import os

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core import paths
from ..core.processor import crs_label
from ..core.qgis_utils import open_file_sources
from . import style
from .widgets import LayerComboBox, LayerCheckList, OutputPathWidget

STATUS_COLORS = {"ok": "#5cb85c", "warn": "#d4932c", "error": "#d9534f", "info": "#5b7fa6"}
STATUS_ICONS = {"ok": "✔", "warn": "⚠", "error": "✖", "info": "ℹ"}


def layer_summary(layer) -> str:
    if layer is None:
        return ""
    n = layer.featureCount()
    sel = layer.selectedFeatureCount()
    parts = [f"CRS: {crs_label(layer)}", f"{n:,} feature(s)" if n >= 0 else "unknown count"]
    if sel:
        parts.append(f"{sel:,} selected")
    return "   ·   ".join(parts)


def make_table(headers, stretch_last=True, select_rows=True) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    if select_rows:
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.verticalHeader().setVisible(False)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    t.horizontalHeader().setStretchLastSection(stretch_last)
    t.setAlternatingRowColors(True)
    return t


def fill_table(table: QTableWidget, rows, data=None, max_rows=5000):
    """Fill ``table`` with ``rows`` (lists of display values); ``data`` is an
    optional per-row object stored in column 0 (UserRole)."""
    table.setRowCount(0)
    rows = list(rows)[:max_rows]
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            it = QTableWidgetItem("" if v is None else str(v))
            if c == 0 and data is not None:
                it.setData(Qt.ItemDataRole.UserRole, data[r])
            table.setItem(r, c, it)
    table.resizeColumnsToContents()


def save_csv(parent, db, rows, default_name="report.csv"):
    start = os.path.join(db.get_setting("last_dir", "") or os.path.expanduser("~"),
                         default_name)
    path, _f = QFileDialog.getSaveFileName(parent, "Save CSV", start, "CSV (*.csv)")
    if not path:
        return None
    if not path.lower().endswith(".csv"):
        path += ".csv"
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        csv.writer(fh).writerows(rows)
    return path


class ToolPage(QWidget):
    TITLE = ""
    DESCRIPTION = ""
    OPERATION = "tool"
    RUN_ICON = "mActionStart.svg"   # theme icon of the page's main (Run) button

    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self.db = dlg.db
        self._layer_combos = []
        self._layer_lists = []
        self._info_labels = []
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 4, 6, 4)
        head = QLabel(f"<span style='font-size:14pt; font-weight:600'>{self.TITLE}</span>"
                      f"<br><span style='color:#777'>{self.DESCRIPTION}</span>")
        head.setWordWrap(True)
        root.addWidget(head)
        self.body = QVBoxLayout()
        root.addLayout(self.body, 1)
        self.footer = QHBoxLayout()
        root.addLayout(self.footer)
        self.output = None
        self.run_btn = None
        self.build()

    # ------------------------------------------------------------ building
    def build(self):  # overridden by pages
        pass

    def group(self, title, layout=None, stretch=0):
        box = QGroupBox(title)
        lay = layout if layout is not None else QVBoxLayout()
        box.setLayout(lay)
        self.body.addWidget(box, stretch)
        return lay

    def layer_input(self, form: QFormLayout, label="Layer:", layer_filter=None,
                    selected_only=True, info=True):
        combo = LayerComboBox(layer_filter=layer_filter)
        self._layer_combos.append(combo)
        row = QHBoxLayout()
        row.addWidget(combo, 1)
        chk = None
        if selected_only:
            chk = QCheckBox("Selected features only")
            row.addWidget(chk)
        form.addRow(label, row)
        if info:
            lbl = QLabel()
            lbl.setStyleSheet("color:#666")
            form.addRow("", lbl)
            self._info_labels.append((combo, lbl))
            combo.layerChanged.connect(lambda _l, c=combo, w=lbl: w.setText(
                layer_summary(c.current_layer())))
        return combo, chk

    def layer_list(self, layout):
        lst = LayerCheckList()
        self._layer_lists.append(lst)
        layout.addWidget(lst)
        return lst

    def add_output(self, setting_key, allow_temp=True, file_filter=None, label="Output:"):
        self.footer.addWidget(QLabel(label))
        self.output = OutputPathWidget(self.db, setting_key, allow_temp=allow_temp,
                                       file_filter=file_filter)
        self.footer.addWidget(self.output, 1)
        return self.output

    def add_run(self, text, slot, icon=None):
        self.run_btn = QPushButton(text)
        self.run_btn.setDefault(False)
        style.set_role(self.run_btn, "primary", icon or self.RUN_ICON)
        self.run_btn.clicked.connect(slot)
        self.footer.addWidget(self.run_btn)
        return self.run_btn

    # ------------------------------------------------------------- layers
    def set_layers(self, layers):
        for c in self._layer_combos:
            c.set_layers(layers)
        for lst in self._layer_lists:
            lst.set_layers(layers)
        self.refresh_info()

    def refresh_info(self):
        for combo, lbl in self._info_labels:
            lbl.setText(layer_summary(combo.current_layer()))

    def showEvent(self, ev):  # noqa: N802
        self.refresh_info()
        super().showEvent(ev)

    # ------------------------------------------------------------ helpers
    def busy(self) -> bool:
        return self.dlg.is_busy()

    def check_input(self, layer, chk=None, need_spatial=False, name="Layer") -> bool:
        if layer is None:
            self.dlg.show_error(self.TITLE, f"{name}: choose a layer.")
            return False
        if not layer.isValid():
            self.dlg.show_error(self.TITLE, f"{name} '{layer.name()}' is not valid.")
            return False
        if need_spatial and not layer.isSpatial():
            self.dlg.show_error(self.TITLE, f"{name} '{layer.name()}' has no geometry.")
            return False
        if chk is not None and chk.isChecked() and layer.selectedFeatureCount() == 0:
            self.dlg.show_error(self.TITLE, f"{name} '{layer.name()}' has no selected "
                                "features. Select some or untick 'Selected features only'.")
            return False
        return True

    def selected(self, chk) -> bool:
        return bool(chk is not None and chk.isChecked())

    def resolve_output(self, stem, drivers=None):
        """→ output path, or None after showing an error. Empty + temp allowed
        → a new temporary GeoPackage."""
        if self.output is None:
            return None
        if self.output.is_temp():
            return self.db.temp_path(paths.safe_file_name(stem, "result"))
        path = self.output.path()
        err = paths.validate_output_path(path, open_file_sources(), drivers)
        if err:
            self.dlg.show_error(self.TITLE, err)
            return None
        self.output.remember()
        return path

    def output_name(self, path, fallback):
        if self.output is not None and self.output.is_temp():
            return fallback
        return os.path.splitext(os.path.basename(path))[0]

    def run_steps(self, steps, title, params, out_path=None, out_name=None, on_success=None,
                  on_finally=None):
        temp = self.output is not None and self.output.is_temp()

        def _ok(res):
            if out_path:
                self.dlg.handle_output(out_path, out_name, force=temp)
            if on_success:
                on_success(res)

        self.dlg.run_steps(steps, title, self.OPERATION, dict(params or {},
                                                              output=out_path or ""),
                           on_success=_ok, on_finally=on_finally)

    def select_features(self, layer, fids, zoom=False):
        if layer is None:
            return
        layer.selectByIds(list(fids))
        if zoom and fids and self.dlg.iface is not None:
            self.dlg.iface.mapCanvas().zoomToSelected(layer)
            self.dlg.iface.mapCanvas().refresh()
        self.dlg.notify(f"Selected {len(fids):,} feature(s) in '{layer.name()}'.", "Info", 3)

    def project_layer(self, layer_id):
        return QgsProject.instance().mapLayer(layer_id) if layer_id else None


# ------------------------------------------------------------ result layers
def memory_layer(name, geom_type, crs, fields):
    """Memory layer; ``fields`` = [(name, "string"|"integer"|"double")]."""
    from qgis.core import QgsVectorLayer
    spec = "&".join(f"field={n}:{t}" for n, t in fields)
    lyr = QgsVectorLayer(f"{geom_type}?{spec}", name, "memory")
    if crs is not None and crs.isValid():
        lyr.setCrs(crs)
    return lyr


def add_features(layer, rows):
    """``rows`` = [(QgsGeometry or None, [attribute values])]."""
    from qgis.core import QgsFeature
    feats = []
    for geom, values in rows:
        f = QgsFeature(layer.fields())
        if geom is not None:
            f.setGeometry(geom)
        f.setAttributes(list(values))
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    layer.updateExtents()
    return layer


def zoom_to_geometry(iface, geom, crs):
    """Pan/zoom the map canvas to ``geom`` (given in ``crs``)."""
    if iface is None or geom is None or geom.isNull():
        return
    from qgis.core import QgsCoordinateTransform, QgsGeometry, QgsProject
    canvas = iface.mapCanvas()
    g = QgsGeometry(geom)
    dest = canvas.mapSettings().destinationCrs()
    if crs is not None and crs.isValid() and dest.isValid() and crs != dest:
        g.transform(QgsCoordinateTransform(crs, dest, QgsProject.instance()))
    box = g.boundingBox()
    if box.width() == 0 and box.height() == 0:
        canvas.setCenter(g.centroid().asPoint())
    else:
        canvas.setExtent(box.buffered(max(box.width(), box.height()) * 0.5))
    canvas.refresh()
    if hasattr(canvas, "flashGeometries"):
        canvas.flashGeometries([g], dest)
