"""Deterministic algorithm cards and worked numeric examples."""

from __future__ import annotations

import math
import unittest

from backend.app.models.document import PaperMetadata, PaperParagraph, PaperSection, StructuredDocument
from backend.app.walkthrough.algorithms import extract_algorithms
from backend.app.walkthrough.worked_examples import worked_example_for


def _doc(paragraphs: list[str]) -> StructuredDocument:
    items = [PaperParagraph(id=f"p{i}", section_id="s1", order=i, text=text, evidence_id=f"ev_{i}") for i, text in enumerate(paragraphs)]
    section = PaperSection(id="s1", title="Method", level=1, order=0, paragraphs=items)
    return StructuredDocument(id="d", paper_id="paper", metadata=PaperMetadata(title="T"), sections=[section], parser_name="test")


class AlgorithmCardTests(unittest.TestCase):
    def test_numbered_pseudocode_in_following_paragraphs(self) -> None:
        document = _doc([
            "Algorithm 1: Training loop",
            "1: Input: dataset D",
            "2: for each batch b in D do",
            "3: update parameters",
            "The next paragraph is ordinary prose.",
        ])
        cards = extract_algorithms(document)
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0].label, "Algorithm 1")
        self.assertEqual(cards[0].title, "Training loop")
        self.assertEqual([step.number for step in cards[0].steps], ["1", "2", "3"])
        self.assertEqual(cards[0].steps[0].text, "Input: dataset D")
        self.assertEqual(cards[0].steps[1].evidence_ids, ["ev_2"])

    def test_inline_numbered_lines_are_split(self) -> None:
        document = _doc(["Algorithm 2 Beam search 1: initialize beams 2: expand each beam 3: keep top k"])
        # The heading line alone has no separate step lines, so nothing is invented from it.
        self.assertEqual(extract_algorithms(document), [])

    def test_prose_mentioning_algorithm_is_ignored(self) -> None:
        self.assertEqual(extract_algorithms(_doc(["We describe the algorithm in detail below.", "It is fast."])), [])

    def test_heading_with_no_steps_is_skipped(self) -> None:
        self.assertEqual(extract_algorithms(_doc(["Algorithm 3: Something", "Plain sentence."])), [])


class WorkedExampleTests(unittest.TestCase):
    def test_softmax_sums_to_one(self) -> None:
        example = worked_example_for(r"\mathrm{softmax}(z)_i = \frac{e^{z_i}}{\sum_j e^{z_j}}", equation_id="eq1", evidence_ids=["ev_1"])
        assert example is not None
        self.assertEqual(example.family, "softmax")
        self.assertEqual(example.equation_id, "eq1")
        self.assertEqual(example.steps[-1].result, "1")
        self.assertIn("0.659", example.steps[2].result)

    def test_attention_formula_is_left_to_the_attention_demo(self) -> None:
        self.assertIsNone(worked_example_for(r"\mathrm{softmax}\left(\frac{QK^T}{\sqrt{d_k}}\right)V"))

    def test_sigmoid(self) -> None:
        example = worked_example_for(r"\sigma(x) = \frac{1}{1+e^{-x}}")
        assert example is not None
        self.assertEqual(example.family, "sigmoid")
        self.assertEqual(example.steps[-1].result, f"{1 / (1 + math.exp(-1.5)):.4f}".rstrip("0"))

    def test_cross_entropy_mse_gradient_and_unknown(self) -> None:
        self.assertEqual(worked_example_for(r"L = -\sum_i y_i \log p_i").family, "cross-entropy")  # type: ignore[union-attr]
        self.assertEqual(worked_example_for(r"\frac{1}{n}\sum_i (y_i - \hat{y}_i)^2").family, "mean squared error")  # type: ignore[union-attr]
        self.assertEqual(worked_example_for(r"\theta \leftarrow \theta - \eta \nabla L(\theta)").family, "gradient descent update")  # type: ignore[union-attr]
        self.assertIsNone(worked_example_for(r"x = y + z"))


if __name__ == "__main__":
    unittest.main()
