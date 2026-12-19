"""QGIS integration tests for the VectorForge tool pages (skipped without QGIS).

Run with QGIS's Python, e.g. on Windows:
    "C:\\Program Files\\QGIS 4.0.1\\bin\\python-qgis.bat" -m unittest tests.test_tools_qgis -v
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
    if QgsApplication.instance() is None:
        _APP = QgsApplication([], True)
        _APP.initQgis()
    plugins = os.path.join(QgsApplication.pkgDataPath(), "python", "plugins")
    if plugins not in sys.path:
        sys.path.append(plugins)
    from processing.core.Processing import Processing
    Processing.initialize()
    # never block on a modal message box in tests: record and fail instead
    from vector_forge.ui import main_dialog
    main_dialog.MainDialog.show_error = lambda self, *a: ERRORS.append(a)


ERRORS = []


class FakeTask:
    def setProgress(self, _p):  # noqa: N802
        pass

    def isCanceled(self):  # noqa: N802
        return False


def mem(name, geom, crs, fields, rows, add=True):
    from qgis.core import QgsFeature, QgsGeometry, QgsProject, QgsVectorLayer
    lyr = QgsVectorLayer(f"{geom}?crs={crs}&" + "&".join(f"field={f}" for f in fields),
                         name, "memory")
    feats = []
    for wkt, attrs in rows:
        f = QgsFeature(lyr.fields())
        if wkt:
            f.setGeometry(QgsGeometry.fromWkt(wkt))
        f.setAttributes(attrs)
        feats.append(f)
    lyr.dataProvider().addFeatures(feats)
    lyr.updateExtents()
    if add:
        QgsProject.instance().addMapLayer(lyr)
    return lyr


def sq(x, y, s=1.0):
    return f"POLYGON(({x} {y}, {x + s} {y}, {x + s} {y + s}, {x} {y + s}, {x} {y}))"


BOWTIE = "POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))"


@unittest.skipUnless(HAVE_QGIS, "QGIS not available")
class ToolsIntegration(unittest.TestCase):
    def setUp(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        ERRORS.clear()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        from vector_forge.core.logdb import LogDB
        self.db = LogDB(os.path.join(self.tmp.name, "data"))
        self.poly = mem("parcels", "Polygon", "EPSG:32643",
                        ["id:integer", "name:string(20)", "zone:string(5)", "empty:string(5)"],
                        [(sq(0, 0), [1, " a ", "A", None]), (sq(0, 0), [2, "b", "A", None]),
                         (BOWTIE, [3, "c", "B", None]), (None, [4, "d", None, None]),
                         (sq(5, 0), [4, "e", "B", None])])

    def tearDown(self):
        from qgis.core import QgsProject
        QgsProject.instance().clear()
        self.tmp.cleanup()
        self.assertEqual(ERRORS, [], "error dialogs were shown")

    def out(self, name):
        return os.path.join(self.tmp.name, name)

    def run_sync(self, steps):
        from vector_forge.core.processor import run_steps_sync
        return run_steps_sync(steps)

    def open(self, path, name="r"):
        from qgis.core import QgsVectorLayer
        lyr = QgsVectorLayer(path, name, "ogr")
        self.assertTrue(lyr.isValid(), path)
        return lyr

    # ------------------------------------------------------------------ UI
    def test_every_page_opens(self):
        from vector_forge.ui.main_dialog import PAGE_INFO, MainDialog
        dlg = MainDialog(None, self.db)
        dlg.refresh_layers(show_loader=False)
        for key in PAGE_INFO:
            dlg.open_page(key)
            self.assertIs(dlg.stack.currentWidget(), dlg.page(key), key)
        self.assertEqual(self.db.get_setting("last_page"), "history")
        # every button of every page is styled; each page's main action is primary
        from qgis.PyQt.QtWidgets import QPushButton
        for key in PAGE_INFO:
            page = dlg.page(key)
            for btn in page.findChildren(QPushButton):
                self.assertIn(btn.property("vfRole"),
                              ("primary", "secondary", "danger", "normal"), (key, btn.text()))
            run_btn = getattr(page, "run_btn", None)
            if run_btn is not None:
                self.assertEqual(run_btn.property("vfRole"), "primary", key)
        dlg.find_edit.setText("dupl")
        self.assertEqual(dlg.nav_visible_labels(), ["Quality", "Duplicates"])
        # a collapsed group is remembered, reopened by a search, and restored after it
        quality = [g for g in dlg._nav_groups if g.text(0) == "Quality"][0]
        dlg.find_edit.clear()
        quality.setExpanded(False)
        self.assertIn("QUALITY", self.db.get_setting("nav_collapsed"))
        dlg.find_edit.setText("dupl")
        self.assertTrue(quality.isExpanded())
        dlg.find_edit.clear()
        self.assertFalse(quality.isExpanded())
        dlg.open_page("dupes")  # opening a tool expands its group
        self.assertTrue(quality.isExpanded())
        self.assertEqual(dlg.current_key(), "dupes")
        h = dlg.page("health")
        h.layer_cb.select_layer_id(self.poly.id())
        self.assertIn("5 feature", h._info_labels[0][1].text())
        dlg.cleanup()
        dlg.close()

    def test_project_clear_with_dialog_open(self):
        """Regression: clearing the project (opening another one) while the
        dialog watches layers used to crash QGIS."""
        from qgis.core import QgsProject
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        from vector_forge.ui.main_dialog import PAGE_INFO, MainDialog
        mem("second", "Polygon", "EPSG:32643", ["id:integer"], [(sq(0, 0), [1])])
        dlg = MainDialog(None, self.db)
        dlg.show()
        dlg.refresh_layers(show_loader=False)
        for key in PAGE_INFO:
            dlg.page(key)
        QgsProject.instance().clear()
        loop = QEventLoop()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        self.assertEqual(dlg.page("mapping").primary_cb.count(), 0)
        mem("again", "Polygon", "EPSG:32643", ["id:integer"], [(sq(0, 0), [1])])
        loop = QEventLoop()
        QTimer.singleShot(400, loop.quit)
        loop.exec()
        self.assertEqual(dlg.page("health").layer_cb.count(), 1)
        dlg.cleanup()
        dlg.close()

    def test_unload_after_layers_deleted(self):
        """Regression: plugin reload called cleanup() while the mapping page
        still listed layers QGIS had already deleted."""
        from qgis.core import QgsProject
        from vector_forge.plugin import VectorForgePlugin
        from vector_forge.ui.main_dialog import MainDialog

        class FakeIface:
            def mainWindow(self):  # noqa: N802
                return None

            def __getattr__(self, _name):
                return lambda *a, **k: None

        mem("second", "Polygon", "EPSG:32643", ["id:integer"], [(sq(0, 0), [1])])
        plugin = VectorForgePlugin(FakeIface())
        plugin.db = self.db
        plugin.dialog = MainDialog(None, self.db)
        plugin.dialog.page("tools")
        self.assertTrue(plugin.dialog.page("mapping")._watched)
        QgsProject.instance().clear()  # no event loop: the dialog has not synced yet
        plugin.unload()                # must not raise
        self.assertIsNone(plugin.dialog)

    def test_coords_page_creates_points(self):
        from qgis.core import QgsProject
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        page = dlg.page("coords")
        page.text.setPlainText("33.6844, 73.0479 Isb\n31°32'59\"N 74°20'37\"E Lhr\nbad line")
        page.parse()
        self.assertEqual(len(page.result.good), 2)
        dlg.ask = lambda *_a: True
        page.create()
        pts = [lyr for lyr in QgsProject.instance().mapLayers().values()
               if lyr.name() == "points"]
        self.assertEqual(len(pts), 1)
        self.assertEqual(pts[0].featureCount(), 2)
        self.assertEqual(pts[0].crs().authid(), "EPSG:4326")
        self.assertEqual(sorted(f["label"] for f in pts[0].getFeatures()), ["Isb", "Lhr"])
        dlg.close()

    def test_stats_page_xlsx(self):
        from vector_forge.core import stats
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        page = dlg.page("stats")
        page.headers, page.rows = stats.grouped_table([("A", 1), ("A", 2), ("B", 3)], ["zone"],
                                                      ["id"], ["sum"])
        path = self.out("s.xlsx")
        page._write_xlsx(path)
        self.assertEqual(self.open(path).featureCount(), 2)
        dlg.close()

    # ------------------------------------------------- UI background runs
    def _wait_idle(self, dlg, timeout_ms=60000):
        from qgis.PyQt.QtCore import QEventLoop, QTimer
        waited = 0
        while (dlg.is_busy() or dlg.loader.isVisible()) and waited < timeout_ms:
            loop = QEventLoop()
            QTimer.singleShot(50, loop.quit)
            loop.exec()
            waited += 50
        self.assertFalse(dlg.is_busy(), "dialog stayed busy")

    def _layers_named(self, prefix):
        from qgis.core import QgsProject
        return [lyr for lyr in QgsProject.instance().mapLayers().values()
                if lyr.name().startswith(prefix)]

    def test_ui_health_scan_fix_and_attrs_in_place(self):
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        dlg.show()
        dlg.ask = lambda *_a: True
        h = dlg.page("health")
        h.layer_cb.select_layer_id(self.poly.id())
        h.scan_btn.click()
        self._wait_idle(dlg)
        self.assertIsNotNone(h.report)
        self.assertEqual(h.table.rowCount(), len(h.report.rows))
        self.assertTrue(h.run_btn.isEnabled())
        h.run_btn.click()  # Fix all -> temporary output, added to the map
        self._wait_idle(dlg)
        fixed = self._layers_named("parcels_fixed")
        self.assertEqual(len(fixed), 1)
        self.assertEqual(fixed[0].featureCount(), 3)

        a = dlg.page("attrs")
        a.layer_cb.select_layer_id(self.poly.id())
        a.op_cb.setCurrentIndex(a.op_cb.findData("case"))
        a._op_widgets["case"].controls["field"].setCurrentText("name")
        a._queue_op()
        a.op_cb.setCurrentIndex(a.op_cb.findData("auto_id"))
        a._op_widgets["auto_id"].controls["field"].setEditText("seq")
        a._queue_op()
        self.assertEqual(len(a.queue), 2)
        a.inplace_rb.setChecked(True)
        a.run_btn.click()
        self._wait_idle(dlg)
        names = sorted(str(f["name"]) for f in self.poly.getFeatures())
        self.assertEqual(names, [" A ", "B", "C", "D", "E"])
        self.assertEqual(sorted(f["seq"] for f in self.poly.getFeatures()), [1, 2, 3, 4, 5])
        # schema change in place is refused, new-layer mode writes a file
        a._load_fields()
        a.table.item(1, 0).setText("label")
        a.run_btn.click()
        self.assertTrue(ERRORS and "new layer" in ERRORS[-1][1])
        ERRORS.clear()
        a.new_rb.setChecked(True)
        a._clear_ops()
        a.output.edit.setText(self.out("edited.gpkg"))
        a.run_btn.click()
        self._wait_idle(dlg)
        self.assertIn("label", self.open(self.out("edited.gpkg")).fields().names())
        runs = [r[2:4] for r in self.db.recent_runs()]
        self.assertTrue(all(st == "success" for _op, st in runs), runs)
        dlg.close()

    def test_ui_export_and_dupes(self):
        from vector_forge.ui.main_dialog import MainDialog
        dlg = MainDialog(None, self.db)
        dlg.show()
        dlg.ask = lambda *_a: True
        e = dlg.page("export")
        e.layers.set_layers([self.poly])
        from qgis.PyQt.QtCore import Qt
        e.layers.item(0).setCheckState(Qt.CheckState.Checked)
        e.fmt_cb.setCurrentText("GeoJSON")
        e.per_layer_rb.setChecked(True)
        e.folder.edit.setText(self.tmp.name)
        e.run_btn.click()
        self._wait_idle(dlg)
        self.assertEqual(self.open(os.path.join(self.tmp.name, "parcels.geojson"))
                         .featureCount(), 5)
        d = dlg.page("dupes")
        d.layer_cb.select_layer_id(self.poly.id())
        d.geom_cb.setCurrentIndex(1)
        before = list(self.poly.selectedFeatureIds())
        d.find()
        self._wait_idle(dlg)
        self.assertEqual(d.tree.topLevelItemCount(), 1)
        d.output.edit.setText(self.out("unique.gpkg"))
        d.run_btn.click()
        self._wait_idle(dlg)
        self.assertEqual(self.open(self.out("unique.gpkg")).featureCount(), 4)
        self.assertEqual(list(self.poly.selectedFeatureIds()), before)  # selection restored
        dlg.close()

    # --------------------------------------------------------------- health
    def test_health_scan_and_fix(self):
        from vector_forge.core import health
        from vector_forge.core.jobs import health_scan_job
        from vector_forge.core.steps import health_fix_steps
        rep = health_scan_job(self.poly, key_field="id")(FakeTask())
        self.assertEqual(rep.feature_count, 5)
        self.assertEqual(rep.row(health.INVALID).count, 1)
        self.assertEqual(rep.row(health.EMPTY).fids, [4])
        self.assertEqual(rep.row(health.DUP_GEOM).count, 1)
        self.assertEqual(rep.row(health.DUP_KEY).count, 2)
        self.assertEqual(rep.row(health.NULL_FIELDS).extra, ["empty"])
        self.assertEqual(rep.row(health.CRS).status, health.WARN)  # meters CRS, tiny coords
        out = self.out("fixed.gpkg")
        keys = [r.key for r in rep.rows if r.action and r.key != health.DUP_KEY]
        self.run_sync(health_fix_steps(self.poly, False, keys, ["empty"], out,
                                       self.db.temp_path))
        res = self.open(out)
        self.assertEqual(res.featureCount(), 3)
        self.assertNotIn("empty", res.fields().names())
        rep2 = health_scan_job(res)(FakeTask())
        self.assertEqual(rep2.row(health.INVALID).count, 0)

    # --------------------------------------------------------------- export
    def test_batch_export(self):
        from qgis.core import QgsCoordinateReferenceSystem
        from vector_forge.core import exporter
        from vector_forge.core.steps import export_steps
        pts = mem("wells", "Point", "EPSG:4326", ["n:integer"], [("POINT(73 33)", [1])])
        by_id = {self.poly.id(): self.poly, pts.id(): pts}
        layers = [(self.poly.id(), "parcels"), (pts.id(), "wells")]
        gpkg = self.out("all.gpkg")
        fmt = exporter.format_by_label("GeoPackage")
        t = exporter.plan_batch(layers, fmt, single_file=gpkg)
        self.run_sync(export_steps(t, fmt, by_id, False, None, self.db.temp_path))
        self.assertEqual(self.open(f"{gpkg}|layername=wells").featureCount(), 1)
        self.assertEqual(self.open(f"{gpkg}|layername=parcels").featureCount(), 5)
        for label in ("ESRI Shapefile", "KML", "CSV (geometry as WKT)", "FlatGeobuf"):
            fmt = exporter.format_by_label(label)
            d = self.out(label.split()[0])
            os.makedirs(d)
            t = exporter.plan_batch([(pts.id(), "wells")], fmt, d)
            crs = QgsCoordinateReferenceSystem("EPSG:3857")
            self.run_sync(export_steps(t, fmt, by_id, False, crs, self.db.temp_path))
            self.assertTrue(os.path.exists(t[0].path), label)
        with open(os.path.join(self.out("CSV"), "wells.csv"), encoding="utf-8") as fh:
            self.assertIn("WKT", fh.readline())

    def test_split(self):
        from vector_forge.core import exporter
        from vector_forge.core.jobs import unique_values_job
        from vector_forge.core.steps import split_steps
        c = unique_values_job(self.poly, "zone")(FakeTask())
        self.assertEqual(c["A"], 2)
        self.assertEqual(c[None], 1)
        fmt = exporter.format_by_label("GeoJSON")
        plan = exporter.plan_split(sorted(c, key=str), fmt, self.tmp.name, "parcels", "zone")
        self.run_sync(split_steps(self.poly, "zone", plan, False, fmt))
        counts = {v: self.open(p).featureCount() for v, p in plan}
        self.assertEqual(counts, {"A": 2, "B": 2, None: 1})

    # ---------------------------------------------------------------- joins
    def test_table_join_normalized(self):
        from vector_forge.core import joins
        from vector_forge.core.jobs import join_keys_job
        from vector_forge.core.steps import table_join_steps
        table = mem("owners", "None", "", ["code:string(10)", "owner:string(20)"],
                    [(None, ["001", "Ali"]), (None, [" 2", "Sara"]), (None, ["9", "X"])])
        lk, tk = join_keys_job(self.poly, "id", table, "code")(FakeTask())
        rep = joins.match_report(lk, tk, True)
        self.assertEqual(rep.matched, 2)
        out = self.out("joined.gpkg")
        self.run_sync(table_join_steps(self.poly, "id", table, "code", ["owner"], "t_", False,
                                       True, out, False, self.db.temp_path))
        res = self.open(out)
        self.assertNotIn("__vf_key", res.fields().names())
        owners = {f["id"]: f["t_owner"] for f in res.getFeatures()}
        self.assertEqual(owners[1], "Ali")
        self.assertEqual(owners[2], "Sara")

    def test_spatial_join_modes(self):
        from vector_forge.core.steps import spatial_join_steps
        pts = mem("pts", "Point", "EPSG:32643", ["v:double"],
                  [("POINT(0.5 0.5)", [2.0]), ("POINT(0.6 0.6)", [3.0]), ("POINT(5.5 0.5)", [7])])
        a = self.out("sj_a.gpkg")
        self.run_sync(spatial_join_steps("attributes", self.poly, pts, False, a,
                                         fields=["v"], method=1))
        self.assertIn("v", self.open(a).fields().names())
        s = self.out("sj_s.gpkg")
        self.run_sync(spatial_join_steps("summary", self.poly, pts, False, s, fields=["v"],
                                         summaries=["count", "sum"]))
        sums = {f["id"]: f["v_sum"] for f in self.open(s).getFeatures() if f["v_sum"]}
        self.assertEqual(sums[1], 5.0)
        n = self.out("sj_n.gpkg")
        self.run_sync(spatial_join_steps("nearest", pts, self.poly, False, n, fields=["id"],
                                         prefix="p_"))
        self.assertIn("distance", self.open(n).fields().names())

    # ------------------------------------------------------- dupes / compare
    def test_duplicates(self):
        from vector_forge.core import dupes
        from vector_forge.core.jobs import duplicates_job
        r = duplicates_job(self.poly, [], "exact")(FakeTask())
        self.assertEqual(len(r["groups"]), 1)
        r2 = duplicates_job(self.poly, ["zone"], "none")(FakeTask())
        self.assertEqual(sorted(len(g) for g in r2["groups"]), [2, 2])
        r3 = duplicates_job(self.poly, ["name"], "none")(FakeTask())
        self.assertEqual(r3["groups"], [])
        self.assertEqual(len(dupes.to_remove(r2["groups"])), 2)

    def test_compare(self):
        from vector_forge.core import diff
        from vector_forge.core.jobs import compare_job
        new = mem("parcels2", "Polygon", "EPSG:32643", ["id:integer", "name:string(20)"],
                  [(sq(0, 0), [1, " a "]), (sq(0, 0, 2), [2, "b"]), (sq(9, 9), [7, "z"]),
                   (BOWTIE, [3, "C"])])
        res = compare_job(self.poly, new, "id", True, 0.0, ["name"])(FakeTask())
        c = diff.counts(res["changes"])
        self.assertEqual(c, {"added": 1, "deleted": 1, "changed": 2, "same": 1})
        self.assertEqual(res["dup_old"], [4])

    # ------------------------------------------------------------- topology
    def test_topology(self):
        from vector_forge.core.jobs import topology_job
        polys = mem("t", "Polygon", "EPSG:32643", ["id:integer"],
                    [(sq(0, 0, 2), [1]), (sq(1, 0, 2), [2]),
                     ("POLYGON((3 0, 6 0, 6 3, 3 3, 3 0),(4 1, 5 1, 5 2, 4 2, 4 1))", [3]),
                     (sq(4, 1), [4]),
                     ("POLYGON((0 2, 3 2, 3 5, 0 5, 0 2),(1 3, 2 3, 2 4, 1 4, 1 3))", [5])])
        errs = topology_job(polys, {"overlaps", "gaps"})(FakeTask())
        kinds = sorted(e[0] for e in errs)
        self.assertIn("overlap", kinds)
        self.assertEqual(kinds.count("gap"), 1)  # the hole of #5 (hole of #3 is filled by #4)
        lines = mem("l", "LineString", "EPSG:32643", ["id:integer"],
                    [("LINESTRING(0 0, 10 0)", [1]), ("LINESTRING(5 0, 5 5)", [2]),
                     ("LINESTRING(10.5 0, 20 0)", [3])])
        errs = topology_job(lines, {"dangles"}, 0.001, 0, 1.0)(FakeTask())
        kinds = sorted(e[0] for e in errs)
        self.assertEqual(kinds.count("undershoot"), 2)  # 10 0 <-> 10.5 0 both ways

    # --------------------------------------------------------- simplify
    def test_simplify(self):
        from vector_forge.core.jobs import simplify_preview_job
        from vector_forge.core.steps import simplify_steps
        wiggly = "LINESTRING(" + ", ".join(f"{i} {0.01 * (i % 2)}" for i in range(50)) + ")"
        lyr = mem("w", "LineString", "EPSG:32643", ["id:integer"], [(wiggly, [1])])
        p = simplify_preview_job(lyr, 0.1, 0)(FakeTask())
        self.assertEqual(p["before"], 50)
        self.assertEqual(p["after"], 2)
        p2 = simplify_preview_job(lyr, 1.0, 2)(FakeTask())
        self.assertLess(p2["after"], 50)
        vis = self.out("vis.gpkg")
        self.run_sync(simplify_steps(lyr, False, 2, 1.0, vis))
        g2 = next(self.open(vis).getFeatures()).geometry()
        self.assertEqual(g2.constGet().nCoordinates(), p2["after"])  # preview == real run
        out = self.out("simple.gpkg")
        self.run_sync(simplify_steps(lyr, False, 0, 0.1, out))
        g = next(self.open(out).getFeatures()).geometry()
        self.assertEqual(g.constGet().nCoordinates(), 2)

    # ------------------------------------------------------- attributes
    def test_attribute_ops_and_refactor(self):
        from vector_forge.core import attrs
        from vector_forge.core.jobs import add_missing_fields, apply_changes, value_changes_job
        from vector_forge.core.qgis_utils import field_definitions
        from vector_forge.core.steps import refactor_steps
        ops = [{"op": "trim", "field": "name"}, {"op": "case", "field": "name", "mode": "upper"},
               {"op": "fill_null", "field": "zone", "value": "Z"},
               {"op": "auto_id", "field": "seq", "start": 10, "step": 5},
               {"op": "measure", "field": "area_m2", "what": "area", "unit": "m²",
                "method": "planar"},
               {"op": "xy", "x_field": "cx", "y_field": "cy"}]
        add_missing_fields(self.poly, attrs.new_fields(ops, self.poly.fields().names()))
        changes = value_changes_job(self.poly, ops)(FakeTask())
        apply_changes(self.poly, changes)
        f = {x["id"]: x for x in self.poly.getFeatures()}
        first = next(x for x in self.poly.getFeatures() if x.id() == min(
            y.id() for y in self.poly.getFeatures()))
        self.assertEqual(first["name"], "A")
        self.assertEqual(first["seq"], 10)
        self.assertAlmostEqual(first["area_m2"], 1.0)
        self.assertAlmostEqual(first["cx"], 0.5)
        self.assertEqual(f[3]["zone"], "B")
        self.assertTrue(all(x["zone"] for x in self.poly.getFeatures()))
        rows = attrs.rows_from_defs(field_definitions(self.poly))
        rows[1].name = "label"
        rows[0].type_key = "Text"
        for r in rows:
            r.delete = r.source in ("empty", "cx", "cy")
        out = self.out("refactored.gpkg")
        self.run_sync(refactor_steps(self.poly, False, attrs.refactor_mapping(rows), out))
        res = self.open(out)
        names = [n for n in res.fields().names() if n != "fid"]
        self.assertEqual(names, ["id", "label", "zone", "seq", "area_m2"])

    # ---------------------------------------------------------- workflows
    def test_workflow(self):
        from vector_forge.core import workflows
        from vector_forge.core.steps import workflow_steps
        clip = mem("clipper", "Polygon", "EPSG:32643", ["id:integer"], [(sq(-1, -1, 3), [1])])
        steps = [workflows.new_step("fix"), workflows.new_step("clip"),
                 workflows.new_step("dedupe"), workflows.new_step("reproject"),
                 workflows.new_step("custom")]
        steps[1]["params"]["OVERLAY"] = clip.id()
        steps[4]["params"].update(ALG_ID="native:centroids", PARAMS='{"ALL_PARTS": false}')
        self.assertEqual(workflows.validate_workflow(steps), [])
        out = self.out("wf.geojson")
        self.run_sync(workflow_steps(self.poly, steps, out, self.db.temp_path))
        res = self.open(out)
        self.assertEqual(res.crs().authid(), "EPSG:4326")
        self.assertEqual(res.featureCount(), 2)  # square copy removed, bowtie fixed
        self.assertEqual(res.geometryType(), 0)  # points (centroids)


if __name__ == "__main__":
    unittest.main()
