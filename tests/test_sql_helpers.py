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


class CommentTests(unittest.TestCase):
    def test_strip_comments(self):
        sql = "-- header\nSELECT '--not' AS a, \"x/*y\" /* c */ FROM t -- tail\n;"
        self.assertEqual(sh.strip_sql(sql), "SELECT '--not' AS a, \"x/*y\"   FROM t")
        self.assertEqual(sh.validate_sql(sql), [])

    def test_only_comments(self):
        self.assertTrue(sh.validate_sql("-- nothing here\n/* x */"))

    def test_escaped_quote(self):
        self.assertEqual(sh.strip_comments("SELECT 'it''s -- ok'"), "SELECT 'it''s -- ok'")


class CommentToggleTests(unittest.TestCase):
    def test_comment_keeps_indent_and_blanks(self):
        self.assertEqual(sh.toggle_sql_comment(["SELECT *", "", "  FROM t"]),
                         ["-- SELECT *", "", "--   FROM t"])
        self.assertEqual(sh.toggle_sql_comment(["  a", "    b"]), ["  -- a", "  --   b"])

    def test_uncomment(self):
        self.assertEqual(sh.toggle_sql_comment(["-- SELECT *", "", "  --FROM t"]),
                         ["SELECT *", "", "  FROM t"])

    def test_mixed_lines_get_commented(self):
        self.assertEqual(sh.toggle_sql_comment(["-- a", "b"]), ["-- -- a", "-- b"])

    def test_blank_line(self):
        self.assertEqual(sh.toggle_sql_comment([""]), ["-- "])

    def test_keywords(self):
        self.assertIn("SELECT", sh.SQL_KEYWORDS)
        self.assertEqual(len(set(sh.SQL_KEYWORDS)), len(sh.SQL_KEYWORDS))


if __name__ == "__main__":
    unittest.main()
