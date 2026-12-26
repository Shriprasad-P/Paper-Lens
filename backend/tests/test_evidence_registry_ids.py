"""Rebuilding evidence for a stored document must reuse the stored ids, never rewrite them."""

from __future__ import annotations

import unittest

from backend.app.document.normalizer import DocumentNormalizer
from backend.app.evidence.registry import EvidenceRegistry
from backend.app.ingestion.raw import ParsedPaper, RawParagraph, RawSection
from backend.app.models.document import PaperEquation, PaperFigure, PaperTable
from backend.tests.test_extraction import _metadata


def _document():
    parsed = ParsedPaper(
        parser_name="fixture",
        sections=[RawSection(title="Method", level=1, order=0, paragraphs=[RawParagraph(text="We encode.", page=1), RawParagraph(text="We decode.", page=2)])],
        figures=[PaperFigure(id="figure_001", label="Figure 1", caption="The model.", page=1)],
        tables=[PaperTable(id="table_001", label="Table 1", caption="Scores.", page=2, raw_text="Table 1: Scores.")],
        equations=[PaperEquation(id="equation_001", raw_text="y = Wx", page=2)],
    )
    return DocumentNormalizer().normalize(parsed, paper_id="p", metadata=_metadata(), source_hash="h")


def _all_ids(document) -> list[str]:
    return [
        *(paragraph.evidence_id for section in document.sections for paragraph in section.paragraphs),
        *(figure.evidence_ids[0] for figure in document.figures),
        *(table.evidence_ids[0] for table in document.tables),
        *(equation.evidence_ids[0] for equation in document.equations),
    ]


class RegistryIdTests(unittest.TestCase):
    def test_a_stored_document_keeps_its_persisted_ids_when_evidence_is_rebuilt(self) -> None:
        document = _document()
        EvidenceRegistry().build_for_document(document)
        for section in document.sections:  # what the database stores: ids namespaced by the document
            for paragraph in section.paragraphs:
                paragraph.evidence_id = f"doc_x__{paragraph.evidence_id}"
        for item in (*document.figures, *document.tables, *document.equations):
            item.evidence_ids = [f"doc_x__{item.evidence_ids[0]}"]
        stored = _all_ids(document)

        records = EvidenceRegistry().build_for_document(document)

        self.assertEqual(_all_ids(document), stored)
        self.assertEqual(sorted(record.id for record in records), sorted(stored))

    def test_a_new_document_still_gets_sequential_ids(self) -> None:
        document = _document()
        records = EvidenceRegistry().build_for_document(document)
        self.assertEqual([record.id for record in records], ["ev_0001", "ev_0002", "ev_0003", "ev_0004", "ev_0005"])


if __name__ == "__main__":
    unittest.main()
