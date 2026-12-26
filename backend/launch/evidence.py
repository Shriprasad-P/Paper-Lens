"""Choose what the launch writer and checker read: the paper itself, not its front matter or bibliography."""

from __future__ import annotations

from ..app.models.document import Evidence, EvidenceType
from ..app.models.walkthrough import ChapterKind
from ..app.walkthrough.planner import _TITLES, ChapterPlan

MIN_PARAGRAPH_CHARS = 40
_CONCEPT_KINDS = {ChapterKind.INTUITION, ChapterKind.HOW_IT_WORKS}


def _useful(item: Evidence) -> bool:
    if item.evidence_type == EvidenceType.REFERENCE:
        return False
    if item.evidence_type == EvidenceType.PARAGRAPH:
        return len(item.source_text.strip()) >= MIN_PARAGRAPH_CHARS and "@" not in item.source_text
    return bool(item.source_text.strip())


def select_evidence(evidence: list[Evidence]) -> list[Evidence]:
    return [item for item in evidence if _useful(item)]


def launch_plans(evidence_ids: list[str]) -> list[ChapterPlan]:
    """The same seven chapters for every paper, each allowed to draw on the whole paper."""

    return [
        ChapterPlan(
            id=f"chapter_{index:02d}_{kind.value.lower()}",
            kind=kind,
            title=_TITLES[kind],
            evidence_ids=list(evidence_ids),
            diagram_source="concept" if kind in _CONCEPT_KINDS else "none",
        )
        for index, kind in enumerate(ChapterKind)
    ]
