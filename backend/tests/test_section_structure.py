"""Step 1: numbered / sub-numbered headings become sections with deterministic types."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import pymupdf

from backend.app.extraction.classifier import SectionClassifier, SectionType
from backend.app.ingestion.parser import PyMuPDFPaperParser


def _attention_like_pdf(path: Path) -> None:
    """Number and title on separate lines, like the NIPS 'Attention' PDF."""

    document = pymupdf.open()
    page = document.new_page()
    y = 60
    for lines in (
        ["Abstract", "We propose a new architecture."],
        ["1", "Introduction", "Recurrent models are common."],
        ["3", "Model Architecture", "The model has an encoder and decoder."],
        ["3.2.1", "Scaled Dot-Product Attention", "We compute dot products of queries and keys."],
        ["5", "Training", "We trained on WMT."],
        ["5.3", "Optimizer", "We used Adam."],
    ):
        page.insert_text((72, y), "\n".join(lines), fontsize=10)
        y += 14 * len(lines) + 10
    page.insert_text((300, 820), "3", fontsize=10)  # a bare page number is not a heading
    document.save(path)
    document.close()


class NumberedHeadingParsingTests(unittest.IsolatedAsyncioTestCase):
    async def test_number_and_title_on_separate_lines_form_one_heading(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "attention_like.pdf"
            _attention_like_pdf(pdf)
            parsed = await PyMuPDFPaperParser().parse_document(pdf)
        titles = [section.title for section in parsed.sections]
        self.assertEqual(
            titles,
            ["Abstract", "1 Introduction", "3 Model Architecture", "3.2.1 Scaled Dot-Product Attention", "5 Training", "5.3 Optimizer"],
        )
        levels = {section.title: section.level for section in parsed.sections}
        self.assertEqual(levels["3.2.1 Scaled Dot-Product Attention"], 3)
        self.assertEqual(levels["5.3 Optimizer"], 2)
        body = next(section for section in parsed.sections if section.title.startswith("3.2.1"))
        self.assertIn("dot products of queries and keys", " ".join(p.text for p in body.paragraphs))

    async def test_bare_numbers_and_table_cells_are_not_headings(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            pdf = Path(directory) / "numbers.pdf"
            document = pymupdf.open()
            page = document.new_page()
            page.insert_text((72, 72), "1 Introduction\nSome body text.\n2\n512\n6.11\n23.7")
            document.save(pdf)
            document.close()
            parsed = await PyMuPDFPaperParser().parse_document(pdf)
        self.assertEqual([section.title for section in parsed.sections], ["1 Introduction"])


class TableRowsAreNotHeadingsTests(unittest.TestCase):
    def test_decimal_scores_and_model_names_are_not_merged_into_headings(self) -> None:
        from backend.app.ingestion.parser import _merge_split_headings

        self.assertEqual(_merge_split_headings(["23.75", "Deep-Att + PosUnk [32]"]), ["23.75", "Deep-Att + PosUnk [32]"])
        self.assertEqual(_merge_split_headings(["39.2", "Seq2Seq"]), ["39.2", "Seq2Seq"])
        self.assertEqual(_merge_split_headings(["3.2.1", "Scaled Dot-Product Attention"]), ["3.2.1 Scaled Dot-Product Attention"])


def _section(section_id: str, title: str, parent_id: str | None = None):
    return SimpleNamespace(id=section_id, title=title, parent_id=parent_id, paragraphs=[])


class KeywordClassificationTests(unittest.IsolatedAsyncioTestCase):
    async def classify(self, sections):
        result = await SectionClassifier().classify(SimpleNamespace(sections=sections))
        return {item.section_id: item.classification for item in result}

    async def test_attention_paper_headings_map_to_types(self) -> None:
        sections = [
            _section("s1", "1 Introduction"),
            _section("s2", "2 Background"),
            _section("s3", "3 Model Architecture"),
            _section("s3_1", "3.1 Encoder and Decoder Stacks", "s3"),
            _section("s3_2", "3.2 Attention", "s3"),
            _section("s3_2_1", "3.2.1 Scaled Dot-Product Attention", "s3_2"),
            _section("s3_5", "3.5 Positional Encoding", "s3"),
            _section("s4", "4 Why Self-Attention"),
            _section("s5", "5 Training"),
            _section("s5_3", "5.3 Optimizer", "s5"),
            _section("s6", "6 Results"),
            _section("s6_2", "6.2 Model Variations", "s6"),
            _section("s7", "7 Conclusion"),
        ]
        got = await self.classify(sections)
        self.assertEqual(got["s1"], SectionType.INTRODUCTION)
        self.assertEqual(got["s2"], SectionType.BACKGROUND)
        self.assertEqual(got["s3"], SectionType.METHOD)
        self.assertEqual(got["s3_1"], SectionType.METHOD)
        self.assertEqual(got["s3_2_1"], SectionType.METHOD)
        self.assertEqual(got["s3_5"], SectionType.METHOD)
        self.assertEqual(got["s4"], SectionType.DISCUSSION)  # "why" wins over "attention"
        self.assertEqual(got["s5"], SectionType.EXPERIMENTS)
        self.assertEqual(got["s5_3"], SectionType.EXPERIMENTS)
        self.assertEqual(got["s6"], SectionType.RESULTS)
        self.assertEqual(got["s6_2"], SectionType.RESULTS)
        self.assertEqual(got["s7"], SectionType.CONCLUSION)

    async def test_unknown_subsection_inherits_parent_but_unknown_top_level_stays_unknown(self) -> None:
        sections = [
            _section("a", "3 Model Architecture"),
            _section("a1", "3.1 Gizmo Widgets", "a"),
            _section("b", "Zebra Considerations"),
        ]
        got = await self.classify(sections)
        self.assertEqual(got["a1"], SectionType.METHOD)
        self.assertEqual(got["b"], SectionType.UNKNOWN)

    async def test_unknown_heading_still_uses_model_fallback_when_available(self) -> None:
        calls: list[str] = []

        class Provider:
            async def generate_structured(self, prompt, schema):
                calls.append(prompt)
                return schema(section_id="b", classification=SectionType.LIMITATIONS)

        result = await SectionClassifier(Provider()).classify(SimpleNamespace(sections=[_section("b", "Zebra Considerations")]))
        self.assertEqual(result[0].classification, SectionType.LIMITATIONS)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
