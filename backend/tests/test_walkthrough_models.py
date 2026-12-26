import unittest
from datetime import datetime, timezone

from pydantic import ValidationError

from backend.app.models.interactive_paper import ValidatorStatus
from backend.app.models.verification import VerificationStatus
from backend.app.models.walkthrough import (
    WALKTHROUGH_SCHEMA_VERSION,
    AttentionDemoWidget,
    EquationWalkerTerm,
    EquationWalkerWidget,
    FigureViewerWidget,
    ResultsExplorerWidget,
    ChapterCheck,
    ChapterDraft,
    ChapterKind,
    ChapterStatus,
    DraftNode,
    DraftStep,
    DraftTerm,
    GlossaryOrigin,
    GlossaryTerm,
    Walkthrough,
    WalkthroughChapter,
    WalkthroughStatus,
    WalkthroughStep,
)


def _draft(**overrides):
    data = dict(
        simple_text="Plain words.",
        technical_text="Technical words.",
        takeaway="One idea.",
        evidence_ids=["ev_0001"],
    )
    data.update(overrides)
    return ChapterDraft(**data)


def _chapter(**overrides):
    data = dict(
        id="chapter_00_big_picture",
        kind=ChapterKind.BIG_PICTURE,
        title="The big picture",
        simple_text="Plain words.",
        technical_text="Technical words.",
        takeaway="One idea.",
        evidence_ids=["ev_0001"],
        status=ChapterStatus.READY,
    )
    data.update(overrides)
    return WalkthroughChapter(**data)


class WalkthroughModelTests(unittest.TestCase):
    def test_chapter_text_rejects_markup(self):
        bad = "<script>alert(1)</script>"
        for field in ("simple_text", "technical_text", "takeaway", "analogy"):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                _chapter(**{field: bad})
        with self.assertRaises(ValidationError):
            WalkthroughStep(index=0, caption=bad)
        with self.assertRaises(ValidationError):
            GlossaryTerm(term="x", definition=bad, origin=GlossaryOrigin.GENERAL_KNOWLEDGE)
        with self.assertRaises(ValidationError):
            _draft(simple_text="see javascript:void(0)")

    def test_chapter_kinds_are_closed(self):
        with self.assertRaises(ValidationError):
            _chapter(kind="SURPRISE")

    def test_draft_limits_concept_graph_to_six_nodes(self):
        nodes = [DraftNode(id=f"n{i}", label=f"Node {i}") for i in range(7)]
        with self.assertRaises(ValidationError):
            _draft(concept_nodes=nodes)
        _draft(concept_nodes=nodes[:6])

    def test_draft_rejects_unknown_fields(self):
        with self.assertRaises(ValidationError):
            ChapterDraft(
                simple_text="a", technical_text="b", takeaway="c", html="<b>x</b>"
            )

    def test_walkthrough_round_trips_json(self):
        chapter = _chapter(
            steps=[WalkthroughStep(index=0, caption="First", evidence_ids=["ev_0001"])],
            glossary=[
                GlossaryTerm(
                    term="attention",
                    definition="Looking at the useful parts.",
                    origin=GlossaryOrigin.PAPER,
                    evidence_ids=["ev_0001"],
                )
            ],
            check=ChapterCheck(status=VerificationStatus.SUPPORTED, rationale="ok"),
            validator_status=ValidatorStatus.PASSED,
        )
        now = datetime(2026, 12, 16, tzinfo=timezone.utc)
        walkthrough = Walkthrough(
            paper_id="paper_1",
            document_id="doc_1",
            document_hash="hash",
            interactive_cache_key="ick",
            cache_key="ck",
            provider="fake",
            model="fixture-model",
            status=WalkthroughStatus.COMPLETED,
            chapters=[chapter],
            generated_at=now,
            updated_at=now,
        )
        restored = Walkthrough.model_validate(walkthrough.model_dump(mode="json"))
        self.assertEqual(restored, walkthrough)

    def test_draft_step_and_term_defaults(self):
        step = DraftStep(caption="x")
        self.assertEqual(step.highlight_node_ids, [])
        term = DraftTerm(term="t", definition="d")
        self.assertEqual(term.origin, GlossaryOrigin.GENERAL_KNOWLEDGE)


def _walker() -> EquationWalkerWidget:
    return EquationWalkerWidget(
        equation_id="eq1", latex="a+b", terms=[EquationWalkerTerm(symbol="a", meaning="The first part.", evidence_ids=["ev_1"])], evidence_ids=["ev_1"]
    )


def _results(rows=None) -> ResultsExplorerWidget:
    return ResultsExplorerWidget(
        table_id="t1", caption="Scores", headers=["Model", "BLEU"], rows=rows or [["A", "1.0"], ["B", "2.0"]], numeric_columns=[1], evidence_ids=["ev_2"]
    )


class WidgetModelTests(unittest.TestCase):
    def test_schema_version_is_v4(self) -> None:
        self.assertEqual(WALKTHROUGH_SCHEMA_VERSION, "walkthrough-v4")

    def test_chapter_defaults_to_no_widgets(self) -> None:
        self.assertEqual(WalkthroughChapter(id="c1", kind=ChapterKind.PROBLEM, title="T").widgets, [])

    def test_widget_union_round_trips_by_kind(self) -> None:
        widgets = [_walker(), _results()]
        chapter = WalkthroughChapter(id="c1", kind=ChapterKind.PROBLEM, title="T", widgets=widgets)
        restored = WalkthroughChapter.model_validate(chapter.model_dump(mode="json"))
        self.assertEqual([type(item) for item in restored.widgets], [EquationWalkerWidget, ResultsExplorerWidget])
        demo = WalkthroughChapter(id="c2", kind=ChapterKind.PROBLEM, title="T", widgets=[AttentionDemoWidget(equation_id=None, evidence_ids=[])])
        self.assertEqual(demo.model_dump(mode="json")["widgets"][0]["kind"], "attention_demo")

    def test_seventh_widget_is_rejected(self) -> None:
        demo = AttentionDemoWidget(equation_id=None, evidence_ids=[])
        WalkthroughChapter(id="c1", kind=ChapterKind.PROBLEM, title="T", widgets=[_walker(), _results(), demo, demo, demo, demo])
        with self.assertRaises(ValidationError):
            WalkthroughChapter(id="c1", kind=ChapterKind.PROBLEM, title="T", widgets=[_walker(), _results(), demo, demo, demo, demo, demo])

    def test_results_widget_rejects_more_than_40_rows(self) -> None:
        with self.assertRaises(ValidationError):
            _results(rows=[["A", "1"]] * 41)
        _results(rows=[["A", "1"]] * 40)

    def test_equation_widget_requires_a_term(self) -> None:
        with self.assertRaises(ValidationError):
            EquationWalkerWidget(equation_id="e", latex="a", terms=[], evidence_ids=[])

    def test_widget_meaning_rejects_markup(self) -> None:
        with self.assertRaises(ValidationError):
            EquationWalkerTerm(symbol="a", meaning="<script>x</script>", evidence_ids=[])

    def test_walkthrough_defaults_widgets_disabled(self) -> None:
        item = Walkthrough(paper_id="p", document_id="d", interactive_cache_key="i", cache_key="c")
        self.assertFalse(item.widgets_enabled)


if __name__ == "__main__":
    unittest.main()


class PhaseThreeModelTests(unittest.TestCase):
    def test_walker_carries_explanation_and_purpose(self) -> None:
        walker = EquationWalkerWidget(
            latex="a+b", terms=[EquationWalkerTerm(symbol="a", meaning="Part.", evidence_ids=[])], explanation="Adds two parts.", purpose="Combines them."
        )
        self.assertEqual((walker.explanation, walker.purpose), ("Adds two parts.", "Combines them."))
        with self.assertRaises(ValueError):
            EquationWalkerWidget(latex="a", terms=[EquationWalkerTerm(symbol="a", meaning="x", evidence_ids=[])], purpose="<script>x</script>")

    def test_figure_viewer_round_trips_and_rejects_markup(self) -> None:
        figure = FigureViewerWidget(figure_id="fig1", label="Figure 1", caption="The model.", explanation="It reads then writes.", evidence_ids=["ev_1"])
        chapter = WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T", widgets=[figure])
        again = WalkthroughChapter.model_validate_json(chapter.model_dump_json())
        self.assertEqual(again.widgets[0].kind, "figure_viewer")
        with self.assertRaises(ValueError):
            FigureViewerWidget(figure_id="fig1", caption="<html>", evidence_ids=[])

    def test_chapter_allows_six_widgets_not_seven(self) -> None:
        figure = FigureViewerWidget(figure_id="fig1", evidence_ids=[])
        WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T", widgets=[figure] * 6)
        with self.assertRaises(ValueError):
            WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T", widgets=[figure] * 7)

    def test_why_this_design_is_plain_text(self) -> None:
        for bad in ("<script>x</script>", "see javascript:alert(1)", "<HTML>"):
            draft = ChapterDraft(simple_text="s", technical_text="t", takeaway="k", why_this_design=bad, why_evidence_ids=["ev_1"])
            self.assertIsNone(draft.why_this_design, bad)
        self.assertEqual(ChapterDraft(simple_text="s", technical_text="t", takeaway="k", why_this_design="Because.").why_this_design, "Because.")
        with self.assertRaises(ValueError):
            WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T", why_this_design="javascript:alert(1)")

    def test_chapter_records_whether_the_why_was_checked(self) -> None:
        self.assertFalse(WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T").why_checked)
        self.assertTrue(WalkthroughChapter(id="c", kind=ChapterKind.HOW_IT_WORKS, title="T", why_checked=True).why_checked)
