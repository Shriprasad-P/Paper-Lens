"""The publishing gate: only fully supported, approved papers become site data."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..app.db.database import SQLDatabase
from ..app.models.verification import VerificationStatus
from ..app.models.walkthrough import ChapterKind
from ..app.explain.claims import chapter_claims
from ..app.explain.quotes import locate
from ..app.explain.payload import chapter_payload
from ..app.explain.writing import save_text
from .pipeline import PAPERS, ensure_same_document, load_checks, load_draft, load_evidence
from .review import Approval, chapter_hash, load_approvals, load_widgets
from ..app.explain.sources import Sources, evidence_ids_in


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


def _payload(slug: str, database: SQLDatabase, root: Path, *, approved: bool) -> dict[str, Any]:
    paper, document_id, evidence = load_evidence(slug, database)
    draft = load_draft(slug, root)
    ensure_same_document(draft, document_id)
    checks, approvals, widgets = load_checks(draft, root), load_approvals(slug, root), load_widgets(slug, root)
    by_id = {item.id: item for item in evidence}
    if not approved:
        # Everything but the human approvals still has to hold, and the page then names no reviewer.
        approvals = {
            chapter.id: Approval(hash=chapter_hash(chapter, widgets.get(chapter.id, []), checks), by="", at=datetime.now(timezone.utc))
            for chapter in draft.chapters
        }
    reasons = _blockers(draft.chapters, checks, approvals, widgets, by_id)
    if reasons:
        raise ExportBlocked(reasons)
    sources = Sources(by_id)
    chapters = [chapter_payload(chapter, widgets.get(chapter.id, []), checks, sources) for chapter in draft.chapters]
    used = [approvals[chapter.id] for chapter in draft.chapters]
    return {
        "slug": slug,
        "arxivId": PAPERS[slug],
        "arxivUrl": f"https://arxiv.org/abs/{PAPERS[slug]}",
        "title": paper.metadata.title,
        "authors": paper.metadata.authors,
        "writerModel": draft.writer_model,
        "checkerModel": draft.checker_model,
        "reviewedBy": ", ".join(dict.fromkeys(approval.by for approval in used)),
        "reviewedAt": max(approval.at for approval in used).date().isoformat() if approved else "",
        "chapters": chapters,
        "sources": sources.items,
    }


def export_paper(slug: str, database: SQLDatabase, root: Path, out: Path) -> Path:
    save_text(out, json.dumps(_payload(slug, database, root, approved=True), indent=2, ensure_ascii=False))
    return out


def export_example(slug: str, database: SQLDatabase, root: Path, out: Path) -> Path:
    """The page the app shows on first use. It names a reviewer only once every chapter is approved."""

    try:
        payload = _payload(slug, database, root, approved=True)
    except ExportBlocked:
        payload = _payload(slug, database, root, approved=False)
    save_text(out, json.dumps(payload, ensure_ascii=False))
    return out
