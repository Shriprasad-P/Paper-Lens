"""Step 2: paper title and authors are read from the PDF's first page."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf

from backend.app.core.config import Settings
from backend.app.db.database import SQLDatabase
from backend.app.ingestion.parser import PyMuPDFPaperParser
from backend.app.ingestion.service import IngestionService


def _first_page(document: pymupdf.Document, *, title: bool = True, authors: bool = True) -> None:
    page = document.new_page()
    page.insert_text((20, 400), "arXiv:1706.03762v7 [cs.CL] 2 Aug 2023", fontsize=24, fontname="hebo", rotate=90)
    y = 80
    if title:
        page.insert_text((140, y), "Attention Is All You Need", fontsize=17, fontname="hebo")
        y += 50
    if authors:
        for name, org, email in (
            ("Ashish Vaswani∗", "Google Brain", "avaswani@google.com"),
            ("Aidan N. Gomez∗†", "University of Toronto", "aidan@cs.toronto.edu"),
            ("Zoë Kaiser∗", "Google Brain", "zkaiser@google.com"),
        ):
            page.insert_text((140, y), name, fontsize=10, fontname="hebo")
            page.insert_text((140, y + 12), org, fontsize=10, fontname="helv")
            page.insert_text((140, y + 24), email, fontsize=10, fontname="cour")
            y += 44
    page.insert_text((250, y + 10), "Abstract", fontsize=12, fontname="hebo")
    page.insert_text((72, y + 30), "The dominant sequence transduction models are based on recurrent networks.", fontsize=10)


def _pdf_bytes(**kwargs: bool) -> bytes:
    document = pymupdf.open()
    _first_page(document, **kwargs)
    content = document.tobytes()
    document.close()
    return content


class FirstPageIdentityTests(unittest.IsolatedAsyncioTestCase):
    async def parse(self, content: bytes):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "NIPS 2017 attention is all you need Paper.pdf"
            path.write_bytes(content)
            return await PyMuPDFPaperParser().parse_document(path)

    async def test_title_is_the_largest_horizontal_line_not_the_rotated_stamp(self) -> None:
        parsed = await self.parse(_pdf_bytes())
        self.assertEqual(parsed.detected_title, "Attention Is All You Need")

    async def test_authors_are_bold_names_without_markers_affiliations_or_emails(self) -> None:
        parsed = await self.parse(_pdf_bytes())
        self.assertEqual(parsed.detected_authors, ["Ashish Vaswani", "Aidan N. Gomez", "Zoë Kaiser"])

    async def test_unreadable_identity_stays_empty(self) -> None:
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "just some body text without any title block or author names in it at all.", fontsize=10)
        content = document.tobytes()
        document.close()
        parsed = await self.parse(content)
        self.assertIsNone(parsed.detected_title)
        self.assertEqual(parsed.detected_authors, [])

    async def test_title_without_authors_is_still_read(self) -> None:
        parsed = await self.parse(_pdf_bytes(authors=False))
        self.assertEqual(parsed.detected_title, "Attention Is All You Need")
        self.assertEqual(parsed.detected_authors, [])


class BoldLineTests(unittest.TestCase):
    def test_a_name_followed_by_a_symbol_font_footnote_marker_is_still_bold(self) -> None:
        from backend.app.ingestion.identity import _is_bold_line

        spans = [
            {"text": "Ashish Vaswani", "font": "NimbusRomNo9L-Medi", "flags": 20},
            {"text": "\u2217", "font": "CMSY10", "flags": 4},
        ]
        self.assertTrue(_is_bold_line(spans))

    def test_a_regular_line_with_one_bold_word_is_not_bold(self) -> None:
        from backend.app.ingestion.identity import _is_bold_line

        spans = [
            {"text": "Google", "font": "NimbusRomNo9L-Medi", "flags": 20},
            {"text": " Brain research group", "font": "NimbusRomNo9L-Regu", "flags": 4},
        ]
        self.assertFalse(_is_bold_line(spans))


class UploadMetadataTests(unittest.IsolatedAsyncioTestCase):
    async def test_upload_replaces_the_file_name_title_and_missing_authors(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = SQLDatabase("sqlite:///:memory:")
            service = IngestionService(db, settings=Settings(paper_storage_path=directory))
            paper = await service.ingest_upload(_pdf_bytes(), "NIPS 2017 attention is all you need Paper.pdf")
        self.assertEqual(paper.metadata.title, "Attention Is All You Need")
        self.assertEqual(paper.metadata.authors, ["Ashish Vaswani", "Aidan N. Gomez", "Zoë Kaiser"])

    async def test_upload_keeps_the_file_name_title_when_nothing_can_be_read(self) -> None:
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "body text only, nothing that looks like a heading or a name here at all.", fontsize=10)
        content = document.tobytes()
        document.close()
        with tempfile.TemporaryDirectory() as directory:
            service = IngestionService(SQLDatabase("sqlite:///:memory:"), settings=Settings(paper_storage_path=directory))
            paper = await service.ingest_upload(content, "my_notes.pdf")
        self.assertEqual(paper.metadata.title, "my notes")
        self.assertEqual(paper.metadata.authors, [])

    async def test_reparse_repairs_an_existing_upload_but_leaves_the_pdf_alone(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            db = SQLDatabase("sqlite:///:memory:")
            service = IngestionService(db, settings=Settings(paper_storage_path=directory))
            paper = await service.ingest_upload(_pdf_bytes(), "paper.pdf")
            stale = paper.metadata.model_copy(update={"title": "paper", "authors": []})
            db.save_metadata(paper.id, stale, status="COMPLETED", owner_id="user_legacy_local")
            await service.reparse_existing(paper.id, "user_legacy_local")
            refreshed = db.get_by_id(paper.id, "user_legacy_local")
        assert refreshed is not None
        self.assertEqual(refreshed.metadata.title, "Attention Is All You Need")
        self.assertEqual(refreshed.metadata.authors[0], "Ashish Vaswani")
        self.assertEqual(refreshed.status, "COMPLETED")


if __name__ == "__main__":
    unittest.main()
