import unittest

from tests import _path  # noqa: F401
from vector_forge.core import mapper
from vector_forge.core.mapper import MappingRow


class AutoMatchTests(unittest.TestCase):
    def test_exact_then_case_insensitive_then_normalized(self):
        res = mapper.auto_match(["id", "Name", "road_type", "extra"],
                                ["ID", "id", "NAME", "Road Type"])
        self.assertEqual(res["id"], "id")            # exact wins over ID
        self.assertEqual(res["Name"], "NAME")        # case-insensitive
        self.assertEqual(res["road_type"], "Road Type")  # normalized
        self.assertIsNone(res["extra"])

    def test_secondary_used_once(self):
        res = mapper.auto_match(["a", "A"], ["a"])
        self.assertEqual(res["a"], "a")
        self.assertIsNone(res["A"])

    def test_no_fuzzy(self):
        res = mapper.auto_match(["road_type"], ["RoadType"], fuzzy=False)
        self.assertIsNone(res["road_type"])

    def test_empty(self):
        self.assertEqual(mapper.auto_match([], ["a"]), {})
        self.assertEqual(mapper.auto_match(["a"], []), {"a": None})


class BuildRowsTests(unittest.TestCase):
    def test_defaults(self):
        rows = mapper.build_rows(["id", "name"], ["NAME"])
        self.assertEqual(rows[0], MappingRow("id", None, "id", True))
        self.assertEqual(rows[1].secondary_field, "NAME")

    def test_keeps_user_edits(self):
        prev = [MappingRow("id", None, "my_id", False)]
        rows = mapper.build_rows(["id"], ["id"], prev)
        self.assertEqual(rows[0].output_name, "my_id")
        self.assertFalse(rows[0].include)
        self.assertEqual(rows[0].secondary_field, "id")  # re-matched

    def test_none_label_normalized(self):
        self.assertIsNone(MappingRow("a", mapper.NONE_LABEL).secondary_field)


class ValidateTests(unittest.TestCase):
    def test_nothing_included(self):
        r = mapper.validate_mapping([MappingRow("a", include=False)])
        self.assertFalse(r.ok)

    def test_duplicates_case_insensitive(self):
        r = mapper.validate_mapping([MappingRow("a", "a", "Name"), MappingRow("b", "b", "NAME")])
        self.assertTrue(any("Duplicate" in e for e in r.errors))

    def test_empty_name(self):
        r = mapper.validate_mapping([MappingRow("a", "a", " ")])
        # whitespace-only name is replaced by primary in __post_init__? no: only when falsy
        self.assertTrue(any("empty" in e for e in r.errors))

    def test_shapefile_length(self):
        r = mapper.validate_mapping([MappingRow("a", "a", "a_very_long_name")], ".shp")
        self.assertFalse(r.ok)
        self.assertTrue(mapper.validate_mapping(
            [MappingRow("a", "a", "a_very_long_name")], ".gpkg").ok)

    def test_reserved(self):
        self.assertFalse(mapper.validate_mapping([MappingRow("a", "a", "fid")], ".gpkg").ok)
        self.assertFalse(mapper.validate_mapping([MappingRow("a", "a", "layer")]).ok)
        self.assertTrue(mapper.validate_mapping([MappingRow("a", "a", "layer")],
                                                drop_tracking_fields=False).ok)

    def test_missing_secondary_field(self):
        r = mapper.validate_mapping([MappingRow("a", "gone")], secondary_fields=["x"])
        self.assertFalse(r.ok)

    def test_warning_when_nothing_mapped(self):
        r = mapper.validate_mapping([MappingRow("a")])
        self.assertTrue(r.ok)
        self.assertTrue(r.warnings)

    def test_special_chars_warning(self):
        r = mapper.validate_mapping([MappingRow("a", "a", "my field")])
        self.assertTrue(r.ok)
        self.assertTrue(r.warnings)


class RefactorMappingTests(unittest.TestCase):
    DEFS = {
        "id": {"name": "id", "type": 2, "type_name": "integer", "length": 10, "precision": 0},
        "na\"me": {"name": "na\"me", "type": 10, "type_name": "string", "length": 50,
                   "precision": 0, "sub_type": 0},
    }

    def test_primary_and_secondary(self):
        rows = [MappingRow("id", "ID", "pk"), MappingRow("na\"me", None, "name"),
                MappingRow("id", "x", "skip", include=False)]
        p = mapper.build_refactor_mapping(rows, self.DEFS, "primary")
        s = mapper.build_refactor_mapping(rows, self.DEFS, "secondary")
        self.assertEqual(len(p), 2)
        self.assertEqual(p[0]["expression"], '"id"')
        self.assertEqual(p[1]["expression"], '"na""me"')
        self.assertEqual(s[0]["expression"], '"ID"')
        self.assertEqual(s[1]["expression"], "NULL")
        self.assertEqual(s[0]["name"], "pk")
        self.assertEqual(s[0]["type"], 2)
        self.assertEqual(s[1]["length"], 50)
        self.assertEqual(p[0]["sub_type"], 0)

    def test_bad_side(self):
        with self.assertRaises(ValueError):
            mapper.build_refactor_mapping([], self.DEFS, "other")

    def test_missing_def(self):
        with self.assertRaises(KeyError):
            mapper.build_refactor_mapping([MappingRow("zzz")], self.DEFS, "primary")


if __name__ == "__main__":
    unittest.main()
