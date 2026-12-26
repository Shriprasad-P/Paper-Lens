"""Deterministic chapter planning from an assembled InteractivePaper. No model call."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..models.interactive_paper import (
    BlockStatus,
    BlockType,
    InteractivePaper,
    InteractivePaperBlock,
    VisualDiagram,
)
from ..models.walkthrough import ChapterKind


class ChapterPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    kind: ChapterKind
    title: str
    source_block_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    diagram_source: Literal["block", "concept", "none"] = "none"
    diagram: VisualDiagram | None = None


_METHOD_TYPES = {BlockType.METHOD, BlockType.ARCHITECTURE, BlockType.WORKFLOW, BlockType.ALGORITHM}
_PROBLEM_TYPES = {BlockType.PROBLEM, BlockType.MOTIVATION, BlockType.BACKGROUND}
_EVIDENCE_TYPES = {
    BlockType.EXPERIMENT,
    BlockType.RESULT,
    BlockType.COMPARISON,
    BlockType.TABLE_EXPLANATION,
    BlockType.FIGURE_EXPLANATION,
    BlockType.DATASET,
}
_RESULT_TYPES = {BlockType.RESULT, BlockType.EXPERIMENT}
_LIMIT_TYPES = {BlockType.LIMITATION, BlockType.CONCLUSION}

_TITLES = {
    ChapterKind.BIG_PICTURE: "The big picture",
    ChapterKind.PROBLEM: "The problem",
    ChapterKind.INTUITION: "The core idea",
    ChapterKind.HOW_IT_WORKS: "How it works",
    ChapterKind.WHY_IT_WORKS: "Why it works",
    ChapterKind.EVIDENCE: "What they found",
    ChapterKind.LIMITS_TAKEAWAYS: "Limits and takeaways",
}


def _evidence(blocks: list[InteractivePaperBlock]) -> list[str]:
    seen: dict[str, None] = {}
    for block in blocks:
        for evidence_id in block.evidence_ids:
            seen.setdefault(evidence_id, None)
    return list(seen)


def plan_chapters(paper: InteractivePaper, *, max_chapters: int = 8) -> list[ChapterPlan]:
    blocks = [block for block in paper.blocks if block.status != BlockStatus.FAILED]

    def of(types: set[BlockType]) -> list[InteractivePaperBlock]:
        return [block for block in blocks if block.type in types]

    method_blocks = of(_METHOD_TYPES)
    result_blocks = of(_RESULT_TYPES)
    drafts: list[tuple[ChapterKind, str, list[InteractivePaperBlock], Literal["block", "concept", "none"], VisualDiagram | None]] = []

    drafts.append((ChapterKind.BIG_PICTURE, _TITLES[ChapterKind.BIG_PICTURE], of({BlockType.OVERVIEW}), "none", None))
    drafts.append((ChapterKind.PROBLEM, _TITLES[ChapterKind.PROBLEM], of(_PROBLEM_TYPES), "none", None))
    if method_blocks:
        drafts.append((ChapterKind.INTUITION, _TITLES[ChapterKind.INTUITION], method_blocks, "concept", None))
    for block in [b for b in method_blocks if b.visual is not None][:2]:
        drafts.append((ChapterKind.HOW_IT_WORKS, block.title, [block], "block", block.visual))
    if method_blocks and result_blocks:
        drafts.append((ChapterKind.WHY_IT_WORKS, _TITLES[ChapterKind.WHY_IT_WORKS], method_blocks + result_blocks, "none", None))
    evidence_blocks = of(_EVIDENCE_TYPES)
    first_visual = next((b.visual for b in evidence_blocks if b.visual is not None), None)
    drafts.append(
        (
            ChapterKind.EVIDENCE,
            _TITLES[ChapterKind.EVIDENCE],
            evidence_blocks,
            "block" if first_visual is not None else "none",
            first_visual,
        )
    )
    drafts.append((ChapterKind.LIMITS_TAKEAWAYS, _TITLES[ChapterKind.LIMITS_TAKEAWAYS], of(_LIMIT_TYPES), "none", None))

    kept = [item for item in drafts if item[2] and _evidence(item[2])]
    while len(kept) > max(max_chapters, 1):
        for index in range(len(kept) - 1, -1, -1):
            if kept[index][0] != ChapterKind.BIG_PICTURE:
                del kept[index]
                break
        else:
            break

    return [
        ChapterPlan(
            id=f"chapter_{index:02d}_{kind.value.lower()}",
            kind=kind,
            title=title,
            source_block_ids=[block.id for block in source],
            evidence_ids=_evidence(source),
            diagram_source=diagram_source,
            diagram=diagram,
        )
        for index, (kind, title, source, diagram_source, diagram) in enumerate(kept)
    ]
