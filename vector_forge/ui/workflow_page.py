"""Workflows: chain processing steps, save them as a recipe, run on many layers."""

import copy
import os

from qgis.core import QgsCoordinateReferenceSystem
from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ..core import exporter, workflows
from ..core.paths import safe_file_name
from ..core.steps import workflow_steps
from .page_base import ToolPage
from .widgets import FolderPicker, LayerComboBox

SETTING = "workflows"


class WorkflowPage(ToolPage):
    TITLE = "Workflows"
    DESCRIPTION = ("Chain steps (fix, reproject, clip, dissolve, any Processing tool...) into "
                   "a workflow, save it, and run it on many layers at once.")
    OPERATION = "workflow"

    def build(self):
        self.saved = self.db.get_setting(SETTING, {}) or {}
        self.steps = []
        self._editor = None
        bar = QHBoxLayout()
        self.body.addLayout(bar)
        bar.addWidget(QLabel("Saved:"))
        self.saved_cb = QComboBox()
        self.saved_cb.setMinimumContentsLength(20)
        self.saved_cb.activated.connect(self._load_selected)
        bar.addWidget(self.saved_cb, 1)
        for text, fn in (("New", self.new), ("Save", self.save), ("Save as...", self.save_as),
                         ("Delete", self.delete), ("Import...", self.import_file),
                         ("Export...", self.export_file)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            bar.addWidget(b)

        mid = QHBoxLayout()
        self.body.addLayout(mid, 1)
        sbox = QGroupBox("Steps (each step uses the result of the previous one)")
        sl = QVBoxLayout(sbox)
        self.step_list = QListWidget()
        self.step_list.currentRowChanged.connect(self._edit_step)
        sl.addWidget(self.step_list, 1)
        srow = QHBoxLayout()
        add = QToolButton()
        add.setText("+ Add step")
        add.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(add)
        for key in workflows.STEP_ORDER:
            act = menu.addAction(workflows.STEP_TYPES[key].label)
            act.triggered.connect(lambda _c=False, k=key: self.add_step(k))
        add.setMenu(menu)
        srow.addWidget(add)
        for text, fn in (("↑", lambda: self._move(-1)), ("↓", lambda: self._move(1)),
                         ("✕ Remove", self._remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            srow.addWidget(b)
        srow.addStretch(1)
        sl.addLayout(srow)
        mid.addWidget(sbox, 1)
        ebox = QGroupBox("Step settings")
        self.edit_lay = QVBoxLayout(ebox)
        self.edit_hint = QLabel("Select a step to edit its settings.")
        self.edit_hint.setWordWrap(True)
        self.edit_lay.addWidget(self.edit_hint)
        self.edit_lay.addStretch(1)
        mid.addWidget(ebox, 1)

        bottom = QHBoxLayout()
        self.body.addLayout(bottom, 1)
        lbox = QGroupBox("Run on layers")
        ll = QVBoxLayout(lbox)
        self.layers = self.layer_list(ll)
        self.sel_chk = QCheckBox("Selected features only (layers with a selection)")
        ll.addWidget(self.sel_chk)
        bottom.addWidget(lbox, 1)
        obox = QGroupBox("Output")
        of = QFormLayout(obox)
        self.fmt_cb = QComboBox()
        self.fmt_cb.addItems(list(exporter.FORMATS))
        self.fmt_cb.setCurrentText(self.db.get_setting("workflow_format",
                                                       exporter.DEFAULT_FORMAT))
        of.addRow("Format:", self.fmt_cb)
        self.folder = FolderPicker(self.db, "workflow_folder")
        of.addRow("Folder:", self.folder)
        self.pattern = QLineEdit(self.db.get_setting("workflow_pattern", "{layer}_{workflow}"))
        self.pattern.setToolTip("Placeholders: {layer}, {workflow}")
        of.addRow("File name:", self.pattern)
        bottom.addWidget(obox, 1)
        self.footer.addStretch(1)
        self.add_run("Run workflow", self.run_workflow)
        self._refresh_saved(self.db.get_setting("workflow_last", ""))
        self._load_selected()

    # ---------------------------------------------------------------- saved
    def _refresh_saved(self, select=""):
        self.saved_cb.clear()
        self.saved_cb.addItem("<unsaved workflow>", "")
        for name in sorted(self.saved, key=str.lower):
            self.saved_cb.addItem(name, name)
        idx = self.saved_cb.findData(select)
        self.saved_cb.setCurrentIndex(idx if idx >= 0 else 0)

    def _current_name(self):
        return self.saved_cb.currentData() or ""

    def _load_selected(self, *_):
        name = self._current_name()
        self.steps = copy.deepcopy(self.saved.get(name, [])) if name else self.steps
        self.db.set_setting("workflow_last", name)
        self._redraw()

    def _persist(self):
        self.db.set_setting(SETTING, self.saved)

    def new(self):
        self.steps = []
        self.saved_cb.setCurrentIndex(0)
        self._redraw()

    def save(self):
        name = self._current_name()
        if not name:
            self.save_as()
            return
        self._commit_editor()
        self.saved[name] = copy.deepcopy(self.steps)
        self._persist()
        self.dlg.notify(f"Workflow '{name}' saved.", "Success", 3)

    def save_as(self):
        self._commit_editor()
        name, ok = QInputDialog.getText(self, "Save workflow", "Workflow name:",
                                        text=self._current_name())
        name = (name or "").strip()
        if not ok or not name:
            return
        if name in self.saved and not self.dlg.ask("Replace", f"Replace workflow '{name}'?"):
            return
        self.saved[name] = copy.deepcopy(self.steps)
        self._persist()
        self._refresh_saved(name)
        self.db.set_setting("workflow_last", name)
        self.dlg.notify(f"Workflow '{name}' saved.", "Success", 3)

    def delete(self):
        name = self._current_name()
        if not name or not self.dlg.ask("Delete", f"Delete workflow '{name}'?"):
            return
        self.saved.pop(name, None)
        self._persist()
        self._refresh_saved()
        self.new()

    def import_file(self):
        start = self.db.get_setting("last_dir", "") or os.path.expanduser("~")
        path, _f = QFileDialog.getOpenFileName(self, "Import workflows", start,
                                               "Workflow (*.json)")
        if not path:
            return
        try:
            with open(path, encoding="utf-8") as fh:
                data = workflows.loads(fh.read())
        except (OSError, ValueError) as exc:
            self.dlg.show_error(self.TITLE, f"Could not import: {exc}")
            return
        self.saved.update(data)
        self._persist()
        self._refresh_saved(next(iter(data), ""))
        self._load_selected()
        self.dlg.notify(f"Imported {len(data)} workflow(s).", "Success")

    def export_file(self):
        if not self.saved:
            self.dlg.show_error(self.TITLE, "No saved workflows to export.")
            return
        start = os.path.join(self.db.get_setting("last_dir", "") or os.path.expanduser("~"),
                             "vectorforge_workflows.json")
        path, _f = QFileDialog.getSaveFileName(self, "Export workflows", start,
                                               "Workflow (*.json)")
        if not path:
            return
        if not path.lower().endswith(".json"):
            path += ".json"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(workflows.dumps(self.saved))
        self.dlg.notify(f"Workflows exported: {path}", "Success")

    # ---------------------------------------------------------------- steps
    def add_step(self, key):
        self._commit_editor()
        self.steps.append(workflows.new_step(key))
        self._redraw(len(self.steps) - 1)

    def _move(self, d):
        self._commit_editor()
        i = self.step_list.currentRow()
        j = i + d
        if i < 0 or not 0 <= j < len(self.steps):
            return
        self.steps[i], self.steps[j] = self.steps[j], self.steps[i]
        self._redraw(j)

    def _remove(self):
        i = self.step_list.currentRow()
        if i < 0:
            return
        self._editor = None
        self.steps.pop(i)
        self._redraw(min(i, len(self.steps) - 1))

    def _redraw(self, select=-1):
        self._editor = None
        self.step_list.blockSignals(True)
        self.step_list.clear()
        for i, s in enumerate(self.steps, 1):
            err = workflows.validate_step(s)
            self.step_list.addItem(f"{i}. {workflows.describe(s)}" + ("   ⚠" if err else ""))
        self.step_list.blockSignals(False)
        if 0 <= select < len(self.steps):
            self.step_list.setCurrentRow(select)
        else:
            self._edit_step(-1)

    def _clear_editor(self):
        while self.edit_lay.count():
            it = self.edit_lay.takeAt(0)
            w = it.widget()
            if w is not None and w is not self.edit_hint:
                w.deleteLater()
        self.edit_hint.setParent(None)

    def _edit_step(self, row):
        self._commit_editor()
        self._clear_editor()
        if not 0 <= row < len(self.steps):
            self.edit_lay.addWidget(self.edit_hint)
            self.edit_hint.show()
            self.edit_lay.addStretch(1)
            return
        step = self.steps[row]
        st = workflows.STEP_TYPES[step["type"]]
        w = QWidget()
        form = QFormLayout(w)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow(QLabel(f"<b>{st.label}</b>" + (f"  <small>({st.alg_id})</small>"
                                                   if st.alg_id else "")))
        controls = {}
        p = step.setdefault("params", {})
        for key, label, kind, default in st.options:
            val = p.get(key, default)
            if kind == "crs":
                c = QgsProjectionSelectionWidget()
                c.setCrs(QgsCoordinateReferenceSystem(str(val or "EPSG:4326")))
            elif kind == "layer":
                c = LayerComboBox(allow_empty=True)
                from ..core.qgis_utils import project_vector_layers
                c.set_layers(project_vector_layers(), val or None)
            elif kind == "number":
                c = QDoubleSpinBox()
                c.setRange(-1e12, 1e12)
                c.setDecimals(6)
                c.setValue(float(val or 0))
            elif kind == "bool":
                c = QCheckBox()
                c.setChecked(bool(val))
            elif kind == "json":
                c = QPlainTextEdit(str(val or "{}"))
                c.setMaximumHeight(90)
                c.setToolTip("INPUT and OUTPUT are filled in automatically")
            else:
                c = QLineEdit(str(val or ""))
            controls[key] = (kind, c)
            form.addRow(label + ":", c)
        if st.key == "custom":
            hint = QLabel("The tool must have an INPUT and an OUTPUT parameter (most vector "
                          "tools do).")
            hint.setWordWrap(True)
            hint.setStyleSheet("color:#666")
            form.addRow(hint)
        self.edit_lay.addWidget(w)
        self.edit_lay.addStretch(1)
        self._editor = (row, controls)

    def _commit_editor(self):
        if not self._editor:
            return
        row, controls = self._editor
        if not 0 <= row < len(self.steps):
            return
        p = self.steps[row].setdefault("params", {})
        try:
            for key, (kind, c) in controls.items():
                if kind == "crs":
                    p[key] = c.crs().authid() or c.crs().toWkt()
                elif kind == "layer":
                    p[key] = c.current_layer_id() or ""
                    lyr = c.current_layer()
                    p[key + "_NAME"] = lyr.name() if lyr else ""
                elif kind == "number":
                    p[key] = c.value()
                elif kind == "bool":
                    p[key] = c.isChecked()
                elif kind == "json":
                    p[key] = c.toPlainText()
                else:
                    p[key] = c.text()
        except RuntimeError:  # widgets already deleted
            return
        it = self.step_list.item(row)
        if it is not None:
            err = workflows.validate_step(self.steps[row])
            it.setText(f"{row + 1}. {workflows.describe(self.steps[row])}"
                       + ("   ⚠" if err else ""))

    # ------------------------------------------------------------------ run
    def run_workflow(self):
        if self.busy():
            return
        self._commit_editor()
        errs = workflows.validate_workflow(self.steps)
        for i, s in enumerate(self.steps, 1):
            if s["type"] == "clip" and self.project_layer(s["params"].get("OVERLAY")) is None:
                errs.append(f"Step {i}: the clip layer is not in the project.")
        if errs:
            self.dlg.show_error(self.TITLE, "Please fix:\n\n• " + "\n• ".join(errs))
            return
        layers = self.layers.checked_layers()
        fmt = exporter.format_by_label(self.fmt_cb.currentText())
        folder = self.folder.path()
        err = exporter.validate_batch(folder, "", fmt, len(layers))
        if err:
            self.dlg.show_error(self.TITLE, err)
            return
        wf_name = safe_file_name(self._current_name() or "workflow")
        pattern = self.pattern.text().strip().replace("{workflow}", wf_name)
        targets = exporter.plan_batch([(lyr.id(), lyr.name()) for lyr in layers], fmt, folder,
                                      "", pattern)
        existing = exporter.existing_outputs([t.path for t in targets])
        if existing:
            if not self.dlg.ask("Overwrite", "These files will be overwritten:\n\n"
                                + "\n".join(existing[:15]) + "\n\nContinue?"):
                return
            for p in existing:
                try:
                    os.remove(p)
                except OSError as exc:
                    self.dlg.show_error(self.TITLE, f"Cannot overwrite {p}: {exc}")
                    return
        self.folder.remember()
        self.db.set_setting("workflow_format", fmt.label)
        self.db.set_setting("workflow_pattern", self.pattern.text().strip())
        by_id = {lyr.id(): lyr for lyr in layers}
        steps = []
        try:
            for i, t in enumerate(targets):
                lyr = by_id[t.layer_id]
                sel = self.sel_chk.isChecked() and lyr.selectedFeatureCount() > 0
                steps += workflow_steps(lyr, self.steps, t.path, self.db.temp_path, sel,
                                        prefix=f"l{i}_")
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error(self.TITLE, str(exc))
            return

        def _done(_r):
            if self.dlg.add_to_map_chk.isChecked():
                for t in targets:
                    self.dlg.handle_output(t.path, t.table)
            self.dlg.notify(f"Workflow finished for {len(targets)} layer(s).", "Success")

        self.dlg.run_steps(steps, "Running workflow", self.OPERATION,
                           {"workflow": self._current_name(), "layers": [lyr.name() for lyr
                                                                         in layers],
                            "steps": [workflows.describe(s) for s in self.steps],
                            "output": folder}, on_success=_done)
