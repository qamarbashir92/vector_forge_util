"""VectorForge single-window dialog: top bar + sidebar of tools + loader overlay.

Tool pages are listed in a grouped sidebar (``SECTIONS``) and created the
first time they are opened.

The dialog owns the "busy" state. Every user action goes through
``loader_start`` / ``run_steps`` / ``run_callable`` which show the animated
loader overlay (blocking further clicks) until the work finishes.
"""

import importlib
import os
from functools import partial

from qgis.core import QgsApplication, QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import QSize, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QFont, QIcon, QPalette
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QHeaderView,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QTreeWidgetItemIterator,
    QVBoxLayout,
    QWidget,
)

from ..core import help_text
from ..core.logdb import LogDB
from ..core.qgis_utils import log_ignored_error, message_level, project_vector_layers
from ..core.worker import CallableTask, ProcessingPipeline
from . import style
from .loader import LoaderOverlay

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ROLE_KEY = Qt.ItemDataRole.UserRole

# (section title, [(key, label, module, class, theme icon, keywords)])
SECTIONS = (
    ("MERGE & QUERY", (
        ("mapping", "Mapping & Merge", "mapping_tab", "MappingTab",
         "mActionMergeFeatures.svg", "merge append combine schema fields"),
        ("sql", "SQL", "sql_tab", "SqlTab", "mIconVirtualLayer.svg",
         "query select spatialite virtual"),
        ("join", "Table Join", "join_page", "TableJoinPage", "mIconTableLayer.svg",
         "attribute join csv excel table key lookup"),
        ("spatial_join", "Spatial Join", "spatial_join_page", "SpatialJoinPage",
         "mActionAddAllToOverview.svg", "location nearest within intersect count points"),
    )),
    ("QUALITY", (
        ("health", "Health Check", "health_page", "HealthPage", "mIconWarning.svg",
         "validate invalid fix geometry qa qc crs null empty"),
        ("dupes", "Duplicates", "dupes_page", "DuplicatesPage", "mActionEditCopy.svg",
         "duplicate same double remove"),
        ("topology", "Topology", "topology_page", "TopologyPage",
         "mActionVertexTool.svg", "gaps overlaps dangles undershoot"),
        ("compare", "Compare Layers", "compare_page", "ComparePage",
         "mActionShowSelectedLayers.svg", "diff change version update"),
    )),
    ("EDIT", (
        ("attrs", "Attribute Editor", "attr_page", "AttributeEditorPage",
         "mActionOpenTable.svg", "field rename type delete reorder area length calculate "
         "fill null replace trim case id xy"),
        ("simplify", "Simplify", "simplify_page", "SimplifyPage",
         "mActionSimplify.svg", "generalize vertices reduce"),
        ("coords", "Coords → Points", "coords_page", "CoordsPage",
         "mActionCapturePoint.svg", "coordinates lat lon dms utm csv points"),
    )),
    ("EXPORT", (
        ("export", "Batch Export", "export_page", "BatchExportPage",
         "mActionFileSaveAs.svg", "save convert format geopackage shapefile kml csv"),
        ("split", "Split by Attribute", "split_page", "SplitPage",
         "mActionSplitFeatures.svg", "separate per value files"),
    )),
    ("ANALYZE", (
        ("stats", "Statistics", "stats_page", "StatsPage", "mActionCalculateField.svg",
         "summary group by sum mean count statistics"),
    )),
    ("AUTOMATE", (
        ("workflows", "Workflows", "workflow_page", "WorkflowPage",
         "processingModel.svg", "chain model recipe batch steps"),
        ("tools", "Data Tools ★", "transform_tab", "TransformTab",
         "processingAlgorithm.svg", "processing toolbox algorithm buffer clip"),
    )),
    ("", (
        ("history", "History & Log", "history_tab", "HistoryTab",
         "mIconHistory.svg", "log runs temp"),
    )),
)
PAGE_INFO = {key: (label, mod, cls, icon, kw) for _t, items in SECTIONS
             for key, label, mod, cls, icon, kw in items}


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
        self.setStyleSheet(style.stylesheet(self._is_dark()))
        self._build()
        style.polish_buttons(self)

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
        self._pages = {}      # key -> created page widget
        self._layers = []
        root = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.side_btn = QToolButton()
        self.side_btn.setText("☰")
        self.side_btn.setToolTip("Show / hide the tool list")
        self.side_btn.setCheckable(True)
        self.side_btn.setChecked(True)
        self.side_btn.toggled.connect(lambda on: self.sidebar.setVisible(on))
        bar.addWidget(self.side_btn)
        self.refresh_btn = QPushButton(QgsApplication.getThemeIcon("mActionRefresh.svg"),
                                       "Refresh")
        self.refresh_btn.setToolTip("Reload vector layers from the QGIS Layers panel")
        self.refresh_btn.clicked.connect(lambda: self.refresh_layers(show_loader=True))
        bar.addWidget(self.refresh_btn)
        self.layer_count_lbl = QLabel()
        bar.addWidget(self.layer_count_lbl)
        bar.addStretch(1)
        self.find_edit = QLineEdit()
        self.find_edit.setPlaceholderText("🔍 Find tool...")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.setMaximumWidth(220)
        self.find_edit.textChanged.connect(self._filter_nav)
        self.find_edit.returnPressed.connect(self._open_first_match)
        bar.addWidget(self.find_edit)
        self.add_to_map_chk = QCheckBox("Add result to QGIS map")
        self.add_to_map_chk.setChecked(True)
        bar.addWidget(self.add_to_map_chk)
        bar.addWidget(self._build_help_button())
        root.addLayout(bar)
        root.addWidget(self._build_welcome())

        split = QSplitter(Qt.Orientation.Horizontal)
        self.sidebar = QWidget()
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(0, 0, 0, 0)
        self.nav = self._build_nav()
        side.addWidget(self.nav)
        split.addWidget(self.sidebar)

        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(2)
        right_lay.addWidget(self._build_help_panel())
        self.stack = QStackedWidget()
        right_lay.addWidget(self.stack, 1)
        split.addWidget(right)
        split.setStretchFactor(1, 1)
        split.setSizes([190, 800])
        root.addWidget(split, 1)

        self.status_lbl = QLabel("Ready.")
        root.addWidget(self.status_lbl)
        last = self.db.get_setting("last_page", "mapping")
        self.open_page(last if last in PAGE_INFO else "mapping")

    # ------------------------------------------------------------------ help
    def _build_help_button(self):
        btn = QToolButton()
        btn.setText("? Help")
        btn.setToolTip("Open the user guide for the current tool")
        btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        btn.clicked.connect(lambda: self.open_help(self.current_key()))
        menu = QMenu(btn)
        menu.addAction("Guide for this tool", lambda: self.open_help(self.current_key()))
        menu.addAction("Getting started", lambda: self.open_url(
            help_text.guide_url("getting-started")))
        menu.addAction("All tools (user guide)", lambda: self.open_url(help_text.doc_url()))
        menu.addAction("FAQ and troubleshooting", lambda: self.open_url(
            help_text.guide_url("faq")))
        menu.addSeparator()
        menu.addAction("Show welcome tips", lambda: self.welcome.setVisible(True))
        menu.addAction("Report a problem...", lambda: self.open_url(help_text.ISSUES_URL))
        btn.setMenu(menu)
        self.help_btn = btn
        return btn

    def _build_welcome(self):
        self.welcome = QFrame()
        self.welcome.setObjectName("vfWelcome")
        c = self._panel_colors()
        self.welcome.setStyleSheet(
            f"#vfWelcome{{background:{c['welcome_bg']}; border:1px solid {c['welcome_border']};"
            f" border-radius:4px}} #vfWelcome QLabel{{color:{c['text']}; background:transparent}}")
        lay = QHBoxLayout(self.welcome)
        lay.setContentsMargins(8, 4, 4, 4)
        msg = QLabel("<b>Welcome to VectorForge!</b> Pick a tool on the left, choose a layer, "
                     "set the options and press the Run button at the bottom. Each tool has "
                     "a <b>How to use</b> panel, and <b>? Help</b> opens the full guide.")
        msg.setWordWrap(True)
        lay.addWidget(msg, 1)
        start = QPushButton("Getting started")
        style.set_role(start, "secondary", "mActionHelpContents.svg")
        start.clicked.connect(lambda: self.open_url(help_text.guide_url("getting-started")))
        lay.addWidget(start)
        close = QPushButton("Got it")
        close.clicked.connect(self._dismiss_welcome)
        lay.addWidget(close)
        self.welcome.setVisible(self.db.get_setting("welcome_done", "") != "1")
        return self.welcome

    def _is_dark(self):
        return self.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _panel_colors(self):
        """Colours for the welcome and help panels that stay readable in both
        light and dark QGIS themes (text colour is set explicitly, never
        inherited, so it can't end up white on a light background)."""
        if self._is_dark():
            return {"text": "#e8e8e8", "link": "#8cc4ff",
                    "welcome_bg": "#1f3550", "welcome_border": "#3d5f86",
                    "help_bg": "#33332d", "help_border": "#55554a"}
        return {"text": "#202020", "link": "#0b57d0",
                "welcome_bg": "#eef4fb", "welcome_border": "#b9cde4",
                "help_bg": "#f7f7f2", "help_border": "#e0e0d0"}

    def _dismiss_welcome(self):
        self.welcome.setVisible(False)
        self.db.set_setting("welcome_done", "1")

    def _build_help_panel(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(6, 0, 6, 0)
        lay.setSpacing(2)
        self.help_toggle = QToolButton()
        self.help_toggle.setCheckable(True)
        self.help_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.help_toggle.setAutoRaise(True)
        self.help_toggle.setText("How to use this tool")
        self.help_toggle.toggled.connect(self._set_help_open)
        lay.addWidget(self.help_toggle)
        self.help_lbl = QLabel()
        self.help_lbl.setWordWrap(True)
        self.help_lbl.setTextFormat(Qt.TextFormat.RichText)
        self.help_lbl.setOpenExternalLinks(True)
        c = self._panel_colors()
        self.help_lbl.setStyleSheet(
            f"QLabel{{background:{c['help_bg']}; color:{c['text']};"
            f" border:1px solid {c['help_border']}; border-radius:4px; padding:6px}}")
        lay.addWidget(self.help_lbl)
        opened = self.db.get_setting("help_panel_open", "0") == "1"
        self.help_toggle.setChecked(opened)
        self._set_help_open(opened)
        return box

    def _set_help_open(self, on):
        self.help_toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.help_lbl.setVisible(bool(on) and bool(self.help_lbl.text()))
        self.db.set_setting("help_panel_open", "1" if on else "0")

    def _update_help(self, key):
        html = help_text.help_html(key).replace(
            "<a href=", f"<a style='color:{self._panel_colors()['link']}' href=")
        self.help_lbl.setText(html)
        self.help_toggle.setVisible(bool(html))
        self.help_lbl.setVisible(bool(html) and self.help_toggle.isChecked())

    def current_key(self):
        it = self.nav.currentItem()
        return it.data(0, ROLE_KEY) if it is not None else None

    def open_help(self, key=None):
        self.open_url(help_text.doc_url(key))

    def open_url(self, url):
        if not QDesktopServices.openUrl(QUrl(url)):
            self.notify(f"Could not open the browser. The guide is at: {url}", "Warning", 10)

    # ----------------------------------------------------------- navigation
    def page(self, key, create=True):
        """The page widget for ``key`` (created on first use)."""
        if key in self._pages or not create:
            return self._pages.get(key)
        _label, mod, cls, _icon, _kw = PAGE_INFO[key]
        module = importlib.import_module(f"{__package__}.{mod}")
        widget = getattr(module, cls)(self)
        self._pages[key] = widget
        style.polish_buttons(widget)
        self.stack.addWidget(widget)
        if hasattr(widget, "set_layers"):
            widget.set_layers(self._layers)
        return widget

    def _build_nav(self):
        """Tool tree: one expandable item per group, the tools as its children."""
        nav = QTreeWidget()
        nav.setObjectName("vfNav")
        nav.setHeaderHidden(True)
        nav.setColumnCount(1)
        nav.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        nav.setRootIsDecorated(True)
        nav.setIndentation(16)
        nav.setAnimated(True)
        nav.setExpandsOnDoubleClick(False)
        nav.setUniformRowHeights(False)
        nav.setIconSize(QSize(20, 20))
        nav.setMinimumWidth(210)
        nav.setMaximumWidth(320)
        nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav.setTextElideMode(Qt.TextElideMode.ElideRight)
        nav.setStyleSheet(
            "#vfNav{font-size:10.5pt; outline:0}"
            "#vfNav::item{padding:5px 4px; border-radius:3px}"
            "#vfNav::item:hover{background:rgba(128,128,128,45)}"
            "#vfNav::item:selected{background:palette(highlight);"
            " color:palette(highlighted-text)}")

        base = QFont(nav.font())
        base.setPointSizeF(10.5)
        group_font = QFont(base)
        group_font.setBold(True)
        group_font.setPointSizeF(10.5)
        collapsed = set(filter(None, str(self.db.get_setting("nav_collapsed", "")).split(",")))
        self._nav_groups = []
        for title, items in SECTIONS:
            parent = None
            if title:
                parent = QTreeWidgetItem(nav, [title.title()])
                parent.setFont(0, group_font)
                parent.setFlags(Qt.ItemFlag.ItemIsEnabled)
                parent.setData(0, ROLE_KEY, None)
                parent.setSizeHint(0, QSize(10, 30))
                self._nav_groups.append(parent)
            for key, label, _m, _c, icon, kw in items:
                it = QTreeWidgetItem([label])
                qicon = QgsApplication.getThemeIcon(icon)
                if qicon.isNull():  # icon missing in this QGIS version: keep text aligned
                    qicon = QgsApplication.getThemeIcon("processingAlgorithm.svg")
                it.setIcon(0, qicon)
                it.setFont(0, base)
                it.setData(0, ROLE_KEY, key)
                it.setToolTip(0, f"{label}: {kw}")
                it.setSizeHint(0, QSize(10, 28))
                if parent is not None:
                    parent.addChild(it)
                else:
                    nav.addTopLevelItem(it)
            if parent is not None:
                parent.setExpanded(title not in collapsed)

        nav.itemClicked.connect(self._on_nav_clicked)
        nav.itemExpanded.connect(lambda _i: self._save_nav_state())
        nav.itemCollapsed.connect(lambda _i: self._save_nav_state())
        nav.currentItemChanged.connect(self._on_nav)
        return nav

    def _on_nav_clicked(self, item, _col=0):
        if item.data(0, ROLE_KEY) is None and item.childCount():
            item.setExpanded(not item.isExpanded())   # a click on a group toggles it

    def _save_nav_state(self):
        if self.find_edit.text().strip():
            return  # the filter expands groups; don't remember that
        closed = [g.text(0).upper() for g in self._nav_groups if not g.isExpanded()]
        self.db.set_setting("nav_collapsed", ",".join(closed))

    def _tool_items(self):
        it = QTreeWidgetItemIterator(self.nav)
        while it.value():
            item = it.value()
            if item.data(0, ROLE_KEY):
                yield item
            it += 1

    def nav_visible_labels(self):
        """Labels of the visible tree rows, top to bottom (groups and tools)."""
        out = []
        it = QTreeWidgetItemIterator(self.nav)
        while it.value():
            item = it.value()
            if not item.isHidden() and (item.parent() is None or not item.parent().isHidden()):
                out.append(item.text(0))
            it += 1
        return out

    def open_page(self, key):
        for it in self._tool_items():
            if it.data(0, ROLE_KEY) == key:
                if it.parent() is not None:
                    it.parent().setExpanded(True)
                self.nav.setCurrentItem(it)
                return

    def _on_nav(self, item, _prev=None):
        key = item.data(0, ROLE_KEY) if item is not None else None
        if not key:
            return
        try:
            w = self.page(key)
        except Exception as exc:  # noqa: BLE001
            import traceback
            self.show_error("Open tool", f"Could not open '{PAGE_INFO[key][0]}': {exc}",
                            traceback.format_exc())
            return
        self.stack.setCurrentWidget(w)
        self._update_help(key)
        self.db.set_setting("last_page", key)
        if key == "history":
            w.reload()

    def _filter_nav(self, text):
        q = text.strip().lower()
        for it in self._tool_items():
            label, _m, _c, _i, kw = PAGE_INFO[it.data(0, ROLE_KEY)]
            show = not q or all(w in (label + " " + kw).lower() for w in q.split())
            it.setHidden(not show)
        collapsed = set(filter(None, str(self.db.get_setting("nav_collapsed", "")).split(",")))
        for g in self._nav_groups:
            any_shown = any(not g.child(i).isHidden() for i in range(g.childCount()))
            g.setHidden(bool(q) and not any_shown)
            g.setExpanded(bool(q) or g.text(0).upper() not in collapsed)

    def _open_first_match(self):
        for it in self._tool_items():
            if not it.isHidden() and (it.parent() is None or not it.parent().isHidden()):
                self.nav.setCurrentItem(it)
                return

    # compatibility with code that addressed the old tabs directly
    @property
    def mapping_tab(self):
        return self.page("mapping")

    @property
    def sql_tab(self):
        return self.page("sql")

    @property
    def transform_tab(self):
        return self.page("tools")

    @property
    def history_tab(self):
        return self.page("history")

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
            self._layers = layers
            for w in list(self._pages.values()):
                if hasattr(w, "set_layers"):
                    w.set_layers(layers)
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
            log_ignored_error("Could not record the run in the history database.")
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
                hist = self._pages.get("history")
                if hist is not None and self.stack.currentWidget() is hist:
                    hist.reload()

        self.loader_stop(_after)

    # ---------------------------------------------------------------- output
    def handle_output(self, path, name, force=False, uri=None):
        """Log the written file and (optionally) add it to the map. ``force``
        adds it even when 'Add result to QGIS map' is off (temporary files)."""
        name = name or os.path.splitext(os.path.basename(path))[0]
        self.db.info(f"Wrote {path}", "output")
        if force or self.add_to_map_chk.isChecked():
            lyr = QgsVectorLayer(uri or path, name, "ogr")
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
        for key, w in list(self._pages.items()):
            try:
                if key == "mapping":
                    w.unwatch_layers()
                elif hasattr(w, "cleanup"):
                    w.cleanup()
            except Exception:  # noqa: BLE001
                log_ignored_error(f"Cleanup of the '{key}' page failed.")
        if self._job is not None:
            self._job.cancel()
        self.db.info("Dialog closed", "ui")
