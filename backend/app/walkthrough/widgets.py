"""Deterministic widget planning from extracted structure. No model call, no model-written data."""

from __future__ import annotations

import math
import re

from ..models.document import PaperFigure, PaperTable, StructuredDocument
from ..models.interactive_paper import BlockType, EquationExplanation, InteractivePaper, InteractivePaperBlock
from ..models.walkthrough import (
    MAX_RESULT_ROWS,
    ChapterKind,
    AttentionDemoWidget,
    ChapterWidget,
    EquationWalkerTerm,
    EquationWalkerWidget,
    FigureViewerWidget,
    ResultsExplorerWidget,
)
from .algorithms import extract_algorithms
from .planner import ChapterPlan
from .worked_examples import worked_example_for

# A comma counts only as a thousands separator: "1,234" is 1234, but "0,85" and "1,2,3" are not numbers.
_NUMBER = re.compile(r"^-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$", re.ASCII)
_MISSING_CELLS = {"", "-", "–", "—", "n/a", "na"}


def parse_table_number(cell: str | None) -> float | None:
    """A plain number, optionally with thousands commas or a trailing percent sign; anything else is not a number."""

    if cell is None:
        return None
    text = cell.strip()
    if text.endswith("%"):
        text = text[:-1].strip()
    if not _NUMBER.match(text):
        return None
    value = float(text.replace(",", ""))
    return value if math.isfinite(value) else None


def numeric_columns(rows: list[list[str]]) -> list[int]:
    """Columns where every cell is a number or a missing marker (blank, -, n/a), with at least two numbers.

    One text cell, such as "28.4 ± 0.3", rules the column out: charting the rest would leave that row off the chart.
    """

    width = max((len(row) for row in rows), default=0)
    columns: list[int] = []
    for index in range(width):
        cells = [row[index].strip() for row in rows if index < len(row)]
        present = [cell for cell in cells if cell.lower() not in _MISSING_CELLS]
        parsed = sum(1 for cell in present if parse_table_number(cell) is not None)
        if parsed >= 2 and parsed == len(present):
            columns.append(index)
    return columns


def _formula(equation: EquationExplanation) -> str:
    return equation.latex or equation.original_expression


_LATEX_TOKEN = re.compile(r"\\[A-Za-z]+|\\.|\S")
_TEXT_COMMANDS = {"\\text", "\\textrm", "\\mathrm", "\\operatorname", "\\mbox"}
_FUNCTION_NAMES = ("softmax", "argmax", "argmin", "sigmoid", "tanh", "relu", "max", "min", "exp", "log", "sin", "cos", "tan", "sum", "ln")


def _latex_tokens(text: str) -> list[str]:
    return _LATEX_TOKEN.findall(text.replace("$", ""))


def _word_positions(tokens: list[str]) -> set[int]:
    """Token positions that belong to words rather than variables.

    That is the argument of \\text, \\mathrm and the like, and a bare function name such as softmax or exp.
    """

    skipped: set[int] = set()
    index = 0
    while index < len(tokens):
        if tokens[index] in _TEXT_COMMANDS and index + 1 < len(tokens) and tokens[index + 1] == "{":
            depth = 0
            end = index + 1
            while end < len(tokens):
                depth += {"{": 1, "}": -1}.get(tokens[end], 0)
                if depth == 0:
                    break
                end += 1
            skipped.update(range(index, min(end, len(tokens) - 1) + 1))
            index = end + 1
            continue
        index += 1
    run_start = 0
    while run_start < len(tokens):
        if not re.fullmatch(r"[A-Za-z]", tokens[run_start]):
            run_start += 1
            continue
        run_end = run_start
        while run_end < len(tokens) and re.fullmatch(r"[A-Za-z]", tokens[run_end]):
            run_end += 1
        letters = "".join(tokens[run_start:run_end]).lower()
        for offset in range(len(letters)):
            for name in _FUNCTION_NAMES:
                if letters.startswith(name, offset):
                    skipped.update(range(run_start + offset, run_start + offset + len(name)))
                    break
        run_start = run_end
    return skipped


def symbol_in_formula(symbol: str, formula: str) -> bool:
    """True when the symbol's LaTeX tokens appear in the formula as variables, not inside a command or a word."""

    wanted = _latex_tokens(symbol)
    tokens = _latex_tokens(formula)
    if not wanted:
        return False
    words = _word_positions(tokens)
    for start in range(len(tokens) - len(wanted) + 1):
        window = range(start, start + len(wanted))
        if tokens[start : start + len(wanted)] == wanted and not any(position in words for position in window):
            return True
    return False


def _same_text(left: str | None, right: str | None) -> bool:
    return " ".join((left or "").split()).casefold() == " ".join((right or "").split()).casefold()


def _line(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


def _equation_widgets(blocks: list[InteractivePaperBlock]) -> tuple[EquationWalkerWidget | None, AttentionDemoWidget | None]:
    walker: EquationWalkerWidget | None = None
    attention: AttentionDemoWidget | None = None
    for block in blocks:
        for equation in block.equations:
            formula = _formula(equation)
            if walker is None:
                terms = [
                    EquationWalkerTerm(symbol=term.symbol, meaning=term.meaning, evidence_ids=term.evidence_ids)
                    for term in equation.terms
                    if symbol_in_formula(term.symbol, formula)
                ]
                if terms:
                    walker = EquationWalkerWidget(
                        equation_id=equation.equation_id or equation.id,
                        latex=formula,
                        terms=terms,
                        explanation=_line(equation.explanation),
                        purpose=_line(equation.purpose),
                        evidence_ids=equation.evidence_ids,
                    )
            if attention is None and "softmax" in formula.lower() and "Q" in formula and "K" in formula:
                attention = AttentionDemoWidget(equation_id=equation.equation_id or equation.id, evidence_ids=equation.evidence_ids)
    return walker, attention


def _worked_example(blocks: list[InteractivePaperBlock]):
    for block in blocks:
        for equation in block.equations:
            example = worked_example_for(
                _formula(equation), equation_id=equation.equation_id or equation.id, evidence_ids=equation.evidence_ids
            )
            if example is not None:
                return example
    return None


def _results_widget(blocks: list[InteractivePaperBlock], tables: dict[str, PaperTable]) -> ResultsExplorerWidget | None:
    for block in blocks:
        for binding in block.tables:
            table = tables.get(binding.table_id)
            if table is None or len(table.rows) < 2:
                continue
            columns = numeric_columns(table.rows)
            if not columns:
                continue
            return ResultsExplorerWidget(
                table_id=table.id,
                caption=table.caption,
                headers=table.headers,
                rows=table.rows[:MAX_RESULT_ROWS],
                numeric_columns=columns,
                evidence_ids=table.evidence_ids,
            )
    return None


def _figure_widget(blocks: list[InteractivePaperBlock], figures: dict[str, PaperFigure], used: set[str]) -> FigureViewerWidget | None:
    for block in blocks:
        for binding in block.figures:
            figure = figures.get(binding.figure_id)
            if figure is None or figure.id in used:
                continue
            if not figure.image_reference and figure.page is None:
                continue  # nothing the figure endpoint could serve
            label = figure.label or (f"Figure {figure.number}" if figure.number else None)
            # The assembler falls back to the caption as the "explanation"; showing it twice would mislabel the caption.
            explanation = None if _same_text(binding.simplified_explanation, figure.caption) else _line(binding.simplified_explanation)
            return FigureViewerWidget(
                figure_id=figure.id,
                label=label,
                caption=_line(figure.caption),
                explanation=explanation,
                evidence_ids=binding.evidence_ids or figure.evidence_ids,
            )
    return None


def plan_widgets(
    plan: ChapterPlan,
    paper: InteractivePaper,
    document: StructuredDocument,
    *,
    max_widgets: int = 5,
    used_figures: set[str] | None = None,
) -> list[ChapterWidget]:
    """Equation widgets, algorithm cards and worked examples belong to "How it works", the results explorer to "What they found".

    Each kind has one home chapter so a widget is never repeated across chapters that share source blocks.
    A figure may appear in either of those two chapters, but only once: ids already in `used_figures` are skipped,
    and the figure chosen here is added to it.
    """

    used = used_figures if used_figures is not None else set()
    figures = {figure.id: figure for figure in document.figures}

    wanted = set(plan.source_block_ids)
    blocks = [block for block in paper.blocks if block.id in wanted]
    ordered: list[ChapterWidget] = []
    if plan.kind == ChapterKind.HOW_IT_WORKS:
        # A paper's equations usually sit in their own "Mathematical formulation" block, outside the method block.
        math_blocks = [block for block in paper.blocks if block.type == BlockType.EQUATION_EXPLANATION and block.id not in wanted]
        walker, attention = _equation_widgets(blocks + math_blocks)
        figure = _figure_widget(blocks, figures, used)
        example = _worked_example(blocks + math_blocks)
        algorithms = extract_algorithms(document)
        ordered = [item for item in (figure, *algorithms, walker, example, attention) if item is not None]
    elif plan.kind == ChapterKind.EVIDENCE:
        results = _results_widget(blocks, {table.id: table for table in document.tables})
        figure = _figure_widget(blocks, figures, used)
        ordered = [item for item in (results, figure) if item is not None]
    chosen = ordered[:max_widgets]
    used.update(item.figure_id for item in chosen if isinstance(item, FigureViewerWidget))
    return chosen
