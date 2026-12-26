import subprocess
import sys
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


class AppEntrypointTests(unittest.TestCase):
    def test_app_imports_the_way_uvicorn_loads_it(self) -> None:
        """`uvicorn app.main:app --app-dir backend` has no top-level `backend` package."""
        result = subprocess.run(
            [sys.executable, "-I", "-c", f"import sys; sys.path.insert(0, {str(BACKEND)!r}); import app.main"],
            capture_output=True,
            text=True,
            cwd=str(BACKEND),
            timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
