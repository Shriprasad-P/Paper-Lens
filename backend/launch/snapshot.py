"""Read PaperLens's data from a private copy, so a long run neither locks the app's database nor is stopped by it."""

from __future__ import annotations

import atexit
import shutil
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import quote

from ..app.db.database import SQLDatabase

_PREFIX = "sqlite:///"


def open_snapshot(database_url: str, *, wait: float = 30.0) -> SQLDatabase:
    if not database_url.startswith(_PREFIX):
        return SQLDatabase(database_url)
    path = Path(database_url.removeprefix(_PREFIX)).resolve()
    if not path.exists():
        raise SystemExit(f"There is no database at {path}. Run this from the PaperLens folder.")
    folder = tempfile.mkdtemp(prefix="paperlens-launch-")
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    copy = Path(folder) / "snapshot.db"
    source = sqlite3.connect(f"file:{quote(str(path))}?mode=ro", uri=True, timeout=wait)
    target = sqlite3.connect(copy)
    try:
        # backup() would wait for ever on a locked file, so find out first.
        source.execute("SELECT count(*) FROM sqlite_master").fetchone()
        source.backup(target)
    except sqlite3.OperationalError as exc:
        raise SystemExit(f"Another program is using {path.name} ({exc}). Close PaperLens, then run the same command again.") from exc
    finally:
        target.close()
        source.close()
    return SQLDatabase(f"{_PREFIX}{copy}")
