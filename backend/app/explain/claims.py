"""Turn a chapter into checkable claims and judge every one of them against the paper."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..ai.provider import AIProvider
from ..models.document import Evidence
from ..models.verification import VerificationStatus
from ..models.walkthrough import GlossaryOrigin, WalkthroughChapter
from .quotes import locate

ClaimField = Literal["simple", "technical", "takeaway", "key_point", "step", "glossary", "own"]

_QUOTED = {VerificationStatus.PARTIALLY_SUPPORTED, VerificationStatus.CONTRADICTORY}
_PROMPT = Path(__file__).parents[1] / "prompts" / "launch_claim_check.md"
_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[\"'“‘(\[]?[A-Z0-9])")
_ABBREVIATION = re.compile(
    r"(?:\b(?i:et al|e\.g|i\.e|etc|cf|vs|approx|resp|w\.r\.t|figs?|eqs?|eqns?|refs?|algs?|secs?|tabs?|dr|prof)|\bNo|\b[A-Z])\.$"
)


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    field: ClaimField
    text: str
    context: str


class SourceQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str
    quote: str


class ClaimCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str
    status: VerificationStatus
    rationale: str
    sources: list[SourceQuote] = Field(default_factory=list)


class _Verdict(BaseModel):
    key: str
    status: VerificationStatus
    rationale: str = ""
    sources: list[SourceQuote] = Field(default_factory=list)


class _Verdicts(BaseModel):
    verdicts: list[_Verdict]


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for part in _BOUNDARY.split(text.strip()):
        if sentences and _ABBREVIATION.search(sentences[-1]):
            sentences[-1] = f"{sentences[-1]} {part}"
        elif part:
            sentences.append(part)
    return sentences


def field_claims(chapter: WalkthroughChapter) -> dict[ClaimField, list[Claim]]:
    """Every statement about the paper, in page order. Analogies and general background are for the human reviewer.

    A claim's key covers the passage around it, because "It is faster" changes meaning with the sentence before it.
    """

    def claims(field: ClaimField, texts: list[str], context: str | None = None) -> list[Claim]:
        made = []
        for text in texts:
            around = text if context is None else context
            digest = hashlib.sha256("\x00".join((chapter.id, around, text)).encode("utf-8")).hexdigest()[:16]
            made.append(Claim(key=f"{field}:{digest}", field=field, text=text, context=around))
        return made

    points, captions = list(chapter.key_points), [step.caption for step in chapter.steps]
    return {
        "simple": claims("simple", split_sentences(chapter.simple_text), chapter.simple_text),
        "technical": claims("technical", split_sentences(chapter.technical_text), chapter.technical_text),
        "takeaway": claims("takeaway", [chapter.takeaway] if chapter.takeaway.strip() else []),
        "key_point": claims("key_point", points, "\n".join(points)),
        "step": claims("step", captions, "\n".join(captions)),
        "glossary": claims(
            "glossary", [f"{term.term}: {term.definition}" for term in chapter.glossary if term.origin == GlossaryOrigin.PAPER]
        ),
    }


def own_claims(text: str) -> list[Claim]:
    """What a reader typed, one claim per line or sentence."""

    sentences = [sentence for line in text.splitlines() if line.strip() for sentence in split_sentences(line)]
    context = "\n".join(sentences)
    return [
        Claim(key=f"own:{hashlib.sha256(chr(0).join((context, item)).encode('utf-8')).hexdigest()[:16]}", field="own", text=item, context=context if len(sentences) > 1 else item)
        for item in dict.fromkeys(sentences)
    ]


def chapter_claims(chapter: WalkthroughChapter) -> list[Claim]:
    return list({claim.key: claim for claims in field_claims(chapter).values() for claim in claims}.values())


def _settle(claim: Claim, verdicts: list[_Verdict], evidence: dict[str, Evidence]) -> ClaimCheck:
    def unverified(reason: str) -> ClaimCheck:
        return ClaimCheck(key=claim.key, status=VerificationStatus.UNVERIFIED, rationale=reason)

    if not verdicts:
        return unverified("The checker did not return a verdict for this claim.")
    if len(verdicts) > 1:
        return unverified("The checker returned more than one verdict for this claim.")
    verdict = verdicts[0]
    if verdict.status != VerificationStatus.SUPPORTED:
        # Show the reader the passage that disagrees, but only words that really are in the paper.
        shown = {} if verdict.status not in _QUOTED else {
            source.evidence_id: source for source in verdict.sources
            if source.evidence_id in evidence and locate(evidence[source.evidence_id].source_text, source.quote) is not None
        }
        return ClaimCheck(key=claim.key, status=verdict.status, rationale=verdict.rationale, sources=list(shown.values()))
    if not verdict.sources:
        return unverified("The checker named no source for this claim.")
    for source in verdict.sources:
        if source.evidence_id not in evidence:
            return unverified(f"The checker cited a source that does not exist: {source.evidence_id}.")
        if locate(evidence[source.evidence_id].source_text, source.quote) is None:
            return unverified(f"The checker's quote is not in {source.evidence_id}.")
    sources = list({source.evidence_id: source for source in reversed(verdict.sources)}.values())[::-1]
    return ClaimCheck(key=claim.key, status=verdict.status, rationale=verdict.rationale, sources=sources)


async def _ask(provider: AIProvider, claims: list[Claim], evidence: dict[str, Evidence]) -> dict[str, ClaimCheck]:
    labelled = {f"c{index}": claim for index, claim in enumerate(claims, start=1)}
    claim_payload = [
        {"key": label, "claim": claim.text, **({"passage": claim.context} if claim.context != claim.text else {})}
        for label, claim in labelled.items()
    ]
    evidence_payload = [{"id": item.id, "page": item.page, "text": item.source_text} for item in evidence.values()]
    prompt = (
        f"{_PROMPT.read_text(encoding='utf-8')}"
        f"\n\nCLAIMS JSON\n{json.dumps(claim_payload, ensure_ascii=False)}"
        f"\n\nSOURCE EVIDENCE JSON\n{json.dumps(evidence_payload, ensure_ascii=False)}"
    )
    reply = await provider.generate_structured(prompt, _Verdicts)
    by_label: dict[str, list[_Verdict]] = defaultdict(list)
    for verdict in reply.verdicts:
        by_label[verdict.key].append(verdict)
    return {claim.key: _settle(claim, by_label[label], evidence) for label, claim in labelled.items()}


async def check_claims(provider: AIProvider, claims: list[Claim], evidence: list[Evidence]) -> dict[str, ClaimCheck]:
    """Judge all claims in one request, asking once more about any without a usable verdict.

    Provider errors propagate; they are never recorded as verdicts.
    """

    if not claims:
        return {}
    by_id = {item.id: item for item in evidence}
    checks = await _ask(provider, claims, by_id)
    unclear = [claim for claim in claims if checks[claim.key].status == VerificationStatus.UNVERIFIED]
    if unclear:
        checks.update(await _ask(provider, unclear, by_id))
    return checks
