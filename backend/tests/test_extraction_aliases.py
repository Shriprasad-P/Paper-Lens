"""Evidence ids are shown to the model as short aliases and mapped back in code."""

from __future__ import annotations

import json
import unittest

from backend.app.ai.provider import AIProvider
from backend.app.extraction.extractors import ClaimListPayload, ContributionExtractor, ProblemExtractor, ProblemPayload
from backend.app.extraction.grounding import EvidenceGroundingError, validate_payload_grounding
from backend.app.models.document import Evidence, EvidenceType, StatementOrigin

LONG_A = "doc_d34dcc70ed38171e__ev_0201"
LONG_B = "doc_d34dcc70ed38171e__ev_0202"


def _evidence() -> list[Evidence]:
    return [
        Evidence(id=item, paper_id="p", document_id="doc_d34dcc70ed38171e", evidence_type=EvidenceType.PARAGRAPH, source_text=text, page=1, section_id="sec")
        for item, text in ((LONG_A, "We propose the Transformer."), (LONG_B, "It relies on attention alone."))
    ]


class EchoProvider(AIProvider):
    """Cites whatever evidence ids the prompt offered, in the order offered."""

    def __init__(self, cite: list[str] | None = None) -> None:
        self.prompt = ""
        self.cite = cite

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        return "{}"

    async def generate_structured(self, prompt: str, schema):
        self.prompt = prompt
        offered = json.loads(prompt.split("SOURCE EVIDENCE JSON\n", 1)[1])
        ids = self.cite if self.cite is not None else [item["evidence_id"] for item in offered]
        if schema is ProblemPayload:
            return ProblemPayload(statement="s", evidence_ids=ids, origin=StatementOrigin.AUTHOR_EXPLICIT)
        return ClaimListPayload(items=[{"statement": "c", "evidence_ids": ids, "origin": "AUTHOR_EXPLICIT"}])


class AliasTests(unittest.IsolatedAsyncioTestCase):
    async def test_the_model_sees_short_aliases_not_long_ids(self) -> None:
        provider = EchoProvider()
        await ProblemExtractor(provider).extract(_evidence())
        self.assertNotIn(LONG_A, provider.prompt)
        offered = json.loads(provider.prompt.split("SOURCE EVIDENCE JSON\n", 1)[1])
        self.assertEqual([item["evidence_id"] for item in offered], ["E1", "E2"])

    async def test_aliases_in_the_answer_become_the_real_ids(self) -> None:
        payload = await ProblemExtractor(EchoProvider()).extract(_evidence())
        self.assertEqual(payload.evidence_ids, [LONG_A, LONG_B])
        validate_payload_grounding(payload, {LONG_A, LONG_B})

    async def test_nested_lists_are_mapped_too(self) -> None:
        payload = await ContributionExtractor(EchoProvider(cite=["E2"])).extract(_evidence())
        self.assertEqual(payload.items[0].evidence_ids, [LONG_B])

    async def test_real_ids_still_pass_through(self) -> None:
        payload = await ProblemExtractor(EchoProvider(cite=[LONG_A])).extract(_evidence())
        self.assertEqual(payload.evidence_ids, [LONG_A])

    async def test_an_alias_the_model_made_up_is_still_rejected(self) -> None:
        payload = await ProblemExtractor(EchoProvider(cite=["E99"])).extract(_evidence())
        self.assertEqual(payload.evidence_ids, ["E99"])
        with self.assertRaises(EvidenceGroundingError):
            validate_payload_grounding(payload, {LONG_A, LONG_B})

    async def test_a_truncated_id_is_not_silently_repaired(self) -> None:
        payload = await ProblemExtractor(EchoProvider(cite=["doc_d34dcc70ed38171e__ev_020"])).extract(_evidence())
        with self.assertRaises(EvidenceGroundingError):
            validate_payload_grounding(payload, {LONG_A, LONG_B})


if __name__ == "__main__":
    unittest.main()
