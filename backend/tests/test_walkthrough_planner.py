import unittest

from backend.app.models.interactive_paper import (
    BlockStatus,
    BlockType,
    DiagramType,
    InteractivePaper,
    InteractivePaperBlock,
    VisualDiagram,
    VisualNode,
)
from backend.app.models.walkthrough import ChapterKind
from backend.app.walkthrough.planner import plan_chapters


def _diagram(title: str = "Diagram") -> VisualDiagram:
    return VisualDiagram(
        type=DiagramType.FLOW,
        title=title,
        nodes=[VisualNode(id="n1", label="A", evidence_ids=["ev_1"]), VisualNode(id="n2", label="B", evidence_ids=["ev_1"])],
    )


def _block(block_id: str, block_type: BlockType, *, evidence=("ev_1",), visual=None, status=BlockStatus.READY):
    return InteractivePaperBlock(
        id=block_id,
        type=block_type,
        title=block_id.replace("_", " ").title(),
        visual=visual,
        evidence_ids=list(evidence),
        status=status,
    )


def _paper(blocks) -> InteractivePaper:
    return InteractivePaper(paper_id="p", document_id="d", cache_key="ick", blocks=list(blocks))


def _full_blocks():
    return [
        _block("overview", BlockType.OVERVIEW, evidence=("ev_1",)),
        _block("problem", BlockType.PROBLEM, evidence=("ev_2",)),
        _block("method", BlockType.METHOD, evidence=("ev_3",), visual=_diagram("Method")),
        _block("results", BlockType.RESULT, evidence=("ev_4",), visual=_diagram("Results")),
        _block("limits", BlockType.LIMITATION, evidence=("ev_5",)),
    ]


class PlannerTests(unittest.TestCase):
    def test_full_paper_plans_seven_chapters_in_teaching_order(self) -> None:
        plans = plan_chapters(_paper(_full_blocks()))
        self.assertEqual(
            [plan.kind for plan in plans],
            [
                ChapterKind.BIG_PICTURE,
                ChapterKind.PROBLEM,
                ChapterKind.INTUITION,
                ChapterKind.HOW_IT_WORKS,
                ChapterKind.WHY_IT_WORKS,
                ChapterKind.EVIDENCE,
                ChapterKind.LIMITS_TAKEAWAYS,
            ],
        )
        self.assertEqual(plans[0].id, "chapter_00_big_picture")
        self.assertEqual(plans[3].id, "chapter_03_how_it_works")

    def test_intuition_needs_method_block(self) -> None:
        blocks = [b for b in _full_blocks() if b.type != BlockType.METHOD]
        kinds = [plan.kind for plan in plan_chapters(_paper(blocks))]
        self.assertNotIn(ChapterKind.INTUITION, kinds)
        self.assertNotIn(ChapterKind.HOW_IT_WORKS, kinds)
        self.assertNotIn(ChapterKind.WHY_IT_WORKS, kinds)

    def test_intuition_is_a_concept_graph_chapter(self) -> None:
        intuition = next(p for p in plan_chapters(_paper(_full_blocks())) if p.kind == ChapterKind.INTUITION)
        self.assertEqual(intuition.diagram_source, "concept")
        self.assertIsNone(intuition.diagram)
        self.assertEqual(intuition.evidence_ids, ["ev_3"])

    def test_why_it_works_needs_method_and_results(self) -> None:
        blocks = [b for b in _full_blocks() if b.type != BlockType.RESULT]
        kinds = [plan.kind for plan in plan_chapters(_paper(blocks))]
        self.assertNotIn(ChapterKind.WHY_IT_WORKS, kinds)
        self.assertNotIn(ChapterKind.EVIDENCE, kinds)
        why = next(p for p in plan_chapters(_paper(_full_blocks())) if p.kind == ChapterKind.WHY_IT_WORKS)
        self.assertEqual(why.evidence_ids, ["ev_3", "ev_4"])
        self.assertEqual(why.diagram_source, "none")

    def test_how_it_works_binds_block_diagram(self) -> None:
        blocks = _full_blocks()
        plan = next(p for p in plan_chapters(_paper(blocks)) if p.kind == ChapterKind.HOW_IT_WORKS)
        self.assertEqual(plan.diagram, blocks[2].visual)
        self.assertEqual(plan.diagram_source, "block")
        self.assertEqual(plan.source_block_ids, ["method"])

    def test_how_it_works_limited_to_two_blocks_with_visuals(self) -> None:
        blocks = _full_blocks() + [
            _block("arch", BlockType.ARCHITECTURE, evidence=("ev_6",), visual=_diagram("Arch")),
            _block("algo", BlockType.ALGORITHM, evidence=("ev_7",), visual=_diagram("Algo")),
            _block("flow_no_visual", BlockType.WORKFLOW, evidence=("ev_8",)),
        ]
        plans = [p for p in plan_chapters(_paper(blocks)) if p.kind == ChapterKind.HOW_IT_WORKS]
        self.assertEqual([p.source_block_ids for p in plans], [["method"], ["arch"]])

    def test_failed_blocks_ignored(self) -> None:
        blocks = _full_blocks()
        blocks[1] = _block("problem", BlockType.PROBLEM, status=BlockStatus.FAILED)
        kinds = [plan.kind for plan in plan_chapters(_paper(blocks))]
        self.assertNotIn(ChapterKind.PROBLEM, kinds)

    def test_chapter_without_evidence_skipped(self) -> None:
        blocks = _full_blocks()
        blocks[0] = _block("overview", BlockType.OVERVIEW, evidence=())
        kinds = [plan.kind for plan in plan_chapters(_paper(blocks))]
        self.assertNotIn(ChapterKind.BIG_PICTURE, kinds)

    def test_max_chapters_cap_keeps_big_picture(self) -> None:
        plans = plan_chapters(_paper(_full_blocks()), max_chapters=3)
        self.assertEqual(len(plans), 3)
        self.assertEqual(plans[0].kind, ChapterKind.BIG_PICTURE)
        self.assertEqual([p.id for p in plans], ["chapter_00_big_picture", "chapter_01_problem", "chapter_02_intuition"])

    def test_empty_paper_plans_nothing(self) -> None:
        self.assertEqual(plan_chapters(_paper([])), [])

    def test_evidence_ids_are_deduplicated_in_order(self) -> None:
        blocks = [
            _block("problem", BlockType.PROBLEM, evidence=("ev_2", "ev_1")),
            _block("motivation", BlockType.MOTIVATION, evidence=("ev_1", "ev_3")),
        ]
        plan = plan_chapters(_paper(blocks))[0]
        self.assertEqual(plan.evidence_ids, ["ev_2", "ev_1", "ev_3"])
        self.assertEqual(plan.source_block_ids, ["problem", "motivation"])


if __name__ == "__main__":
    unittest.main()
