"""Duplicate Finder: duplicates by attributes and/or geometry, review, remove."""

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from . import style
from ..core import dupes
from ..core.jobs import duplicates_job
from ..core.steps import copy_steps
from .page_base import ToolPage
from .widgets import FieldCheckList

ROLE = Qt.ItemDataRole.UserRole
GEOM_MODES = (("none", "Don't compare geometry"), ("exact", "Identical geometry"),
              ("tolerance", "Same geometry within tolerance"))


class DuplicatesPage(ToolPage):
    TITLE = "Duplicates"
    RUN_ICON = "mActionFileSave.svg"
    DESCRIPTION = ("Find features that repeat by attribute values, by geometry, or both. "
                   "Review the groups, choose which one to keep, then remove the extra copies.")
    OPERATION = "duplicates"

    def build(self):
        self.result = None
        self._layer_id = None
        self._selected_only = False
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form)
        self.layer_cb.layerChanged.connect(self._on_layer)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        fbox = QGroupBox("Compare these fields")
        fl = QVBoxLayout(fbox)
        self.fields = FieldCheckList()
        fl.addWidget(self.fields, 1)
        self.case_chk = QCheckBox("Ignore case and extra spaces in text")
        self.case_chk.setChecked(True)
        fl.addWidget(self.case_chk)
        gform = QFormLayout()
        self.geom_cb = QComboBox()
        for key, label in GEOM_MODES:
            self.geom_cb.addItem(label, key)
        self.geom_cb.setCurrentIndex(1)
        gform.addRow("Geometry:", self.geom_cb)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0, 1e9)
        self.tol.setDecimals(6)
        self.tol.setValue(0.001)
        self.tol.setToolTip("Used with 'Same geometry within tolerance': geometries whose "
                            "vertices are closer than this distance (layer units) count as "
                            "the same")
        gform.addRow("Tolerance:", self.tol)
        fl.addLayout(gform)
        find = QPushButton("Find duplicates")
        style.set_role(find, "secondary", "search.svg")
        find.clicked.connect(self.find)
        fl.addWidget(find)
        mid.addWidget(fbox, 2)

        rbox = QGroupBox("Duplicate groups")
        rl = QVBoxLayout(rbox)
        self.summary_lbl = QLabel("")
        rl.addWidget(self.summary_lbl)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Group / feature id", "Values"])
        self.tree.itemDoubleClicked.connect(self._zoom_item)
        rl.addWidget(self.tree, 1)
        krow = QHBoxLayout()
        krow.addWidget(QLabel("Keep:"))
        self.keep_cb = QComboBox()
        for key, label in dupes.KEEP_RULES:
            self.keep_cb.addItem(label, key)
        self.keep_cb.setToolTip("Which feature of each duplicate group is kept; the others "
                                "are the 'extra copies'")
        krow.addWidget(self.keep_cb, 1)
        rl.addLayout(krow)
        arow = QHBoxLayout()
        self.sel_btn = QPushButton("Select extra copies")
        self.sel_btn.clicked.connect(self.select_extras)
        self.del_btn = QPushButton("Delete extras from layer")
        style.set_role(self.del_btn, "danger", "mActionDeleteSelectedFeatures.svg",
                       "Delete the extra copies from the source layer (asks first)")
        self.del_btn.clicked.connect(self.delete_extras)
        for b in (self.sel_btn, self.del_btn):
            b.setEnabled(False)
            arow.addWidget(b)
        arow.addStretch(1)
        rl.addLayout(arow)
        mid.addWidget(rbox, 3)

        self.add_output("dupes_output", label="Layer without duplicates:")
        self.add_run("Export unique", self.export_unique)
        self.run_btn.setEnabled(False)
        self.geom_cb.currentIndexChanged.connect(
            lambda _i: self.tol.setEnabled(self.geom_cb.currentData() == "tolerance"))
        self.tol.setEnabled(False)

    def _on_layer(self, layer):
        names = layer.fields().names() if layer else []
        self.fields.set_fields(names, checked=[], keep=False)
        self.geom_cb.setEnabled(bool(layer and layer.isSpatial()))
        self._clear()

    def _clear(self):
        self.result = None
        self.tree.clear()
        self.summary_lbl.setText("")
        for b in (self.sel_btn, self.del_btn, self.run_btn):
            if b:
                b.setEnabled(False)

    def find(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        fields = self.fields.checked()
        gmode = self.geom_cb.currentData() if layer.isSpatial() else "none"
        if not fields and gmode == "none":
            self.dlg.show_error(self.TITLE, "Tick at least one field or compare geometry.")
            return
        self._layer_id = layer.id()
        self._selected_only = self.selected(self.sel_chk)
        self._fields = fields
        fn = duplicates_job(layer, fields, gmode, self.tol.value(), self._selected_only,
                            self.case_chk.isChecked())
        self.dlg.run_callable(fn, "Finding duplicates", self.OPERATION,
                              {"layer": layer.name(), "fields": fields, "geometry": gmode},
                              on_success=self._show)

    def _show(self, result):
        if result is None:
            return
        self.result = result
        layer = self.project_layer(self._layer_id)
        groups = result["groups"]
        self.tree.clear()
        idx = [layer.fields().indexOf(f) for f in self._fields] if layer else []
        for gi, g in enumerate(groups[:2000], 1):
            top = QTreeWidgetItem([f"Group {gi}  ({len(g)} features)", ""])
            top.setData(0, ROLE, list(g))
            for fid in g:
                vals = ""
                if layer is not None and idx:
                    f = layer.getFeature(fid)
                    vals = ", ".join(str(f.attributes()[i]) for i in idx)
                ch = QTreeWidgetItem([str(fid), vals])
                ch.setData(0, ROLE, [fid])
                top.addChild(ch)
            self.tree.addTopLevelItem(top)
        self.tree.resizeColumnToContents(0)
        text = dupes.summary(groups)
        if len(groups) > 2000:
            text += " (first 2,000 groups shown)"
        self.summary_lbl.setText(text)
        for b in (self.sel_btn, self.del_btn, self.run_btn):
            b.setEnabled(bool(groups))

    def _extras(self):
        if not self.result:
            return []
        return dupes.to_remove(self.result["groups"], self.keep_cb.currentData(),
                               self.result.get("sizes"), self.result.get("filled"))

    def _layer(self):
        layer = self.project_layer(self._layer_id)
        if layer is None:
            self.dlg.show_error(self.TITLE, "The checked layer is no longer in the project.")
        return layer

    def _zoom_item(self, item, _col=0):
        layer = self._layer()
        if layer is not None:
            self.select_features(layer, item.data(0, ROLE) or [], zoom=True)

    def select_extras(self):
        layer = self._layer()
        if layer is not None:
            self.select_features(layer, self._extras())

    def delete_extras(self):
        if self.busy():
            return
        layer = self._layer()
        if layer is None:
            return
        extras = self._extras()
        if layer.isEditable():
            self.dlg.show_error(self.TITLE, f"'{layer.name()}' is in edit mode. Save or "
                                "discard its edits first.")
            return
        if not self.dlg.ask("Delete duplicates",
                            f"Delete {len(extras):,} duplicate feature(s) from "
                            f"'{layer.name()}'?\n\nThis changes the data source and cannot "
                            "be undone. Use 'Export unique' to keep the original."):
            return
        if not layer.dataProvider().deleteFeatures(extras):
            self.dlg.show_error(self.TITLE, f"Could not delete features from '{layer.name()}' "
                                "(read-only format?).")
            return
        layer.triggerRepaint()
        self.db.info(f"Deleted {len(extras)} duplicates from {layer.name()}", self.OPERATION)
        self.dlg.notify(f"Deleted {len(extras):,} duplicate feature(s).", "Success")
        self._clear()

    def export_unique(self):
        if self.busy():
            return
        layer = self._layer()
        if layer is None:
            return
        out = self.resolve_output(f"{layer.name()}_unique")
        if not out:
            return
        extras = set(self._extras())
        before = list(layer.selectedFeatureIds())
        if self._selected_only:
            keep = [f for f in before if f not in extras]
            layer.selectByIds(keep)
        else:
            layer.selectAll()
            layer.deselect(list(extras))
        steps = copy_steps(layer, True, out)

        self.run_steps(steps, "Writing unique features",
                       {"layer": layer.name(), "removed": len(extras)}, out,
                       self.output_name(out, f"{layer.name()}_unique"),
                       on_finally=lambda: layer.selectByIds(before))
