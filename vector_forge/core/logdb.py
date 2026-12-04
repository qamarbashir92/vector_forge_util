"""SQLite store inside the plugin folder (``vector_forge/data/vectorforge.db``).

Tables
------
logs      - free-form log lines (level, source, message)
runs      - one row per user operation (merge / sql / transform) with params,
            status, duration and output path
settings  - key/value store (last used paths, UI state)
temp_files - intermediate files created in ``data/tmp`` so they can be purged

Pure Python (sqlite3) so it is unit-testable and thread-safe: every call opens
its own short-lived connection, guarded by a process-wide lock.
"""

import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from typing import Any, List, Optional

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DATA_DIR = os.path.join(PLUGIN_DIR, "data")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    level TEXT NOT NULL,
    source TEXT,
    message TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    operation TEXT NOT NULL,
    params TEXT,
    status TEXT NOT NULL DEFAULT 'running',
    duration_s REAL,
    output TEXT,
    message TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS temp_files (
    path TEXT PRIMARY KEY,
    created REAL NOT NULL
);
"""


class LogDB:
    _lock = threading.RLock()

    def __init__(self, data_dir: Optional[str] = None):
        self.data_dir = data_dir or DEFAULT_DATA_DIR
        self.tmp_dir = os.path.join(self.data_dir, "tmp")
        os.makedirs(self.tmp_dir, exist_ok=True)
        self.path = os.path.join(self.data_dir, "vectorforge.db")
        self._run_started = {}
        with self._conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self):
        with self._lock:
            conn = sqlite3.connect(self.path, timeout=10)
            try:
                yield conn
                conn.commit()
            finally:
                conn.close()

    # ------------------------------------------------------------------ logs
    def log(self, level: str, message: str, source: str = "") -> None:
        try:
            with self._conn() as c:
                c.execute("INSERT INTO logs(level, source, message) VALUES (?,?,?)",
                          (level.upper(), source, str(message)))
        except sqlite3.Error:
            pass  # logging must never break the plugin

    def info(self, msg, source=""):
        self.log("INFO", msg, source)

    def warning(self, msg, source=""):
        self.log("WARNING", msg, source)

    def error(self, msg, source=""):
        self.log("ERROR", msg, source)

    def recent_logs(self, limit: int = 200) -> List[tuple]:
        with self._conn() as c:
            return c.execute(
                "SELECT ts, level, source, message FROM logs ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()

    # ------------------------------------------------------------------ runs
    def start_run(self, operation: str, params: Any = None) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO runs(operation, params) VALUES (?,?)",
                            (operation, json.dumps(params, default=str) if params else None))
            run_id = cur.lastrowid
        self._run_started[run_id] = time.time()
        return run_id

    def finish_run(self, run_id: int, status: str, output: str = "",
                   message: str = "") -> None:
        dur = time.time() - self._run_started.pop(run_id, time.time())
        with self._conn() as c:
            c.execute("UPDATE runs SET status=?, duration_s=?, output=?, message=? WHERE id=?",
                      (status, round(dur, 3), output, message, run_id))

    def recent_runs(self, limit: int = 100) -> List[tuple]:
        with self._conn() as c:
            return c.execute(
                "SELECT id, started, operation, status, duration_s, output, message "
                "FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()

    def clear_history(self) -> None:
        with self._conn() as c:
            c.execute("DELETE FROM logs")
            c.execute("DELETE FROM runs")

    # -------------------------------------------------------------- settings
    def set_setting(self, key: str, value: Any) -> None:
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)",
                      (key, json.dumps(value)))

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self._conn() as c:
            row = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row[0])
        except (TypeError, ValueError):
            return default

    # ------------------------------------------------------------ temp files
    def temp_path(self, stem: str = "tmp", ext: str = ".gpkg") -> str:
        """Return a unique path in ``data/tmp`` and register it for cleanup."""
        path = os.path.join(self.tmp_dir, f"{stem}_{uuid.uuid4().hex[:10]}{ext}")
        with self._conn() as c:
            c.execute("INSERT OR REPLACE INTO temp_files(path, created) VALUES (?,?)",
                      (path, time.time()))
        return path

    def cleanup_temp(self, max_age_s: float = 0) -> int:
        """Delete registered temp files older than ``max_age_s`` seconds.
        Files still locked (e.g. loaded in QGIS) are kept for a later attempt."""
        cutoff = time.time() - max_age_s
        removed = 0
        with self._conn() as c:
            rows = c.execute("SELECT path FROM temp_files WHERE created <= ?",
                             (cutoff,)).fetchall()
        for (path,) in rows:
            base = os.path.splitext(path)[0]
            ok = True
            for p in [path, base + ".gpkg-wal", base + ".gpkg-shm"]:
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p)
                    elif os.path.exists(p):
                        os.remove(p)
                except OSError:
                    ok = False
            if ok:
                removed += 1
                with self._conn() as c:
                    c.execute("DELETE FROM temp_files WHERE path=?", (path,))
        return removed
