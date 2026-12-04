import unittest

from tests import _path  # noqa: F401
from vector_forge.core import sql_helpers as sh


class QuotingTests(unittest.TestCase):
    def test_identifier(self):
        self.assertEqual(sh.quote_identifier('a"b'), '"a""b"')

    def test_literal(self):
        self.assertEqual(sh.quote_literal("O'Brien"), "'O''Brien'")
        self.assertEqual(sh.quote_literal(None), "NULL")
        self.assertEqual(sh.quote_literal(3), "3")
        self.assertEqual(sh.quote_literal(2.5), "2.5")
        self.assertEqual(sh.quote_literal(True), "1")


class AliasTests(unittest.TestCase):
    def test_make_alias(self):
        self.assertEqual(sh.make_alias("Roads 2024 (OSM)"), "roads_2024_osm")
        self.assertEqual(sh.make_alias("2020 data"), "l_2020_data")
        self.assertEqual(sh.make_alias(""), "layer")
        self.assertEqual(sh.make_alias("roads", ["roads"]), "roads_2")

    def test_assign_unique(self):
        self.assertEqual(sh.assign_aliases(["Roads", "roads", "ROADS"]),
                         ["roads", "roads_2", "roads_3"])


class SqlValidationTests(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(sh.validate_sql("SELECT * FROM a;"), [])
        self.assertEqual(sh.validate_sql("  with x as (select 1) select * from x"), [])

    def test_errors(self):
        self.assertTrue(sh.validate_sql(""))
        self.assertTrue(sh.validate_sql("DROP TABLE a"))
        self.assertTrue(sh.validate_sql("select 1; select 2"))
        self.assertTrue(sh.validate_sql("explain select 1"))

    def test_strip_and_limit(self):
        self.assertEqual(sh.strip_sql(" select 1 ;; "), "select 1")
        self.assertEqual(sh.add_limit("select * from a;", 5),
                         "SELECT * FROM (select * from a) AS _vf_preview LIMIT 5")


class SnippetTests(unittest.TestCase):
    def test_all_kinds(self):
        for k in sh.SNIPPET_KINDS:
            text = sh.snippet(k, "roads", "parcels")
            self.assertIn('"roads"', text)
            self.assertEqual(sh.validate_sql(text), [], k)

    def test_intersects(self):
        t = sh.snippet("ST_Intersects", "a", "b")
        self.assertIn('ST_Intersects(t1."geometry", t2."geometry")', t)

    def test_unknown(self):
        with self.assertRaises(KeyError):
            sh.snippet("ST_Nope")


class FilterTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(sh.build_filter("pop", ">", "1000"), '"pop" > 1000')
        self.assertEqual(sh.build_filter("name", "=", "Main St"), "\"name\" = 'Main St'")
        self.assertEqual(sh.build_filter("v", "<=", "2.5"), '"v" <= 2.5')

    def test_like_keeps_string(self):
        self.assertEqual(sh.build_filter("code", "LIKE", "12%"), "\"code\" LIKE '12%'")

    def test_in_and_null(self):
        self.assertEqual(sh.build_filter("id", "IN", "1, 2,x"), "\"id\" IN (1, 2, 'x')")
        self.assertEqual(sh.build_filter("id", "is null"), '"id" IS NULL')
        self.assertEqual(sh.build_filter("id", "=", "1", "t1"), 't1."id" = 1')

    def test_errors(self):
        with self.assertRaises(ValueError):
            sh.build_filter("a", "~", "1")
        with self.assertRaises(ValueError):
            sh.build_filter("a", "IN", " , ")

    def test_append_where(self):
        self.assertEqual(sh.append_where("SELECT * FROM a", "x = 1"),
                         "SELECT * FROM a\nWHERE x = 1")
        self.assertEqual(sh.append_where("SELECT * FROM a WHERE y = 2;", "x = 1"),
                         "SELECT * FROM a WHERE y = 2\n  AND x = 1")
        wrapped = sh.append_where("SELECT f, COUNT(*) FROM a GROUP BY f", "f = 1")
        self.assertTrue(wrapped.startswith("SELECT * FROM (SELECT f"))
        self.assertTrue(wrapped.endswith("WHERE f = 1"))


if __name__ == "__main__":
    unittest.main()
