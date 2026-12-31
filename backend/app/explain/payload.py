"""The JSON the page is drawn from. The public site and the app use the same shape."""

from __future__ import annotations

from typing import Any

from ..models.verification import VerificationStatus
from ..models.walkthrough import GlossaryOrigin, WalkthroughChapter
from .claims import Claim, ClaimCheck, ClaimField, field_claims, split_sentences
from .sources import Sources


def chapter_payload(chapter: WalkthroughChapter, widgets: list, checks: dict[str, ClaimCheck], sources: Sources) -> dict[str, Any]:
    fields = field_claims(chapter)

    def ids(claim: Claim) -> list[str]:
        return sources.for_check(checks[claim.key])

    def doubt(check: ClaimCheck) -> dict[str, Any]:
        """Only sentences that did not pass carry a status, so a fully supported page stays as it was."""

        return {} if check.status == VerificationStatus.SUPPORTED else {"status": check.status.value, "rationale": check.rationale}

    def shown(field: ClaimField) -> list[dict[str, Any]]:
        return [{"text": claim.text, "sourceIds": ids(claim), **doubt(checks[claim.key])} for claim in fields[field]]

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

    def term_json(term) -> dict[str, Any]:
        if term.origin != GlossaryOrigin.PAPER:
            return {**term.model_dump(mode="json"), "evidence_ids": []}
        claim = next(paper_terms)
        return {**term.model_dump(mode="json"), "evidence_ids": ids(claim), **doubt(checks[claim.key])}

    return {
        "id": chapter.id,
        "kind": chapter.kind.value,
        "title": chapter.title,
        "simple": passage("simple", chapter.simple_text),
        "technical": passage("technical", chapter.technical_text),
        "takeaway": next(iter(shown("takeaway")), {"text": "", "sourceIds": []}),
        "keyPoints": shown("key_point"),
        "analogy": chapter.analogy,
        "diagram": sources.in_json(diagram, chapter.title),
        "steps": [
            {**step.model_dump(mode="json"), "evidence_ids": ids(claim), **doubt(checks[claim.key])} for step, claim in zip(chapter.steps, fields["step"], strict=True)
        ],
        "glossary": [term_json(term) for term in chapter.glossary],
        "widgets": [sources.in_json(widget.model_dump(mode="json"), chapter.title) for widget in widgets],
    }
