"""Integration tests that need QGIS (skipped automatically elsewhere).

Run with QGIS's Python, e.g. on Windows:
    "C:\\Program Files\\QGIS 4.0.1\\bin\\python-qgis.bat" -m unittest tests.test_qgis_integration -v
"""
import os
import sys
import tempfile
import unittest

from tests import _path  # noqa: F401

try:
    from qgis.core import QgsApplication
    HAVE_QGIS = True
except ImportError:  # pragma: no cover
    HAVE_QGIS = False

_APP = None


def setUpModule():
    global _APP
    if not HAVE_QGIS:
        return
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    _APP = QgsApplication([], True)
    _APP.initQgis()
    plugins = os.path.join(QgsApplication.pkgDataPath(), "python", "plugins")
    if plugins not in sys.path:
        sys.path.append(plugins)
    from processing.core.Processing import Processing
    Processing.initialize()


def _layer(name, crs, fields, rows, geom="Polygon"):
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    lyr = QgsVectorLayer(f"{geom}?crs={crs}&" + "&".join(f"field={f}" for f in fields),
                         name, "memory")
    feats = []
    for wkt, attrs in rows:
        f = QgsFeature(lyr.fields())
        f.setGeometry(QgsGeometry.fromWkt(wkt))
        f.setAttributes(attrs)
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    lyr.updateExtents()
    QgsProject.instance().addMapLayer(lyr)
    return lyr


SQ = "POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))"
SQ2 = "POLYGON((0.5 0.5, 2 0.5, 2 2, 0.5 2, 0.5 0.5))"


@unittest.skipUnless(HAVE_QGIS, "QGIS not available")
class ProcessingIntegration(unittest.TestCase):
    def setUp(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        from vector_forge.core.logdb import LogDB
        self.db = LogDB(os.path.join(self.tmp.name, "data"))
        self.a = _layer("Parcels A", "EPSG:4326", ["id:integer", "Name:string(30)"],
                        [(SQ, [1, "one"]), (SQ2, [2, "two"])])
        self.b = _layer("parcels b", "EPSG:3857", ["ID:integer", "name:string(30)", "x:double"],
                        [("POLYGON((0 0, 1000 0, 1000 1000, 0 1000, 0 0))", [9, "nine", 1.5])])

    def tearDown(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        self.tmp.cleanup()

    def out(self, name):
        return os.path.join(self.tmp.name, name)

    def _check_merge(self, path, names):
        from qgis.core import QgsVectorLayer
        res = QgsVectorLayer(path, "res", "ogr")
        self.assertTrue(res.isValid())
        self.assertEqual(res.featureCount(), 3)
        flds = [f for f in res.fields().names() if f != "fid"]
        self.assertEqual(flds, names)
        self.assertEqual(res.crs().authid(), "EPSG:4326")
        vals = sorted(str(f["pk"]) for f in res.getFeatures())
        self.assertEqual(vals, ["1", "2", "9"])

    def test_merge_sync(self):
        from vector_forge.core import mapper
        from vector_forge.core.processor import MergeJob, run_steps_sync
        rows = mapper.build_rows(self.a.fields().names(), self.b.fields().names())
        rows[0].output_name = "pk"
        out = self.out("merged.gpkg")
        job = MergeJob(self.a, self.b, rows, out, temp_path_factory=self.db.temp_path,
                       reproject_secondary=True)
        v = job.validate()
        self.assertTrue(v.ok, v.errors)
        self.assertTrue(job.needs_reprojection())
        self.assertIn("Reproject 2nd layer", [s.label for s in job.steps()])
        run_steps_sync(job.steps())
        self._check_merge(out, ["pk", "Name"])

    def test_merge_crs_mismatch_blocked_without_reprojection(self):
        from vector_forge.core import mapper
        from vector_forge.core.processor import JobError, MergeJob, crs_label
        rows = mapper.build_rows(self.a.fields().names(), self.b.fields().names())
        job = MergeJob(self.a, self.b, rows, self.out("x.gpkg"),
                       temp_path_factory=self.db.temp_path)
        self.assertTrue(job.crs_mismatch())
        v = job.validate()
        self.assertFalse(v.ok)
        self.assertTrue(any("CRS mismatch" in e and "EPSG:3857" in e for e in v.errors))
        with self.assertRaises(JobError):  # steps() refuses an unvalidated merge
            job.steps()
        self.assertTrue(crs_label(self.a).startswith("EPSG:4326 - WGS 84"))

    def test_merge_same_crs_no_reprojection(self):
        from vector_forge.core import mapper
        from vector_forge.core.processor import MergeJob, run_steps_sync
        c = _layer("parcels c", "EPSG:4326", ["id:integer", "Name:string(30)"],
                   [(SQ, [7, "seven"])])
        rows = mapper.build_rows(self.a.fields().names(), c.fields().names())
        out = self.out("same.gpkg")
        job = MergeJob(self.a, c, rows, out, temp_path_factory=self.db.temp_path)
        self.assertFalse(job.crs_mismatch())
        self.assertTrue(job.validate().ok)
        steps = job.steps()
        self.assertNotIn("Reproject 2nd layer", [s.label for s in steps])
        run_steps_sync(steps)
        from qgis.core import QgsVectorLayer
        self.assertEqual(QgsVectorLayer(out, "s", "ogr").featureCount(), 3)

    def test_invalid_crs_blocks_merge(self):
        from qgis.core import QgsCoordinateReferenceSystem
        from vector_forge.core import mapper
        from vector_forge.core.processor import MergeJob
        self.b.setCrs(QgsCoordinateReferenceSystem())
        rows = mapper.build_rows(self.a.fields().names(), self.b.fields().names())
        job = MergeJob(self.a, self.b, rows, self.out("y.gpkg"),
                       temp_path_factory=self.db.temp_path, reproject_secondary=True)
        self.assertTrue(any("no valid CRS" in e for e in job.validate().errors))

    def test_merge_async_pipeline_keep_fields(self):
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        from vector_forge.core import mapper
        from vector_forge.core.processor import MergeJob
        from vector_forge.core.worker import ProcessingPipeline
        rows = mapper.build_rows(self.a.fields().names(), self.b.fields().names())
        rows[0].output_name = "pk"
        out = self.out("merged_async.gpkg")
        job = MergeJob(self.a, self.b, rows, out, keep_source_fields=True,
                       temp_path_factory=self.db.temp_path, reproject_secondary=True)
        pipe = ProcessingPipeline(job.steps())
        loop = QEventLoop()
        done = {}
        progress = []
        pipe.progress.connect(lambda p, m: progress.append(p))
        pipe.finished.connect(lambda ok, r, e: (done.update(ok=ok, err=e), loop.quit()))
        QTimer.singleShot(60000, loop.quit)
        pipe.start()
        loop.exec()
        self.assertTrue(done.get("ok"), done.get("err"))
        self.assertTrue(progress)
        self._check_merge(out, ["pk", "Name", "layer", "path"])

    def test_sql_preview_and_export(self):
        from vector_forge.core.processor import (build_virtual_layer, preview_job,
                                                 run_steps_sync, sql_export_steps)

        class FakeTask:
            def isCanceled(self):
                return False

        vl = build_virtual_layer([("pa", self.a)],
                                 'SELECT id, ST_Area(geometry) AS area, geometry FROM "pa" '
                                 'WHERE id > 1')
        data = preview_job(vl, 10)(FakeTask())
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["fields"][:2], ["id", "area"])
        out = self.out("sql.geojson")
        run_steps_sync(sql_export_steps(vl, out))
        self.assertTrue(os.path.exists(out))

    def test_sql_error(self):
        from vector_forge.core.processor import JobError, build_virtual_layer
        with self.assertRaises(JobError):
            build_virtual_layer([("pa", self.a)], "SELECT nope FROM missing_table")

    def test_toolbox_entries(self):
        from vector_forge.core.qgis_utils import toolbox_entries
        from vector_forge.core.transforms import QUICK_TOOLS, rank_tools
        entries = toolbox_entries()
        ids = {e.alg_id for e in entries}
        self.assertGreater(len(entries), 100)
        for _name, alg_id in QUICK_TOOLS:
            self.assertIn(alg_id, ids)
        self.assertEqual(rank_tools("buffer", entries)[0].alg_id, "native:buffer")
        for raster_id in ("native:zonalstatisticsfb", "gdal:rasterize", "gdal:polygonize"):
            self.assertNotIn(raster_id, ids)
        self.assertGreater(len(toolbox_entries(vector_only=False)), len(entries))

    def test_sql_editor_tools(self):
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        st = dlg.sql_tab
        ed = st.editor
        ed.setPlainText("SELECT 1\nFROM t")
        self.assertIn("Ln", st.pos_lbl.text())
        self.assertGreater(ed.line_number_width(), 0)
        size = ed.font_size()
        st.font_up_btn.click()
        self.assertEqual(ed.font_size(), size + 1)
        self.assertEqual(self.db.get_setting("sql_font_size"), str(size + 1))
        st.font_down_btn.click()
        self.assertEqual(ed.font_size(), size)
        ed.selectAll()
        ed.toggle_comment()
        self.assertEqual(ed.toPlainText(), "-- SELECT 1\n-- FROM t")
        ed.toggle_comment()
        self.assertEqual(ed.toPlainText(), "SELECT 1\nFROM t")
        st.clear_btn.click()
        self.assertEqual(ed.toPlainText(), "")
        ed.undo()
        self.assertEqual(ed.toPlainText(), "SELECT 1\nFROM t")
        dlg.close()

    def test_dialog_same_crs_status(self):
        from vector_forge.ui.main_dialog import MainDialog
        c = _layer("parcels c", "EPSG:4326", ["id:integer"], [(SQ, [7])])
        dlg = MainDialog(None, self.db)
        mt = dlg.mapping_tab
        mt.primary_cb.select_layer_id(self.a.id())
        mt.secondary_cb.select_layer_id(c.id())
        self.assertIn("Same CRS", mt.crs_status_lbl.text())
        self.assertFalse(mt.reproject_chk.isEnabled())
        # changing a layer's CRS updates the labels live
        from qgis.core import QgsCoordinateReferenceSystem
        c.setCrs(QgsCoordinateReferenceSystem("EPSG:32633"))
        self.assertIn("EPSG:32633", mt.secondary_crs_lbl.text())
        self.assertIn("CRSs differ", mt.crs_status_lbl.text())
        self.assertTrue(mt.reproject_chk.isEnabled())
        dlg.cleanup()
        dlg.deleteLater()

    def test_dialog_smoke(self):
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        self.assertEqual(dlg.mapping_tab.primary_cb.count(), 2)
        dlg.mapping_tab.primary_cb.select_layer_id(self.a.id())
        self.assertNotEqual(dlg.mapping_tab.primary_cb.current_layer_id(),
                            dlg.mapping_tab.secondary_cb.current_layer_id())
        rows = dlg.mapping_tab.rows()
        self.assertEqual([(r.primary_field, r.secondary_field) for r in rows],
                         [("id", "ID"), ("Name", "name")])
        # project sync: new layer appears after the debounce timer
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        _layer("third", "EPSG:4326", ["k:integer"], [(SQ, [1])])
        loop = QEventLoop()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        self.assertEqual(dlg.sql_tab.layer_list.count(), 3)
        # busy guard: a second start is ignored while the loader is up
        dlg.loader_start("x")
        self.assertTrue(dlg.is_busy())
        dlg.run_steps([], "y", "noop", {})
        dlg.loader_stop()
        loop = QEventLoop()
        QTimer.singleShot(600, loop.quit)
        loop.exec()
        self.assertFalse(dlg.is_busy())
        self.assertEqual(self.db.recent_runs(), [])  # ignored run was never logged
        # help: the "How to use" panel follows the open tool; the welcome banner hides
        dlg.open_page("health")
        self.assertEqual(dlg.current_key(), "health")
        self.assertIn("Scan", dlg.help_lbl.text())
        self.assertIn("health-check.md", dlg.help_lbl.text())
        self.assertFalse(dlg.help_toggle.isChecked())  # collapsed by default
        self.assertTrue(dlg.help_lbl.isHidden())
        dlg.help_toggle.setChecked(True)
        self.assertFalse(dlg.help_lbl.isHidden())
        self.assertEqual(self.db.get_setting("help_panel_open"), "1")
        dlg.help_toggle.setChecked(False)
        dlg._dismiss_welcome()
        self.assertEqual(self.db.get_setting("welcome_done"), "1")
        dlg.cleanup()
        dlg.deleteLater()

    def _wait_idle(self, dlg, timeout_ms=60000):
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        waited = 0
        while (dlg.is_busy() or dlg.loader.isVisible()) and waited < timeout_ms:
            loop = QEventLoop()
            QTimer.singleShot(50, loop.quit)
            loop.exec()
            waited += 50
        self.assertFalse(dlg.is_busy(), "dialog stayed busy")

    def test_dialog_end_to_end(self):
        from qgis.core import QgsProject
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        dlg.show()
        errors = []
        dlg.show_error = lambda t, m, d=None: errors.append((t, m, d))
        dlg.confirm_validation = lambda res, t: (errors.extend(res.errors) or res.ok)
        mt = dlg.mapping_tab
        mt.primary_cb.select_layer_id(self.a.id())
        mt.output.edit.setText(self.out("ui_merge.gpkg"))
        n_layers = len(QgsProject.instance().mapLayers())

        # CRS shown under each dropdown, mismatch flagged, option offered
        self.assertIn("EPSG:4326", mt.primary_crs_lbl.text())
        self.assertIn("EPSG:3857", mt.secondary_crs_lbl.text())
        self.assertIn("CRSs differ", mt.crs_status_lbl.text())
        self.assertTrue(mt.reproject_chk.isEnabled())
        self.assertFalse(mt.reproject_chk.isChecked())
        self.assertIn("EPSG:4326", mt.reproject_chk.text())

        # user declines reprojection -> nothing runs
        asked = []
        dlg.ask = lambda t, m: asked.append(m) or False
        mt.run_btn.click()
        self.assertEqual(len(asked), 1)
        self.assertIn("EPSG:3857", asked[0])
        self.assertFalse(dlg.is_busy())
        self.assertEqual(self.db.recent_runs(), [])

        # user accepts -> option gets ticked and the merge runs
        dlg.ask = lambda t, m: asked.append(m) or True
        mt.run_btn.click()
        self.assertTrue(mt.reproject_chk.isChecked())
        self.assertTrue(dlg.is_busy())
        self.assertTrue(dlg.loader.isVisible())
        mt.run_btn.click()  # double click while busy is ignored
        self._wait_idle(dlg)
        self.assertEqual(errors, [])
        self.assertEqual(len(QgsProject.instance().mapLayers()), n_layers + 1)  # added to map
        runs = self.db.recent_runs()
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][2:4], ("merge", "success"))

        st = dlg.sql_tab
        for i in range(st.layer_list.count()):
            it = st.layer_list.item(i)
            if it.data(256) == self.a.id():
                from qgis.PyQt.QtCore import Qt
                it.setCheckState(Qt.CheckState.Checked)
        alias = st._aliases[self.a.id()]
        st.editor.setPlainText(f'SELECT * FROM "{alias}"')
        st.preview_btn.click()
        self._wait_idle(dlg)
        self.assertEqual(errors, [])
        self.assertEqual(st.result_table.rowCount(), 2)
        self.assertIn("2", st.count_lbl.text())

        # Two statements: whole editor is rejected, selected statement runs.
        first = f'-- all\nSELECT * FROM "{alias}";'
        second = f'SELECT id FROM "{alias}"\nWHERE id = 2;'
        st.editor.setPlainText(first + "\n\n" + second)
        st.preview_btn.click()
        self._wait_idle(dlg)
        self.assertEqual(len(errors), 1)
        self.assertIn("more than one statement", errors[0][1])
        errors.clear()
        from qgis.PyQt.QtGui import QTextCursor
        cur = st.editor.textCursor()
        start = st.editor.toPlainText().index(second)
        cur.setPosition(start)
        cur.setPosition(start + len(second), QTextCursor.MoveMode.KeepAnchor)
        st.editor.setTextCursor(cur)
        self.assertIn("selected", st.scope_lbl.text())
        self.assertEqual(st.query_to_run(), second)
        st.preview_btn.click()
        self._wait_idle(dlg)
        self.assertEqual(errors, [])
        self.assertEqual(st.result_table.rowCount(), 1)
        self.assertEqual(st.result_table.columnCount(), 1)
        self.assertEqual(st.result_table.item(0, 0).text(), "2")

        self._run_embedded_tool(dlg, errors)
        dlg.cleanup()
        dlg.deleteLater()

    def _run_embedded_tool(self, dlg, errors):
        from qgis.core import QgsVectorLayer
        from qgis.PyQt.QtCore import QEventLoop, Qt, QTimer
        tt = dlg.transform_tab
        dlg.open_page("tools")
        self.assertGreater(tt.tool_cb.count(), 100)
        # typing filters the whole toolbox
        tt.tool_cb.lineEdit().setText("buffer")
        tt._on_search("buffer")
        first = tt._cmodel.index(0, 0)
        self.assertEqual(first.data(), "Buffer")     # tool name only, no provider
        self.assertEqual(first.data(Qt.ItemDataRole.UserRole), "native:buffer")
        tt._on_completer_activated(first)            # choose it
        self._wait_idle(dlg)
        tool = tt.current_tool()
        self.assertIsNotNone(tool, errors)
        self.assertIs(tool.parentWidget(), tt.host)  # embedded, not a separate window
        self.assertTrue(tool.isVisible())
        self.assertTrue(tt.placeholder.isHidden())

        out = self.out("embedded_buffer.gpkg")
        tool.setParameters({"INPUT": self.a, "DISTANCE": 0.2, "OUTPUT": out})
        tool.runButton().click()
        self.assertTrue(dlg.is_busy())               # loader is up while it runs
        self.assertTrue(dlg.loader.isVisible())
        self._wait_idle(dlg)
        loop = QEventLoop()
        QTimer.singleShot(300, loop.quit)
        loop.exec()
        self.assertEqual(QgsVectorLayer(out, "b", "ogr").featureCount(), 2)
        run = self.db.recent_runs()[0]
        self.assertEqual(run[2:4], ("transform", "success"))

        # a bad run (missing input) is rejected by QGIS and the loader clears
        tt.open_tool("native:clip")
        self._wait_idle(dlg)
        self.assertIsNot(tt.current_tool(), tool)
        clip = tt.current_tool()
        QTimer.singleShot(200, lambda: [w.close() for w in __import__(
            "qgis.PyQt.QtWidgets", fromlist=["QApplication"]).QApplication.topLevelWidgets()
            if w.isVisible() and w.inherits("QMessageBox")])
        clip.setParameters({"INPUT": None, "OVERLAY": None, "OUTPUT": self.out("c.gpkg")})
        clip.runButton().click()
        self._wait_idle(dlg)
        self.assertFalse(dlg.loader.isVisible())

        # QGIS "Close" button removes the tool and restores the placeholder
        clip.reject()
        self.assertIsNone(tt.current_tool())
        self.assertFalse(tt.placeholder.isHidden())


if __name__ == "__main__":
    unittest.main()
