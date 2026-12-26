import unittest

from backend.app.models.document import PaperFigure, PaperTable, StructuredDocument
from backend.app.models.interactive_paper import (
    BlockStatus,
    BlockType,
    EquationExplanation,
    EquationTerm,
    FigureBinding,
    InteractivePaper,
    InteractivePaperBlock,
    TableBinding,
)
from backend.app.models.walkthrough import (
    AttentionDemoWidget,
    WorkedExampleWidget,
    ChapterKind,
    EquationWalkerWidget,
    FigureViewerWidget,
    ResultsExplorerWidget,
)
from backend.app.walkthrough.planner import ChapterPlan
from backend.app.walkthrough.widgets import numeric_columns, parse_table_number, plan_widgets
from backend.tests.test_extraction import _metadata


def _equation(expression: str = "Attention(Q,K,V) = softmax(QK^T / sqrt(d_k))V", terms=None, equation_id: str = "eq1") -> EquationExplanation:
    if terms is None:
        terms = [EquationTerm(symbol="Q", meaning="The queries.", evidence_ids=["ev_1"]), EquationTerm(symbol="d_k", meaning="Key size.", evidence_ids=["ev_1"])]
    return EquationExplanation(id=f"{equation_id}_x", equation_id=equation_id, original_expression=expression, latex=expression, terms=terms, evidence_ids=["ev_1"])


def _block(block_id: str, *, equations=(), tables=(), figures=()) -> InteractivePaperBlock:
    return InteractivePaperBlock(
        id=block_id, type=BlockType.METHOD, title=block_id, equations=list(equations), tables=[TableBinding(table_id=t) for t in tables],
        figures=[FigureBinding(figure_id=f, simplified_explanation="It reads, then writes.", evidence_ids=["ev_3"]) for f in figures],
        evidence_ids=["ev_1"], status=BlockStatus.READY,
    )


def _plan(*block_ids: str, kind: ChapterKind = ChapterKind.HOW_IT_WORKS) -> ChapterPlan:
    return ChapterPlan(id=f"chapter_00_{kind.value.lower()}", kind=kind, title="Chapter", source_block_ids=list(block_ids), evidence_ids=["ev_1"])


def _paper(*blocks) -> InteractivePaper:
    return InteractivePaper(paper_id="p", document_id="d", cache_key="k", blocks=list(blocks))


def _document(*tables: PaperTable, figures=()) -> StructuredDocument:
    return StructuredDocument(id="d", paper_id="p", metadata=_metadata(), parser_name="fixture", tables=list(tables), figures=list(figures))


def _figure(figure_id: str = "fig1", **overrides) -> PaperFigure:
    data = dict(id=figure_id, label="Figure 1", number="1", caption="The model.", page=3, evidence_ids=["ev_3"])
    data.update(overrides)
    return PaperFigure(**data)


def _table(rows=None, table_id: str = "t1") -> PaperTable:
    rows = rows if rows is not None else [["Transformer", "28.4", "n/a"], ["ConvS2S", "25.2", "n/a"]]
    return PaperTable(id=table_id, caption="Scores", headers=["Model", "BLEU", "Notes"], rows=rows, evidence_ids=["ev_2"])


class TableNumberTests(unittest.TestCase):
    def test_parse_table_number_cases(self) -> None:
        self.assertEqual(parse_table_number("12.5"), 12.5)
        self.assertEqual(parse_table_number(" 1,234 "), 1234.0)
        self.assertEqual(parse_table_number("28.4%"), 28.4)
        self.assertEqual(parse_table_number("-3"), -3.0)
        for bad in ("—", "n/a", "28.4 ± 0.3", "", "1e5", "NaN", "inf"):
            self.assertIsNone(parse_table_number(bad), bad)

    def test_comma_is_only_a_thousands_separator(self) -> None:
        for bad in ("0,85", "1,2,3", "1,23", "3,4", "1,2345", ",5", "12,"):
            self.assertIsNone(parse_table_number(bad), bad)
        self.assertEqual(parse_table_number("1,234,567"), 1234567.0)
        self.assertEqual(parse_table_number("1,234.5"), 1234.5)

    def test_numeric_columns_conservative(self) -> None:
        rows = [["A", "1.0", "x", "5"], ["B", "2.0", "y", "—"], ["C", "—", "3", "—"], ["D", "4.0", "n/a", "—"]]
        self.assertEqual(numeric_columns(rows), [1])

    def test_two_of_three_parsed_counts(self) -> None:
        self.assertEqual(numeric_columns([["A", "1"], ["B", "2"], ["C", "—"]]), [1])

    def test_a_cell_with_plus_minus_makes_the_column_non_numeric(self) -> None:
        rows = [["Ours", "30.1 ± 0.2"], ["Base", "28.4"], ["Other", "27.3"]]
        self.assertEqual(numeric_columns(rows), [])

    def test_a_text_cell_among_numbers_makes_the_column_non_numeric(self) -> None:
        self.assertEqual(numeric_columns([["A", "1"], ["B", "2"], ["C", "see text"]]), [])

    def test_missing_markers_are_allowed(self) -> None:
        self.assertEqual(numeric_columns([["A", "1"], ["B", "2"], ["C", "–"], ["D", "N/A"], ["E", "-"], ["F", ""]]), [1])

    def test_one_parsed_cell_is_not_numeric(self) -> None:
        self.assertEqual(numeric_columns([["A", "1"], ["B", "—"]]), [])

    def test_ragged_rows_do_not_crash(self) -> None:
        self.assertEqual(numeric_columns([["A", "1"], ["B"], ["C", "3"]]), [1])


class PlanWidgetsTests(unittest.TestCase):
    def test_equation_walker_for_equation_with_terms(self) -> None:
        widgets = plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation("E = mc^2", [EquationTerm(symbol="m", meaning="Mass.", evidence_ids=["ev_1"])])])), _document())
        self.assertEqual([type(w) for w in widgets], [EquationWalkerWidget])
        self.assertEqual(widgets[0].latex, "E = mc^2")
        self.assertEqual([t.symbol for t in widgets[0].terms], ["m"])

    def test_equation_without_terms_gives_no_walker(self) -> None:
        self.assertEqual(plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation("E = mc^2", terms=[])])), _document()), [])

    def test_term_with_symbol_not_in_formula_is_dropped(self) -> None:
        terms = [EquationTerm(symbol="m", meaning="Mass.", evidence_ids=[]), EquationTerm(symbol="z", meaning="Ghost.", evidence_ids=[])]
        widgets = plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation("E = mc^2", terms)])), _document())
        self.assertEqual([t.symbol for t in widgets[0].terms], ["m"])

    def test_symbol_must_be_a_token_not_a_piece_of_a_command_or_word(self) -> None:
        cases = [
            ("t", r"\sqrt{z}"),
            ("a", r"\frac{1}{2}"),
            ("x", r"\mathrm{softmax}(z)"),
            ("x", r"\exp(z)"),
            ("x", r"softmax(z)"),
            ("t", r"\text{test} + z"),
        ]
        for symbol, formula in cases:
            terms = [EquationTerm(symbol=symbol, meaning="Ghost.", evidence_ids=[])]
            widgets = [w for w in plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation(formula, terms)])), _document()) if not isinstance(w, WorkedExampleWidget)]
            self.assertEqual(widgets, [], f"{symbol!r} in {formula!r}")

    def test_real_token_occurrences_still_match(self) -> None:
        cases = [("x", r"\mathrm{softmax}(Wx+b)"), ("Q", "softmax(QK^T)"), ("d_k", r"\sqrt{d_k}"), (r"\alpha", r"\alpha + 1")]
        for symbol, formula in cases:
            terms = [EquationTerm(symbol=symbol, meaning="Real.", evidence_ids=[])]
            widgets = plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation(formula, terms)])), _document())
            self.assertEqual([t.symbol for t in widgets[0].terms], [symbol], f"{symbol!r} in {formula!r}")

    def test_all_terms_unmatched_gives_no_walker(self) -> None:
        terms = [EquationTerm(symbol="z", meaning="Ghost.", evidence_ids=[])]
        self.assertEqual(plan_widgets(_plan("m"), _paper(_block("m", equations=[_equation("E = mc^2", terms)])), _document()), [])

    def test_attention_demo_needs_softmax_q_and_k(self) -> None:
        def plan(text: str | None = None) -> list:
            equation = _equation(terms=[]) if text is None else _equation(text, terms=[])
            return [w for w in plan_widgets(_plan("m"), _paper(_block("m", equations=[equation])), _document()) if not isinstance(w, WorkedExampleWidget)]

        self.assertEqual([type(w) for w in plan()], [AttentionDemoWidget])
        for text in ("softmax(x)", "QK^T", "Q K"):
            self.assertEqual(plan(text), [], text)

    def test_results_explorer_needs_two_rows_and_a_numeric_column(self) -> None:
        paper = _paper(_block("m", tables=["t1"]))
        evidence = _plan("m", kind=ChapterKind.EVIDENCE)
        widgets = plan_widgets(evidence, paper, _document(_table()))
        self.assertEqual([type(w) for w in widgets], [ResultsExplorerWidget])
        self.assertEqual(widgets[0].numeric_columns, [1])
        self.assertEqual(widgets[0].headers, ["Model", "BLEU", "Notes"])
        self.assertEqual(plan_widgets(evidence, paper, _document(_table(rows=[["A", "1"]]))), [])
        self.assertEqual(plan_widgets(evidence, paper, _document(_table(rows=[["A", "x"], ["B", "y"]]))), [])

    def test_results_rows_truncated_to_forty(self) -> None:
        rows = [[f"M{i}", str(i)] for i in range(60)]
        table = PaperTable(id="t1", headers=["Model", "Score"], rows=rows, evidence_ids=["ev_2"])
        widget = plan_widgets(_plan("m", kind=ChapterKind.EVIDENCE), _paper(_block("m", tables=["t1"])), _document(table))[0]
        self.assertEqual(len(widget.rows), 40)

    def test_blocks_outside_the_chapter_are_ignored(self) -> None:
        paper = _paper(_block("m", equations=[_equation()]), _block("other", equations=[_equation()]))
        self.assertEqual(plan_widgets(_plan("other_not_listed"), paper, _document()), [])

    def test_how_it_works_never_gets_a_results_explorer(self) -> None:
        paper = _paper(_block("m", equations=[_equation()], tables=["t1"]))
        widgets = plan_widgets(_plan("m"), paper, _document(_table()))
        self.assertEqual([type(w) for w in widgets], [EquationWalkerWidget, AttentionDemoWidget])

    def test_equation_widgets_only_in_how_it_works(self) -> None:
        paper = _paper(_block("m", equations=[_equation()]))
        for kind in (ChapterKind.INTUITION, ChapterKind.WHY_IT_WORKS, ChapterKind.EVIDENCE, ChapterKind.PROBLEM):
            self.assertEqual(plan_widgets(_plan("m", kind=kind), paper, _document()), [], kind)

    def test_results_explorer_only_in_evidence_chapter(self) -> None:
        paper = _paper(_block("m", tables=["t1"]))
        for kind in (ChapterKind.HOW_IT_WORKS, ChapterKind.WHY_IT_WORKS, ChapterKind.LIMITS_TAKEAWAYS):
            self.assertEqual(plan_widgets(_plan("m", kind=kind), paper, _document(_table())), [], kind)

    def test_max_widgets_limits_the_result(self) -> None:
        paper = _paper(_block("m", equations=[_equation()]))
        widgets = plan_widgets(_plan("m"), paper, _document(), max_widgets=1)
        self.assertEqual([type(w) for w in widgets], [EquationWalkerWidget])

    def test_unknown_table_id_is_skipped(self) -> None:
        self.assertEqual(plan_widgets(_plan("m", kind=ChapterKind.EVIDENCE), _paper(_block("m", tables=["missing"])), _document(_table())), [])


if __name__ == "__main__":
    unittest.main()


class PhaseThreeWidgetTests(unittest.TestCase):
    def test_walker_carries_explanation_and_purpose_and_blanks_become_none(self) -> None:
        equation = _equation("E = mc^2", [EquationTerm(symbol="m", meaning="Mass.", evidence_ids=[])])
        equation = equation.model_copy(update={"explanation": "Energy equals mass times c squared.", "purpose": "   "})
        walker = plan_widgets(_plan("m"), _paper(_block("m", equations=[equation])), _document())[0]
        self.assertEqual(walker.explanation, "Energy equals mass times c squared.")
        self.assertIsNone(walker.purpose)

    def test_figure_widget_comes_first_in_how_it_works(self) -> None:
        paper = _paper(_block("m", equations=[_equation()], figures=["fig1"]))
        widgets = plan_widgets(_plan("m"), paper, _document(figures=[_figure()]))
        self.assertEqual([w.kind for w in widgets], ["figure_viewer", "equation_walker", "attention_demo"])
        figure = widgets[0]
        self.assertEqual((figure.figure_id, figure.label, figure.caption), ("fig1", "Figure 1", "The model."))
        self.assertEqual((figure.explanation, figure.evidence_ids), ("It reads, then writes.", ["ev_3"]))

    def test_explanation_that_only_repeats_the_caption_is_not_shown_as_a_simplification(self) -> None:
        block = _block("m", figures=["fig1"])
        block.figures[0].simplified_explanation = "  The model.\n"
        widget = plan_widgets(_plan("m"), _paper(block), _document(figures=[_figure(caption="The model.")]))[0]
        self.assertEqual(widget.caption, "The model.")
        self.assertIsNone(widget.explanation)
        block.figures[0].simplified_explanation = "the   MODEL."
        self.assertIsNone(plan_widgets(_plan("m"), _paper(block), _document(figures=[_figure(caption="The model.")]))[0].explanation)

    def test_figure_without_image_or_unknown_is_skipped(self) -> None:
        paper = _paper(_block("m", figures=["ghost", "noimage", "fig1"]))
        document = _document(figures=[_figure("noimage", page=None), _figure()])
        self.assertEqual([w.figure_id for w in plan_widgets(_plan("m"), paper, document)], ["fig1"])
        self.assertEqual(plan_widgets(_plan("m"), _paper(_block("m", figures=["ghost"])), _document()), [])

    def test_figure_with_image_reference_and_no_page_is_allowed(self) -> None:
        paper = _paper(_block("m", figures=["fig1"]))
        document = _document(figures=[_figure(page=None, image_reference="figures/fig1.png")])
        self.assertEqual([w.figure_id for w in plan_widgets(_plan("m"), paper, document)], ["fig1"])

    def test_used_figures_are_not_repeated_and_are_recorded(self) -> None:
        paper = _paper(_block("m", figures=["fig1", "fig2"]))
        document = _document(figures=[_figure(), _figure("fig2")])
        used: set[str] = set()
        first = plan_widgets(_plan("m"), paper, document, used_figures=used)
        self.assertEqual([w.figure_id for w in first], ["fig1"])
        self.assertEqual(used, {"fig1"})
        second = plan_widgets(_plan("m", kind=ChapterKind.EVIDENCE), paper, document, used_figures=used)
        self.assertEqual([w.figure_id for w in second], ["fig2"])

    def test_evidence_chapter_gets_results_then_figure(self) -> None:
        paper = _paper(_block("r", tables=["t1"], figures=["fig1"]))
        widgets = plan_widgets(_plan("r", kind=ChapterKind.EVIDENCE), paper, _document(_table(), figures=[_figure()]))
        self.assertEqual([w.kind for w in widgets], ["results_explorer", "figure_viewer"])

    def test_other_chapters_get_no_figure(self) -> None:
        paper = _paper(_block("m", figures=["fig1"]))
        for kind in (ChapterKind.PROBLEM, ChapterKind.INTUITION, ChapterKind.WHY_IT_WORKS):
            self.assertEqual(plan_widgets(_plan("m", kind=kind), paper, _document(figures=[_figure()])), [], kind)


class EquationsInTheirOwnBlockTests(unittest.TestCase):
    def test_how_it_works_uses_equations_from_the_formulation_block(self) -> None:
        method = _block("method")
        math = _block("math", equations=[_equation(terms=[])])
        math = math.model_copy(update={"type": BlockType.EQUATION_EXPLANATION})
        widgets = plan_widgets(_plan("method"), _paper(method, math), _document())
        self.assertIn(AttentionDemoWidget, [type(w) for w in widgets])

    def test_other_chapters_do_not_pull_in_equations(self) -> None:
        math = _block("math", equations=[_equation(terms=[])]).model_copy(update={"type": BlockType.EQUATION_EXPLANATION})
        widgets = plan_widgets(_plan("method", kind=ChapterKind.EVIDENCE), _paper(_block("method"), math), _document())
        self.assertEqual(widgets, [])

    def test_plain_text_attention_gets_the_demo_not_a_softmax_example(self) -> None:
        math = _block("math", equations=[_equation("Attention(Q, K, V ) = softmax(QKT / sqrt(dk))V", terms=[])]).model_copy(update={"type": BlockType.EQUATION_EXPLANATION})
        kinds = [type(w) for w in plan_widgets(_plan("method"), _paper(_block("method"), math), _document())]
        self.assertIn(AttentionDemoWidget, kinds)
        self.assertNotIn(WorkedExampleWidget, kinds)
