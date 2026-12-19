"""Batch Export: save several layers at once, to one GeoPackage or one file each."""

import os

from qgis.gui import QgsProjectionSelectionWidget
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from ..core import exporter
from ..core.qgis_utils import open_file_sources
from ..core.steps import export_steps
from .page_base import ToolPage
from .widgets import FolderPicker, OutputPathWidget


class BatchExportPage(ToolPage):
    TITLE = "Batch Export"
    RUN_ICON = "mActionFileSave.svg"
    DESCRIPTION = ("Export several layers in one go: all into one GeoPackage, or one file "
                   "per layer in any common format, with optional reprojection.")
    OPERATION = "export"

    def build(self):
        top = QHBoxLayout()
        self.body.addLayout(top, 1)
        from qgis.PyQt.QtWidgets import QGroupBox
        lbox = QGroupBox("Layers")
        llay = QVBoxLayout(lbox)
        self.layers = self.layer_list(llay)
        btns = QHBoxLayout()
        for text, fn in (("All", lambda: self._check(True)), ("None", lambda: self._check(False)),
                         ("Invert", self._invert)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            btns.addWidget(b)
        btns.addStretch(1)
        llay.addLayout(btns)
        top.addWidget(lbox, 1)

        obox = QGroupBox("Options")
        form = QFormLayout(obox)
        self.fmt_cb = QComboBox()
        for label in exporter.FORMATS:
            self.fmt_cb.addItem(label)
        self.fmt_cb.setCurrentText(self.db.get_setting("export_format",
                                                       exporter.DEFAULT_FORMAT))
        self.fmt_cb.currentTextChanged.connect(self._update_mode)
        form.addRow("Format:", self.fmt_cb)
        self.one_file_rb = QRadioButton("All layers into one file")
        self.per_layer_rb = QRadioButton("One file per layer")
        self.per_layer_rb.setChecked(True)
        self.one_file_rb.toggled.connect(self._update_mode)
        mode = QVBoxLayout()
        mode.addWidget(self.one_file_rb)
        mode.addWidget(self.per_layer_rb)
        form.addRow("Mode:", mode)
        self.crs_chk = QCheckBox("Reproject to")
        self.crs_w = QgsProjectionSelectionWidget()
        self.crs_w.setEnabled(False)
        self.crs_chk.toggled.connect(self.crs_w.setEnabled)
        crs_row = QHBoxLayout()
        crs_row.addWidget(self.crs_chk)
        crs_row.addWidget(self.crs_w, 1)
        form.addRow("CRS:", crs_row)
        self.sel_chk = QCheckBox("Selected features only (layers with a selection)")
        form.addRow("", self.sel_chk)
        self.folder = FolderPicker(self.db, "export_folder")
        form.addRow("Folder:", self.folder)
        self.pattern = QLineEdit(self.db.get_setting("export_pattern", "{layer}"))
        self.pattern.setToolTip("File name pattern; {layer} = layer name")
        form.addRow("File name:", self.pattern)
        self.single = OutputPathWidget(self.db, "export_single_file",
                                       file_filter="GeoPackage (*.gpkg)")
        form.addRow("File:", self.single)
        top.addWidget(obox, 1)

        self.progress_lbl = self._label("")
        self.body.addWidget(self.progress_lbl)
        self.footer.addStretch(1)
        self.add_run("Export", self.run_export)
        self._update_mode()

    @staticmethod
    def _label(text):
        from qgis.PyQt.QtWidgets import QLabel
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        return lbl

    def _check(self, state):
        from qgis.PyQt.QtCore import Qt
        for i in range(self.layers.count()):
            self.layers.item(i).setCheckState(Qt.CheckState.Checked if state
                                              else Qt.CheckState.Unchecked)

    def _invert(self):
        from qgis.PyQt.QtCore import Qt
        for i in range(self.layers.count()):
            it = self.layers.item(i)
            it.setCheckState(Qt.CheckState.Unchecked if it.checkState() == Qt.CheckState.Checked
                             else Qt.CheckState.Checked)

    def _update_mode(self, *_):
        fmt = exporter.format_by_label(self.fmt_cb.currentText())
        self.one_file_rb.setEnabled(fmt.multi_layer)
        if not fmt.multi_layer and self.one_file_rb.isChecked():
            self.per_layer_rb.setChecked(True)
        one = self.one_file_rb.isChecked()
        self.single.setEnabled(one)
        self.folder.setEnabled(not one)
        self.pattern.setEnabled(not one)

    def run_export(self):
        if self.busy():
            return
        layers = self.layers.checked_layers()
        fmt = exporter.format_by_label(self.fmt_cb.currentText())
        one = self.one_file_rb.isChecked()
        single = self.single.path() if one else ""
        folder = self.folder.path()
        err = exporter.validate_batch(folder, single, fmt, len(layers))
        if err:
            self.dlg.show_error(self.TITLE, err)
            return
        target_crs = self.crs_w.crs() if self.crs_chk.isChecked() else None
        if target_crs is not None and not target_crs.isValid():
            self.dlg.show_error(self.TITLE, "Choose a valid target CRS.")
            return
        sel = self.sel_chk.isChecked()
        if sel and not any(lyr.selectedFeatureCount() for lyr in layers):
            self.dlg.show_error(self.TITLE, "None of the ticked layers has a selection.")
            return
        targets = exporter.plan_batch([(lyr.id(), lyr.name()) for lyr in layers], fmt,
                                      folder, single, self.pattern.text().strip())
        opened = {os.path.normcase(os.path.abspath(p)) for p in open_file_sources()}
        clash = [t.path for t in targets if os.path.normcase(os.path.abspath(t.path)) in opened]
        if clash:
            self.dlg.show_error(self.TITLE, "These outputs are loaded in the project; remove "
                                "them or choose other names:\n\n" + "\n".join(sorted(set(clash))))
            return
        existing = exporter.existing_outputs([t.path for t in targets])
        if existing:
            what = ("Layers with the same names in this file will be replaced; other layers "
                    "in it are kept." if one else "These files will be overwritten:\n\n"
                    + "\n".join(existing[:15]) + ("\n..." if len(existing) > 15 else ""))
            if not self.dlg.ask("Overwrite", what + "\n\nContinue?"):
                return
            if not one:
                for p in existing:
                    try:
                        os.remove(p)
                    except OSError as exc:
                        self.dlg.show_error(self.TITLE, f"Cannot overwrite {p}: {exc}")
                        return
        self.db.set_setting("export_format", fmt.label)
        self.db.set_setting("export_pattern", self.pattern.text().strip())
        if one:
            self.single.remember()
        else:
            self.folder.remember()
        by_id = {lyr.id(): lyr for lyr in layers}
        try:
            steps = export_steps(targets, fmt, by_id, sel, target_crs, self.db.temp_path)
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error(self.TITLE, str(exc))
            return
        self.progress_lbl.setText(f"Exporting {len(targets)} layer(s)...")

        def _done(_res):
            where = single or folder
            self.progress_lbl.setText(f"✔ Exported {len(targets)} layer(s) to {where}")
            if self.dlg.add_to_map_chk.isChecked():
                for t in targets:
                    uri = f"{t.path}|layername={t.table}" if one else None
                    self.dlg.handle_output(t.path, t.table or t.layer_name, uri=uri)
            self.dlg.notify(f"Exported {len(targets)} layer(s) to {where}", "Success")

        self.dlg.run_steps(steps, "Exporting layers", self.OPERATION,
                           {"layers": [lyr.name() for lyr in layers], "format": fmt.label,
                            "output": single or folder,
                            "crs": target_crs.authid() if target_crs else ""},
                           on_success=_done)
