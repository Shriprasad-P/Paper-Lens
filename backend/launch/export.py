"""The publishing gate: only fully supported, approved papers become site data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..app.db.database import SQLDatabase
from ..app.models.verification import VerificationStatus
from ..app.models.walkthrough import ChapterKind, GlossaryOrigin, WalkthroughChapter
from .claims import Claim, ClaimCheck, ClaimField, chapter_claims, field_claims, split_sentences
from .quotes import locate
from .pipeline import PAPERS, _save, ensure_same_document, load_checks, load_draft, load_evidence
from .review import chapter_hash, load_approvals, load_widgets
from .sources import Sources, evidence_ids_in


class ExportBlocked(Exception):
    def __init__(self, reasons: list[str]) -> None:
        super().__init__("\n".join(reasons))
        self.reasons = reasons


def _blockers(chapters, checks, approvals, widgets, evidence) -> list[str]:
    reasons: list[str] = []
    written = {chapter.kind for chapter in chapters}
    reasons += [f"The {kind.value} chapter has not been written." for kind in ChapterKind if kind not in written]
    known = {chapter.id for chapter in chapters}
    reasons += [f"widgets.json names {chapter_id}, which is not a chapter." for chapter_id in widgets if chapter_id not in known]
    for chapter in chapters:
        for name in ("simple_text", "technical_text", "takeaway"):
            if not getattr(chapter, name).strip():
                reasons.append(f"{chapter.id}: {name} is empty.")
        for claim in chapter_claims(chapter):
            check = checks.get(claim.key)
            if check is None:
                reasons.append(f'{chapter.id}: not checked yet: "{claim.text}"')
            elif check.status != VerificationStatus.SUPPORTED:
                reasons.append(f'{chapter.id}: {check.status.value}: "{claim.text}"')
            elif not check.sources or any(
                item.evidence_id not in evidence or locate(evidence[item.evidence_id].source_text, item.quote) is None for item in check.sources
            ):
                reasons.append(f'{chapter.id}: no usable source: "{claim.text}"')
        for widget in widgets.get(chapter.id, []):
            if widget.kind == "figure_viewer":
                reasons.append(f"{chapter.id}: figure_viewer shows the paper's own figure, which the site must not publish.")
            unknown = [item for item in evidence_ids_in(widget.model_dump(mode="json")) if item not in evidence]
            if unknown:
                reasons.append(f"{chapter.id}: a {widget.kind} cites unknown sources: {', '.join(unknown)}")
        if chapter.diagram is not None:
            unknown = [item for item in evidence_ids_in(chapter.diagram.model_dump(mode="json")) if item not in evidence]
            if unknown:
                reasons.append(f"{chapter.id}: the diagram cites unknown sources: {', '.join(unknown)}")
        approval = approvals.get(chapter.id)
        if approval is None:
            reasons.append(f"{chapter.id}: not approved yet.")
        elif approval.hash != chapter_hash(chapter, widgets.get(chapter.id, []), checks):
            reasons.append(f"{chapter.id}: changed after it was approved. Review it again.")
    return reasons


def _chapter_json(chapter: WalkthroughChapter, widgets: list, checks: dict[str, ClaimCheck], sources: Sources) -> dict[str, Any]:
    fields = field_claims(chapter)

    def ids(claim: Claim) -> list[str]:
        return sources.for_check(checks[claim.key])

    def shown(field: ClaimField) -> list[dict[str, Any]]:
        return [{"text": claim.text, "sourceIds": ids(claim)} for claim in fields[field]]

    def passage(field: ClaimField, text: str) -> list[dict[str, Any]]:
        sentences = shown(field)
        paragraphs = [split_sentences(part) for part in text.split("\n\n") if part.strip()]
        # Mark breaks only if the paragraphs divide into exactly the sentences that were checked.
        if [item for part in paragraphs for item in part] == [item["text"] for item in sentences]:
            start = 0
            for part in paragraphs[:-1]:
                start += len(part)
                sentences[start]["startsParagraph"] = True
        return sentences

    diagram = chapter.diagram.model_dump(mode="json") if chapter.diagram is not None else None
    paper_terms = iter(fields["glossary"])
    return {
        "id": chapter.id,
        "kind": chapter.kind.value,
        "title": chapter.title,
        "simple": passage("simple", chapter.simple_text),
        "technical": passage("technical", chapter.technical_text),
        "takeaway": shown("takeaway")[0],
        "keyPoints": shown("key_point"),
        "analogy": chapter.analogy,
        "diagram": sources.in_json(diagram, chapter.title),
        "steps": [
            {**step.model_dump(mode="json"), "evidence_ids": ids(claim)} for step, claim in zip(chapter.steps, fields["step"], strict=True)
        ],
        "glossary": [
            {**term.model_dump(mode="json"), "evidence_ids": ids(next(paper_terms)) if term.origin == GlossaryOrigin.PAPER else []}
            for term in chapter.glossary
        ],
        "widgets": [sources.in_json(widget.model_dump(mode="json"), chapter.title) for widget in widgets],
    }


def export_paper(slug: str, database: SQLDatabase, root: Path, out: Path) -> Path:
    paper, document_id, evidence = load_evidence(slug, database)
    draft = load_draft(slug, root)
    ensure_same_document(draft, document_id)
    checks, approvals, widgets = load_checks(draft, root), load_approvals(slug, root), load_widgets(slug, root)
    by_id = {item.id: item for item in evidence}
    reasons = _blockers(draft.chapters, checks, approvals, widgets, by_id)
    if reasons:
        raise ExportBlocked(reasons)
    sources = Sources(by_id)
    chapters = [_chapter_json(chapter, widgets.get(chapter.id, []), checks, sources) for chapter in draft.chapters]
    used = [approvals[chapter.id] for chapter in draft.chapters]
    payload = {
        "slug": slug,
        "arxivId": PAPERS[slug],
        "arxivUrl": f"https://arxiv.org/abs/{PAPERS[slug]}",
        "title": paper.metadata.title,
        "authors": paper.metadata.authors,
        "writerModel": draft.writer_model,
        "checkerModel": draft.checker_model,
        "reviewedBy": ", ".join(dict.fromkeys(approval.by for approval in used)),
        "reviewedAt": max(approval.at for approval in used).date().isoformat(),
        "chapters": chapters,
        "sources": sources.items,
    }
    _save(out, json.dumps(payload, indent=2, ensure_ascii=False))
    return out
