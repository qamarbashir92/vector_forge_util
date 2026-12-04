"""Tab 3 - Data Transformation.

Every operation is an existing QGIS Processing tool. VectorForge collects the
inputs and either runs the tool in the background ("Run Transform") or opens
QGIS's own tool dialog pre-filled with the same inputs (the tool link).
"""

import os

from qgis.core import QgsProject, QgsUnitTypes
from qgis.gui import QgsDoubleSpinBox, QgsProjectionSelectionWidget
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core import transforms
from ..core.processor import JobError, transform_steps
from ..core.qgis_utils import is_polygon_layer
from .widgets import LayerComboBox, OutputPathWidget


class TransformTab(QWidget):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        box = QGroupBox("Input")
        form = QFormLayout(box)
        self.layer_cb = LayerComboBox()
        self.layer_cb.layerChanged.connect(self._on_layer_changed)
        form.addRow("Layer:", self.layer_cb)
        self.op_cb = QComboBox()
        self.op_cb.addItems(transforms.OPERATION_NAMES)
        self.op_cb.currentIndexChanged.connect(self._on_op_changed)
        form.addRow("Operation:", self.op_cb)
        self.help_lbl = QLabel()
        self.help_lbl.setWordWrap(True)
        form.addRow("", self.help_lbl)
        self.tool_link = QLabel()
        self.tool_link.setTextFormat(Qt.TextFormat.RichText)
        self.tool_link.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse)
        self.tool_link.linkActivated.connect(lambda _l: self.open_native_tool())
        form.addRow("QGIS tool:", self.tool_link)
        root.addWidget(box)

        pbox = QGroupBox("Parameters")
        pl = QVBoxLayout(pbox)
        self.stack = QStackedWidget()
        pl.addWidget(self.stack)
        root.addWidget(pbox)

        # Reproject
        w = QWidget()
        f = QFormLayout(w)
        self.crs_w = QgsProjectionSelectionWidget()
        f.addRow("Target CRS:", self.crs_w)
        self.stack.addWidget(w)
        # Buffer
        w = QWidget()
        f = QFormLayout(w)
        self.dist_sb = QgsDoubleSpinBox()
        self.dist_sb.setRange(-1e12, 1e12)
        self.dist_sb.setDecimals(4)
        self.dist_sb.setValue(10.0)
        self.dist_units = QLabel()
        f.addRow("Distance:", self.dist_sb)
        f.addRow("", self.dist_units)
        self.seg_sb = QSpinBox()
        self.seg_sb.setRange(1, 100)
        self.seg_sb.setValue(5)
        f.addRow("Segments:", self.seg_sb)
        self.buf_dissolve = QCheckBox("Dissolve result")
        f.addRow("", self.buf_dissolve)
        self.stack.addWidget(w)
        # Dissolve
        w = QWidget()
        f = QVBoxLayout(w)
        f.addWidget(QLabel("Dissolve by fields (none ticked = dissolve all):"))
        self.dissolve_fields = QListWidget()
        f.addWidget(self.dissolve_fields)
        self.stack.addWidget(w)
        # Fix geometries
        w = QWidget()
        f = QVBoxLayout(w)
        f.addWidget(QLabel("No extra parameters."))
        self.stack.addWidget(w)
        # Clip
        w = QWidget()
        f = QFormLayout(w)
        self.overlay_cb = LayerComboBox(layer_filter=is_polygon_layer)
        f.addRow("Overlay (polygon) layer:", self.overlay_cb)
        self.stack.addWidget(w)

        obox = QGroupBox("Output")
        ol = QVBoxLayout(obox)
        self.output = OutputPathWidget(self.dlg.db, "transform_output")
        ol.addWidget(self.output)
        self.run_btn = QPushButton("Run Transform")
        self.run_btn.setMinimumHeight(32)
        self.run_btn.clicked.connect(self.run_transform)
        ol.addWidget(self.run_btn)
        root.addWidget(obox)
        root.addStretch(1)
        self._on_op_changed()

    # ---------------------------------------------------------------- layers
    def set_layers(self, layers):
        self.layer_cb.set_layers(layers)
        self.overlay_cb.set_layers(layers)
        self._on_layer_changed(self.layer_cb.current_layer())

    def _on_layer_changed(self, layer):
        ticked = {self.dissolve_fields.item(i).text() for i in range(self.dissolve_fields.count())
                  if self.dissolve_fields.item(i).checkState() == Qt.CheckState.Checked}
        self.dissolve_fields.clear()
        if layer is None:
            self.dist_units.setText("")
            return
        for name in layer.fields().names():
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if name in ticked else Qt.CheckState.Unchecked)
            self.dissolve_fields.addItem(it)
        if not self.crs_w.crs().isValid():
            self.crs_w.setCrs(QgsProject.instance().crs())
        try:
            units = QgsUnitTypes.toString(layer.crs().mapUnits())
        except Exception:  # noqa: BLE001
            units = "layer units"
        self.dist_units.setText(f"<i>in {units} ({layer.crs().authid()})</i>")

    def _on_op_changed(self, *_):
        op = self.op_cb.currentText()
        self.stack.setCurrentIndex(self.op_cb.currentIndex())
        info = transforms.OPERATIONS[op]
        self.help_lbl.setText(info["help"])
        self.tool_link.setText(
            f"<a href='#'>Open “{op}” in QGIS ({info['alg_id']}) ↗</a>")

    # -------------------------------------------------------------- options
    def _options(self):
        op = self.op_cb.currentText()
        if op == "Reproject Layer":
            return {"target_crs": self.crs_w.crs()}
        if op == "Buffer":
            return {"distance": self.dist_sb.value(), "segments": self.seg_sb.value(),
                    "dissolve": self.buf_dissolve.isChecked()}
        if op == "Dissolve":
            return {"fields": [self.dissolve_fields.item(i).text()
                               for i in range(self.dissolve_fields.count())
                               if self.dissolve_fields.item(i).checkState()
                               == Qt.CheckState.Checked]}
        if op == "Clip":
            return {"overlay": self.overlay_cb.current_layer()}
        return {}

    def open_native_tool(self):
        """Open QGIS's own Processing dialog for the operation, pre-filled."""
        if self.dlg.is_busy():
            return
        op = self.op_cb.currentText()
        layer = self.layer_cb.current_layer()
        try:
            import processing
            params = {}
            if layer is not None:
                opts = {k: v for k, v in self._options().items() if v is not None}
                try:
                    params = transforms.build_params(op, layer, self.output.path() or
                                                     "TEMPORARY_OUTPUT", opts)
                except KeyError:
                    params = {"INPUT": layer}
            processing.execAlgorithmDialog(transforms.alg_id_for(op), params)
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error("Open QGIS tool", str(exc))

    # ------------------------------------------------------------------- run
    def run_transform(self):
        if self.dlg.is_busy():
            return
        op = self.op_cb.currentText()
        layer = self.layer_cb.current_layer()
        out = self.output.path()
        try:
            steps = transform_steps(op, layer, out, self._options())
        except JobError as exc:
            self.dlg.show_error("Run Transform", str(exc))
            return
        self.output.remember()
        name = os.path.splitext(os.path.basename(out))[0]
        self.dlg.run_steps(steps, f"Running {op}", "transform",
                           {"operation": op, "layer": layer.name(), "output": out},
                           on_success=lambda _r: self.dlg.handle_output(out, name))
