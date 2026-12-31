"""The human step: a readable sheet of claims with their sources, and approvals that an edit cancels."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from ..app.db.database import SQLDatabase
from ..app.models.verification import VerificationStatus
from ..app.models.walkthrough import ChapterWidget, GlossaryOrigin, WalkthroughChapter
from ..app.explain.claims import ClaimCheck, chapter_claims
from ..app.explain.excerpts import quoted_excerpt
from ..app.explain.writing import save_text
from .pipeline import ensure_same_document, load_checks, load_draft, load_evidence
from ..app.explain.sources import Sources, evidence_ids_in

_WIDGETS = TypeAdapter(dict[str, list[ChapterWidget]])


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hash: str
    by: str
    at: datetime


def load_widgets(slug: str, root: Path) -> dict[str, list[ChapterWidget]]:
    path = root / slug / "widgets.json"
    if not path.exists():
        return {}
    try:
        return _WIDGETS.validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise SystemExit(f"{path} is not valid: {exc}") from exc


def chapter_hash(chapter: WalkthroughChapter, widgets: list[ChapterWidget], checks: dict[str, ClaimCheck]) -> str:
    """Covers everything a reader will see and why it was accepted: text, widgets, verdicts and quotes."""

    verdicts = {claim.key: checks[claim.key].model_dump(mode="json") for claim in chapter_claims(chapter) if claim.key in checks}
    payload = [chapter.model_dump(mode="json"), [widget.model_dump(mode="json") for widget in widgets], verdicts]
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def load_approvals(slug: str, root: Path) -> dict[str, Approval]:
    path = root / slug / "approvals.json"
    if not path.exists():
        return {}
    return {key: Approval.model_validate(value) for key, value in json.loads(path.read_text(encoding="utf-8")).items()}


def _load_shown(slug: str, root: Path) -> dict[str, str]:
    path = root / slug / "review.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def approve(slug: str, chapter_id: str, reviewer: str, root: Path) -> None:
    draft = load_draft(slug, root)
    chapter = next((item for item in draft.chapters if item.id == chapter_id), None)
    if chapter is None:
        raise SystemExit(f"{slug} has no chapter called {chapter_id}.")
    if not reviewer.strip():
        raise SystemExit("Say who reviewed it: --by <name>")
    checks = load_checks(draft, root)
    current = chapter_hash(chapter, load_widgets(slug, root).get(chapter_id, []), checks)
    if _load_shown(slug, root).get(chapter_id) != current:
        raise SystemExit(f"{chapter_id} is not on the latest review sheet. Run: python -m backend.launch review {slug}, read it, then approve.")
    failing = [claim.text for claim in chapter_claims(chapter) if claim.key not in checks or checks[claim.key].status != VerificationStatus.SUPPORTED]
    if failing:
        raise SystemExit(f"{chapter_id} cannot be approved while these are not supported:\n- " + "\n- ".join(failing))
    approvals = load_approvals(slug, root)
    approvals[chapter_id] = Approval(hash=current, by=reviewer.strip(), at=datetime.now(timezone.utc))
    save_text(root / slug / "approvals.json", json.dumps({key: approvals[key].model_dump(mode="json") for key in sorted(approvals)}, indent=2))


def write_review(slug: str, database: SQLDatabase, root: Path) -> Path:
    paper, document_id, evidence = load_evidence(slug, database)
    draft = load_draft(slug, root)
    ensure_same_document(draft, document_id)
    checks, widgets, by_id = load_checks(draft, root), load_widgets(slug, root), {item.id: item for item in evidence}
    lines = [f"# Review: {paper.metadata.title}", "", "Edit draft.json, not this file. It is rebuilt every time.", ""]
    for chapter in draft.chapters:
        lines += [f"## {chapter.title} (`{chapter.id}`)", ""]
        for claim in chapter_claims(chapter):
            check = checks.get(claim.key)
            lines.append(f"- **{check.status.value if check else 'NOT CHECKED'}** ({claim.field}) {claim.text}")
            if check is None:
                continue
            if check.status.value != "SUPPORTED":
                lines.append(f"  - Why: {check.rationale}")
            for source in check.sources:
                item = by_id[source.evidence_id]
                lines.append(f"  - p.{item.page or '?'} `{item.id}`: {quoted_excerpt(item.source_text, source.quote)}")
        lines += ["", "### Check these yourself", "", "The checker does not cover them.", ""]
        if chapter.analogy:
            lines.append(f"- Analogy: {chapter.analogy}")
        lines += [
            f"- General definition: {term.term}: {term.definition}"
            for term in chapter.glossary if term.origin == GlossaryOrigin.GENERAL_KNOWLEDGE
        ]
        if chapter.diagram is not None:
            labels = {node.id: node.label for node in chapter.diagram.nodes}
            lines += [f"- Diagram box: {node.label}" + (f" ({node.description})" if node.description else "") for node in chapter.diagram.nodes]
            lines += [
                f"- Diagram arrow: {labels.get(edge.source, edge.source)} to {labels.get(edge.target, edge.target)}" + (f" ({edge.label})" if edge.label else "")
                for edge in chapter.diagram.edges
            ]
        for widget in widgets.get(chapter.id, []):
            lines.append(f"- Widget: `{widget.model_dump_json(exclude_none=True)}`")
            data = widget.model_dump(mode="json")
            unknown = [item for item in evidence_ids_in(data) if item not in by_id]
            if unknown:
                lines.append(f"  - UNKNOWN SOURCES: {', '.join(unknown)}")
                continue
            shown = Sources(by_id)
            shown.in_json(data, chapter.title)
            lines += [f"  - Readers will see p.{item['page'] or '?'}: {item['excerpt']}" for item in shown.items.values()]
        lines.append("")
    path = root / slug / "review.md"
    save_text(path, "\n".join(lines))
    hashes = {chapter.id: chapter_hash(chapter, widgets.get(chapter.id, []), checks) for chapter in draft.chapters}
    save_text(root / slug / "review.json", json.dumps(hashes, indent=2))
    return path
