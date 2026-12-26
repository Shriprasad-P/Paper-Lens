import json
import tempfile
import unittest
from pathlib import Path

from backend.app.db.database import SQLDatabase
from backend.app.models.interactive_paper import ValidatorStatus
from backend.app.models.verification import VerificationStatus
from backend.app.models.walkthrough import (
    ChapterCheck,
    ChapterKind,
    ChapterStatus,
    Walkthrough,
    WalkthroughChapter,
    WalkthroughStatus,
)
from backend.evaluation.walkthrough_report import build_walkthrough_report, main, write_report
from backend.tests.test_extraction import _metadata


def _chapter(index: int, status: ChapterStatus, validator=None, check=None) -> WalkthroughChapter:
    return WalkthroughChapter(
        id=f"chapter_{index:02d}_problem",
        kind=ChapterKind.PROBLEM,
        title=f"Chapter {index}",
        status=status,
        validator_status=validator,
        check=check,
    )


def _walkthrough(paper_id: str, status: WalkthroughStatus, chapters) -> Walkthrough:
    return Walkthrough(
        paper_id=paper_id, document_id="d", document_hash="h", interactive_cache_key="i",
        cache_key=f"ck-{paper_id}", status=status, chapters=chapters,
    )


SUPPORTED = ChapterCheck(status=VerificationStatus.SUPPORTED, rationale="ok")
UNVERIFIED = ChapterCheck(status=VerificationStatus.UNVERIFIED, rationale="no")


class WalkthroughReportTests(unittest.TestCase):
    def test_report_counts_statuses_and_grounding_rate(self) -> None:
        first = _walkthrough(
            "p1",
            WalkthroughStatus.PARTIAL,
            [
                _chapter(0, ChapterStatus.READY, ValidatorStatus.PASSED, SUPPORTED),
                _chapter(1, ChapterStatus.READY, ValidatorStatus.PARTIAL, UNVERIFIED),
                _chapter(2, ChapterStatus.DROPPED, ValidatorStatus.REJECTED),
                _chapter(3, ChapterStatus.FAILED),
            ],
        )
        second = _walkthrough("p2", WalkthroughStatus.COMPLETED, [_chapter(0, ChapterStatus.READY, ValidatorStatus.PASSED, SUPPORTED)])
        report = build_walkthrough_report([first, second])
        self.assertEqual(report["papers"], 2)
        self.assertEqual(report["chapters_total"], 5)
        self.assertEqual(report["chapters_ready"], 3)
        self.assertEqual(report["chapters_passed"], 2)
        self.assertEqual(report["chapters_partial"], 1)
        self.assertEqual(report["chapters_dropped"], 1)
        self.assertEqual(report["chapters_failed"], 1)
        self.assertEqual(report["checked_supported"], 2)
        self.assertEqual(report["checked_unverified"], 1)
        self.assertEqual(report["grounding_rate"], 0.4)
        self.assertEqual(report["status_counts"], {"PARTIAL": 1, "COMPLETED": 1})

    def test_empty_input_reports_zero_without_error(self) -> None:
        report = build_walkthrough_report([])
        self.assertEqual(report["papers"], 0)
        self.assertEqual(report["chapters_total"], 0)
        self.assertEqual(report["grounding_rate"], 0.0)
        self.assertEqual(report["status_counts"], {})

    def test_cli_writes_json_and_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            url = f"sqlite:///{root / 'report.db'}"
            db = SQLDatabase(url)
            db.create_placeholder(paper_id="paper_1", source_identity="arxiv:1234.56789", arxiv_id="1234.56789")
            db.save_metadata("paper_1", _metadata(), status="COMPLETED")
            db.create_placeholder(paper_id="paper_2", source_identity="arxiv:2222.22222", arxiv_id="2222.22222")
            db.save_metadata("paper_2", _metadata(), status="COMPLETED")
            db.save_walkthrough(_walkthrough("paper_1", WalkthroughStatus.COMPLETED, [_chapter(0, ChapterStatus.READY, ValidatorStatus.PASSED, SUPPORTED)]))
            output = root / "out"
            main(["--database-url", url, "--output-dir", str(output)])
            payload = json.loads((output / "walkthrough-report.json").read_text(encoding="utf-8"))
            self.assertEqual(payload["papers"], 1)
            self.assertEqual(payload["grounding_rate"], 1.0)
            markdown = (output / "walkthrough-report.md").read_text(encoding="utf-8")
            self.assertIn("Grounding rate", markdown)
            self.assertIn("100.0%", markdown)

    def test_write_report_creates_output_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "nested" / "dir"
            paths = write_report(build_walkthrough_report([]), target)
            self.assertTrue(all(path.exists() for path in paths))


if __name__ == "__main__":
    unittest.main()
