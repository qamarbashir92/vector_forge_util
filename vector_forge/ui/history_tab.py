"""Tab 4 - History & Log (reads the plugin's SQLite log database)."""

import os

from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from qgis.PyQt.QtCore import Qt

from . import style


def _fill(table, headers, rows):
    table.clear()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            table.setItem(r, c, QTableWidgetItem("" if v is None else str(v)))
    table.resizeColumnsToContents()
    table.horizontalHeader().setStretchLastSection(True)


class HistoryTab(QWidget):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        for text, slot in (("Reload", self.reload),
                           ("Clean temp files", self.clean_temp),
                           ("Clear history", self.clear),
                           ("Open data folder", self.open_folder)):
            b = QPushButton(text)
            if text == "Clear history":
                style.set_role(b, "danger")
            b.clicked.connect(slot)
            bar.addWidget(b)
        bar.addStretch(1)
        self.db_lbl = QLabel(f"<small>{dlg.db.path}</small>")
        bar.addWidget(self.db_lbl)
        root.addLayout(bar)
        split = QSplitter(Qt.Orientation.Vertical)
        self.runs = QTableWidget()
        self.logs = QTableWidget()
        for t in (self.runs, self.logs):
            t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
            split.addWidget(t)
        root.addWidget(split, 1)

    def reload(self):
        _fill(self.runs, ["#", "Started", "Operation", "Status", "Seconds", "Output", "Message"],
              self.dlg.db.recent_runs())
        _fill(self.logs, ["Time", "Level", "Source", "Message"], self.dlg.db.recent_logs())

    def clean_temp(self):
        if self.dlg.is_busy():
            return
        self.dlg.loader_start("Cleaning temporary files")
        try:
            n = self.dlg.db.cleanup_temp(0)
            self.dlg.db.info(f"Removed {n} temp file(s)", "history")
        finally:
            self.dlg.loader_stop()
        self.dlg.notify(f"Removed {n} temporary file(s).", "Info")
        self.reload()

    def clear(self):
        if QMessageBox.question(self, "VectorForge", "Delete all run history and log lines?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.dlg.db.clear_history()
        self.reload()

    def open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.dlg.db.path)))
