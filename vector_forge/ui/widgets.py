"""Reusable widgets: project-synced layer combo / checklist, output path picker."""

import os
import re

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QWidget,
)

from ..core import paths
from ..core.qgis_utils import geometry_type_name

ROLE_ID = Qt.ItemDataRole.UserRole


def layer_label(lyr) -> str:
    gt = geometry_type_name(lyr) if lyr.isSpatial() else "Table"
    return f"{lyr.name()}  [{gt}]"


class LayerComboBox(QComboBox):
    """Combo of vector layers keyed by layer id; keeps selection on refresh."""

    layerChanged = pyqtSignal(object)  # QgsVectorLayer or None

    def __init__(self, parent=None, allow_empty=False, layer_filter=None):
        super().__init__(parent)
        self.allow_empty = allow_empty
        self.layer_filter = layer_filter
        self.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(18)
        self.currentIndexChanged.connect(lambda _i: self.layerChanged.emit(self.current_layer()))

    def current_layer_id(self):
        return self.currentData(ROLE_ID)

    def current_layer(self):
        lid = self.current_layer_id()
        return QgsProject.instance().mapLayer(lid) if lid else None

    def set_layers(self, layers, preferred_id=None) -> bool:
        """Repopulate. Returns True if the selected layer changed."""
        old = self.current_layer_id()
        keep = preferred_id or old
        self.blockSignals(True)
        self.clear()
        if self.allow_empty:
            self.addItem("<None>", None)
        for lyr in layers:
            if self.layer_filter and not self.layer_filter(lyr):
                continue
            self.addItem(layer_label(lyr), lyr.id())
        idx = self.findData(keep, ROLE_ID) if keep else -1
        self.setCurrentIndex(idx if idx >= 0 else (0 if self.count() else -1))
        self.blockSignals(False)
        changed = self.current_layer_id() != old
        if changed:
            self.layerChanged.emit(self.current_layer())
        return changed

    def select_layer_id(self, layer_id):
        idx = self.findData(layer_id, ROLE_ID)
        if idx >= 0:
            self.setCurrentIndex(idx)


class LayerCheckList(QListWidget):
    """Checkable list of layers; check state preserved across refreshes."""

    checkedChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.itemChanged.connect(lambda _i: self.checkedChanged.emit())

    def set_layers(self, layers, labels=None):
        checked = set(self.checked_ids())
        self.blockSignals(True)
        self.clear()
        for i, lyr in enumerate(layers):
            text = labels[i] if labels else layer_label(lyr)
            it = QListWidgetItem(text)
            it.setData(ROLE_ID, lyr.id())
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if lyr.id() in checked
                             else Qt.CheckState.Unchecked)
            self.addItem(it)
        self.blockSignals(False)
        self.checkedChanged.emit()

    def checked_ids(self):
        return [self.item(i).data(ROLE_ID) for i in range(self.count())
                if self.item(i).checkState() == Qt.CheckState.Checked]

    def checked_layers(self):
        proj = QgsProject.instance()
        return [lyr for lyr in (proj.mapLayer(i) for i in self.checked_ids()) if lyr]


class OutputPathWidget(QWidget):
    """QLineEdit + Browse... for .gpkg / .shp / .geojson outputs.

    With ``allow_temp`` an empty path means "temporary file" (the page then
    asks ``LogDB.temp_path`` for one)."""

    def __init__(self, db, setting_key, parent=None, placeholder="Output file path",
                 allow_temp=False, file_filter=None):
        super().__init__(parent)
        self.db = db
        self.setting_key = setting_key
        self.allow_temp = allow_temp
        self.file_filter = file_filter or paths.FILE_FILTER
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(self)
        exts = ", ".join(re.findall(r"\*(\.\w+)", self.file_filter))
        if allow_temp:
            self.edit.setPlaceholderText(f"Leave empty for a temporary layer, or choose a "
                                         f"file ({exts})")
            self.edit.setToolTip("Temporary layers are files in the plugin's data/tmp "
                                 "folder and are deleted after one day.\n"
                                 "Choose a file to keep the result.")
        else:
            self.edit.setPlaceholderText(f"{placeholder} ({exts})")
        self.edit.setClearButtonEnabled(True)
        btn = QPushButton("Browse...", self)
        btn.clicked.connect(self.browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)
        last = db.get_setting(setting_key, "")
        if last:
            self.edit.setText(last)

    def path(self) -> str:
        return self.edit.text().strip()

    def remember(self):
        self.db.set_setting(self.setting_key, self.path())
        if self.path():
            self.db.set_setting("last_dir", os.path.dirname(self.path()))

    def is_temp(self) -> bool:
        return self.allow_temp and not self.path()

    def browse(self):
        start = self.path() or self.db.get_setting("last_dir", "") or os.path.expanduser("~")
        path, flt = QFileDialog.getSaveFileName(self, "Output file", start, self.file_filter)
        if path:
            self.edit.setText(ensure_filter_extension(path, flt))
            self.remember()


def ensure_filter_extension(path: str, selected_filter: str) -> str:
    """Add the extension of the chosen file-dialog filter when missing."""
    m = re.search(r"\*(\.[\w.]+)", selected_filter or "")
    if not m:
        return paths.ensure_extension(path, selected_filter)
    ext = m.group(1)
    return path if path.lower().endswith(ext.lower()) else path + ext


class FolderPicker(QWidget):
    """QLineEdit + Browse... for an output folder (remembered in settings)."""

    def __init__(self, db, setting_key, parent=None):
        super().__init__(parent)
        self.db = db
        self.setting_key = setting_key
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Output folder")
        self.edit.setClearButtonEnabled(True)
        btn = QPushButton("Browse...", self)
        btn.clicked.connect(self.browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)
        self.edit.setText(db.get_setting(setting_key, "") or "")

    def path(self) -> str:
        return self.edit.text().strip()

    def remember(self):
        self.db.set_setting(self.setting_key, self.path())

    def browse(self):
        start = self.path() or self.db.get_setting("last_dir", "") or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Output folder", start)
        if path:
            self.edit.setText(path)
            self.remember()


class FieldCheckList(QListWidget):
    """Checkable list of field names."""

    def set_fields(self, names, checked=None, keep=True):
        old = set(self.checked()) if keep else set()
        want = set(checked) if checked is not None else old
        self.clear()
        for n in names:
            it = QListWidgetItem(n)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if n in want else Qt.CheckState.Unchecked)
            self.addItem(it)

    def checked(self):
        return [self.item(i).text() for i in range(self.count())
                if self.item(i).checkState() == Qt.CheckState.Checked]

    def set_all(self, state: bool):
        for i in range(self.count()):
            self.item(i).setCheckState(Qt.CheckState.Checked if state
                                       else Qt.CheckState.Unchecked)


def field_names_of(layer):
    return layer.fields().names() if layer is not None else []
