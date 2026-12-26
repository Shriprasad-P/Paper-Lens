import unittest

from backend.app.models.interactive_paper import DiagramType, ValidatorStatus, VisualDiagram, VisualEdge, VisualNode
from backend.app.models.walkthrough import (
    ChapterDraft,
    ChapterKind,
    ChapterStatus,
    DraftEdge,
    DraftNode,
    DraftStep,
    DraftTerm,
    GlossaryOrigin,
)
from backend.app.walkthrough import validator
from backend.app.walkthrough.planner import ChapterPlan
from backend.app.walkthrough.validator import build_chapter, validate_chapter

AVAILABLE = {"ev_1", "ev_2"}


def _diagram() -> VisualDiagram:
    return VisualDiagram(
        type=DiagramType.FLOW,
        title="How it works",
        nodes=[VisualNode(id="n1", label="Encode", evidence_ids=["ev_1"]), VisualNode(id="n2", label="Decode", evidence_ids=["ev_1"])],
        edges=[VisualEdge(id="e1", source="n1", target="n2", evidence_ids=["ev_1"])],
    )


def _plan(**overrides) -> ChapterPlan:
    data = dict(
        id="chapter_03_how_it_works",
        kind=ChapterKind.HOW_IT_WORKS,
        title="How it works",
        source_block_ids=["method"],
        evidence_ids=["ev_1", "ev_2"],
        diagram_source="block",
        diagram=_diagram(),
    )
    data.update(overrides)
    return ChapterPlan(**data)


def _draft(**overrides) -> ChapterDraft:
    data = dict(
        simple_text="The model reads text and writes an answer.",
        technical_text="An encoder-decoder maps tokens to tokens.",
        takeaway="Read, then write.",
        evidence_ids=["ev_1"],
        steps=[
            DraftStep(caption="Read the input.", highlight_node_ids=["n1"], evidence_ids=["ev_1"]),
            DraftStep(caption="Write the output.", highlight_node_ids=["n2"], highlight_edge_ids=["e1"], evidence_ids=["ev_1"]),
        ],
    )
    data.update(overrides)
    return ChapterDraft(**data)


def _validate(plan=None, draft=None):
    return validate_chapter(build_chapter(plan or _plan(), draft or _draft()), AVAILABLE)


class ValidatorTests(unittest.TestCase):
    def test_clean_chapter_passes(self) -> None:
        result = _validate()
        self.assertEqual(result.status, ValidatorStatus.PASSED)
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.chapter.steps), 2)
        self.assertEqual(result.chapter.status, ChapterStatus.READY)
        self.assertEqual(result.chapter.diagram_source, "block")

    def test_unknown_evidence_ids_removed_and_chapter_kept(self) -> None:
        result = _validate(draft=_draft(evidence_ids=["ev_1", "ev_9999"]))
        self.assertEqual(result.chapter.evidence_ids, ["ev_1"])
        self.assertEqual(result.status, ValidatorStatus.PARTIAL)
        self.assertTrue(any("ev_9999" in error for error in result.errors))

    def test_chapter_with_only_unknown_evidence_is_rejected(self) -> None:
        result = _validate(draft=_draft(evidence_ids=["ev_9999"]))
        self.assertIsNone(result.chapter)
        self.assertEqual(result.status, ValidatorStatus.REJECTED)

    def test_step_with_missing_node_is_stripped_and_reindexed(self) -> None:
        steps = [
            DraftStep(caption="Bad.", highlight_node_ids=["ghost"], evidence_ids=["ev_1"]),
            DraftStep(caption="Read.", highlight_node_ids=["n1"], evidence_ids=["ev_1"]),
            DraftStep(caption="Write.", highlight_node_ids=["n2"], evidence_ids=["ev_1"]),
        ]
        result = _validate(draft=_draft(steps=steps))
        self.assertEqual([step.caption for step in result.chapter.steps], ["Read.", "Write."])
        self.assertEqual([step.index for step in result.chapter.steps], [0, 1])
        self.assertEqual(result.status, ValidatorStatus.PARTIAL)
        self.assertTrue(any("ghost" in error for error in result.errors))

    def test_step_without_valid_evidence_is_stripped(self) -> None:
        steps = [
            DraftStep(caption="Read.", highlight_node_ids=["n1"], evidence_ids=["ev_1"]),
            DraftStep(caption="Write.", highlight_node_ids=["n2"], evidence_ids=["ev_1"]),
            DraftStep(caption="Invented.", highlight_node_ids=["n2"], evidence_ids=["ev_9999"]),
        ]
        result = _validate(draft=_draft(steps=steps))
        self.assertEqual(len(result.chapter.steps), 2)

    def test_fewer_than_two_steps_drops_diagram(self) -> None:
        steps = [DraftStep(caption="Only.", highlight_node_ids=["n1"], evidence_ids=["ev_1"])]
        result = _validate(draft=_draft(steps=steps))
        self.assertIsNone(result.chapter.diagram)
        self.assertEqual(result.chapter.steps, [])
        self.assertEqual(result.chapter.diagram_source, "none")
        self.assertEqual(result.status, ValidatorStatus.PARTIAL)

    def test_long_caption_step_stripped(self) -> None:
        long_caption = " ".join(["word"] * (validator.MAX_CAPTION_WORDS + 1))
        steps = [
            DraftStep(caption=long_caption, highlight_node_ids=["n1"], evidence_ids=["ev_1"]),
            DraftStep(caption="Read.", highlight_node_ids=["n1"], evidence_ids=["ev_1"]),
            DraftStep(caption="Write.", highlight_node_ids=["n2"], evidence_ids=["ev_1"]),
        ]
        result = _validate(draft=_draft(steps=steps))
        self.assertEqual([step.caption for step in result.chapter.steps], ["Read.", "Write."])

    def test_concept_graph_nodes_are_inferred(self) -> None:
        plan = _plan(kind=ChapterKind.INTUITION, diagram_source="concept", diagram=None)
        draft = _draft(
            concept_nodes=[DraftNode(id="a", label="Input"), DraftNode(id="b", label="Output")],
            concept_edges=[DraftEdge(source="a", target="b"), DraftEdge(source="a", target="ghost")],
            steps=[
                DraftStep(caption="Input.", highlight_node_ids=["a"], evidence_ids=["ev_1"]),
                DraftStep(caption="Output.", highlight_node_ids=["b"], evidence_ids=["ev_1"]),
            ],
        )
        result = _validate(plan, draft)
        diagram = result.chapter.diagram
        self.assertEqual(result.chapter.diagram_source, "concept")
        self.assertTrue(all(node.inferred for node in diagram.nodes))
        self.assertEqual(len(diagram.edges), 1)
        self.assertTrue(all(edge.inferred for edge in diagram.edges))
        self.assertEqual(len(result.chapter.steps), 2)

    def test_concept_graph_with_one_node_has_no_diagram(self) -> None:
        plan = _plan(kind=ChapterKind.INTUITION, diagram_source="concept", diagram=None)
        result = _validate(plan, _draft(concept_nodes=[DraftNode(id="a", label="Only")]))
        self.assertIsNone(result.chapter.diagram)
        self.assertEqual(result.chapter.diagram_source, "none")

    def test_paper_glossary_term_without_evidence_dropped_general_kept(self) -> None:
        glossary = [
            DraftTerm(term="attention", definition="Looking at useful parts.", origin=GlossaryOrigin.PAPER),
            DraftTerm(term="token", definition="A piece of text.", origin=GlossaryOrigin.GENERAL_KNOWLEDGE),
            DraftTerm(term="encoder", definition="Reads input.", origin=GlossaryOrigin.PAPER, evidence_ids=["ev_1"]),
        ]
        result = _validate(draft=_draft(glossary=glossary))
        self.assertEqual([term.term for term in result.chapter.glossary], ["token", "encoder"])
        self.assertEqual(result.status, ValidatorStatus.PARTIAL)

    def test_chapter_without_diagram_ignores_steps(self) -> None:
        plan = _plan(kind=ChapterKind.PROBLEM, diagram_source="none", diagram=None)
        result = _validate(plan, _draft())
        self.assertEqual(result.chapter.steps, [])
        self.assertEqual(result.status, ValidatorStatus.PASSED)

    def test_overlong_lists_are_truncated(self) -> None:
        glossary = [
            DraftTerm(term=f"t{i}", definition="d", origin=GlossaryOrigin.GENERAL_KNOWLEDGE)
            for i in range(validator.MAX_GLOSSARY_TERMS + 2)
        ]
        result = _validate(draft=_draft(glossary=glossary))
        self.assertEqual(len(result.chapter.glossary), validator.MAX_GLOSSARY_TERMS)

    def test_overlong_simple_text_is_cut_at_a_sentence(self) -> None:
        sentence = "This is a sentence. "
        text = sentence * (validator.MAX_SIMPLE_TEXT_CHARS // len(sentence) + 5)
        result = _validate(draft=_draft(simple_text=text))
        self.assertLessEqual(len(result.chapter.simple_text), validator.MAX_SIMPLE_TEXT_CHARS)
        self.assertTrue(result.chapter.simple_text.endswith("."))
        self.assertEqual(result.status, ValidatorStatus.PARTIAL)


if __name__ == "__main__":
    unittest.main()


class WhyThisDesignTests(unittest.TestCase):
    WHY = "The authors say attention lets every word look at every other word at once."

    def _why_draft(self, **overrides) -> ChapterDraft:
        return _draft(why_this_design=self.WHY, why_evidence_ids=["ev_1"], **overrides)

    def test_kept_for_how_it_works_when_enabled_and_grounded(self) -> None:
        result = validate_chapter(build_chapter(_plan(), self._why_draft(), include_why=True), AVAILABLE)
        self.assertEqual(result.status, ValidatorStatus.PASSED)
        self.assertEqual(result.chapter.why_this_design, self.WHY)
        self.assertEqual(result.chapter.why_evidence_ids, ["ev_1"])

    def test_dropped_when_not_enabled(self) -> None:
        result = validate_chapter(build_chapter(_plan(), self._why_draft()), AVAILABLE)
        self.assertIsNone(result.chapter.why_this_design)
        self.assertEqual(result.chapter.why_evidence_ids, [])

    def test_dropped_for_other_chapter_kinds(self) -> None:
        plan = _plan(kind=ChapterKind.PROBLEM, diagram_source="none", diagram=None)
        draft = _draft(steps=[], why_this_design=self.WHY, why_evidence_ids=["ev_1"])
        result = validate_chapter(build_chapter(plan, draft, include_why=True), AVAILABLE)
        self.assertIsNone(result.chapter.why_this_design)

    def test_dropped_without_valid_evidence_but_chapter_survives(self) -> None:
        for ids in ([], ["ev_404"]):
            draft = _draft(why_this_design=self.WHY, why_evidence_ids=ids)
            result = validate_chapter(build_chapter(_plan(), draft, include_why=True), AVAILABLE)
            self.assertIsNone(result.chapter.why_this_design, ids)
            self.assertEqual(result.status, ValidatorStatus.PASSED, ids)

    def test_blank_why_is_dropped_and_long_why_is_cut(self) -> None:
        blank = validate_chapter(build_chapter(_plan(), _draft(why_this_design="   ", why_evidence_ids=["ev_1"]), include_why=True), AVAILABLE)
        self.assertIsNone(blank.chapter.why_this_design)
        long_text = ("They chose it because it is fast. " * 30).strip()
        cut = validate_chapter(build_chapter(_plan(), _draft(why_this_design=long_text, why_evidence_ids=["ev_1"]), include_why=True), AVAILABLE)
        self.assertLessEqual(len(cut.chapter.why_this_design), 400)
        self.assertTrue(cut.chapter.why_this_design.endswith("."))
