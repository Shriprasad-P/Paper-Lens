"""Step 3: tables keep their header cells and rows, with the original cell text."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pymupdf

from backend.app.ingestion.parser import PyMuPDFPaperParser

CORPUS_PDF = Path(__file__).parents[1] / "evaluation/datasets/corpus/pdfs/1706.03762v7.pdf"

PROSE = (
    "The results show that the model is clearly better than the others on every benchmark that we tried, "
    "and the gap grows with the size of the training set that was used here."
)


def _table_pdf(path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 60), "Table 2: The model achieves better scores than earlier models.", fontsize=10)
    # Header row 1: a spanning cell over two columns.
    page.insert_text((100, 100), "Model", fontsize=10)
    page.insert_text((305, 100), "BLEU on newstest", fontsize=10)
    page.insert_text((430, 100), "Cost", fontsize=10)
    # Header row 2.
    page.insert_text((300, 112), "EN-DE", fontsize=10)
    page.insert_text((360, 112), "EN-FR", fontsize=10)
    page.insert_text((430, 112), "FLOPs", fontsize=10)
    rows = [
        ("ByteNet [15]", "23.75", None, "2.3 · 1019"),
        ("Deep-Att + PosUnk [32]", None, "39.2", "1.0"),
        ("Transformer (big)", "28.4", "41.0", "2.3 · 1019"),
    ]
    y = 130
    for label, a, b, cost in rows:
        page.insert_text((100, y), label, fontsize=10)
        if a:
            page.insert_text((300, y), a, fontsize=10)
        if b:
            page.insert_text((360, y), b, fontsize=10)
        page.insert_text((430, y), cost, fontsize=10)
        y += 12
    page.insert_text((72, y + 30), PROSE, fontsize=10)
    page.insert_text((72, y + 44), "Table 2 summarizes our results and compares the translation quality of the models.", fontsize=10)
    document.save(path)
    document.close()


class SyntheticTableTests(unittest.IsolatedAsyncioTestCase):
    async def parse(self):
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "table.pdf"
            _table_pdf(pdf)
            return await PyMuPDFPaperParser().parse_document(pdf)

    async def test_header_cells_rows_and_blank_cells_are_kept_in_their_columns(self) -> None:
        parsed = await self.parse()
        table = parsed.tables[0]
        self.assertEqual(table.headers, ["Model", "BLEU on newstest EN-DE", "BLEU on newstest EN-FR", "Cost FLOPs"])
        self.assertEqual(
            table.rows,
            [
                ["ByteNet [15]", "23.75", "", "2.3 · 1019"],
                ["Deep-Att + PosUnk [32]", "", "39.2", "1.0"],
                ["Transformer (big)", "28.4", "41.0", "2.3 · 1019"],
            ],
        )

    async def test_a_sentence_that_starts_with_table_n_is_not_a_second_table(self) -> None:
        parsed = await self.parse()
        self.assertEqual([table.label for table in parsed.tables], ["Table 2"])

    async def test_the_table_stops_before_the_following_paragraph(self) -> None:
        parsed = await self.parse()
        flattened = " ".join(cell for row in parsed.tables[0].rows for cell in row)
        self.assertNotIn("clearly better", flattened)

    async def test_source_region_covers_the_grid(self) -> None:
        table = (await self.parse()).tables[0]
        assert table.source_region is not None
        self.assertLess(table.source_region.y0, 125)
        self.assertGreater(table.source_region.y1, 150)  # last row's baseline is y=154


@unittest.skipUnless(CORPUS_PDF.exists(), "the paper PDF is not part of the public repository")
class AttentionPaperTableTests(unittest.IsolatedAsyncioTestCase):
    async def test_table_3_keeps_one_header_cell_per_column(self) -> None:
        parsed = await PyMuPDFPaperParser().parse_document(CORPUS_PDF)
        table = next(item for item in parsed.tables if item.label == "Table 3")
        self.assertGreaterEqual(len(table.headers), 12)
        for expected in ("N", "dmodel", "dff", "h", "PPL", "BLEU"):
            self.assertTrue(any(expected in cell.split() for cell in table.headers), expected)
        widths = {len(row) for row in table.rows}
        self.assertEqual(widths, {len(table.headers)})
        base = next(row for row in table.rows if row[0] == "base")
        self.assertIn("4.92", base)
        self.assertIn("25.8", base)
        self.assertIn("2048", base)

    async def test_table_2_has_the_models_and_their_scores(self) -> None:
        parsed = await PyMuPDFPaperParser().parse_document(CORPUS_PDF)
        tables = [item for item in parsed.tables if item.label == "Table 2"]
        self.assertEqual(len(tables), 1)
        table = tables[0]
        self.assertGreaterEqual(len(table.rows), 8)
        big = next(row for row in table.rows if row[0] == "Transformer (big)")
        self.assertIn("28.4", big)
        self.assertIn("41.8", big)  # arXiv v7 prints 41.8; the NIPS copy printed 41.0

    async def test_table_1_has_its_layer_types(self) -> None:
        parsed = await PyMuPDFPaperParser().parse_document(CORPUS_PDF)
        table = next(item for item in parsed.tables if item.label == "Table 1")
        self.assertGreaterEqual(len(table.rows), 4)
        self.assertTrue(any(row[0].startswith("Self-Attention") for row in table.rows))
        self.assertGreaterEqual(len(table.headers), 4)

    async def test_table_4_has_its_parsers_and_f1_scores(self) -> None:
        parsed = await PyMuPDFPaperParser().parse_document(CORPUS_PDF)
        table = next(item for item in parsed.tables if item.label == "Table 4")
        self.assertGreaterEqual(len(table.rows), 8)
        self.assertTrue(any("Transformer (4 layers)" in row[0] for row in table.rows))
        self.assertGreaterEqual(len(table.headers), 3)


if __name__ == "__main__":
    unittest.main()
