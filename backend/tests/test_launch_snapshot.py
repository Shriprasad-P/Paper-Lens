import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.app.db.database import SQLDatabase
from backend.launch.snapshot import open_snapshot


class SnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "paper lens.db"
        self.url = f"sqlite:///{self.path}"
        SQLDatabase(self.url).engine.dispose()

    def test_reads_the_same_data_without_touching_the_original(self) -> None:
        with sqlite3.connect(self.path) as original:
            original.execute("UPDATE users SET email = 'marker@example.invalid'")
        original.close()
        before = self.path.read_bytes()
        snapshot = open_snapshot(self.url)
        with snapshot.engine.connect() as connection:
            self.assertEqual(connection.exec_driver_sql("SELECT email FROM users").scalar(), "marker@example.invalid")
            connection.exec_driver_sql("DELETE FROM users")
            connection.commit()
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_locked_database_gives_a_plain_message(self) -> None:
        other = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(other.close)
        other.execute("PRAGMA locking_mode=EXCLUSIVE")
        other.execute("BEGIN EXCLUSIVE")
        with self.assertRaisesRegex(SystemExit, "Another program is using"):
            open_snapshot(self.url, wait=0.1)

    def test_a_missing_database_is_not_created(self) -> None:
        missing = self.path.with_name("nothing.db")
        with self.assertRaisesRegex(SystemExit, "PaperLens folder"):
            open_snapshot(f"sqlite:///{missing}")
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
