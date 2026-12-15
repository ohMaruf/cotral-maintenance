import sqlite3
import threading
from pathlib import Path

from cotral_maintenance.runstore import DB_NAME, SCHEMA_VERSION, RunStore, RunStoreError


class ReadOnlyRunStore(RunStore):
    def __init__(self, root: Path) -> None:
        db = root / DB_NAME
        if not db.is_file():
            raise RunStoreError(f"no run at {root} (missing {DB_NAME})")
        self.root = root
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(f"{db.as_uri()}?mode=ro", uri=True, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        version = self._conn.execute("PRAGMA user_version").fetchone()[0]
        if version != SCHEMA_VERSION:
            self._conn.close()
            raise RunStoreError(f"{db} has schema {version}; this code reads {SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True
