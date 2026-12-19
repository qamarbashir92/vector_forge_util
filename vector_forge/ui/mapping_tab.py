"""Tab 1 - Data Mapping & Merge."""

import os

from qgis.PyQt import sip
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import style
from ..core import mapper
from ..core.processor import MergeJob, crs_label
from .widgets import ROLE_ID, LayerComboBox, OutputPathWidget

COL_PRIMARY, COL_SECOND, COL_OUTPUT, COL_INCLUDE = range(4)


class MappingTab(QWidget):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self._watched = []  # layers whose updatedFields we listen to
        self._build()

    # ----------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)

        box = QGroupBox("Layers")
        form = QFormLayout(box)
        self.primary_cb = LayerComboBox()
        self.secondary_cb = LayerComboBox()
        swap = QPushButton("Swap")
        swap.setToolTip("Swap primary and 2nd layer")
        swap.clicked.connect(self._swap)
        row2 = QHBoxLayout()
        row2.addWidget(self.secondary_cb, 1)
        row2.addWidget(swap)

        self.primary_crs_lbl = self._crs_label()
        self.secondary_crs_lbl = self._crs_label()
        col1 = QVBoxLayout()
        col1.setSpacing(2)
        col1.addWidget(self.primary_cb)
        col1.addWidget(self.primary_crs_lbl)
        col2 = QVBoxLayout()
        col2.setSpacing(2)
        col2.addLayout(row2)
        col2.addWidget(self.secondary_crs_lbl)
        form.addRow("Primary Layer:", col1)
        form.addRow("2nd Layer:", col2)

        # CRS check: status and reproject option on a single line
        crs_row = QHBoxLayout()
        crs_row.setContentsMargins(0, 0, 0, 0)
        self.crs_status_lbl = QLabel("")
        crs_row.addWidget(self.crs_status_lbl)
        crs_row.addSpacing(16)
        self.reproject_chk = QCheckBox("Reproject 2nd layer to primary CRS")
        self.reproject_chk.setToolTip(
            "The merge needs both layers in the same CRS. When ticked, the 2nd layer is "
            "reprojected (native:reprojectlayer) to the primary layer's CRS before merging.")
        self.reproject_chk.toggled.connect(lambda _c: self._update_info())
        crs_row.addWidget(self.reproject_chk)
        crs_row.addStretch(1)
        form.addRow("CRS check:", crs_row)
        self.info_lbl = QLabel("")
        self.info_lbl.setWordWrap(True)
        form.addRow("", self.info_lbl)
        root.addWidget(box)

        tools = QHBoxLayout()
        tools.addWidget(QLabel("<b>Field mapping</b> (Primary column → 2nd layer column)"))
        tools.addStretch(1)
        for text, slot in (("Auto-match", self.auto_match),
                           ("Include all", lambda: self._set_all_include(True)),
                           ("Include none", lambda: self._set_all_include(False)),
                           ("Reset names", self._reset_names)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            tools.addWidget(b)
        root.addLayout(tools)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Primary Field", "2nd Layer Field", "Output Field Name", "Include"])
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(COL_PRIMARY, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(COL_SECOND, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(COL_OUTPUT, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(COL_INCLUDE, QHeaderView.ResizeMode.ResizeToContents)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        root.addWidget(self.table, 1)

        out_box = QGroupBox("Output")
        ol = QVBoxLayout(out_box)
        self.keep_src_chk = QCheckBox("Keep source info fields ('layer', 'path') added by merge")
        ol.addWidget(self.keep_src_chk)
        self.output = OutputPathWidget(self.dlg.db, "merge_output")
        ol.addWidget(self.output)
        self.run_btn = QPushButton("Merge && Export")
        style.set_role(self.run_btn, "primary", "mActionMergeFeatures.svg",
                       "Check the inputs, then merge both layers into the output file")
        self.run_btn.setMinimumHeight(32)
        self.run_btn.setMinimumWidth(170)
        self.run_btn.clicked.connect(self.run_merge)
        ol.addWidget(self.run_btn, 0, Qt.AlignmentFlag.AlignRight)
        root.addWidget(out_box)

        self.primary_cb.layerChanged.connect(self._on_primary_changed)
        self.secondary_cb.layerChanged.connect(self._on_secondary_changed)

    @staticmethod
    def _crs_label():
        lbl = QLabel("")
        lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl.setStyleSheet("color: #9aa0a6; padding-left: 4px;")  # light grey
        return lbl

    # ---------------------------------------------------------------- layers
    def set_layers(self, layers):
        p_changed = self.primary_cb.set_layers(layers)
        prim = self.primary_cb.current_layer_id()
        sec = self.secondary_cb.current_layer_id()
        preferred = sec
        if (not sec or sec == prim) and len(layers) > 1:
            preferred = next((lyr.id() for lyr in layers if lyr.id() != prim), None)
        s_changed = self.secondary_cb.set_layers(layers, preferred)
        if not p_changed and not s_changed and self.table.rowCount() == 0 and prim:
            self._rebuild_rows(keep_edits=False)

    def _swap(self):
        p, s = self.primary_cb.current_layer_id(), self.secondary_cb.current_layer_id()
        if not p or not s:
            return
        self.primary_cb.blockSignals(True)
        self.primary_cb.select_layer_id(s)
        self.primary_cb.blockSignals(False)
        self.secondary_cb.blockSignals(True)
        self.secondary_cb.select_layer_id(p)
        self.secondary_cb.blockSignals(False)
        self._watch_layers()
        self._rebuild_rows(keep_edits=False)

    def _on_primary_changed(self, layer):
        if layer is not None and self.secondary_cb.current_layer_id() == layer.id():
            other = next((self.secondary_cb.itemData(i, ROLE_ID)
                          for i in range(self.secondary_cb.count())
                          if self.secondary_cb.itemData(i, ROLE_ID) != layer.id()), None)
            if other:
                self.secondary_cb.blockSignals(True)
                self.secondary_cb.select_layer_id(other)
                self.secondary_cb.blockSignals(False)
        self._watch_layers()
        self._rebuild_rows(keep_edits=False)

    def _on_secondary_changed(self, _layer):
        self._watch_layers()
        self._rebuild_rows(keep_edits=True)

    def unwatch_layers(self):
        for lyr in self._watched:
            # Layers removed by QgsProject.clear() are already deleted: touching
            # their signals would crash QGIS.
            try:
                if sip.isdeleted(lyr):
                    continue
                pairs = ((lyr.updatedFields, self._on_fields_changed),
                         (lyr.crsChanged, self._update_info),
                         (lyr.willBeDeleted, self._forget_layer))
            except RuntimeError:  # deleted behind sip's back
                continue
            for sig, slot in pairs:
                try:
                    sig.disconnect(slot)
                except (TypeError, RuntimeError):
                    pass
        self._watched = []

    def _forget_layer(self):
        """A watched layer is about to be deleted: stop tracking it."""
        sender = self.sender()
        self._watched = [lyr for lyr in self._watched
                         if not sip.isdeleted(lyr) and lyr is not sender]

    def _watch_layers(self):
        """Re-match automatically when either layer's columns change."""
        self.unwatch_layers()
        for lyr in (self.primary_cb.current_layer(), self.secondary_cb.current_layer()):
            if lyr is not None and lyr not in self._watched:
                lyr.updatedFields.connect(self._on_fields_changed)
                lyr.crsChanged.connect(self._update_info)  # CRS labels stay current
                lyr.willBeDeleted.connect(self._forget_layer)
                self._watched.append(lyr)

    def _on_fields_changed(self):
        self._rebuild_rows(keep_edits=True)

    def _update_info(self):
        p, s = self.primary_cb.current_layer(), self.secondary_cb.current_layer()
        self.primary_crs_lbl.setText(self._layer_info(p))
        self.secondary_crs_lbl.setText(self._layer_info(s))
        if not p or not s:
            self._set_message("Add at least two vector layers to the project.")
            self._set_status("", "#000")
            self._set_reproject_enabled(False)
            return
        self._set_message("Primary and 2nd layer are the same layer."
                          if p.id() == s.id() else "")

        job = MergeJob(p, s, [], "", reproject_secondary=True)
        invalid = job.crs_errors()  # with reprojection allowed only invalid CRSs remain
        if invalid:
            which = " and ".join(
                n for n, lyr in (("primary", p), ("2nd layer", s)) if not lyr.crs().isValid())
            self._set_status(f"✖ No valid CRS on {which}", "#d9534f", "\n".join(invalid))
            self._set_reproject_enabled(False)
        elif job.crs_mismatch():
            self._set_reproject_enabled(True)
            pair = f"{s.crs().authid() or 'custom'} → {p.crs().authid() or 'custom'}"
            if self.reproject_chk.isChecked():
                self._set_status(f"⚠ CRSs differ ({pair}), will reproject", "#d4932c")
            else:
                self._set_status(f"⚠ CRSs differ ({pair})", "#d9534f",
                                 "Tick the option, or you'll be asked when merging.")
        else:
            self._set_reproject_enabled(False)
            what = "no geometry" if not p.isSpatial() else (p.crs().authid() or "custom")
            self._set_status(f"✔ Same CRS ({what})", "#5cb85c")

    @staticmethod
    def _layer_info(layer):
        """'CRS: EPSG:4326 - WGS 84   ·   1,234 features' (shown under a dropdown)."""
        if layer is None:
            return ""
        n = layer.featureCount()
        count = f"{n:,} feature{'s' if n != 1 else ''}" if n >= 0 else "unknown count"
        return f"CRS: {crs_label(layer)}   ·   {count}"

    def _set_message(self, text):
        """Problem line under the CRS check (hidden when there is nothing to say)."""
        self.info_lbl.setText(f"<span style='color:#d9534f'>{text}</span>" if text else "")
        self.info_lbl.setVisible(bool(text))

    def _set_status(self, text, color, tooltip=""):
        self.crs_status_lbl.setText(f"<span style='color:{color}'>{text}</span>")
        self.crs_status_lbl.setToolTip(tooltip)

    def _set_reproject_enabled(self, enabled):
        self.reproject_chk.setEnabled(enabled)
        self.reproject_chk.setVisible(enabled)  # only offered when the CRSs differ
        if not enabled and self.reproject_chk.isChecked():
            self.reproject_chk.blockSignals(True)
            self.reproject_chk.setChecked(False)
            self.reproject_chk.blockSignals(False)
        p = self.primary_cb.current_layer()
        target = p.crs().authid() if (p is not None and enabled) else ""
        self.reproject_chk.setText("Reproject 2nd layer to primary CRS"
                                   + (f" ({target})" if target else ""))

    # ----------------------------------------------------------------- table
    def _rebuild_rows(self, keep_edits: bool):
        self._update_info()
        p, s = self.primary_cb.current_layer(), self.secondary_cb.current_layer()
        previous = self.rows() if keep_edits else None
        self.table.setRowCount(0)
        if p is None:
            return
        p_fields = p.fields()
        s_names = s.fields().names() if s is not None else []
        rows = mapper.build_rows(p_fields.names(), s_names, previous)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            fld = p_fields.field(row.primary_field)
            item = QTableWidgetItem(f"{row.primary_field}  ({fld.typeName()})")
            item.setData(ROLE_ID, row.primary_field)
            item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.table.setItem(i, COL_PRIMARY, item)

            combo = QComboBox()
            combo.addItem(mapper.NONE_LABEL, None)
            for n in s_names:
                combo.addItem(n, n)
            idx = combo.findData(row.secondary_field) if row.secondary_field else 0
            combo.setCurrentIndex(max(idx, 0))
            self.table.setCellWidget(i, COL_SECOND, combo)

            edit = QLineEdit(row.output_name)
            self.table.setCellWidget(i, COL_OUTPUT, edit)

            holder = QWidget()
            hl = QHBoxLayout(holder)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chk = QCheckBox()
            chk.setChecked(row.include)
            hl.addWidget(chk)
            self.table.setCellWidget(i, COL_INCLUDE, holder)

    def _row_widgets(self, i):
        combo = self.table.cellWidget(i, COL_SECOND)
        edit = self.table.cellWidget(i, COL_OUTPUT)
        holder = self.table.cellWidget(i, COL_INCLUDE)
        chk = holder.findChild(QCheckBox) if holder else None
        return combo, edit, chk

    def rows(self):
        out = []
        for i in range(self.table.rowCount()):
            item = self.table.item(i, COL_PRIMARY)
            combo, edit, chk = self._row_widgets(i)
            if item is None or combo is None:
                continue
            out.append(mapper.MappingRow(
                primary_field=item.data(ROLE_ID),
                secondary_field=combo.currentData(),
                output_name=edit.text().strip(),
                include=chk.isChecked()))
        return out

    def auto_match(self):
        self._rebuild_rows(keep_edits=True)
        self.dlg.notify("Fields auto-matched.", "Info", 2)

    def _set_all_include(self, state):
        for i in range(self.table.rowCount()):
            _c, _e, chk = self._row_widgets(i)
            if chk:
                chk.setChecked(state)

    def _reset_names(self):
        for i in range(self.table.rowCount()):
            _c, edit, _k = self._row_widgets(i)
            edit.setText(self.table.item(i, COL_PRIMARY).data(ROLE_ID))

    # ------------------------------------------------------------------- run
    def run_merge(self):
        if self.dlg.is_busy():
            return
        p, s = self.primary_cb.current_layer(), self.secondary_cb.current_layer()
        out = self.output.path()
        job = MergeJob(p, s, self.rows(), out, self.keep_src_chk.isChecked(),
                       temp_path_factory=self.dlg.db.temp_path,
                       reproject_secondary=self.reproject_chk.isChecked())

        # 1) CRS check: different CRSs are never merged silently.
        if p is not None and s is not None and job.crs_mismatch() \
                and not job.reproject_secondary and not MergeJob(
                    p, s, [], "", reproject_secondary=True).crs_errors():
            if not self.dlg.ask(
                    "CRS mismatch",
                    "The layers use different coordinate reference systems:\n\n"
                    f"Primary:  {crs_label(p)}\n2nd layer:  {crs_label(s)}\n\n"
                    "Reproject the 2nd layer to the primary CRS and continue?"):
                self.dlg.notify("Merge cancelled: layers have different CRSs.", "Warning")
                return
            self.reproject_chk.setChecked(True)
            job.reproject_secondary = True

        # 2) Full validation (layers, CRS, geometry, mapping, output path).
        res = job.validate()
        if not self.dlg.confirm_validation(res, "Merge & Export"):
            return
        self.output.remember()
        try:
            steps = job.steps()  # re-validates; refuses to build an invalid merge
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error("Merge & Export", str(exc))
            return
        name = os.path.splitext(os.path.basename(out))[0]
        self.dlg.run_steps(
            steps, "Merging layers", "merge",
            {"primary": p.name(), "secondary": s.name(), "output": out,
             "primary_crs": p.crs().authid(), "secondary_crs": s.crs().authid(),
             "reprojected": job.needs_reprojection(),
             "fields": [r.__dict__ for r in self.rows() if r.include]},
            on_success=lambda _r: self.dlg.handle_output(out, name))
