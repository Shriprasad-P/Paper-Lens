import unittest
from types import SimpleNamespace

from backend.app.ai.provider import AIProvider, AIProviderError
from backend.app.models.document import Evidence, EvidenceType
from backend.app.models.verification import VerificationStatus
from backend.app.models.walkthrough import (
    ChapterKind,
    GlossaryOrigin,
    GlossaryTerm,
    WalkthroughChapter,
    WalkthroughStep,
)
from backend.app.explain.claims import Claim, _settle, _Verdict, chapter_claims, check_claims, split_sentences

ANALOGY = "Like a librarian with a torch."
GENERAL_DEFINITION = "A program that learns from examples."


def full_chapter() -> WalkthroughChapter:
    return WalkthroughChapter(
        id="chapter_00_big_picture",
        kind=ChapterKind.BIG_PICTURE,
        title="The big picture",
        simple_text="It reads everything at once. That is faster.",
        technical_text="It relies on self-attention.",
        analogy=ANALOGY,
        takeaway="Attention is enough.",
        key_points=["No recurrence."],
        steps=[WalkthroughStep(index=0, caption="Compare the words.", evidence_ids=["e1"])],
        glossary=[
            GlossaryTerm(term="self-attention", definition="Relates positions of one sequence.", origin=GlossaryOrigin.PAPER, evidence_ids=["e1"]),
            GlossaryTerm(term="model", definition=GENERAL_DEFINITION, origin=GlossaryOrigin.GENERAL_KNOWLEDGE),
        ],
        evidence_ids=["e1"],
    )


def evidence() -> list[Evidence]:
    return [
        Evidence(id=i, paper_id="p", document_id="d", evidence_type=EvidenceType.PARAGRAPH, source_text=f"Source text {i}.", page=1)
        for i in ("e1", "e2")
    ]


class ReplyProvider(AIProvider):
    """Builds a reply from the keys the prompt lists: c1, c2, ..."""

    model = "reply"

    def __init__(self, verdicts) -> None:
        self.verdicts = verdicts
        self.prompts: list[str] = []

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    async def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        if isinstance(self.verdicts, Exception):
            raise self.verdicts
        return schema.model_validate({"verdicts": self.verdicts})


def verdict(key, status="SUPPORTED", ids=("e1",), quote=None):
    return {"key": key, "status": status, "rationale": "r", "sources": [{"evidence_id": i, "quote": quote or f"Source text {i}"} for i in ids]}


class SplitTests(unittest.TestCase):
    def test_sentences_survive_abbreviations_and_decimals(self) -> None:
        text = "Vaswani et al. used dropout of 0.1 here. It helped, e.g. on German. Did it scale? Yes."
        self.assertEqual(split_sentences(text), [
            "Vaswani et al. used dropout of 0.1 here.", "It helped, e.g. on German.", "Did it scale?", "Yes."])

    def test_abbreviation_before_a_capital_or_number(self) -> None:
        text = "See Fig. 2 and Eq. 1. Work by Vaswani et al. Shows this, i.e. BLEU rises."
        self.assertEqual(split_sentences(text), ["See Fig. 2 and Eq. 1.", "Work by Vaswani et al. Shows this, i.e. BLEU rises."])

    def test_more_abbreviations(self) -> None:
        for text in ("E.g. BLEU rises.", "See Eqn. 3 and Alg. 1 here.", "Taken w.r.t. Q and resp. K.", "As in Refs. 4 and 5."):
            self.assertEqual(split_sentences(text), [text])

    def test_nothing_is_lost(self) -> None:
        text = "One. Two!  Three?\nFour without a stop"
        self.assertEqual(" ".join(split_sentences(text)), "One. Two! Three? Four without a stop")
        self.assertEqual(split_sentences("  "), [])


class ClaimTests(unittest.TestCase):
    def test_claims_cover_every_factual_field(self) -> None:
        fields = {claim.field for claim in chapter_claims(full_chapter())}
        self.assertEqual(fields, {"simple", "technical", "takeaway", "key_point", "step", "glossary"})

    def test_analogy_and_general_glossary_are_not_claims(self) -> None:
        texts = " | ".join(claim.text for claim in chapter_claims(full_chapter()))
        self.assertNotIn(ANALOGY, texts)
        self.assertNotIn(GENERAL_DEFINITION, texts)

    def test_editing_one_sentence_renews_the_whole_passage(self) -> None:
        before = {claim.text: claim.key for claim in chapter_claims(full_chapter())}
        edited = full_chapter().model_copy(update={"simple_text": "The old model reads slowly. That is faster."})
        after = {claim.text: claim.key for claim in chapter_claims(edited)}
        self.assertNotEqual(before["That is faster."], after["That is faster."])
        self.assertEqual(before["It relies on self-attention."], after["It relies on self-attention."])

    def test_same_sentence_in_two_chapters_is_judged_twice(self) -> None:
        other = full_chapter().model_copy(update={"id": "chapter_01_problem"})
        self.assertNotEqual(chapter_claims(full_chapter())[0].key, chapter_claims(other)[0].key)

    def test_key_changes_with_the_text(self) -> None:
        before = chapter_claims(full_chapter())[0].key
        after = chapter_claims(full_chapter().model_copy(update={"simple_text": "It reads everything twice."}))[0].key
        self.assertNotEqual(before, after)


class CheckTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_contradiction_shows_the_passage_but_only_with_a_real_quote(self) -> None:
        claim = Claim(key="k", field="own", text="It uses nine layers.", context="It uses nine layers.")
        evidence = {"e1": SimpleNamespace(source_text="The encoder is a stack of six identical layers.")}
        for status, quote, kept in (("CONTRADICTORY", "a stack of six identical layers", 1), ("CONTRADICTORY", "a stack of nine layers", 0), ("UNSUPPORTED", "a stack of six identical layers", 0)):
            with self.subTest(status=status, quote=quote):
                verdict = _Verdict.model_validate({"key": "k", "status": status, "rationale": "Six, not nine.", "sources": [{"evidence_id": "e1", "quote": quote}, {"evidence_id": "made_up", "quote": quote}]})
                check = _settle(claim, [verdict], evidence)
                self.assertEqual((check.status.value, len(check.sources)), (status, kept))

    async def test_supported_claim_keeps_its_sources(self) -> None:
        claims = chapter_claims(full_chapter())[:1]
        checks = await check_claims(ReplyProvider([verdict("c1", ids=("e2",))]), claims, evidence())
        self.assertEqual(checks[claims[0].key].status, VerificationStatus.SUPPORTED)
        self.assertEqual([item.evidence_id for item in checks[claims[0].key].sources], ["e2"])

    async def test_missing_unknown_or_sourceless_verdicts_are_unverified(self) -> None:
        claims = chapter_claims(full_chapter())[:3]
        provider = ReplyProvider([verdict("c1", ids=("nope",)), verdict("c2", ids=())])
        checks = await check_claims(provider, claims, evidence())
        self.assertEqual(set(checks), {claim.key for claim in claims})
        self.assertEqual({check.status for check in checks.values()}, {VerificationStatus.UNVERIFIED})

    async def test_one_invented_source_spoils_the_verdict(self) -> None:
        claims = chapter_claims(full_chapter())[:1]
        checks = await check_claims(ReplyProvider([verdict("c1", ids=("e1", "made_up"))]), claims, evidence())
        self.assertEqual(checks[claims[0].key].status, VerificationStatus.UNVERIFIED)

    async def test_quote_must_really_be_in_the_source(self) -> None:
        claims = chapter_claims(full_chapter())[:1]
        for quote, expected in [
            ("source  TEXT\ne1.", VerificationStatus.SUPPORTED),
            ("words that are not there", VerificationStatus.UNVERIFIED),
            ("...", VerificationStatus.UNVERIFIED),
        ]:
            checks = await check_claims(ReplyProvider([verdict("c1", quote=quote)]), claims, evidence())
            self.assertEqual(checks[claims[0].key].status, expected, quote)

    async def test_skipped_claims_are_asked_again_once(self) -> None:
        claims = chapter_claims(full_chapter())[:2]
        provider = ReplyProvider([verdict("c1")])
        checks = await check_claims(provider, claims, evidence())
        self.assertEqual(len(provider.prompts), 2)
        self.assertNotIn(f'"claim": "{claims[0].text}"', provider.prompts[1])
        self.assertEqual({check.status for check in checks.values()}, {VerificationStatus.SUPPORTED})

    async def test_checker_sees_the_passage_around_a_claim(self) -> None:
        claims = [claim for claim in chapter_claims(full_chapter()) if claim.text == "That is faster."]
        provider = ReplyProvider([verdict("c1")])
        await check_claims(provider, claims, evidence())
        self.assertIn("It reads everything at once. That is faster.", provider.prompts[0])

    async def test_conflicting_verdicts_for_one_claim_are_unverified(self) -> None:
        claims = chapter_claims(full_chapter())[:1]
        provider = ReplyProvider([verdict("c1", "UNSUPPORTED"), verdict("c1")])
        checks = await check_claims(provider, claims, evidence())
        self.assertEqual(checks[claims[0].key].status, VerificationStatus.UNVERIFIED)

    async def test_whole_source_text_and_every_claim_reach_the_checker(self) -> None:
        claims = chapter_claims(full_chapter())
        provider = ReplyProvider([verdict(f"c{i}") for i in range(1, len(claims) + 1)])
        await check_claims(provider, claims, evidence())
        self.assertEqual(len(provider.prompts), 1)
        for expected in ["Source text e1.", "Source text e2.", *[claim.text for claim in claims]]:
            self.assertIn(expected, provider.prompts[0])

    async def test_no_claims_makes_no_call(self) -> None:
        provider = ReplyProvider([])
        self.assertEqual(await check_claims(provider, [], evidence()), {})
        self.assertEqual(provider.prompts, [])

    async def test_provider_error_propagates(self) -> None:
        with self.assertRaises(AIProviderError):
            await check_claims(ReplyProvider(AIProviderError("down")), chapter_claims(full_chapter()), evidence())


if __name__ == "__main__":
    unittest.main()
