"""QGIS plugin entry: toolbar button + Vector menu item opening the dialog."""

import os

from qgis.PyQt.QtGui import QIcon

try:  # Qt6 / QGIS 4
    from qgis.PyQt.QtGui import QAction
except ImportError:  # Qt5 / QGIS 3
    from qgis.PyQt.QtWidgets import QAction

from .core.logdb import LogDB
from .core.qgis_utils import log_ignored_error

PLUGIN_DIR = os.path.dirname(os.path.abspath(__file__))
MENU = "&VectorForge"


class VectorForgePlugin:
    def __init__(self, iface):
        self.iface = iface
        self.action = None
        self.help_action = None
        self.dialog = None
        self.db = None

    def initGui(self):  # noqa: N802 - QGIS API name
        self.db = LogDB()
        # Purge intermediate files older than one day from previous sessions.
        try:
            self.db.cleanup_temp(max_age_s=24 * 3600)
        except Exception:  # noqa: BLE001
            log_ignored_error("Could not clean up old temporary files.")
        self.action = QAction(QIcon(os.path.join(PLUGIN_DIR, "icon.svg")),
                              "VectorForge", self.iface.mainWindow())
        self.action.setToolTip("VectorForge: mapping & merge, spatial SQL, transforms")
        self.action.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToVectorMenu(MENU, self.action)
        self.help_action = QAction("User guide", self.iface.mainWindow())
        self.help_action.setToolTip("Open the VectorForge user guide in your browser")
        self.help_action.triggered.connect(self.open_guide)
        self.iface.addPluginToVectorMenu(MENU, self.help_action)
        self.db.info("Plugin loaded", "plugin")

    def unload(self):
        if self.dialog is not None:
            # Never let a cleanup error stop the unload: the toolbar icon and
            # menu entry below must always be removed, or reloading duplicates them.
            for step in (self.dialog.cleanup, self.dialog.close, self.dialog.deleteLater):
                try:
                    step()
                except Exception as exc:  # noqa: BLE001
                    if self.db is not None:
                        self.db.error(f"Unload: {step.__name__} failed: {exc}", "plugin")
            self.dialog = None
        if self.help_action is not None:
            self.iface.removePluginVectorMenu(MENU, self.help_action)
            self.help_action.deleteLater()
            self.help_action = None
        if self.action is not None:
            self.iface.removePluginVectorMenu(MENU, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action.deleteLater()
            self.action = None
        if self.db is not None:
            self.db.info("Plugin unloaded", "plugin")

    def run(self):
        if self.dialog is None:
            from .ui.main_dialog import MainDialog
            self.dialog = MainDialog(self.iface, self.db)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()

    def open_guide(self):
        from qgis.PyQt.QtCore import QUrl
        from qgis.PyQt.QtGui import QDesktopServices

        from .core.help_text import guide_url
        QDesktopServices.openUrl(QUrl(guide_url("getting-started")))
