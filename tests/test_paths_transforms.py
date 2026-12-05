import os
import tempfile
import unittest

from tests import _path  # noqa: F401
from vector_forge.core import paths, transforms


class PathTests(unittest.TestCase):
    def test_driver(self):
        self.assertEqual(paths.driver_for_path("a/b.GPKG"), "GPKG")
        self.assertEqual(paths.driver_for_path("x.shp"), "ESRI Shapefile")
        self.assertEqual(paths.driver_for_path("x.geojson"), "GeoJSON")
        self.assertIsNone(paths.driver_for_path("x.csv"))

    def test_ensure_extension(self):
        self.assertEqual(paths.ensure_extension("out", "ESRI Shapefile (*.shp)"), "out.shp")
        self.assertEqual(paths.ensure_extension("out", ""), "out.gpkg")
        self.assertEqual(paths.ensure_extension("out.geojson", "x"), "out.geojson")

    def test_validate(self):
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "r.gpkg")
            self.assertIsNone(paths.validate_output_path(good))
            self.assertIn("empty", paths.validate_output_path(""))
            self.assertIn(".gpkg", paths.validate_output_path(os.path.join(d, "r.csv")))
            self.assertIn("does not exist",
                          paths.validate_output_path(os.path.join(d, "nope", "r.gpkg")))
            self.assertIn("loaded", paths.validate_output_path(good, [good]))

    def test_source_file_path(self):
        self.assertEqual(paths.source_file_path("C:/a.gpkg|layername=x"), "C:/a.gpkg")


def _e(alg_id, name, group="", provider="QGIS", tags=()):
    return transforms.ToolEntry(alg_id, name, group, provider, tags)


ENTRIES = [
    _e("native:buffer", "Buffer", "Vector geometry", tags=("grow", "around")),
    _e("native:multiringconstantbuffer", "Multi-ring buffer (constant distance)",
       "Vector geometry"),
    _e("native:singlesidedbuffer", "Single sided buffer", "Vector geometry"),
    _e("gdal:buffervectors", "Buffer vectors", "Vector geoprocessing", "GDAL"),
    _e("native:clip", "Clip", "Vector overlay", tags=("cut", "extent")),
    _e("native:dissolve", "Dissolve", "Vector geometry"),
    _e("native:reprojectlayer", "Reproject layer", "Vector general",
       tags=("transform", "crs")),
]


class ToolSearchTests(unittest.TestCase):
    def ids(self, q, limit=200):
        return [e.alg_id for e in transforms.rank_tools(q, ENTRIES, limit)]

    def test_empty_query_sorted_by_name(self):
        names = [e.name for e in transforms.rank_tools("", ENTRIES)]
        self.assertEqual(names, sorted(names, key=str.lower))

    def test_exact_name_first_then_prefix_then_word(self):
        ids = self.ids("buffer")
        self.assertEqual(ids[0], "native:buffer")
        self.assertEqual(ids[1], "gdal:buffervectors")        # name starts with
        self.assertIn("native:singlesidedbuffer", ids)          # contained
        self.assertNotIn("native:clip", ids)

    def test_case_and_whitespace_insensitive(self):
        self.assertEqual(self.ids("  CLIP ")[0], "native:clip")

    def test_multi_word_all_must_match(self):
        self.assertEqual(self.ids("ring buffer"), ["native:multiringconstantbuffer"])

    def test_search_by_id_group_provider_tag(self):
        self.assertEqual(self.ids("native:dissolve"), ["native:dissolve"])
        self.assertEqual(self.ids("crs"), ["native:reprojectlayer"])
        self.assertEqual(self.ids("cut"), ["native:clip"])
        self.assertEqual(self.ids("gdal"), ["gdal:buffervectors"])
        self.assertIn("native:clip", self.ids("overlay"))

    def test_no_match_and_limit(self):
        self.assertEqual(self.ids("zzzz"), [])
        self.assertEqual(len(self.ids("buffer", limit=2)), 2)

    def test_label_unique_and_readable(self):
        e = ENTRIES[0]
        self.assertEqual(e.label, "Buffer  —  QGIS: Vector geometry  [native:buffer]")
        self.assertEqual(len({x.label for x in ENTRIES}), len(ENTRIES))

    def test_quick_tools(self):
        self.assertIn(("Buffer", "native:buffer"), transforms.QUICK_TOOLS)
        self.assertEqual(len(transforms.QUICK_TOOLS), 5)


class VectorFilterTests(unittest.TestCase):
    def test_vector_tools(self):
        v = transforms.is_vector_tool
        self.assertTrue(v([("source", None), ("distance", None), ("sink", None)]))  # buffer
        self.assertTrue(v([("extent", None), ("sink", None)]))                       # create grid
        self.assertTrue(v([("multilayer", 5), ("sink", None)]))                      # merge layers

    def test_non_vector_tools(self):
        v = transforms.is_vector_tool
        self.assertFalse(v([("source", None), ("rasterDestination", None)]))  # rasterize
        self.assertFalse(v([("raster", None), ("band", None), ("sink", None)]))  # polygonize
        self.assertFalse(v([("multilayer", 3), ("rasterDestination", None)]))
        self.assertFalse(v([("string", None), ("number", None)]))             # no layers
        self.assertFalse(v([]))


if __name__ == "__main__":
    unittest.main()
