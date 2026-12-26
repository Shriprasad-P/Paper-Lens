"""Step 4: simplification is shown, checked, and labelled honestly."""

from __future__ import annotations

import unittest

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.db.database import SQLDatabase
from backend.app.document.normalizer import DocumentNormalizer
from backend.app.evidence.registry import EvidenceRegistry
from backend.app.extraction.service import ResearchExtractionService
from backend.app.ingestion.raw import ParsedPaper, RawParagraph, RawSection
from backend.app.interactive.service import InteractivePaperService
from backend.app.main import create_app
from backend.app.models.document import PaperFigure, PaperTable
from backend.app.models.interactive_paper import BlockSimplification, BlockType
from backend.app.models.verification import VerificationOutput, VerificationStatus
from backend.tests.test_extraction import FakeProvider, _metadata


def _database_with_table_and_figure() -> tuple[SQLDatabase, str]:
    db = SQLDatabase("sqlite:///:memory:")
    paper_id = "paper_simplify"
    db.create_placeholder(paper_id=paper_id, source_identity="arxiv:1234.56789", arxiv_id="1234.56789")
    db.save_metadata(paper_id, _metadata(), status="COMPLETED")
    parsed = ParsedPaper(
        parser_name="fixture",
        page_count=4,
        sections=[
            RawSection(title="Abstract", level=1, order=0, paragraphs=[RawParagraph(text="The problem is important.", page=1)]),
            RawSection(title="Introduction", level=1, order=1, paragraphs=[RawParagraph(text="Existing approaches fail.", page=1)]),
            RawSection(title="Method", level=1, order=2, paragraphs=[RawParagraph(text="We encode inputs and decode outputs.", page=2)]),
            RawSection(title="Experiments", level=1, order=3, paragraphs=[RawParagraph(text="We evaluate on Dataset A with F1 0.51.", page=3)]),
            RawSection(title="Results", level=1, order=4, paragraphs=[RawParagraph(text="Our method reaches 0.51 F1.", page=3)]),
        ],
        tables=[
            PaperTable(
                id="table_001", label="Table 1", number="1", caption="Results on Dataset A.", page=3,
                headers=["Model", "F1"], rows=[["Baseline", "0.44"], ["Ours", "0.51"]],
                raw_text="Table 1: Results on Dataset A.\nModel\tF1\nBaseline\t0.44\nOurs\t0.51",
            )
        ],
        figures=[PaperFigure(id="figure_001", label="Figure 1", number="1", caption="The model encodes then decodes.", page=2)],
    )
    document = DocumentNormalizer().normalize(parsed, paper_id=paper_id, metadata=_metadata(), source_hash="fixture-hash")
    db.replace_document(document, EvidenceRegistry().build_for_document(document))
    return db, paper_id


class SimplifyingProvider(FakeProvider):
    """Writes a simple sentence for each item and verifies with a chosen status."""

    def __init__(self, *, verdict: VerificationStatus = VerificationStatus.SUPPORTED, fail_simplify: bool = False) -> None:
        super().__init__()
        self.verdict = verdict
        self.fail_simplify = fail_simplify
        self.simplify_prompts: list[str] = []
        self.verify_calls = 0

    async def generate_structured(self, prompt: str, schema):
        if schema is BlockSimplification:
            self.simplify_prompts.append(prompt)
            if self.fail_simplify:
                raise ValueError("model returned nothing usable")
            ids = [token.strip(",.") for token in prompt.split() if token.startswith(("doc_", "ev_")) or "__ev_" in token]
            return BlockSimplification(simplified_explanation="In plain words: Ours scores 0.51 and the baseline 0.44.", evidence_ids=ids[:1])
        if schema is VerificationOutput:
            self.verify_calls += 1
            return VerificationOutput(status=self.verdict, rationale="Checked against the cited text.")
        return await super().generate_structured(prompt, schema)


async def _generate(provider: SimplifyingProvider):
    database, paper_id = _database_with_table_and_figure()
    settings = Settings(ai_provider="mock", ai_model="fixture-model", ai_analysis_enabled=True)
    await ResearchExtractionService(database, FakeProvider(), settings=settings).extract(paper_id)
    service = InteractivePaperService(database, provider, settings=settings)
    return await service.generate(paper_id, simplify=True, include_vision=False)


def _table_binding(paper):
    return next(binding for block in paper.blocks for binding in block.tables if binding.table_id.endswith("table_001"))


def _figure_binding(paper):
    return next(binding for block in paper.blocks for binding in block.figures if binding.figure_id.endswith("figure_001"))


class TableAndFigureSimplificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_table_gets_a_model_written_sentence_that_was_checked(self) -> None:
        provider = SimplifyingProvider()
        paper = await _generate(provider)
        binding = _table_binding(paper)
        self.assertEqual(binding.simplified_explanation, "In plain words: Ours scores 0.51 and the baseline 0.44.")
        self.assertTrue(binding.simplified)
        self.assertEqual(binding.check_status, VerificationStatus.SUPPORTED)
        self.assertTrue(binding.evidence_ids)
        self.assertTrue(any("Baseline" in prompt and "0.44" in prompt for prompt in provider.simplify_prompts), "the model sees the table cells")

    async def test_figure_gets_a_checked_sentence_too(self) -> None:
        paper = await _generate(SimplifyingProvider())
        binding = _figure_binding(paper)
        self.assertTrue(binding.simplified)
        self.assertEqual(binding.check_status, VerificationStatus.SUPPORTED)

    async def test_unchecked_text_is_kept_but_labelled_unverified(self) -> None:
        paper = await _generate(SimplifyingProvider(verdict=VerificationStatus.UNVERIFIED))
        binding = _table_binding(paper)
        self.assertTrue(binding.simplified)
        self.assertEqual(binding.check_status, VerificationStatus.UNVERIFIED)

    async def test_contradicted_text_is_dropped_and_the_original_caption_stays(self) -> None:
        paper = await _generate(SimplifyingProvider(verdict=VerificationStatus.CONTRADICTORY))
        binding = _table_binding(paper)
        self.assertFalse(binding.simplified)
        self.assertIsNone(binding.check_status)
        self.assertEqual(binding.simplified_explanation, "Results on Dataset A.")

    async def test_a_failed_model_call_leaves_no_simplified_flag(self) -> None:
        paper = await _generate(SimplifyingProvider(fail_simplify=True))
        self.assertFalse(_table_binding(paper).simplified)
        self.assertFalse(_figure_binding(paper).simplified)
        self.assertFalse(any(block.simplified for block in paper.blocks))

    async def test_block_text_is_checked_and_flagged(self) -> None:
        paper = await _generate(SimplifyingProvider())
        overview = next(block for block in paper.blocks if block.type == BlockType.OVERVIEW)
        self.assertTrue(overview.simplified)
        self.assertEqual(overview.check_status, VerificationStatus.SUPPORTED)


class _ExplodingProvider(SimplifyingProvider):
    def __init__(self, error: BaseException) -> None:
        super().__init__()
        self.error = error

    async def generate_structured(self, prompt: str, schema):
        if schema is BlockSimplification:
            raise self.error
        return await super().generate_structured(prompt, schema)


class GeneratingBlocksNeverStickTests(unittest.IsolatedAsyncioTestCase):
    async def _interrupted(self, error: BaseException):
        database, paper_id = _database_with_table_and_figure()
        settings = Settings(ai_provider="mock", ai_model="fixture-model", ai_analysis_enabled=True)
        await ResearchExtractionService(database, FakeProvider(), settings=settings).extract(paper_id)
        service = InteractivePaperService(database, _ExplodingProvider(error), settings=settings)
        with self.assertRaises(BaseException):
            await service.generate(paper_id, simplify=True, include_vision=False)
        return database, paper_id, service

    async def test_an_unexpected_error_does_not_leave_a_generating_block_behind(self) -> None:
        database, paper_id, _service = await self._interrupted(RuntimeError("boom"))
        stored, _key = database.get_interactive_paper_record(paper_id, "user_legacy_local")
        self.assertNotIn("GENERATING", [block.status.value for block in stored.blocks])

    async def test_a_cancelled_request_does_not_leave_a_generating_block_behind(self) -> None:
        import asyncio

        database, paper_id, _service = await self._interrupted(asyncio.CancelledError())
        stored, _key = database.get_interactive_paper_record(paper_id, "user_legacy_local")
        self.assertNotIn("GENERATING", [block.status.value for block in stored.blocks])

    async def test_a_stored_paper_stuck_in_generating_is_rebuilt_when_nothing_is_running(self) -> None:
        database, paper_id = _database_with_table_and_figure()
        settings = Settings(ai_provider="mock", ai_model="fixture-model", ai_analysis_enabled=True)
        await ResearchExtractionService(database, FakeProvider(), settings=settings).extract(paper_id)
        service = InteractivePaperService(database, SimplifyingProvider(), settings=settings)
        paper = await service.generate(paper_id, simplify=False, include_vision=False)
        stuck = paper.model_copy(update={"blocks": [paper.blocks[0].model_copy(update={"status": "GENERATING"}), *paper.blocks[1:]]})
        database.save_interactive_paper(stuck, owner_id="user_legacy_local")
        self.assertIsNone(service.current(paper_id, "user_legacy_local"))
        rebuilt = await service.get_or_assemble(paper_id, "user_legacy_local")
        self.assertNotIn("GENERATING", [block.status.value for block in rebuilt.blocks])


class LocalProviderSimplificationRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_post_interactive_simplifies_with_the_local_mlx_provider(self) -> None:
        database, paper_id = _database_with_table_and_figure()
        settings = Settings(
            database_url="sqlite:///:memory:", paper_storage_path="/tmp/paperlens-simplify",
            ai_provider="mlx_vlm", ai_model="fixture-model", ai_analysis_enabled=True,
        )
        provider = SimplifyingProvider()
        extraction = ResearchExtractionService(database, FakeProvider(), settings=settings)
        await extraction.extract(paper_id)
        client = TestClient(
            create_app(
                database=database,
                extraction_service=extraction,
                interactive_paper_service=InteractivePaperService(database, provider, settings=settings),
                settings=settings,
            )
        )
        response = client.post(f"/api/papers/{paper_id}/interactive")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(provider.simplify_prompts, "the local provider must be asked to simplify")
        self.assertTrue(any(block["simplified"] for block in response.json()["blocks"]))


if __name__ == "__main__":
    unittest.main()
