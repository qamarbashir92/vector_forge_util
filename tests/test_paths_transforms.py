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


class TransformTests(unittest.TestCase):
    def test_alg_ids(self):
        self.assertEqual(transforms.alg_id_for("Buffer"), "native:buffer")
        self.assertEqual(transforms.alg_id_for("Clip"), "native:clip")
        with self.assertRaises(KeyError):
            transforms.alg_id_for("Nope")

    def test_params(self):
        p = transforms.build_params("Buffer", "L", "o.gpkg", {"distance": "5", "dissolve": 1})
        self.assertEqual(p["DISTANCE"], 5.0)
        self.assertTrue(p["DISSOLVE"])
        self.assertEqual(p["SEGMENTS"], 5)
        p = transforms.build_params("Dissolve", "L", "o.gpkg", {"fields": ["a"]})
        self.assertEqual(p["FIELD"], ["a"])
        p = transforms.build_params("Fix Geometries", "L", "o.gpkg", {})
        self.assertEqual(p, {"INPUT": "L", "OUTPUT": "o.gpkg"})

    def test_validate(self):
        self.assertTrue(transforms.validate_options("Buffer", {"distance": 0}))
        self.assertFalse(transforms.validate_options("Buffer", {"distance": 1}))
        self.assertTrue(transforms.validate_options("Reproject Layer", {}))
        self.assertTrue(transforms.validate_options("Clip", {"overlay": None}))
        self.assertTrue(transforms.validate_options("Dissolve", {"fields": ["z"]}, ["a"]))
        self.assertFalse(transforms.validate_options("Dissolve", {"fields": ["a"]}, ["a"]))


if __name__ == "__main__":
    unittest.main()
