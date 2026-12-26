import unittest

from backend.app.ingestion.errors import PaperPersistenceError
from backend.app.models.walkthrough import (
    ChapterKind,
    ChapterStatus,
    Walkthrough,
    WalkthroughChapter,
    WalkthroughStatus,
)
from backend.tests.test_extraction import _document_fixture


def _walkthrough(paper_id: str, status: WalkthroughStatus = WalkthroughStatus.RUNNING) -> Walkthrough:
    return Walkthrough(
        paper_id=paper_id,
        document_id="doc_1",
        document_hash="hash",
        interactive_cache_key="ick",
        cache_key=f"ck-{status.value}",
        provider="fake",
        model="fixture-model",
        status=status,
        chapters=[
            WalkthroughChapter(
                id="chapter_00_big_picture",
                kind=ChapterKind.BIG_PICTURE,
                title="Big picture",
                status=ChapterStatus.PLANNED,
            )
        ],
    )


class WalkthroughPersistenceTests(unittest.TestCase):
    def test_save_then_get_round_trips(self) -> None:
        db, paper_id = _document_fixture()
        saved = _walkthrough(paper_id)
        db.save_walkthrough(saved)
        self.assertEqual(db.get_walkthrough(paper_id), saved)

    def test_save_twice_updates_single_row(self) -> None:
        db, paper_id = _document_fixture()
        db.save_walkthrough(_walkthrough(paper_id))
        db.save_walkthrough(_walkthrough(paper_id, WalkthroughStatus.COMPLETED))
        loaded = db.get_walkthrough(paper_id)
        self.assertEqual(loaded.status, WalkthroughStatus.COMPLETED)
        from sqlalchemy import func, select

        from backend.app.db.database import WalkthroughRecord

        with db.session_factory() as session:
            self.assertEqual(session.scalar(select(func.count()).select_from(WalkthroughRecord)), 1)

    def test_other_owner_cannot_read_or_write(self) -> None:
        db, paper_id = _document_fixture()
        db.ensure_local_user("user_other", "other@paperlens.invalid")
        db.save_walkthrough(_walkthrough(paper_id))
        self.assertIsNone(db.get_walkthrough(paper_id, "user_other"))
        with self.assertRaises(PaperPersistenceError):
            db.save_walkthrough(_walkthrough(paper_id), owner_id="user_other")

    def test_missing_returns_none(self) -> None:
        db, paper_id = _document_fixture()
        self.assertIsNone(db.get_walkthrough(paper_id))


if __name__ == "__main__":
    unittest.main()
