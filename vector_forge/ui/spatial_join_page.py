"""Spatial Join: attributes, summaries or nearest features by location."""

from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..core import joins
from ..core.steps import spatial_join_steps
from .page_base import ToolPage
from .widgets import FieldCheckList, LayerComboBox


def _spatial(lyr):
    return lyr.isSpatial()


class SpatialJoinPage(ToolPage):
    TITLE = "Spatial Join"
    DESCRIPTION = ("For each feature of the target layer, take the attributes of the features "
                   "of the join layer it touches, a summary of them (count, sum, mean...), or "
                   "the nearest ones with their distance.")
    OPERATION = "spatial_join"

    def build(self):
        form = self.group("Input", QFormLayout())
        self.target_cb, self.sel_chk = self.layer_input(form, "Target layer:", _spatial)
        self.join_cb = LayerComboBox(layer_filter=_spatial)
        self._layer_combos.append(self.join_cb)
        form.addRow("Join layer:", self.join_cb)
        self.mode_cb = QComboBox()
        for key, label in joins.SPATIAL_MODES:
            self.mode_cb.addItem(label, key)
        form.addRow("Mode:", self.mode_cb)
        self.join_cb.layerChanged.connect(self._on_join)
        self.mode_cb.currentIndexChanged.connect(self._update_mode)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        obox = QGroupBox("Options")
        self.opt_form = QFormLayout(obox)
        pred = QWidget()
        grid = QGridLayout(pred)
        grid.setContentsMargins(0, 0, 0, 0)
        self.pred_chk = {}
        for i, p in enumerate(joins.PREDICATES):
            cb = QCheckBox(p)
            cb.setChecked(p == "intersect")
            self.pred_chk[p] = cb
            grid.addWidget(cb, i // 4, i % 4)
        self.pred_row = pred
        self.opt_form.addRow("Where target features:", pred)
        self.method_cb = QComboBox()
        self.method_cb.addItems(list(joins.ATTR_METHODS))
        self.method_cb.setCurrentIndex(1)
        self.method_cb.setToolTip("What to do when a target feature matches several join "
                                  "features")
        self.opt_form.addRow("Join type:", self.method_cb)
        sumw = QWidget()
        sgrid = QGridLayout(sumw)
        sgrid.setContentsMargins(0, 0, 0, 0)
        self.sum_chk = {}
        for i, s in enumerate(joins.SUMMARIES):
            cb = QCheckBox(s)
            cb.setChecked(s in joins.DEFAULT_SUMMARIES)
            self.sum_chk[s] = cb
            sgrid.addWidget(cb, i // 5, i % 5)
        self.sum_row = sumw
        self.opt_form.addRow("Summaries:", sumw)
        self.neigh = QSpinBox()
        self.neigh.setRange(1, 1000)
        self.neigh.setToolTip("How many nearest join features to take for each target feature")
        self.opt_form.addRow("Neighbors:", self.neigh)
        self.maxd = QDoubleSpinBox()
        self.maxd.setRange(0, 1e12)
        self.maxd.setDecimals(3)
        self.maxd.setSpecialValueText("no limit")
        self.maxd.setToolTip("Ignore join features farther than this (target layer units); "
                             "0 = no limit")
        self.opt_form.addRow("Max distance:", self.maxd)
        self.prefix = QLineEdit()
        self.prefix.setPlaceholderText("optional, e.g. j_")
        self.prefix.setToolTip("Added in front of every joined field name, to avoid clashes "
                               "with the target layer's fields")
        self.opt_form.addRow("Field prefix:", self.prefix)
        self.discard_chk = QCheckBox("Drop target features without a match")
        self.opt_form.addRow("", self.discard_chk)
        mid.addWidget(obox, 3)

        fbox = QGroupBox("Join layer fields")
        fl = QVBoxLayout(fbox)
        self.fields = FieldCheckList()
        fl.addWidget(self.fields, 1)
        row = QHBoxLayout()
        for text, st in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=st: self.fields.set_all(s))
            row.addWidget(b)
        row.addStretch(1)
        fl.addLayout(row)
        mid.addWidget(fbox, 2)

        self.add_output("spatial_join_output")
        self.add_run("Join", self.run_join)
        self._update_mode()

    def _on_join(self, layer):
        names = layer.fields().names() if layer else []
        self.fields.set_fields(names, checked=names, keep=False)

    def _update_mode(self, *_):
        mode = self.mode_cb.currentData()
        vis = {
            "attributes": (self.pred_row, self.method_cb, self.prefix),
            "summary": (self.pred_row, self.sum_row),
            "nearest": (self.neigh, self.maxd, self.prefix),
        }[mode]
        for w in (self.pred_row, self.method_cb, self.sum_row, self.neigh, self.maxd,
                  self.prefix):
            show = w in vis
            w.setVisible(show)
            lbl = self.opt_form.labelForField(w)
            if lbl is not None:
                lbl.setVisible(show)

    def run_join(self):
        if self.busy():
            return
        target, join = self.target_cb.current_layer(), self.join_cb.current_layer()
        if not self.check_input(target, self.sel_chk, True, "Target layer") or \
                not self.check_input(join, None, True, "Join layer"):
            return
        if target.id() == join.id():
            if not self.dlg.ask("Same layer", "Target and join layer are the same. "
                                "Continue (self join)?"):
                return
        mode = self.mode_cb.currentData()
        preds = [p for p, cb in self.pred_chk.items() if cb.isChecked()]
        if mode != "nearest" and not preds:
            self.dlg.show_error(self.TITLE, "Tick at least one spatial relation.")
            return
        fields = self.fields.checked()
        sums = [s for s, cb in self.sum_chk.items() if cb.isChecked()]
        if mode == "summary":
            if not fields:
                self.dlg.show_error(self.TITLE, "Tick at least one join field to summarize.")
                return
            if not sums:
                self.dlg.show_error(self.TITLE, "Tick at least one summary.")
                return
        out = self.resolve_output(f"{target.name()}_spatial_join")
        if not out:
            return
        steps = spatial_join_steps(
            mode, target, join, self.selected(self.sel_chk), out, preds, fields,
            self.method_cb.currentIndex(), sums, self.discard_chk.isChecked(),
            joins.clean_prefix(self.prefix.text()), self.neigh.value(),
            self.maxd.value() or None)
        self.run_steps(steps, "Spatial join", {"target": target.name(), "join": join.name(),
                                               "mode": mode},
                       out, self.output_name(out, f"{target.name()}_spatial_join"))
