"""Split by Attribute: one output file per unique value of a field."""

import os

from qgis.gui import QgsFieldComboBox
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from . import style
from ..core import exporter
from ..core.jobs import unique_values_job
from ..core.steps import split_steps
from .page_base import ToolPage
from .widgets import FolderPicker

ROLE = Qt.ItemDataRole.UserRole


class SplitPage(ToolPage):
    TITLE = "Split by Attribute"
    RUN_ICON = "mActionSplitFeatures.svg"
    DESCRIPTION = ("Write one file per unique value of a field (for example one file per "
                   "district). Load the values, untick the ones you don't need, and run.")
    OPERATION = "split"

    def build(self):
        form = self.group("Input", QFormLayout())
        self.layer_cb, self.sel_chk = self.layer_input(form)
        self.field_cb = QgsFieldComboBox()
        frow = QHBoxLayout()
        frow.addWidget(self.field_cb, 1)
        load = QPushButton("Load values")
        style.set_role(load, "secondary", "mActionRefresh.svg")
        load.clicked.connect(self.load_values)
        frow.addWidget(load)
        form.addRow("Split by field:", frow)
        self.layer_cb.layerChanged.connect(self._on_layer)
        self.field_cb.fieldChanged.connect(lambda _f: self.values.clear())

        vbox = self.group("Values", stretch=1)
        self.values = QListWidget()
        vbox.addWidget(self.values, 1)
        vrow = QHBoxLayout()
        for text, state in (("All", True), ("None", False)):
            b = QPushButton(text)
            b.clicked.connect(lambda _c=False, s=state: self._check_all(s))
            vrow.addWidget(b)
        vrow.addStretch(1)
        self.count_lbl = QLabel()
        vrow.addWidget(self.count_lbl)
        vbox.addLayout(vrow)

        oform = self.group("Output", QFormLayout())
        self.fmt_cb = QComboBox()
        self.fmt_cb.addItems(list(exporter.FORMATS))
        self.fmt_cb.setCurrentText(self.db.get_setting("split_format", exporter.DEFAULT_FORMAT))
        oform.addRow("Format:", self.fmt_cb)
        self.folder = FolderPicker(self.db, "split_folder")
        oform.addRow("Folder:", self.folder)
        self.pattern = QLineEdit(self.db.get_setting("split_pattern", "{layer}_{value}"))
        self.pattern.setToolTip("Placeholders: {layer}, {field}, {value}, {n} (running number)")
        oform.addRow("File name:", self.pattern)
        self.footer.addStretch(1)
        self.add_run("Split", self.run_split)

    def _on_layer(self, layer):
        self.field_cb.setLayer(layer)
        self.values.clear()
        self.count_lbl.setText("")

    def _check_all(self, state):
        for i in range(self.values.count()):
            self.values.item(i).setCheckState(Qt.CheckState.Checked if state
                                              else Qt.CheckState.Unchecked)

    def load_values(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        field = self.field_cb.currentField()
        if not field:
            self.dlg.show_error(self.TITLE, "Choose the field to split by.")
            return
        fn = unique_values_job(layer, field, self.selected(self.sel_chk))
        self.dlg.run_callable(fn, "Reading values", self.OPERATION,
                              {"layer": layer.name(), "field": field},
                              on_success=self._show_values)

    def _show_values(self, counter):
        if counter is None:
            return
        self.values.clear()
        items = sorted(counter.items(), key=lambda kv: (kv[0] is None, str(kv[0])))
        for value, n in items:
            it = QListWidgetItem(f"{'NULL' if value is None else value}   ({n:,})")
            it.setData(ROLE, value)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked)
            self.values.addItem(it)
        self.count_lbl.setText(f"{len(items):,} unique value(s)")
        if len(items) > 500:
            self.dlg.notify(f"{len(items):,} values: that is a lot of files.", "Warning")

    def run_split(self):
        if self.busy():
            return
        layer = self.layer_cb.current_layer()
        if not self.check_input(layer, self.sel_chk):
            return
        values = [self.values.item(i).data(ROLE) for i in range(self.values.count())
                  if self.values.item(i).checkState() == Qt.CheckState.Checked]
        if not values:
            self.dlg.show_error(self.TITLE, "Load the values and tick at least one.")
            return
        folder = self.folder.path()
        fmt = exporter.format_by_label(self.fmt_cb.currentText())
        err = exporter.validate_batch(folder, "", fmt, 1)
        if err:
            self.dlg.show_error(self.TITLE, err)
            return
        plan = exporter.plan_split(values, fmt, folder, layer.name(),
                                   self.field_cb.currentField(), self.pattern.text().strip())
        existing = exporter.existing_outputs([p for _v, p in plan])
        if existing:
            if not self.dlg.ask("Overwrite", f"{len(existing)} file(s) already exist and will "
                                "be overwritten. Continue?"):
                return
            for p in existing:
                try:
                    os.remove(p)
                except OSError as exc:
                    self.dlg.show_error(self.TITLE, f"Cannot overwrite {p}: {exc}")
                    return
        self.folder.remember()
        self.db.set_setting("split_format", fmt.label)
        self.db.set_setting("split_pattern", self.pattern.text().strip())
        steps = split_steps(layer, self.field_cb.currentField(), plan,
                            self.selected(self.sel_chk), fmt)

        def _done(_r):
            if self.dlg.add_to_map_chk.isChecked() and len(plan) <= 50:
                for _v, p in plan:
                    self.dlg.handle_output(p, None)
            self.dlg.notify(f"Wrote {len(plan)} file(s) to {folder}", "Success")

        self.dlg.run_steps(steps, f"Splitting {layer.name()}", self.OPERATION,
                           {"layer": layer.name(), "field": self.field_cb.currentField(),
                            "files": len(plan), "output": folder}, on_success=_done)
