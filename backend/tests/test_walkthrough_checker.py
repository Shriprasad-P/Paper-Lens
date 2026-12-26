import unittest

from backend.app.ai.provider import AIProvider, AIProviderError
from backend.app.core.config import Settings
from backend.app.models.document import Evidence, EvidenceType, StatementOrigin
from backend.app.models.verification import VerificationOutput, VerificationStatus
from backend.app.models.walkthrough import ChapterKind, ChapterStatus, WalkthroughChapter
from backend.app.verification.verifier import FaithfulnessVerifier
from backend.app.walkthrough import checker
from backend.app.walkthrough.checker import check_chapter, check_why


class VerifierProvider(AIProvider):
    model = "verifier-model"

    def __init__(self, result) -> None:
        self.result = result
        self.prompts: list[str] = []

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    async def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


EVIDENCE = {
    "ev_0001": Evidence(
        id="ev_0001", paper_id="p", document_id="d", evidence_type=EvidenceType.PARAGRAPH,
        source_text="We encode inputs and decode outputs.", page=1,
    )
}


def _chapter(**overrides) -> WalkthroughChapter:
    data = dict(
        id="chapter_03_how_it_works",
        kind=ChapterKind.HOW_IT_WORKS,
        title="How it works",
        simple_text="It reads the input and writes the output.",
        technical_text="Encoder-decoder.",
        takeaway="Read, then write.",
        evidence_ids=["ev_0001"],
        status=ChapterStatus.READY,
    )
    data.update(overrides)
    return WalkthroughChapter(**data)


async def _check(provider, chapter=None, evidence=EVIDENCE):
    verifier = FaithfulnessVerifier(provider, settings=Settings(ai_provider="mock", ai_model="verifier-model"))
    return await check_chapter(
        chapter or _chapter(),
        verifier=verifier,
        evidence=evidence,
        paper_id="p",
        document_id="d",
        document_hash="hash",
        owner_id="user_1",
        provider_name="mock",
        model_name="verifier-model",
    )


class CheckerTests(unittest.IsolatedAsyncioTestCase):
    async def test_supported_chapter_gets_supported_badge(self) -> None:
        provider = VerifierProvider(VerificationOutput(status=VerificationStatus.SUPPORTED, rationale="Matches the text.", confidence=0.9))
        check = await _check(provider)
        self.assertEqual(check.status, VerificationStatus.SUPPORTED)
        self.assertEqual(check.rationale, "Matches the text.")
        self.assertIn("It reads the input and writes the output.", provider.prompts[0])

    async def test_provider_failure_becomes_unverified(self) -> None:
        provider = VerifierProvider(AIProviderError("The AI provider request timed out.", code="TIMEOUT"))
        check = await _check(provider)
        self.assertEqual(check.status, VerificationStatus.UNVERIFIED)

    async def test_verifier_exception_never_raises(self) -> None:
        class ExplodingVerifier(FaithfulnessVerifier):
            async def verify_claim(self, *args, **kwargs):
                raise RuntimeError("boom")

        verifier = ExplodingVerifier(VerifierProvider(None), settings=Settings(ai_provider="mock", ai_model="m"))
        check = await check_chapter(
            _chapter(), verifier=verifier, evidence=EVIDENCE, paper_id="p", document_id="d",
            document_hash="hash", owner_id="u", provider_name="mock", model_name="m",
        )
        self.assertEqual(check.status, VerificationStatus.UNVERIFIED)
        self.assertEqual(check.rationale, "The check could not be completed.")

    async def test_missing_evidence_is_unverified_without_calling_provider(self) -> None:
        provider = VerifierProvider(VerificationOutput(status=VerificationStatus.SUPPORTED, rationale="x"))
        check = await _check(provider, evidence={})
        self.assertEqual(check.status, VerificationStatus.UNVERIFIED)
        self.assertEqual(provider.prompts, [])

    async def test_claim_uses_chapter_id_and_model_inferred_origin(self) -> None:
        claim = checker.build_claim(
            _chapter(), paper_id="p", document_id="d", document_hash="hash"
        )
        self.assertEqual(claim.claim_id, "chapter_03_how_it_works")
        self.assertEqual(claim.kind, "WALKTHROUGH_CHAPTER")
        self.assertEqual(claim.origin, StatementOrigin.MODEL_INFERRED)
        self.assertEqual(claim.statement, "It reads the input and writes the output.")
        self.assertEqual(claim.evidence_ids, ["ev_0001"])


if __name__ == "__main__":
    unittest.main()


class WhyCheckTests(unittest.IsolatedAsyncioTestCase):
    WHY = "The authors dropped recurrence so every word is processed at once."

    def _chapter_with_why(self) -> WalkthroughChapter:
        return _chapter(why_this_design=self.WHY, why_evidence_ids=["ev_0001"])

    async def _why(self, provider, chapter=None, evidence=EVIDENCE):
        verifier = FaithfulnessVerifier(provider, settings=Settings(ai_provider="mock", ai_model="verifier-model"))
        return await check_why(
            chapter or self._chapter_with_why(), verifier=verifier, evidence=evidence, paper_id="p", document_id="d",
            document_hash="hash", owner_id="user_1", provider_name="mock", model_name="verifier-model",
        )

    async def test_why_statement_and_its_own_evidence_are_what_gets_checked(self) -> None:
        provider = VerifierProvider(VerificationOutput(status=VerificationStatus.SUPPORTED, rationale="Stated.", confidence=0.9))
        check = await self._why(provider)
        self.assertEqual(check.status, VerificationStatus.SUPPORTED)
        self.assertIn(self.WHY, provider.prompts[0])
        self.assertNotIn("It reads the input and writes the output.", provider.prompts[0])

    async def test_unsupported_why_is_reported_unsupported(self) -> None:
        provider = VerifierProvider(VerificationOutput(status=VerificationStatus.UNSUPPORTED, rationale="No such reason.", confidence=0.9))
        self.assertEqual((await self._why(provider)).status, VerificationStatus.UNSUPPORTED)

    async def test_provider_failure_is_unverified_and_never_raises(self) -> None:
        provider = VerifierProvider(AIProviderError("The AI provider request timed out.", code="TIMEOUT"))
        self.assertEqual((await self._why(provider)).status, VerificationStatus.UNVERIFIED)
