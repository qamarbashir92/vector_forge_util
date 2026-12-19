"""Compare Layers: added / deleted / changed features between two versions."""

from qgis.core import QgsProject, QgsWkbTypes
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from ..core import diff as diffmod
from ..core.jobs import compare_job
from .page_base import ToolPage, add_features, fill_table, make_table, memory_layer, \
    zoom_to_geometry
from .widgets import FieldCheckList, LayerComboBox

FILTERS = (("changes", "Added, deleted and changed"), ("added", "Added"),
           ("deleted", "Deleted"), ("changed", "Changed"), ("all", "Everything"))


class ComparePage(ToolPage):
    TITLE = "Compare Layers"
    RUN_ICON = "mActionShowSelectedLayers.svg"
    DESCRIPTION = ("Compare an old and a new version of a layer by an ID field and list the "
                   "added, deleted and changed features (attributes and geometry).")
    OPERATION = "compare"

    def build(self):
        self.changes = []
        self.res = None
        form = self.group("Input", QFormLayout())
        self.old_cb, _ = self.layer_input(form, "Old layer:", selected_only=False)
        self.new_cb = LayerComboBox()
        self._layer_combos.append(self.new_cb)
        form.addRow("New layer:", self.new_cb)
        self.id_cb = QComboBox()
        form.addRow("ID field:", self.id_cb)
        self.old_cb.layerChanged.connect(self._fields_changed)
        self.new_cb.layerChanged.connect(self._fields_changed)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        obox = QGroupBox("Compare")
        ol = QVBoxLayout(obox)
        grow = QHBoxLayout()
        self.geom_chk = QCheckBox("Geometry, tolerance:")
        self.geom_chk.setChecked(True)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0, 1e9)
        self.tol.setDecimals(6)
        self.tol.setToolTip("Geometries that moved less than this (Hausdorff distance, layer "
                            "units) count as unchanged")
        grow.addWidget(self.geom_chk)
        grow.addWidget(self.tol)
        grow.addStretch(1)
        ol.addLayout(grow)
        ol.addWidget(QLabel("Attributes (fields in both layers):"))
        self.fields = FieldCheckList()
        ol.addWidget(self.fields, 1)
        frow = QHBoxLayout()
        for text, st in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=st: self.fields.set_all(s))
            frow.addWidget(b)
        frow.addStretch(1)
        ol.addLayout(frow)
        mid.addWidget(obox, 2)

        rbox = QGroupBox("Result")
        rl = QVBoxLayout(rbox)
        self.summary_lbl = QLabel("")
        rl.addWidget(self.summary_lbl)
        srow = QHBoxLayout()
        srow.addWidget(QLabel("Show:"))
        self.filter_cb = QComboBox()
        for key, label in FILTERS:
            self.filter_cb.addItem(label, key)
        self.filter_cb.currentIndexChanged.connect(self._render)
        srow.addWidget(self.filter_cb, 1)
        rl.addLayout(srow)
        self.table = make_table(["ID", "Change", "Details"])
        self.table.cellDoubleClicked.connect(self._zoom)
        rl.addWidget(self.table, 1)
        self.layer_chk = QCheckBox("Add a diff layer (change_type field) to the map")
        self.layer_chk.setChecked(True)
        rl.addWidget(self.layer_chk)
        mid.addWidget(rbox, 3)
        self.footer.addStretch(1)
        self.add_run("Compare", self.run_compare)

    def _fields_changed(self, *_):
        o, n = self.old_cb.current_layer(), self.new_cb.current_layer()
        names = []
        if o is not None and n is not None:
            nl = {x.lower() for x in n.fields().names()}
            names = [f for f in o.fields().names() if f.lower() in nl]
        cur = self.id_cb.currentText()
        self.id_cb.clear()
        self.id_cb.addItems(names)
        guess = next((f for f in names if f.lower() in ("id", "fid", "objectid", "gid", "uid")),
                     None)
        if cur in names:
            self.id_cb.setCurrentText(cur)
        elif guess:
            self.id_cb.setCurrentText(guess)
        self.fields.set_fields(names, checked=names, keep=False)

    def run_compare(self):
        if self.busy():
            return
        o, n = self.old_cb.current_layer(), self.new_cb.current_layer()
        if not self.check_input(o, name="Old layer") or not self.check_input(n, name="New layer"):
            return
        if o.id() == n.id():
            self.dlg.show_error(self.TITLE, "Choose two different layers.")
            return
        idf = self.id_cb.currentText()
        if not idf:
            self.dlg.show_error(self.TITLE, "The layers need a shared ID field.")
            return
        fields = diffmod.common_fields(self.fields.checked(), n.fields().names(), idf)
        n_old = n.fields().names()
        fields = [f for f in fields if f in n_old]
        geom = self.geom_chk.isChecked() and o.isSpatial() and n.isSpatial()
        if not fields and not geom:
            self.dlg.show_error(self.TITLE, "Tick geometry or at least one attribute.")
            return
        self._crs = o.crs()
        self._names = (o.name(), n.name())
        self._wkb = n.wkbType() if n.isSpatial() else None
        fn = compare_job(o, n, idf, geom, self.tol.value(), fields)
        self.dlg.run_callable(fn, "Comparing layers", self.OPERATION,
                              {"old": o.name(), "new": n.name(), "id": idf},
                              on_success=self._show)

    def _show(self, res):
        if res is None:
            return
        self.res = res
        self.changes = res["changes"]
        c = diffmod.counts(self.changes)
        text = (f"<b style='color:#5cb85c'>+ Added {c['added']:,}</b> &nbsp; "
                f"<b style='color:#d9534f'>− Deleted {c['deleted']:,}</b> &nbsp; "
                f"<b style='color:#d4932c'>✎ Changed {c['changed']:,}</b> &nbsp; "
                f"= Same {c['same']:,}")
        warn = []
        if res["dup_old"]:
            warn.append(f"{len(res['dup_old'])} duplicate ID(s) in the old layer")
        if res["dup_new"]:
            warn.append(f"{len(res['dup_new'])} duplicate ID(s) in the new layer")
        if warn:
            text += ("<br><span style='color:#d9534f'>⚠ " + "; ".join(warn) +
                     " — only the last feature per ID is compared.</span>")
        self.summary_lbl.setText(text)
        self._render()
        if self.layer_chk.isChecked() and (c["added"] or c["deleted"] or c["changed"]):
            self._add_layer()

    def _visible(self):
        key = self.filter_cb.currentData()
        if key == "all":
            return list(self.changes)
        if key == "changes":
            return [ch for ch in self.changes if ch.kind != diffmod.SAME]
        return [ch for ch in self.changes if ch.kind == key]

    def _render(self, *_):
        vis = self._visible()
        fill_table(self.table, [(ch.key, ch.what, ch.detail) for ch in vis], data=vis)

    def _geom_of(self, ch):
        if self.res is None:
            return None
        if ch.kind == diffmod.DELETED:
            return self.res["old_geoms"].get(ch.key)
        return self.res["new_geoms"].get(ch.key)

    def _zoom(self, row, _col=0):
        item = self.table.item(row, 0)
        if item is None:
            return
        from qgis.PyQt.QtCore import Qt
        ch = item.data(Qt.ItemDataRole.UserRole)
        zoom_to_geometry(self.dlg.iface, self._geom_of(ch), self._crs)

    def _add_layer(self):
        gtype = "None"
        if self._wkb is not None:
            gtype = QgsWkbTypes.displayString(QgsWkbTypes.multiType(
                QgsWkbTypes.flatType(self._wkb)))
        lyr = memory_layer(f"diff_{self._names[0]}_{self._names[1]}", gtype, self._crs,
                           [("id_value", "string"), ("change_type", "string"),
                            ("details", "string")])
        rows = []
        for ch in self.changes:
            if ch.kind == diffmod.SAME:
                continue
            g = self._geom_of(ch)
            if g is not None and not g.isNull():
                from qgis.core import QgsGeometry
                g = QgsGeometry(g)
                g.convertToMultiType()
            rows.append((g, [str(ch.key), ch.what, ch.detail[:250]]))
        add_features(lyr, rows)
        QgsProject.instance().addMapLayer(lyr)
        self.dlg.notify(f"Added diff layer '{lyr.name()}'.", "Info")
