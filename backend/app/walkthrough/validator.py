"""Assemble a chapter from a model draft and enforce evidence and diagram integrity."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from ..interactive.validator import sanitize_diagram
from ..models.interactive_paper import DiagramType, ValidatorStatus, VisualDiagram, VisualEdge, VisualNode
from ..models.walkthrough import (
    ChapterKind,
    ChapterDraft,
    ChapterStatus,
    GlossaryOrigin,
    GlossaryTerm,
    WalkthroughChapter,
    WalkthroughStep,
)
from .planner import ChapterPlan

MAX_CAPTION_WORDS = 30
MAX_SIMPLE_TEXT_CHARS = 1800
MAX_STEPS = 8
MAX_GLOSSARY_TERMS = 8
MIN_STEPS_FOR_DIAGRAM = 2


class ChapterValidation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter: WalkthroughChapter | None
    errors: list[str]
    status: ValidatorStatus


def _concept_diagram(plan: ChapterPlan, draft: ChapterDraft) -> VisualDiagram | None:
    nodes: dict[str, VisualNode] = {}
    for node in draft.concept_nodes:
        nodes.setdefault(
            node.id,
            VisualNode(id=node.id, label=node.label, description=node.description, inferred=True),
        )
    if len(nodes) < 2:
        return None
    edges = [
        VisualEdge(id=f"edge_{index:03d}", source=edge.source, target=edge.target, label=edge.label, inferred=True)
        for index, edge in enumerate(draft.concept_edges)
    ]
    diagram = VisualDiagram(type=DiagramType.FLOW, title=plan.title, nodes=list(nodes.values()), edges=edges)
    return sanitize_diagram(diagram, set())


WHY_KINDS = {ChapterKind.HOW_IT_WORKS, ChapterKind.WHY_IT_WORKS}
MAX_WHY_CHARS = 400


def build_chapter(plan: ChapterPlan, draft: ChapterDraft, *, include_why: bool = False) -> WalkthroughChapter:
    """Combine plan and draft. No grounding checks happen here."""

    keep_why = include_why and plan.kind in WHY_KINDS

    diagram = plan.diagram
    diagram_source = plan.diagram_source
    if plan.diagram_source == "concept":
        diagram = _concept_diagram(plan, draft)
        diagram_source = "concept" if diagram is not None else "none"
    elif diagram is None:
        diagram_source = "none"
    return WalkthroughChapter(
        id=plan.id,
        kind=plan.kind,
        title=plan.title,
        simple_text=draft.simple_text,
        technical_text=draft.technical_text,
        analogy=draft.analogy,
        diagram=diagram,
        diagram_source=diagram_source,
        steps=[
            WalkthroughStep(
                index=index,
                caption=step.caption,
                highlight_node_ids=step.highlight_node_ids,
                highlight_edge_ids=step.highlight_edge_ids,
                evidence_ids=step.evidence_ids,
            )
            for index, step in enumerate(draft.steps)
        ],
        takeaway=draft.takeaway,
        key_points=draft.key_points,
        glossary=[
            GlossaryTerm(term=item.term, definition=item.definition, origin=item.origin, evidence_ids=item.evidence_ids)
            for item in draft.glossary
        ],
        evidence_ids=draft.evidence_ids,
        source_block_ids=plan.source_block_ids,
        why_this_design=draft.why_this_design if keep_why else None,
        why_evidence_ids=draft.why_evidence_ids if keep_why else [],
        status=ChapterStatus.READY,
    )


def _cut_at_sentence(text: str, limit: int) -> str:
    clipped = text[:limit]
    end = max(clipped.rfind(". "), clipped.rfind("? "), clipped.rfind("! "))
    if end == -1 and clipped.rstrip().endswith((".", "?", "!")):
        return clipped.rstrip()
    return clipped[: end + 1] if end != -1 else clipped.rstrip()


def validate_chapter(chapter: WalkthroughChapter, available_ids: set[str]) -> ChapterValidation:
    errors: list[str] = []

    def known(ids: list[str], where: str) -> list[str]:
        kept = [item for item in dict.fromkeys(ids) if item in available_ids]
        unknown = [item for item in dict.fromkeys(ids) if item not in available_ids]
        if unknown:
            errors.append(f"{where} cited unknown evidence ids: {', '.join(unknown)}.")
        return kept

    evidence_ids = known(chapter.evidence_ids, "The chapter")
    if not evidence_ids:
        errors.append("The chapter cited no valid evidence ids.")
        return ChapterValidation(chapter=None, errors=errors, status=ValidatorStatus.REJECTED)

    simple_text = chapter.simple_text
    if len(simple_text) > MAX_SIMPLE_TEXT_CHARS:
        simple_text = _cut_at_sentence(simple_text, MAX_SIMPLE_TEXT_CHARS)
        errors.append(f"simple_text exceeded {MAX_SIMPLE_TEXT_CHARS} characters and was shortened.")

    diagram = chapter.diagram
    diagram_source = chapter.diagram_source
    steps: list[WalkthroughStep] = []
    if diagram is not None:
        node_ids = {node.id for node in diagram.nodes}
        edge_ids = {edge.id for edge in diagram.edges}
        for step in chapter.steps:
            label = f"Step {step.index + 1}"
            if len(step.caption.split()) > MAX_CAPTION_WORDS:
                errors.append(f"{label} caption is longer than {MAX_CAPTION_WORDS} words; it was removed.")
                continue
            missing = [item for item in step.highlight_node_ids if item not in node_ids]
            missing += [item for item in step.highlight_edge_ids if item not in edge_ids]
            if missing:
                errors.append(f"{label} highlights ids not in the diagram: {', '.join(missing)}; it was removed.")
                continue
            step_evidence = [item for item in dict.fromkeys(step.evidence_ids) if item in available_ids]
            if not step_evidence:
                errors.append(f"{label} cites no valid evidence id; it was removed.")
                continue
            steps.append(step.model_copy(update={"evidence_ids": step_evidence}))
        if len(steps) > MAX_STEPS:
            steps = steps[:MAX_STEPS]
            errors.append(f"Only the first {MAX_STEPS} steps were kept.")
        if len(steps) < MIN_STEPS_FOR_DIAGRAM:
            errors.append("Fewer than 2 valid steps remained; the diagram was removed.")
            diagram, diagram_source, steps = None, "none", []
        steps = [step.model_copy(update={"index": index}) for index, step in enumerate(steps)]

    glossary: list[GlossaryTerm] = []
    for term in chapter.glossary:
        term_evidence = [item for item in dict.fromkeys(term.evidence_ids) if item in available_ids]
        if term.origin == GlossaryOrigin.PAPER and not term_evidence:
            errors.append(f"Glossary term '{term.term}' is marked from the paper but cites no valid evidence; it was removed.")
            continue
        glossary.append(term.model_copy(update={"evidence_ids": term_evidence}))
    if len(glossary) > MAX_GLOSSARY_TERMS:
        glossary = glossary[:MAX_GLOSSARY_TERMS]
        errors.append(f"Only the first {MAX_GLOSSARY_TERMS} glossary terms were kept.")

    # A "why" the paper does not back is dropped quietly; the chapter itself is fine without it.
    why = (chapter.why_this_design or "").strip()
    why_ids = [item for item in dict.fromkeys(chapter.why_evidence_ids) if item in available_ids]
    if not why or not why_ids:
        why, why_ids = "", []
    elif len(why) > MAX_WHY_CHARS:
        why = _cut_at_sentence(why, MAX_WHY_CHARS)

    status = ValidatorStatus.PASSED if not errors else ValidatorStatus.PARTIAL
    cleaned = chapter.model_copy(
        update={
            "simple_text": simple_text,
            "diagram": diagram,
            "diagram_source": diagram_source,
            "steps": steps,
            "glossary": glossary,
            "evidence_ids": evidence_ids,
            "why_this_design": why or None,
            "why_evidence_ids": why_ids,
            "validator_status": status,
        }
    )
    return ChapterValidation(chapter=cleaned, errors=errors, status=status)
