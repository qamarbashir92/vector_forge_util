"""VectorForge single-window dialog: global top bar + tabs + loader overlay.

The dialog owns the "busy" state. Every user action goes through
``loader_start`` / ``run_steps`` / ``run_callable`` which show the animated
loader overlay (blocking further clicks) until the work finishes.
"""

import os
from functools import partial

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
)

from ..core.logdb import LogDB
from ..core.qgis_utils import message_level, project_vector_layers
from ..core.worker import CallableTask, ProcessingPipeline
from .history_tab import HistoryTab
from .loader import LoaderOverlay
from .mapping_tab import MappingTab
from .sql_tab import SqlTab
from .transform_tab import TransformTab

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class MainDialog(QDialog):
    def __init__(self, iface, db: LogDB = None, parent=None):
        super().__init__(parent or (iface.mainWindow() if iface else None))
        self.iface = iface
        self.db = db or LogDB()
        self._busy = False
        self._job = None  # running ProcessingPipeline / CallableTask (keep alive!)
        self._cursor_overridden = False

        self.setWindowTitle("VectorForge")
        self.setWindowIcon(QIcon(os.path.join(PLUGIN_DIR, "icon.svg")))
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.WindowMinMaxButtonsHint
                            | Qt.WindowType.WindowCloseButtonHint)
        self.resize(980, 760)
        self._build()

        self.loader = LoaderOverlay(self)

        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.setInterval(150)
        self._sync_timer.timeout.connect(lambda: self.refresh_layers(show_loader=False))
        proj = QgsProject.instance()
        proj.layersAdded.connect(self._schedule_sync)
        proj.layersRemoved.connect(self._schedule_sync)
        proj.cleared.connect(self._schedule_sync)

        self.refresh_layers(show_loader=False)
        self.db.info("Dialog opened", "ui")

    # ----------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.refresh_btn = QPushButton(QgsApplication.getThemeIcon("mActionRefresh.svg"),
                                       "Refresh")
        self.refresh_btn.setToolTip("Reload vector layers from the QGIS Layers panel")
        self.refresh_btn.clicked.connect(lambda: self.refresh_layers(show_loader=True))
        bar.addWidget(self.refresh_btn)
        self.layer_count_lbl = QLabel()
        bar.addWidget(self.layer_count_lbl)
        bar.addStretch(1)
        self.add_to_map_chk = QCheckBox("Add result to QGIS map")
        self.add_to_map_chk.setChecked(True)
        bar.addWidget(self.add_to_map_chk)
        root.addLayout(bar)

        self.tabs = QTabWidget()
        self.mapping_tab = MappingTab(self)
        self.sql_tab = SqlTab(self)
        self.transform_tab = TransformTab(self)
        self.history_tab = HistoryTab(self)
        self.tabs.addTab(self.mapping_tab, "Data Mapping && Merge")
        self.tabs.addTab(self.sql_tab, "SQL")
        self.tabs.addTab(self.transform_tab, "Data Tools")
        self.tabs.addTab(self.history_tab, "History && Log")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        self.status_lbl = QLabel("Ready.")
        root.addWidget(self.status_lbl)

    def _on_tab_changed(self, idx):
        if self.tabs.widget(idx) is self.history_tab:
            self.history_tab.reload()

    # ---------------------------------------------------------------- layers
    def _schedule_sync(self, *_):
        self._sync_timer.start()

    def refresh_layers(self, show_loader=True):
        if show_loader:
            if self.is_busy():
                return
            self.loader_start("Refreshing layers", "Reading the QGIS Layers panel...")
        try:
            layers = project_vector_layers()
            for tab in (self.mapping_tab, self.sql_tab, self.transform_tab):
                tab.set_layers(layers)
            self.layer_count_lbl.setText(f"{len(layers)} vector layer(s) in project")
        except Exception as exc:  # noqa: BLE001
            self.db.error(f"Refresh failed: {exc}", "ui")
            if show_loader:
                self.show_error("Refresh", str(exc))
        finally:
            if show_loader:
                self.loader_stop()

    # ------------------------------------------------------------ busy state
    def is_busy(self) -> bool:
        return self._busy

    def loader_start(self, title, message="", cancel_cb=None):
        self._busy = True
        if not self._cursor_overridden:
            QApplication.setOverrideCursor(Qt.CursorShape.BusyCursor)
            self._cursor_overridden = True
        self.status_lbl.setText(title + "...")
        self.loader.start(title, message, cancel_cb)

    def loader_stop(self, callback=None):
        if self._cursor_overridden:
            QApplication.restoreOverrideCursor()
            self._cursor_overridden = False

        def _after():
            self._busy = False
            self.status_lbl.setText("Ready.")
            if callback:
                callback()

        self.loader.stop(_after)

    def run_steps(self, steps, title, operation, log_params, on_success=None,
                  keep_loader=False, on_finally=None):
        """Run Processing ``steps`` in background tasks behind the loader."""
        if self._busy and not keep_loader:
            return
        run_id = self.db.start_run(operation, log_params)
        pipe = ProcessingPipeline(steps, self)
        self._job = pipe
        self.loader_start(title, "Starting...", cancel_cb=pipe.cancel)
        pipe.progress.connect(self.loader.set_progress)
        pipe.finished.connect(partial(self._job_done, run_id, operation,
                                      (log_params or {}).get("output", ""),
                                      on_success, on_finally))
        try:
            pipe.start()
        except Exception as exc:  # noqa: BLE001
            self._job_done(run_id, operation, "", None, on_finally, False, {}, str(exc))

    def run_callable(self, fn, title, operation, log_params, on_success=None,
                     keep_loader=False, on_finally=None):
        """Run a Python callable in a QgsTask behind the loader."""
        if self._busy and not keep_loader:
            return
        run_id = self.db.start_run(operation, log_params)

        def _done(ok, result, error):
            self._job_done(run_id, operation, "", on_success, on_finally,
                           ok, result, error)

        task = CallableTask(f"VectorForge: {title}", fn, _done)
        self._job = task
        self.loader_start(title, "Running in background...", cancel_cb=task.cancel)
        QgsApplication.taskManager().addTask(task)

    def _job_done(self, run_id, operation, output, on_success, on_finally,
                  ok, results, error):
        cancelled = (not ok) and "Cancelled" in (error or "")
        status = "success" if ok else ("cancelled" if cancelled else "failed")
        try:
            self.db.finish_run(run_id, status, output, "" if ok else error)
        except Exception:  # noqa: BLE001
            pass
        self._job = None

        def _after():
            try:
                if ok:
                    if on_success:
                        on_success(results)
                elif cancelled:
                    self.notify(f"{operation}: cancelled.", "Warning")
                else:
                    self.db.error(error, operation)
                    self.show_error(operation, "The operation failed.", error)
            except Exception as exc:  # noqa: BLE001
                self.show_error(operation, str(exc))
            finally:
                if on_finally:
                    on_finally()
                if self.tabs.currentWidget() is self.history_tab:
                    self.history_tab.reload()

        self.loader_stop(_after)

    # ---------------------------------------------------------------- output
    def handle_output(self, path, name):
        name = name or os.path.splitext(os.path.basename(path))[0]
        self.db.info(f"Wrote {path}", "output")
        if self.add_to_map_chk.isChecked():
            lyr = QgsVectorLayer(path, name, "ogr")
            if lyr.isValid():
                QgsProject.instance().addMapLayer(lyr)
                self.notify(f"Saved and added to map: {path}", "Success")
                return
            self.notify(f"Saved, but could not load result: {path}", "Warning")
            return
        self.notify(f"Saved: {path}", "Success")

    # ------------------------------------------------------------- messaging
    def notify(self, msg, level="Info", duration=6):
        self.status_lbl.setText(msg)
        if self.iface is not None:
            self.iface.messageBar().pushMessage("VectorForge", msg,
                                                level=message_level(level),
                                                duration=duration)

    def show_error(self, title, msg, detail=None):
        self.db.error(f"{title}: {msg} {detail or ''}".strip(), "ui")
        if self.iface is not None:
            self.iface.messageBar().pushMessage("VectorForge", f"{title}: {msg.splitlines()[0]}",
                                                level=message_level("Critical"), duration=8)
        box = QMessageBox(QMessageBox.Icon.Critical, f"VectorForge — {title}", msg,
                          QMessageBox.StandardButton.Ok, self)
        if detail:
            box.setDetailedText(detail)
        box.exec()

    def ask(self, title, text) -> bool:
        """Yes/No question; returns True for Yes."""
        ans = QMessageBox.question(self, f"VectorForge — {title}", text)
        return ans == QMessageBox.StandardButton.Yes

    def confirm_validation(self, res, title) -> bool:
        """Show errors (abort) or warnings (ask to continue)."""
        if res.errors:
            self.show_error(title, "Please fix the following:\n\n• " + "\n• ".join(res.errors))
            return False
        if res.warnings:
            ans = QMessageBox.question(
                self, f"VectorForge — {title}",
                "Warnings:\n\n• " + "\n• ".join(res.warnings) + "\n\nContinue?")
            return ans == QMessageBox.StandardButton.Yes
        return True

    # --------------------------------------------------------------- closing
    def closeEvent(self, event):
        if self._busy and self._job is not None:
            ans = QMessageBox.question(self, "VectorForge",
                                       "An operation is running. Cancel it and close?")
            if ans != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._job.cancel()
        super().closeEvent(event)

    def cleanup(self):
        proj = QgsProject.instance()
        for sig in (proj.layersAdded, proj.layersRemoved, proj.cleared):
            try:
                sig.disconnect(self._schedule_sync)
            except (TypeError, RuntimeError):
                pass
        self.mapping_tab.unwatch_layers()
        self.transform_tab.cleanup()
        if self._job is not None:
            self._job.cancel()
        self.db.info("Dialog closed", "ui")
