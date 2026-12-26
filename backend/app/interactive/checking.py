"""Check one model-written sentence against only the evidence it cites."""

from __future__ import annotations

import logging

from ..models.document import Evidence, StatementOrigin
from ..models.verification import VerificationStatus
from ..verification.claims import VerifiableClaim
from ..verification.service import _cache_key, _evidence_hash, _hash_payload
from ..verification.verifier import FaithfulnessVerifier

logger = logging.getLogger("paperlens.interactive")


async def check_statement(
    verifier: FaithfulnessVerifier,
    *,
    claim_id: str,
    kind: str,
    statement: str,
    evidence_ids: list[str],
    evidence_by_id: dict[str, Evidence],
    paper_id: str,
    document_id: str,
    document_hash: str | None,
    owner_id: str,
    provider_name: str,
    model_name: str,
) -> VerificationStatus:
    """Return the faithfulness verdict, or UNVERIFIED when no verdict could be reached."""

    try:
        claim = VerifiableClaim(
            paper_id=paper_id,
            document_id=document_id,
            document_hash=document_hash,
            claim_id=claim_id,
            kind=kind,
            statement=statement,
            origin=StatementOrigin.MODEL_INFERRED,
            evidence_ids=list(evidence_ids),
        )
        linked = [evidence_by_id[item] for item in claim.evidence_ids if item in evidence_by_id]
        claim_hash = _hash_payload(claim.model_dump(mode="json"))
        evidence_hash = _evidence_hash(claim.evidence_ids, evidence_by_id)
        cache_key = _cache_key(
            owner_id, document_hash, claim_hash, evidence_hash, provider_name, model_name,
            verifier.PROMPT_VERSION, verifier.SCHEMA_VERSION,
        )
        result = await verifier.verify_claim(
            claim, linked, claim_hash=claim_hash, evidence_hash=evidence_hash, cache_key=cache_key
        )
        return result.status
    except Exception:  # noqa: BLE001 - a check must never break generation
        logger.warning("Interactive-paper check failed", exc_info=True)
        return VerificationStatus.UNVERIFIED


def rejects_text(status: VerificationStatus) -> bool:
    """Text the verifier found unsupported or contradicted is never shown as an explanation."""

    return status in {VerificationStatus.UNSUPPORTED, VerificationStatus.CONTRADICTORY}
