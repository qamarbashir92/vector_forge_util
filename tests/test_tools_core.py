"""Unit tests for the pure-Python logic of the VectorForge tool pages."""
import os
import tempfile
import unittest

from tests import _path  # noqa: F401
from vector_forge.core import (attrs, coords, diff, dupes, exporter, health, joins, paths,
                               stats, workflows)


class PathHelperTests(unittest.TestCase):
    def test_safe_file_name(self):
        self.assertEqual(paths.safe_file_name("Roads / Main: 2024"), "Roads_Main_2024")
        self.assertEqual(paths.safe_file_name("***"), "layer")
        self.assertEqual(paths.safe_file_name("con"), "_con")
        self.assertEqual(paths.safe_file_name("a\\b"), "a_b")

    def test_unique_path(self):
        taken = set()
        self.assertEqual(paths.unique_path("a.gpkg", taken), "a.gpkg")
        self.assertEqual(paths.unique_path("a.gpkg", taken), "a_2.gpkg")
        self.assertEqual(paths.unique_path("a.gpkg", taken), "a_3.gpkg")

    def test_validate_with_drivers(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "x.kml")
            self.assertIn(".gpkg", paths.validate_output_path(p))
            self.assertIsNone(paths.validate_output_path(p, drivers=exporter.ALL_DRIVERS))


class HealthTests(unittest.TestCase):
    def test_crs_check(self):
        self.assertEqual(health.crs_check(False, False, None)[0], health.ERROR)
        self.assertEqual(health.crs_check(True, True, (70, 30, 75, 35), "EPSG:4326")[0],
                         health.OK)
        st, msg = health.crs_check(True, True, (300000, 3700000, 310000, 3710000), "EPSG:4326")
        self.assertEqual(st, health.ERROR)
        self.assertIn("projected", msg)
        st, _m = health.crs_check(True, False, (70, 30, 75, 35), "EPSG:32643")
        self.assertEqual(st, health.WARN)
        self.assertEqual(health.crs_check(True, False, (3e5, 3.7e6, 3.1e5, 3.71e6))[0],
                         health.OK)
        self.assertEqual(health.crs_check(True, False, None, spatial=False)[0], health.INFO)

    def test_null_fields_and_groups(self):
        self.assertEqual(health.all_null_fields(["a", "b"], {"a": 3, "b": 1}, 3), ["a"])
        self.assertEqual(health.all_null_fields(["a"], {}, 0), [])
        g = health.duplicate_groups({1: "x", 2: "y", 3: "x", 4: None, 5: None})
        self.assertEqual(g, [[1, 3]])
        self.assertEqual(health.extra_fids([[1, 3, 7], [2, 4]]), [3, 4, 7])

    def test_build_report(self):
        rep = health.build_report("roads", 10, {
            "spatial": True, "invalid": [(1, "Self-intersection"), (2, "Self-intersection")],
            "empty": [5], "dup_geom_groups": [[3, 4]], "single": 2, "multi": 8,
            "layer_is_multi": True, "crs": (health.OK, "EPSG:4326"),
            "null_fields": ["x"], "dup_key_groups": [], "key_field": "id"})
        self.assertEqual(rep.row(health.INVALID).count, 2)
        self.assertIn("Self-intersection (2)", rep.row(health.INVALID).message)
        self.assertEqual(rep.row(health.DUP_GEOM).fids, [4])
        self.assertEqual(rep.row(health.MULTIPART).status, health.WARN)
        self.assertEqual(rep.row(health.NULL_FIELDS).extra, ["x"])
        self.assertEqual(rep.row(health.DUP_KEY).status, health.OK)
        self.assertEqual(len(rep.problems()), 5)
        self.assertEqual(rep.as_csv_rows()[0][0], "check")


class AttrsTests(unittest.TestCase):
    DEFS = {"id": {"type": 2, "length": 10, "precision": 0},
            "name": {"type": 10, "length": 80, "precision": 0}}

    def test_schema(self):
        rows = attrs.rows_from_defs(self.DEFS)
        self.assertFalse(attrs.schema_changed(rows, self.DEFS))
        rows[1].name = "label"
        self.assertTrue(attrs.schema_changed(rows, self.DEFS))
        m = attrs.refactor_mapping(rows)
        self.assertEqual(m[1]["name"], "label")
        self.assertEqual(m[1]["expression"], '"name"')
        rows[0].delete = True
        self.assertEqual(len(attrs.refactor_mapping(rows)), 1)
        rows2 = list(reversed(attrs.rows_from_defs(self.DEFS)))
        self.assertTrue(attrs.schema_changed(rows2, self.DEFS))

    def test_validate_schema(self):
        rows = attrs.rows_from_defs(self.DEFS)
        rows[1].name = "ID"
        self.assertTrue(any("twice" in e for e in attrs.validate_schema(rows)))
        rows[1].name = "a_very_long_name"
        self.assertTrue(any("10 characters" in e for e in attrs.validate_schema(rows, ".shp")))
        for r in rows:
            r.delete = True
        self.assertTrue(attrs.validate_schema(rows))

    def test_value_ops(self):
        self.assertEqual(attrs.apply_value_op(None, {"op": "fill_null", "value": "N/A"}), "N/A")
        self.assertEqual(attrs.apply_value_op(" ", {"op": "fill_null", "value": "x",
                                                    "blank_too": True}), "x")
        self.assertEqual(attrs.apply_value_op("a", {"op": "fill_null", "value": "x"}), "a")
        self.assertEqual(attrs.apply_value_op("  a  b ", {"op": "trim"}), "a  b")
        self.assertEqual(attrs.apply_value_op("  a  b ", {"op": "trim", "inner": True}), "a b")
        self.assertEqual(attrs.apply_value_op("hello world", {"op": "case", "mode": "title"}),
                         "Hello World")
        self.assertEqual(attrs.apply_value_op("Road", {"op": "replace", "find": "road",
                                                       "replace": "Rd"}), "Rd")
        self.assertEqual(attrs.apply_value_op("Road", {"op": "replace", "find": "road",
                                                       "replace": "Rd", "case": True}), "Road")
        self.assertEqual(attrs.apply_value_op("a1b22", {"op": "replace", "find": r"\d+",
                                                        "replace": "#", "regex": True}), "a#b#")
        self.assertEqual(attrs.apply_value_op("a.b", {"op": "replace", "find": ".",
                                                      "replace": "\\"}), "a\\b")
        self.assertIsNone(attrs.apply_value_op(None, {"op": "case", "mode": "upper"}))

    def test_validate_and_new_fields(self):
        self.assertIsNone(attrs.validate_op({"op": "trim", "field": "name"}, ["name"]))
        self.assertIn("does not exist", attrs.validate_op({"op": "trim", "field": "x"}, ["name"]))
        self.assertIn("regular", attrs.validate_op(
            {"op": "replace", "field": "name", "find": "(", "regex": True}, ["name"]))
        ops = [{"op": "auto_id", "field": "id"}, {"op": "measure", "field": "area_ha"},
               {"op": "xy", "x_field": "x", "y_field": "y"}]
        self.assertEqual(attrs.new_fields(ops, ["ID", "name"]),
                         [("area_ha", "Decimal"), ("x", "Decimal"), ("y", "Decimal")])
        self.assertAlmostEqual(attrs.convert_area(10000, "ha"), 1.0)
        self.assertAlmostEqual(attrs.convert_length(1609.344, "mi"), 1.0)
        for op in ops:
            self.assertTrue(attrs.describe(op))


class ExporterTests(unittest.TestCase):
    def test_plan_batch(self):
        fmt = exporter.format_by_label("ESRI Shapefile")
        t = exporter.plan_batch([("1", "roads"), ("2", "roads"), ("3", "a/b")], fmt, "/out")
        self.assertEqual([os.path.basename(x.path) for x in t],
                         ["roads.shp", "roads_2.shp", "a_b.shp"])
        g = exporter.plan_batch([("1", "roads"), ("2", "roads")],
                                exporter.format_by_label("GeoPackage"), single_file="/o/all.gpkg")
        self.assertEqual([x.table for x in g], ["roads", "roads_2"])
        self.assertTrue(all(x.path == "/o/all.gpkg" for x in g))

    def test_plan_split(self):
        fmt = exporter.format_by_label("GeoJSON")
        p = exporter.plan_split(["A", None, "a/b"], fmt, "/o", "parcels", "zone")
        self.assertEqual([os.path.basename(x[1]) for x in p],
                         ["parcels_A.geojson", "parcels_NULL.geojson", "parcels_a_b.geojson"])
        p2 = exporter.plan_split([1], fmt, "/o", "L", "f", "{field}-{value}-{n}")
        self.assertEqual(os.path.basename(p2[0][1]), "f-1-1.geojson")

    def test_validate_and_uri(self):
        fmt = exporter.format_by_label("KML")
        self.assertIn("several", exporter.validate_batch("", "/x.kml", fmt, 2))
        self.assertIn("Tick", exporter.validate_batch("", "", fmt, 0))
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(exporter.validate_batch(d, "", fmt, 1))
        self.assertEqual(exporter.ogr_table_uri("C:/a'b.gpkg", 'x"y'),
                         "ogr:dbname='C:/a''b.gpkg' table=\"xy\" (geom)")


class JoinTests(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(joins.normalize_key(" 007 "), "7")
        self.assertEqual(joins.normalize_key(12.0), "12")
        self.assertEqual(joins.normalize_key("AbC"), "abc")
        self.assertEqual(joins.normalize_key("0"), "0")
        self.assertIsNone(joins.normalize_key("  "))
        self.assertIsNone(joins.normalize_key(None))

    def test_report(self):
        r = joins.match_report(["001", "2", "3", None], [1, 2, 2, 9], True, "String", "Integer")
        self.assertEqual(r.matched, 2)
        self.assertEqual(r.unmatched_layer, ["3"])
        self.assertEqual(r.unused_table, ["9"])
        self.assertEqual(r.duplicate_table_keys, ["2"])
        self.assertEqual(r.null_layer_keys, 1)
        self.assertTrue(any("types differ" in w for w in r.warnings()))
        r2 = joins.match_report(["001"], [1], False)
        self.assertEqual(r2.matched, 0)

    def test_indexes(self):
        self.assertEqual(joins.summary_indexes(["count", "mean", "bogus"]), [0, 6])
        self.assertEqual(joins.predicate_indexes(["intersect", "are within"]), [0, 5])
        self.assertEqual(joins.clean_prefix(" t-1 "), "t_1")
        self.assertIn("regexp_replace", joins.normalize_expression('"k"'))


class DupesDiffStatsTests(unittest.TestCase):
    def test_dupes(self):
        self.assertEqual(dupes.attr_key([" A ", 1.0, None]), ("a", 1, None))
        g = dupes.group({1: "x", 2: "x", 3: "y", 4: "x", 5: None, 6: None})
        self.assertEqual(g, [[1, 2, 4]])
        self.assertEqual(dupes.to_remove(g), [2, 4])
        self.assertEqual(dupes.to_remove(g, "last"), [1, 2])
        self.assertEqual(dupes.to_remove(g, "largest", sizes={1: 1, 2: 5, 4: 3}), [1, 4])
        self.assertEqual(dupes.to_remove(g, "most_filled", filled={1: 1, 2: 1, 4: 3}), [1, 2])
        self.assertIn("1 duplicate group", dupes.summary(g))

    def test_diff(self):
        old = {1: {"fid": 10, "attrs": {"a": "x", "b": 1}},
               2: {"fid": 11, "attrs": {"a": "y", "b": 2}},
               3: {"fid": 12, "attrs": {"a": "z", "b": 3.0}}}
        new = {1: {"fid": 20, "attrs": {"a": "x", "b": 1}},
               3: {"fid": 22, "attrs": {"a": "Z", "b": 3}},
               4: {"fid": 23, "attrs": {"a": "w", "b": 4}}}
        ch = diff.diff(old, new, ["a", "b"], {1: (True, "shift up to 2")})
        c = diff.counts(ch)
        self.assertEqual(c, {"added": 1, "deleted": 1, "changed": 2, "same": 0})
        by = {x.key: x for x in ch}
        self.assertEqual(by[3].attr_changes, [("a", "z", "Z")])
        self.assertEqual(by[1].what, "changed (geom)")
        self.assertIn("'z' → 'Z'", by[3].detail)
        self.assertEqual(diff.common_fields(["id", "A", "b", "fid"], ["a", "B", "id"], "id"),
                         ["A", "b"])
        self.assertEqual(diff.duplicate_ids([1, 2, 1]), [1])

    def test_stats(self):
        s = stats.summarize([1, 2, 3, None, 4])
        self.assertEqual((s["count"], s["filled"], s["null"], s["unique"]), (5, 4, 1, 4))
        self.assertAlmostEqual(s["mean"], 2.5)
        self.assertAlmostEqual(s["median"], 2.5)
        self.assertEqual(s["sum"], 10)
        t = stats.summarize(["a", "bb", "a", None])
        self.assertFalse(t["numeric"])
        self.assertEqual(t["most_common"], "a (2)")
        self.assertEqual(t["max_length"], 2)
        h, rows = stats.grouped_table([("x", 1), ("x", 3), ("y", 5), (None, 1)],
                                      ["zone"], ["v"], ["sum", "mean"])
        self.assertEqual(h, ["zone", "count", "v_sum", "v_mean"])
        self.assertEqual(rows[0], [None, 1, 1.0, 1.0])
        self.assertEqual(rows[1], ["x", 2, 4.0, 2.0])
        self.assertEqual(stats.fmt(1234.5), "1,234.5")
        self.assertEqual(stats.fmt(2.0), "2")
        self.assertEqual(len(stats.table({"a": [1]}, ["a"])[0]), len(stats.TABLE_HEADERS))


class CoordsTests(unittest.TestCase):
    def test_decimal(self):
        r = coords.parse_line("33.6844, 73.0479 Islamabad")
        self.assertTrue(r.ok, r.error)
        self.assertAlmostEqual(r.y, 33.6844)
        self.assertAlmostEqual(r.x, 73.0479)
        self.assertEqual(r.attrs, ["Islamabad"])
        self.assertEqual(r.crs, "EPSG:4326")

    def test_swap_and_order(self):
        r = coords.parse_line("120.5 -33.2")
        self.assertEqual((r.x, r.y, r.note), (120.5, -33.2, "swapped"))
        r = coords.parse_line("10 20", order="lonlat")
        self.assertEqual((r.x, r.y), (10, 20))
        self.assertFalse(coords.parse_line("500 600").ok)

    def test_dms(self):
        r = coords.parse_line("31°32'59\"N 74°20'37\"E Lahore")
        self.assertTrue(r.ok, r.error)
        self.assertAlmostEqual(r.y, 31 + 32 / 60 + 59 / 3600, places=6)
        self.assertAlmostEqual(r.x, 74 + 20 / 60 + 37 / 3600, places=6)
        r = coords.parse_line("E74 20 37 S31 32 59")
        self.assertTrue(r.ok, r.error)
        self.assertLess(r.y, 0)
        self.assertGreater(r.x, 74)
        r = coords.parse_line("33 41 12.5 73 2 45")
        self.assertTrue(r.ok, r.error)
        self.assertAlmostEqual(r.y, 33.686806, places=5)
        r = coords.parse_line("33d41'12\"N, 73d2'45\"W")
        self.assertTrue(r.ok, r.error)
        self.assertLess(r.x, 0)
        self.assertFalse(coords.parse_line("33 70 0 N 73 0 0 E").ok)

    def test_utm_and_projected(self):
        r = coords.parse_line("43S 312345 3723456 site A")
        self.assertEqual((r.x, r.y, r.crs), (312345, 3723456, "EPSG:32643"))
        self.assertEqual(r.attrs, ["site A"])
        r = coords.parse_line("33N 500000 0")
        self.assertFalse(r.ok)  # "0" is not a 4+ digit northing, and not degrees
        r = coords.parse_line("312345, 3723456", mode="projected")
        self.assertEqual((r.x, r.y, r.crs), (312345, 3723456, ""))
        self.assertEqual(coords.utm_epsg(33, False), "EPSG:32733")

    def test_table(self):
        text = "name;lat;lon\nA;33.5;73.1\nB;bad;73\n\nC;31°30'N;74°20'E"
        res = coords.parse_text(text)
        self.assertEqual(res.columns, ["name"])
        self.assertEqual(len(res.good), 2)
        self.assertEqual(len(res.bad), 1)
        self.assertEqual(res.good[1].attrs, ["C"])
        self.assertAlmostEqual(res.good[1].y, 31.5)

    def test_free_text(self):
        res = coords.parse_text("# comment\n33.1 73.2\n\nfoo\n")
        self.assertEqual(len(res.rows), 2)
        self.assertEqual(len(res.good), 1)
        self.assertEqual(res.bad[0].line_no, 4)


class WorkflowTests(unittest.TestCase):
    def test_validate_and_params(self):
        steps = [workflows.new_step("fix"), workflows.new_step("reproject"),
                 workflows.new_step("buffer")]
        self.assertEqual(workflows.validate_workflow(steps), [])
        self.assertEqual(workflows.validate_workflow([]), ["Add at least one step."])
        p = workflows.step_params(steps[2])
        self.assertEqual(p["SEGMENTS"], 8)
        self.assertEqual(p["DISTANCE"], 10.0)
        self.assertIn("END_CAP_STYLE", p)
        clip = workflows.new_step("clip")
        self.assertIn("empty", workflows.validate_step(clip))
        dele = workflows.new_step("delfields")
        self.assertIn("at least one", workflows.validate_step(dele))
        dele["params"]["COLUMN"] = "a, b"
        self.assertEqual(workflows.step_params(dele)["COLUMN"], ["a", "b"])
        custom = workflows.new_step("custom")
        custom["params"].update(ALG_ID="native:centroids", PARAMS='{"ALL_PARTS": true}')
        self.assertIsNone(workflows.validate_step(custom))
        self.assertEqual(workflows.step_params(custom), {"ALL_PARTS": True})
        self.assertEqual(workflows.step_alg_id(custom), "native:centroids")
        custom["params"]["PARAMS"] = "[1]"
        self.assertIn("JSON object", workflows.validate_step(custom))
        for key in workflows.STEP_ORDER:
            self.assertTrue(workflows.describe(workflows.new_step(key)))

    def test_roundtrip(self):
        data = {"clean": [workflows.new_step("fix"), workflows.new_step("dedupe")]}
        self.assertEqual(workflows.loads(workflows.dumps(data)), data)
        with self.assertRaises(ValueError):
            workflows.loads('{"x": [{"type": "nope"}]}')
        with self.assertRaises(ValueError):
            workflows.loads("[1]")


class FavouriteTests(unittest.TestCase):
    def test_favourites(self):
        from vector_forge.core.transforms import favourite_ids
        self.assertIn("native:buffer", favourite_ids(None))
        self.assertEqual(favourite_ids([]), [])
        self.assertEqual(favourite_ids(["a", "a", "", 3, "b"]), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
