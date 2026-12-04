import os
import tempfile
import unittest

from tests import _path  # noqa: F401
from vector_forge.core.logdb import LogDB


class LogDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = LogDB(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_logs_and_runs(self):
        self.db.info("hello", "test")
        self.db.error("bad", "test")
        logs = self.db.recent_logs()
        self.assertEqual(logs[0][1], "ERROR")
        rid = self.db.start_run("merge", {"a": 1})
        self.db.finish_run(rid, "success", "out.gpkg")
        run = self.db.recent_runs()[0]
        self.assertEqual(run[2:4], ("merge", "success"))
        self.db.clear_history()
        self.assertEqual(self.db.recent_runs(), [])

    def test_settings(self):
        self.assertEqual(self.db.get_setting("x", 5), 5)
        self.db.set_setting("x", {"k": [1, 2]})
        self.assertEqual(self.db.get_setting("x"), {"k": [1, 2]})

    def test_temp_cleanup(self):
        p = self.db.temp_path("t", ".txt")
        self.assertTrue(p.startswith(self.db.tmp_dir))
        with open(p, "w") as f:
            f.write("x")
        self.assertEqual(self.db.cleanup_temp(max_age_s=3600), 0)  # too new
        self.assertEqual(self.db.cleanup_temp(0), 1)
        self.assertFalse(os.path.exists(p))


if __name__ == "__main__":
    unittest.main()
