"""Simplify: reduce vertices with a live before/after preview."""

import math

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QSlider,
)

from ..core.jobs import geometry_kind, simplify_preview_job
from ..core.steps import simplify_steps
from ..core.worker import CallableTask
from .page_base import ToolPage

METHODS = ("Distance (Douglas-Peucker)", "Snap to grid", "Area (Visvalingam)")


def _line_or_poly(lyr):
    return lyr.isSpatial() and geometry_kind(lyr) in ("line", "polygon")


class SimplifyPage(ToolPage):
    TITLE = "Simplify"
    RUN_ICON = "mActionSimplify.svg"
    DESCRIPTION = ("Reduce the number of vertices of lines or polygons. Move the slider to see "
                   "how many vertices are removed and how much the shapes change.")
    OPERATION = "simplify"

    def build(self):
        self._preview_task = None
        self._pending = False
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form, layer_filter=_line_or_poly)
        self.layer_cb.layerChanged.connect(self._on_layer)

        of = self.group("Options", QFormLayout())
        self.method_cb = QComboBox()
        self.method_cb.addItems(list(METHODS))
        self.method_cb.setToolTip("Distance: removes vertices closer than the tolerance to the "
                                  "simplified line (classic).\nSnap to grid: moves vertices to "
                                  "a grid of this size.\nArea: removes vertices that form "
                                  "small triangles first (smoother shapes).")
        of.addRow("Method:", self.method_cb)
        row = QHBoxLayout()
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.tol = QDoubleSpinBox()
        self.tol.setDecimals(6)
        self.tol.setRange(0, 1e9)
        self.tol.setValue(1.0)
        self.tol.setToolTip("Larger = fewer vertices and more change (layer units). "
                            "Watch the preview below.")
        row.addWidget(self.slider, 1)
        row.addWidget(self.tol)
        of.addRow("Tolerance:", row)
        self.units_lbl = QLabel()
        self.units_lbl.setStyleSheet("color:#666")
        of.addRow("", self.units_lbl)

        pv = self.group("Preview", stretch=1)
        self.preview_lbl = QLabel("Choose a layer to see the preview.")
        self.preview_lbl.setWordWrap(True)
        self.preview_lbl.setAlignment(Qt.AlignmentFlag.AlignTop)
        pv.addWidget(self.preview_lbl, 1)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.preview)
        self.slider.valueChanged.connect(self._slider_moved)
        self.tol.valueChanged.connect(lambda _v: self._timer.start())
        self.method_cb.currentIndexChanged.connect(lambda _i: self._timer.start())
        self.sel_chk.toggled.connect(lambda _b: self._timer.start())

        self.add_output("simplify_output")
        self.add_run("Simplify", self.run_simplify)

    # The slider maps 0..1000 to a log scale between extent/1e6 and extent/10.
    def _range(self):
        layer = self.layer_cb.current_layer()
        if layer is None:
            return 1e-6, 1.0
        ext = layer.extent()
        size = max(ext.width(), ext.height()) or 1.0
        return size / 1e6, size / 10.0

    def _slider_moved(self, v):
        lo, hi = self._range()
        val = lo * math.pow(hi / lo, v / 1000.0)
        self.tol.blockSignals(True)
        self.tol.setValue(float(f"{val:.4g}"))
        self.tol.blockSignals(False)
        self._timer.start()

    def _on_layer(self, layer):
        if layer is None:
            return
        try:
            from qgis.core import QgsUnitTypes
            u = QgsUnitTypes.toString(layer.crs().mapUnits())
        except Exception:  # noqa: BLE001
            u = "layer units"
        self.units_lbl.setText(f"Tolerance is in layer units ({u}).")
        lo, hi = self._range()
        self.tol.setValue(float(f"{lo * math.pow(hi / lo, 0.3):.4g}"))
        self.slider.blockSignals(True)
        self.slider.setValue(300)
        self.slider.blockSignals(False)
        self._timer.start()

    def preview(self):
        layer = self.layer_cb.current_layer()
        if layer is None or not layer.isSpatial():
            return
        if self._preview_task is not None:
            self._pending = True
            try:
                self._preview_task.cancel()
            except RuntimeError:
                self._preview_task = None
            return
        if self.selected(self.sel_chk) and layer.selectedFeatureCount() == 0:
            self.preview_lbl.setText("No selected features.")
            return
        fn = simplify_preview_job(layer, self.tol.value(), self.method_cb.currentIndex(),
                                  self.selected(self.sel_chk))
        self.preview_lbl.setText("Calculating preview...")
        task = CallableTask("VectorForge: simplify preview", fn, self._preview_done)
        self._preview_task = task
        QgsApplication.taskManager().addTask(task)

    def _preview_done(self, ok, res, _err):
        self._preview_task = None
        if self._pending:
            self._pending = False
            self.preview()
            return
        if not ok or not res:
            return
        b, a = res["before"], res["after"]
        pct = (100.0 * (b - a) / b) if b else 0
        m0, m1 = res["measure_before"], res["measure_after"]
        mpct = (100.0 * (m1 - m0) / m0) if m0 else 0
        what = "area" if res["kind"] == "polygon" else "length"
        sample = "" if res["sampled"] >= res["total"] else \
            f" (first {res['sampled']:,} of {res['total']:,} features)"
        html = (f"<p style='font-size:12pt'>Vertices: <b>{b:,}</b> → <b>{a:,}</b> "
                f"<span style='color:#5cb85c'>(−{pct:.1f}%)</span></p>"
                f"<p>Total {what} change: <b>{mpct:+.2f}%</b>{sample}</p>")
        if res["collapsed"]:
            html += (f"<p style='color:#d9534f'>⚠ {res['collapsed']:,} geometr"
                     f"{'y' if res['collapsed'] == 1 else 'ies'} would collapse (become "
                     "empty). Use a smaller tolerance.</p>")
        self.preview_lbl.setText(html)

    def run_simplify(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk, True):
            return
        if self.tol.value() <= 0:
            self.dlg.show_error(self.TITLE, "Tolerance must be greater than 0.")
            return
        out = self.resolve_output(f"{layer.name()}_simplified")
        if not out:
            return
        steps = simplify_steps(layer, self.selected(self.sel_chk),
                               self.method_cb.currentIndex(), self.tol.value(), out)
        self.run_steps(steps, f"Simplifying {layer.name()}",
                       {"layer": layer.name(), "tolerance": self.tol.value(),
                        "method": METHODS[self.method_cb.currentIndex()]},
                       out, self.output_name(out, f"{layer.name()}_simplified"))

    def cleanup(self):
        self._timer.stop()
        if self._preview_task is not None:
            try:
                self._preview_task.cancel()
            except RuntimeError:
                pass
