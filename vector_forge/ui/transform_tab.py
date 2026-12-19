"""Tab 3 - Data Tools.

A searchable dropdown over the vector tools of the QGIS Processing Toolbox
(raster, mesh and point cloud tools are left out). Picking a tool
embeds that tool's own QGIS dialog (parameters, Run, Log, Help) inside this
tab, so the user fills in the inputs and runs it there. While a tool runs,
the plugin loader overlay is shown (progress + Cancel) and blocks repeat clicks.
"""

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QModelIndex, Qt, QTimer
from qgis.PyQt.QtGui import QStandardItem, QStandardItemModel
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QCompleter,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from . import style
from ..core.qgis_utils import log_ignored_error, toolbox_entries
from ..core.transforms import favourite_ids, rank_tools

PLACEHOLDER = ("<div style='color:#666'><h3>Pick a QGIS vector tool</h3>"
               "Type in the search box above (for example <i>buffer</i>, <i>clip</i>, "
               "<i>reproject</i>, <i>dissolve</i>, <i>join</i>) or use a favourite button.<br>"
               "Press ☆ next to the search box to add the open tool to your favourites; "
               "right-click a favourite to remove it.<br>"
               "The tool's QGIS window opens here. Fill in its inputs and press "
               "<b>Run</b>.</div>")


class TransformTab(QWidget):
    def __init__(self, dlg):
        super().__init__(dlg)
        self.dlg = dlg
        self._entries = []
        self._icons = {}
        self._by_id = {}
        self._tool = None       # embedded QGIS algorithm dialog
        self._tool_id = None
        self._run = None        # state of the running tool
        self._watch = QTimer(self)
        self._watch.setInterval(250)
        self._watch.timeout.connect(self._watch_tick)
        self._reload_timer = QTimer(self)
        self._reload_timer.setSingleShot(True)
        self._reload_timer.setInterval(300)
        self._reload_timer.timeout.connect(self.reload_tools)
        self._build()
        self.reload_tools()
        reg = QgsApplication.processingRegistry()
        reg.providerAdded.connect(self._reload_timer.start)
        reg.providerRemoved.connect(self._reload_timer.start)

    # ----------------------------------------------------------------- build
    def _build(self):
        root = QVBoxLayout(self)
        row = QHBoxLayout()
        row.addWidget(QLabel("<b>Tool:</b>"))
        self.tool_cb = QComboBox()
        self.tool_cb.setEditable(True)
        self.tool_cb.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.tool_cb.setMaxVisibleItems(20)
        self.tool_cb.lineEdit().setPlaceholderText(
            "Search vector tools (name, id, group or tag)...")
        self.tool_cb.lineEdit().setClearButtonEnabled(True)
        self.tool_cb.activated.connect(self._on_combo_activated)

        self._cmodel = QStandardItemModel(self)
        self.completer = QCompleter(self._cmodel, self)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.completer.setMaxVisibleItems(15)
        self.completer.activated[QModelIndex].connect(self._on_completer_activated)
        self.tool_cb.setCompleter(self.completer)
        self.tool_cb.lineEdit().textEdited.connect(self._on_search)
        self.tool_cb.lineEdit().returnPressed.connect(self._on_return)
        row.addWidget(self.tool_cb, 1)
        self.star_btn = QToolButton()
        self.star_btn.setText("☆")
        self.star_btn.setToolTip("Add the open tool to your favourites")
        self.star_btn.setEnabled(False)
        self.star_btn.clicked.connect(self.toggle_favourite)
        row.addWidget(self.star_btn)
        self.count_lbl = QLabel()
        row.addWidget(self.count_lbl)
        root.addLayout(row)

        self.quick = QHBoxLayout()
        root.addLayout(self.quick)
        self._build_favourites()

        self.host = QWidget()
        self.host_layout = QVBoxLayout(self.host)
        self.host_layout.setContentsMargins(0, 0, 0, 0)
        self.placeholder = QLabel(PLACEHOLDER)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setWordWrap(True)
        self.host_layout.addWidget(self.placeholder)
        root.addWidget(self.host, 1)

    # ------------------------------------------------------------ favourites
    def _favourites(self):
        return favourite_ids(self.dlg.db.get_setting("favourite_tools", None))

    def _build_favourites(self):
        while self.quick.count():
            it = self.quick.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        self.quick.addWidget(QLabel("★ Favourites:"))
        reg = QgsApplication.processingRegistry()
        for alg_id in self._favourites():
            alg = reg.algorithmById(alg_id)
            if alg is None:
                continue
            b = QPushButton(alg.icon(), alg.displayName())
            style.set_role(b, "normal")
            b.setToolTip(f"{alg_id}\nRight-click to remove from favourites")
            b.clicked.connect(lambda _c=False, a=alg_id: self.open_tool(a))
            b.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            b.customContextMenuRequested.connect(
                lambda _pos, a=alg_id, w=b: self._fav_menu(a, w))
            self.quick.addWidget(b)
        self.quick.addStretch(1)
        self._update_star()

    def _fav_menu(self, alg_id, widget):
        menu = QMenu(widget)
        for text, fn in (("Remove from favourites", lambda: self._set_favourite(alg_id, False)),
                         ("Move left", lambda: self._move_favourite(alg_id, -1)),
                         ("Move right", lambda: self._move_favourite(alg_id, 1))):
            act = menu.addAction(text)
            act.triggered.connect(lambda _c=False, f=fn: f())
        menu.exec(widget.mapToGlobal(widget.rect().bottomLeft()))

    def _set_favourite(self, alg_id, on):
        favs = [a for a in self._favourites() if a != alg_id]
        if on:
            favs.append(alg_id)
        self.dlg.db.set_setting("favourite_tools", favs)
        self._build_favourites()

    def _move_favourite(self, alg_id, d):
        favs = self._favourites()
        i = favs.index(alg_id) if alg_id in favs else -1
        j = i + d
        if i < 0 or not 0 <= j < len(favs):
            return
        favs[i], favs[j] = favs[j], favs[i]
        self.dlg.db.set_setting("favourite_tools", favs)
        self._build_favourites()

    def toggle_favourite(self):
        if self._tool_id:
            self._set_favourite(self._tool_id, self._tool_id not in self._favourites())

    def _update_star(self):
        on = bool(self._tool_id) and self._tool_id in self._favourites()
        self.star_btn.setEnabled(bool(self._tool_id))
        self.star_btn.setText("★" if on else "☆")
        self.star_btn.setToolTip("Remove from favourites" if on else
                                 "Add the open tool to your favourites")

    # ------------------------------------------------------------- tool list
    def set_layers(self, _layers):
        """Layers are chosen inside the embedded QGIS tool; nothing to sync."""

    def reload_tools(self):
        reg = QgsApplication.processingRegistry()
        self._entries = rank_tools("", toolbox_entries(), limit=100000)
        self._by_id = {e.alg_id: e for e in self._entries}
        self._icons = {}
        text = self.tool_cb.currentText()
        self.tool_cb.blockSignals(True)
        self.tool_cb.clear()
        for i, e in enumerate(self._entries):
            alg = reg.algorithmById(e.alg_id)
            if alg is not None:
                self._icons[e.alg_id] = alg.icon()
                self.tool_cb.addItem(alg.icon(), e.name, e.alg_id)
            else:
                self.tool_cb.addItem(e.name, e.alg_id)
            self.tool_cb.setItemData(i, e.label, Qt.ItemDataRole.ToolTipRole)
        idx = self.tool_cb.findData(self._tool_id) if self._tool_id else -1
        self.tool_cb.setCurrentIndex(idx)
        if idx < 0:
            names = {e.name for e in self._entries}
            self.tool_cb.setEditText(text if text in names else "")
        self.tool_cb.blockSignals(False)
        self.count_lbl.setText(f"{len(self._entries)} vector tools")

    def _on_search(self, text):
        matches = rank_tools(text, self._entries, limit=150)
        self._cmodel.clear()
        for e in matches:
            item = QStandardItem(e.name)
            icon = self._icons.get(e.alg_id)
            if icon is not None:
                item.setIcon(icon)
            item.setToolTip(e.label)
            item.setData(e.alg_id, Qt.ItemDataRole.UserRole)
            self._cmodel.appendRow(item)
        if text.strip() and matches:
            self.completer.complete()

    def _on_completer_activated(self, index):
        alg_id = index.data(Qt.ItemDataRole.UserRole) if index.isValid() else None
        if alg_id:
            self.open_tool(alg_id)

    def _on_combo_activated(self, index):
        alg_id = self.tool_cb.itemData(index)
        if alg_id:
            self.open_tool(alg_id)

    def _on_return(self):
        text = self.tool_cb.currentText()
        cur = self._by_id.get(self._tool_id)
        if cur is not None and cur.name == text:
            return  # the completer already opened this tool (names may repeat)
        best = rank_tools(text, self._entries, limit=1)
        alg_id = best[0].alg_id if best else None
        if alg_id:
            self.open_tool(alg_id)

    # ------------------------------------------------------------ embedding
    def current_tool(self):
        return self._tool

    def open_tool(self, alg_id):
        """Embed the QGIS dialog of ``alg_id`` in this tab."""
        if self.dlg.is_busy():
            return
        if alg_id == self._tool_id and self._tool is not None:
            return
        alg = QgsApplication.processingRegistry().createAlgorithmById(alg_id)
        if alg is None:
            self.dlg.show_error("Open tool", f"Processing tool '{alg_id}' is not available.")
            return
        self.dlg.loader_start("Opening tool", alg.displayName())
        try:
            tool = self._create_tool_dialog(alg)
            self._close_tool()
            tool.setWindowFlags(Qt.WindowType.Widget)
            self.placeholder.hide()
            self.host_layout.addWidget(tool)
            tool.show()
            # QgsProcessingAlgorithmDialogBase shadows QDialog.finished with a
            # method, so listen to accepted/rejected (Close button, Esc, close()).
            tool.rejected.connect(lambda t=tool: self._on_tool_closed(t))
            tool.accepted.connect(lambda t=tool: self._on_tool_closed(t))
            if hasattr(tool, "algorithmAboutToRun"):
                tool.algorithmAboutToRun.connect(lambda _ctx, t=tool: self._on_about_to_run(t))
                tool.algorithmFinished.connect(
                    lambda ok, _res, t=tool: self._on_alg_finished(t, ok))
            self._tool, self._tool_id = tool, alg_id
            self._update_star()
            idx = self.tool_cb.findData(alg_id)
            self.tool_cb.blockSignals(True)
            self.tool_cb.setCurrentIndex(idx)
            self.tool_cb.blockSignals(False)
            self.dlg.db.info(f"Opened tool {alg_id}", "transform")
        except Exception as exc:  # noqa: BLE001
            self.dlg.show_error("Open tool", f"Could not open '{alg_id}': {exc}")
        finally:
            self.dlg.loader_stop()

    def _create_tool_dialog(self, alg):
        widget = None
        try:
            widget = alg.createCustomParametersWidget(self.host)
        except TypeError:
            widget = alg.createCustomParametersWidget()
        if widget is None:
            from processing.gui.AlgorithmDialog import AlgorithmDialog
            widget = AlgorithmDialog(alg, parent=self.host)
        if not isinstance(widget, QDialog):
            raise RuntimeError("This tool uses a custom window that cannot be embedded.")
        return widget

    def _close_tool(self):
        tool, self._tool, self._tool_id = self._tool, None, None
        if tool is None:
            return
        for sig in (tool.rejected, tool.accepted):
            try:
                sig.disconnect()
            except (TypeError, RuntimeError):
                pass
        tool.hide()
        self.host_layout.removeWidget(tool)
        tool.close()
        tool.deleteLater()

    def _on_tool_closed(self, tool):
        """The tool's own Close button (or auto-close after success)."""
        if tool is not self._tool:
            return
        if self._run is not None:
            self._end_run()
        self._close_tool()
        self.placeholder.show()
        self._update_star()
        self.tool_cb.setCurrentIndex(-1)
        self.tool_cb.setEditText("")

    # ---------------------------------------------------- run → loader glue
    def _on_about_to_run(self, tool):
        if tool is not self._tool or self._run is not None:
            return
        name = tool.algorithm().displayName() if hasattr(tool, "algorithm") else self._tool_id
        self._run = {"id": self.dlg.db.start_run("transform", {"tool": self._tool_id}),
                     "ok": None, "name": name}
        self.dlg.loader_start(f"Running {name}", "Checking parameters...",
                              cancel_cb=self._cancel_run)
        fb = getattr(tool, "feedback", None)
        if fb is not None:
            fb.progressChanged.connect(
                lambda p: self.dlg.loader.set_progress(p, f"{name}: {int(p)}%"))
        self._watch.start()

    def _on_alg_finished(self, tool, ok):
        if tool is self._tool and self._run is not None:
            self._run["ok"] = bool(ok)
            self._end_run()

    def _watch_tick(self):
        """End the loader if the tool stopped without algorithmFinished
        (parameter check failed, user declined a prompt, results not loaded)."""
        if self._run is None:
            self._watch.stop()
            return
        if QApplication.activeModalWidget() is not None:
            return  # a QGIS question / warning box is open: wait for the user
        tool = self._tool
        if tool is None or tool.isHidden():
            self._end_run()
            return
        try:
            running = not tool.runButton().isEnabled()
        except (AttributeError, RuntimeError):
            running = False
        if not running:
            self._end_run()

    def _cancel_run(self):
        tool = self._tool
        fb = getattr(tool, "feedback", None) if tool is not None else None
        if fb is not None:
            fb.cancel()
        try:
            if tool is not None and tool.cancelButton().isEnabled():
                tool.cancelButton().click()
        except (AttributeError, RuntimeError):
            pass

    def _end_run(self):
        self._watch.stop()
        run, self._run = self._run, None
        if run is None:
            return
        ok = run["ok"]
        status = "success" if ok else ("failed" if ok is False else "not run")
        try:
            self.dlg.db.finish_run(run["id"], status, "", "" if ok else
                                   "See the tool's Log tab for details.")
        except Exception:  # noqa: BLE001
            log_ignored_error("Could not record the workflow run in the history database.")

        def _after():
            if ok:
                self.dlg.notify(f"{run['name']} finished.", "Success")
            elif ok is False:
                self.dlg.notify(f"{run['name']} failed. See the tool's Log tab.", "Warning")

        self.dlg.loader_stop(_after)

    def cleanup(self):
        reg = QgsApplication.processingRegistry()
        for sig in (reg.providerAdded, reg.providerRemoved):
            try:
                sig.disconnect(self._reload_timer.start)
            except (TypeError, RuntimeError):
                pass
        self._watch.stop()
        self._close_tool()
