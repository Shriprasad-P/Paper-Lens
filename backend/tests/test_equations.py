"""Step 5: equations come from the whole body and prose is not mistaken for math."""

from __future__ import annotations

import unittest

from backend.app.db.database import SQLDatabase
from backend.app.document.normalizer import DocumentNormalizer
from backend.app.evidence.registry import EvidenceRegistry
from backend.app.extraction.classifier import SectionClassifier
from backend.app.extraction.selector import EvidenceSelector
from backend.app.ingestion.parser import _looks_like_equation
from backend.app.ingestion.raw import ParsedPaper, RawParagraph, RawSection
from backend.app.models.document import EvidenceType, PaperEquation, PaperTable
from backend.tests.test_extraction import _metadata

REAL_EQUATIONS = [
    "Attention(Q, K, V ) = softmax(QKT",
    "MultiHead(Q, K, V ) = Concat(head1, ..., headh)W O",
    "FFN(x) = max(0, xW1 + b1)W2 + b2",
    "PE(pos,2i) = sin(pos/100002i/dmodel)",
    "PE(pos,2i+1) = cos(pos/100002i/dmodel)",
    "lrate = d−0.5",
]
PROSE_WITH_EQUALS = [
    "Encoder: The encoder is composed of a stack of N = 6 identical layers. Each layer has two sub-layers.",
    "i=1 qiki, has mean 0 and variance dk.",
    "4To illustrate why the dot products get large, assume that the components of q and k are independent random variables with mean 0 and variance 1.",
    "We used the Adam optimizer [17] with β1 = 0.9, β2 = 0.98 and ϵ = 10−9. We varied the learning rate over the course of training.",
    "This corresponds to increasing the learning rate linearly for the first warmup_steps training steps, and decreasing it thereafter.",
    "Label Smoothing During training, we employed label smoothing of value ϵls = 0.1 [30]. This hurts perplexity.",
]


class EquationDetectionTests(unittest.TestCase):
    def test_real_equations_are_kept(self) -> None:
        for text in REAL_EQUATIONS:
            self.assertTrue(_looks_like_equation(text), text)

    def test_sentences_that_contain_an_equals_sign_are_not_equations(self) -> None:
        for text in PROSE_WITH_EQUALS:
            self.assertFalse(_looks_like_equation(text), text)


def _document():
    db = SQLDatabase("sqlite:///:memory:")
    db.create_placeholder(paper_id="paper_eq", source_identity="arxiv:1234.56789", arxiv_id="1234.56789")
    db.save_metadata("paper_eq", _metadata(), status="COMPLETED")
    parsed = ParsedPaper(
        parser_name="fixture",
        page_count=4,
        sections=[
            RawSection(title="1 Introduction", level=1, order=0, paragraphs=[RawParagraph(text="Existing approaches fail.", page=1)]),
            RawSection(title="3 Model Architecture", level=1, order=1, paragraphs=[RawParagraph(text="We use scaled dot-product attention.", page=2)]),
            RawSection(title="5 Training", level=1, order=2, paragraphs=[
                RawParagraph(text="We varied the learning rate over the course of training according to the formula:", page=3),
                RawParagraph(text="This corresponds to increasing the rate linearly for warmup steps.", page=3),
            ]),
            RawSection(title="References", level=1, order=3, paragraphs=[RawParagraph(text="[1] Somebody. A paper. 2014.", page=4)]),
        ],
        equations=[
            PaperEquation(id="equation_001", raw_text="Attention(Q, K, V ) = softmax(QKT", page=2),
            PaperEquation(id="equation_002", raw_text="lrate = d−0.5", page=3),
        ],
    )
    document = DocumentNormalizer().normalize(parsed, paper_id="paper_eq", metadata=_metadata(), source_hash="h")
    evidence = EvidenceRegistry().build_for_document(document)
    return document, evidence


class EquationSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_equation_stage_reads_every_section_that_has_an_equation(self) -> None:
        document, _evidence = _document()
        classifications = await SectionClassifier().classify(document)
        selected = EvidenceSelector().select(document, classifications, "equations")
        texts = " | ".join(item.source_text for item in selected)
        self.assertIn("lrate = d−0.5", texts)  # an equation printed in the Training section
        self.assertIn("scaled dot-product attention", texts)  # method paragraph on the same page as an equation
        self.assertIn("learning rate over the course of training", texts)  # training paragraph, not a METHOD section
        self.assertNotIn("Existing approaches fail", texts)  # a page with no equation
        self.assertNotIn("Somebody", texts)  # references are never equation context
        self.assertTrue(any(item.evidence_type == EvidenceType.EQUATION for item in selected))


class PersistedIdTests(unittest.IsolatedAsyncioTestCase):
    async def test_equation_evidence_keeps_the_persisted_ids_and_the_document_is_not_changed(self) -> None:
        document, _evidence = _document()
        for equation in document.equations:  # what the database stores: ids namespaced by the document
            equation.evidence_ids = [f"doc_x__{equation.evidence_ids[0]}"]
        persisted = [list(equation.evidence_ids) for equation in document.equations]
        classifications = await SectionClassifier().classify(document)
        selected = EvidenceSelector().select(document, classifications, "equations")
        equation_ids = [item.id for item in selected if item.evidence_type == EvidenceType.EQUATION]
        self.assertEqual(sorted(equation_ids), sorted(ids[0] for ids in persisted))
        self.assertEqual([list(equation.evidence_ids) for equation in document.equations], persisted)


def _results_document():
    db = SQLDatabase("sqlite:///:memory:")
    db.create_placeholder(paper_id="paper_res", source_identity="arxiv:1234.56789", arxiv_id="1234.56789")
    db.save_metadata("paper_res", _metadata(), status="COMPLETED")
    parsed = ParsedPaper(
        parser_name="fixture",
        page_count=4,
        sections=[
            RawSection(title="5 Training", level=1, order=0, paragraphs=[RawParagraph(text="We trained on 8 GPUs for three days.", page=2)]),
            RawSection(title="6 Results", level=1, order=1, paragraphs=[]),
            RawSection(title="6.1 Machine Translation", level=2, order=2, paragraphs=[RawParagraph(text="The big model reaches 28.4 BLEU on English-to-German.", page=3)]),
            RawSection(title="6.2 Model Variations", level=2, order=3, paragraphs=[RawParagraph(text="Reducing the key size hurts quality.", page=3)]),
            RawSection(title="7 Conclusion", level=1, order=4, paragraphs=[RawParagraph(text="We presented the Transformer.", page=4)]),
        ],
        tables=[PaperTable(id="table_001", label="Table 2", caption="BLEU scores.", page=3, headers=["Model", "BLEU"], rows=[["Big", "28.4"]], raw_text="Table 2: BLEU scores.\nModel\tBLEU\nBig\t28.4")],
    )
    document = DocumentNormalizer().normalize(parsed, paper_id="paper_res", metadata=_metadata(), source_hash="h")
    EvidenceRegistry().build_for_document(document)
    return document


class ResultsSelectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_results_use_the_results_subsections_and_the_tables_not_the_training_text(self) -> None:
        document = _results_document()
        classifications = await SectionClassifier().classify(document)
        selected = EvidenceSelector().select(document, classifications, "results")
        texts = " | ".join(item.source_text for item in selected)
        self.assertIn("28.4 BLEU", texts)  # 6.1 holds the text although "6 Results" has none
        self.assertIn("Reducing the key size", texts)  # 6.2
        self.assertIn("Big\t28.4", texts)  # the table the numbers come from
        self.assertNotIn("8 GPUs", texts)  # training prose is not a result
        self.assertEqual(selected[0].evidence_type, EvidenceType.TABLE)  # numbers first

    async def test_results_fall_back_to_experiments_when_nothing_is_classified_as_results(self) -> None:
        document, _ = _document()  # no results section at all
        classifications = await SectionClassifier().classify(document)
        selected = EvidenceSelector().select(document, classifications, "results")
        self.assertTrue(any("learning rate" in item.source_text for item in selected))


if __name__ == "__main__":
    unittest.main()
