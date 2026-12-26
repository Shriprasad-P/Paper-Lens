"""Non-blocking faithfulness badge for a chapter's simple text."""

from __future__ import annotations

import logging

from ..models.document import Evidence, StatementOrigin
from ..models.verification import VerificationStatus
from ..models.walkthrough import ChapterCheck, WalkthroughChapter
from ..verification.claims import VerifiableClaim
from ..verification.service import _cache_key, _evidence_hash, _hash_payload
from ..verification.verifier import FaithfulnessVerifier

logger = logging.getLogger("paperlens.walkthrough")

_FAILED = ChapterCheck(status=VerificationStatus.UNVERIFIED, rationale="The check could not be completed.")


def build_claim(
    chapter: WalkthroughChapter, *, paper_id: str, document_id: str, document_hash: str | None
) -> VerifiableClaim:
    return VerifiableClaim(
        paper_id=paper_id,
        document_id=document_id,
        document_hash=document_hash,
        claim_id=chapter.id,
        kind="WALKTHROUGH_CHAPTER",
        statement=chapter.simple_text,
        origin=StatementOrigin.MODEL_INFERRED,
        evidence_ids=list(chapter.evidence_ids),
    )


def build_why_claim(
    chapter: WalkthroughChapter, *, paper_id: str, document_id: str, document_hash: str | None
) -> VerifiableClaim:
    """The authors' stated reason, checked against the evidence the note itself cites."""

    return VerifiableClaim(
        paper_id=paper_id,
        document_id=document_id,
        document_hash=document_hash,
        claim_id=f"{chapter.id}:why",
        kind="WALKTHROUGH_WHY",
        statement=chapter.why_this_design or "",
        origin=StatementOrigin.MODEL_INFERRED,
        evidence_ids=list(chapter.why_evidence_ids),
    )


async def _verify(
    claim: VerifiableClaim,
    *,
    verifier: FaithfulnessVerifier,
    evidence: dict[str, Evidence],
    owner_id: str,
    document_hash: str | None,
    provider_name: str,
    model_name: str,
) -> ChapterCheck:
    try:
        linked = [evidence[item] for item in claim.evidence_ids if item in evidence]
        claim_hash = _hash_payload(claim.model_dump(mode="json"))
        evidence_hash = _evidence_hash(claim.evidence_ids, evidence)
        cache_key = _cache_key(
            owner_id, document_hash, claim_hash, evidence_hash, provider_name, model_name,
            verifier.PROMPT_VERSION, verifier.SCHEMA_VERSION,
        )
        result = await verifier.verify_claim(
            claim, linked, claim_hash=claim_hash, evidence_hash=evidence_hash, cache_key=cache_key
        )
        return ChapterCheck(status=result.status, rationale=result.rationale)
    except Exception:  # noqa: BLE001 - a check must never raise into the run
        logger.warning("Walkthrough check failed", exc_info=True)
        return _FAILED


async def check_why(
    chapter: WalkthroughChapter,
    *,
    verifier: FaithfulnessVerifier,
    evidence: dict[str, Evidence],
    paper_id: str,
    document_id: str,
    document_hash: str | None,
    owner_id: str,
    provider_name: str,
    model_name: str,
) -> ChapterCheck:
    """Verify the "why they built it this way" note against its own evidence. Never raises."""

    try:
        claim = build_why_claim(chapter, paper_id=paper_id, document_id=document_id, document_hash=document_hash)
    except Exception:  # noqa: BLE001
        logger.warning("Walkthrough why claim could not be built", exc_info=True)
        return _FAILED
    return await _verify(
        claim, verifier=verifier, evidence=evidence, owner_id=owner_id, document_hash=document_hash,
        provider_name=provider_name, model_name=model_name,
    )


async def check_chapter(
    chapter: WalkthroughChapter,
    *,
    verifier: FaithfulnessVerifier,
    evidence: dict[str, Evidence],
    paper_id: str,
    document_id: str,
    document_hash: str | None,
    owner_id: str,
    provider_name: str,
    model_name: str,
) -> ChapterCheck:
    """Verify the chapter's simple text against its evidence. Never raises."""

    try:
        claim = build_claim(chapter, paper_id=paper_id, document_id=document_id, document_hash=document_hash)
        linked = [evidence[item] for item in claim.evidence_ids if item in evidence]
        claim_hash = _hash_payload(claim.model_dump(mode="json"))
        evidence_hash = _evidence_hash(claim.evidence_ids, evidence)
        cache_key = _cache_key(
            owner_id, document_hash, claim_hash, evidence_hash, provider_name, model_name,
            verifier.PROMPT_VERSION, verifier.SCHEMA_VERSION,
        )
        result = await verifier.verify_claim(
            claim, linked, claim_hash=claim_hash, evidence_hash=evidence_hash, cache_key=cache_key
        )
        return ChapterCheck(status=result.status, rationale=result.rationale)
    except Exception:  # noqa: BLE001 - the badge is advisory and must never fail a chapter
        logger.warning("Walkthrough chapter check failed", exc_info=True)
        return _FAILED
