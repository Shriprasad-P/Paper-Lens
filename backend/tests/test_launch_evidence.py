import unittest

from backend.app.ai.provider import AIProvider
from backend.app.models.document import Evidence, EvidenceType
from backend.app.models.walkthrough import ChapterDraft, ChapterKind
from backend.app.walkthrough.writer import ChapterWriter
from backend.app.explain.evidence import launch_plans, select_evidence


def ev(evidence_id: str, kind: EvidenceType, text: str) -> Evidence:
    return Evidence(id=evidence_id, paper_id="p", document_id="d", evidence_type=kind, source_text=text, page=1)


class RecordingProvider(AIProvider):
    model = "recording"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    async def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        return ChapterDraft(simple_text="a", technical_text="b", takeaway="c", evidence_ids=["e00"])


class SelectEvidenceTests(unittest.TestCase):
    def test_drops_references_author_block_and_fragments(self) -> None:
        kept = select_evidence([
            ev("ref", EvidenceType.REFERENCE, "[1] Jimmy Lei Ba, Jamie Ryan Kiros. Layer normalization. 2016."),
            ev("mail", EvidenceType.PARAGRAPH, "Google Brain avaswani@google.com and other author contact details"),
            ev("frag", EvidenceType.PARAGRAPH, "41 GB"),
            ev("eq", EvidenceType.EQUATION, "y = Wx"),
            ev("body", EvidenceType.PARAGRAPH, "We propose the Transformer, a model based solely on attention mechanisms."),
        ])
        self.assertEqual([item.id for item in kept], ["eq", "body"])


class LaunchPlanTests(unittest.TestCase):
    def test_seven_plans_each_see_all_evidence(self) -> None:
        plans = launch_plans(["a", "b"])
        self.assertEqual([plan.kind for plan in plans], list(ChapterKind))
        self.assertTrue(all(plan.evidence_ids == ["a", "b"] for plan in plans))
        self.assertEqual(
            {plan.kind for plan in plans if plan.diagram_source == "concept"},
            {ChapterKind.INTUITION, ChapterKind.HOW_IT_WORKS},
        )
        self.assertEqual(plans[0].id, "chapter_00_big_picture")


class WriterLimitTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.evidence = {f"e{i:02d}": ev(f"e{i:02d}", EvidenceType.PARAGRAPH, "x" * 1000) for i in range(20)}
        self.plan = launch_plans(list(self.evidence))[0]

    def test_writer_limits_are_configurable_and_defaults_hold(self) -> None:
        default = ChapterWriter(RecordingProvider()).build_prompt(self.plan, self.evidence)
        self.assertEqual(default.count(" p.1] "), 7)
        wide = ChapterWriter(RecordingProvider(), evidence_limit=2000, evidence_chars=400_000, snippet_chars=4000)
        prompt = wide.build_prompt(self.plan, self.evidence)
        self.assertEqual(prompt.count(" p.1] "), 20)
        self.assertIn("x" * 1000, prompt)

    async def test_wide_writer_may_cite_everything_it_was_shown(self) -> None:
        provider = RecordingProvider()
        wide = ChapterWriter(provider, evidence_limit=2000, evidence_chars=400_000, snippet_chars=4000)
        chapter = await wide.write(self.plan, self.evidence, set(self.evidence), feedback=["'x' was UNSUPPORTED: no"])
        self.assertEqual(chapter.evidence_ids, ["e00"])
        self.assertIn("'x' was UNSUPPORTED: no", provider.prompts[0])


if __name__ == "__main__":
    unittest.main()
