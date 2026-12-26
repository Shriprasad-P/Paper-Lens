import asyncio
import unittest
from unittest import mock

from backend.app.ai.provider import AIProvider, AIProviderError
from backend.app.core.config import Settings
from backend.app.interactive.service import InteractivePaperError
from backend.app.models.document import ExtractionState, ExtractionStatus, PaperFigure, PaperIR, PaperTable
from backend.app.models.interactive_paper import (
    BlockStatus,
    BlockType,
    DiagramType,
    EquationExplanation,
    EquationTerm,
    FigureBinding,
    InteractivePaper,
    InteractivePaperBlock,
    TableBinding,
    VisualDiagram,
    VisualNode,
)
from backend.app.models.verification import VerificationOutput, VerificationStatus
from backend.app.models.walkthrough import (
    ChapterDraft,
    ChapterKind,
    ChapterStatus,
    DraftStep,
    WalkthroughStatus,
)
from backend.app.walkthrough import service as walkthrough_service
from backend.app.walkthrough.service import WalkthroughError, WalkthroughService, walkthrough_cache_key
from backend.tests.test_extraction import _document_fixture

OWNER = "user_legacy_local"


class ChapterProvider(AIProvider):
    """Answers chapter prompts and verification prompts, with per-kind failure injection."""

    model = "fixture-model"

    def __init__(self) -> None:
        self.chapter_calls: list[str] = []
        self.why_requested: list[bool] = []
        self.verify_calls = 0
        self.fail_kinds: set[str] = set()
        self.unknown_evidence_kinds: set[str] = set()
        self.fail_verification = False
        self.unsupported_why = False
        self.fail_why_verification = False
        self.gate: asyncio.Event | None = None

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    async def generate_structured(self, prompt, schema):
        if schema is VerificationOutput:
            self.verify_calls += 1
            if "keep it simple" in prompt:
                if self.fail_why_verification:
                    raise AIProviderError("verifier down", code="UNAVAILABLE")
                if self.unsupported_why:
                    return VerificationOutput(status=VerificationStatus.UNSUPPORTED, rationale="The paper gives no such reason.")
            if self.fail_verification:
                raise AIProviderError("verifier down", code="UNAVAILABLE")
            return VerificationOutput(status=VerificationStatus.SUPPORTED, rationale="Matches the evidence.")
        kind = next(line.split(": ", 1)[1] for line in prompt.splitlines() if line.startswith("CHAPTER KIND: "))
        self.chapter_calls.append(kind)
        if self.gate is not None:
            await self.gate.wait()
        if kind in self.fail_kinds:
            raise AIProviderError("The AI provider request timed out.", code="TIMEOUT")
        allowed = next(line.split(": ", 1)[1] for line in prompt.splitlines() if line.startswith("ALLOWED EVIDENCE IDS: "))
        evidence_id = "ev_9999" if kind in self.unknown_evidence_kinds else allowed.split(", ")[0]
        node_ids = [line.split()[1] for line in prompt.splitlines() if line.startswith("  node ")]
        steps = [DraftStep(caption=f"Look at {node}.", highlight_node_ids=[node], evidence_ids=[evidence_id]) for node in node_ids]
        wants_why = any(line.startswith("WHY THIS DESIGN") for line in prompt.splitlines())
        self.why_requested.append(wants_why)
        return ChapterDraft(
            simple_text=f"Simple {kind}.",
            technical_text=f"Technical {kind}.",
            takeaway="Remember this.",
            evidence_ids=[evidence_id],
            steps=steps,
            why_this_design="They chose it to keep it simple." if wants_why else None,
            why_evidence_ids=[evidence_id] if wants_why else [],
        )


def _block(block_id, block_type, evidence, visual=None, equations=(), tables=(), figures=()):
    return InteractivePaperBlock(
        id=block_id, type=block_type, title=block_id.title(), evidence_ids=[evidence], visual=visual, status=BlockStatus.READY,
        equations=list(equations), tables=list(tables), figures=list(figures),
    )


ATTENTION = "Attention(Q,K,V) = softmax(QK^T / sqrt(d_k))V"


def _equation() -> EquationExplanation:
    return EquationExplanation(
        id="eq_x", equation_id="eq1", original_expression=ATTENTION, latex=ATTENTION,
        terms=[EquationTerm(symbol="Q", meaning="The queries.", evidence_ids=["ev_0003"])], evidence_ids=["ev_0003"],
    )


def _with_results_table(db, paper_id: str) -> None:
    """The fixture document has no tables; give it one the results block can bind to."""

    original = db.get_document
    table = PaperTable(id="t1", caption="Scores", headers=["Model", "BLEU"], rows=[["A", "28.4"], ["B", "25.2"]], evidence_ids=["ev_0005"])
    figure = PaperFigure(id="fig1", label="Figure 1", caption="The model.", page=1, evidence_ids=["ev_0003"])

    def get_document(requested_paper_id, owner_id=OWNER):
        document = original(requested_paper_id, owner_id)
        return document.model_copy(update={"tables": [table], "figures": [figure]}) if document is not None else None

    db.get_document = get_document


def _interactive_paper(paper_id: str, *, thin: bool = False) -> InteractivePaper:
    visual = VisualDiagram(
        type=DiagramType.FLOW,
        title="Method",
        nodes=[VisualNode(id="n1", label="Encode", evidence_ids=["ev_0003"]), VisualNode(id="n2", label="Decode", evidence_ids=["ev_0003"])],
    )
    blocks = [_block("overview", BlockType.OVERVIEW, "ev_0001"), _block("problem", BlockType.PROBLEM, "ev_0002")]
    if not thin:
        blocks += [
            _block("method", BlockType.METHOD, "ev_0003", visual, equations=[_equation()], figures=[FigureBinding(figure_id="fig1")]),
            _block("results", BlockType.RESULT, "ev_0005", tables=[TableBinding(table_id="t1")], figures=[FigureBinding(figure_id="fig1")]),
            _block("limits", BlockType.LIMITATION, "ev_0006"),
        ]
    return InteractivePaper(paper_id=paper_id, document_id="d", cache_key="ick", blocks=blocks)


class StubInteractive:
    def __init__(self, paper: InteractivePaper) -> None:
        self.paper = paper
        self.calls = 0

    async def get_or_assemble(self, paper_id, owner_id=OWNER):
        self.calls += 1
        await asyncio.sleep(0)
        return self.paper


class MissingInteractive:
    async def get_or_assemble(self, paper_id, owner_id=OWNER):
        raise InteractivePaperError("Structured document not found.")


def _make(*, thin=False, verify=True, interactive=None, widgets=False):
    db, paper_id = _document_fixture()
    _with_results_table(db, paper_id)
    provider = ChapterProvider()
    settings = Settings(ai_provider="mock", ai_model="fixture-model", walkthrough_verify_enabled=verify, walkthrough_widgets_enabled=widgets)
    interactive = interactive or StubInteractive(_interactive_paper(paper_id, thin=thin))
    service = WalkthroughService(db, provider, interactive, settings=settings)
    return db, paper_id, provider, service


class WalkthroughServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        walkthrough_service.ACTIVE_RUNS.clear()
        walkthrough_service.START_LOCKS.clear()

    async def test_start_returns_running_then_completes(self) -> None:
        db, paper_id, provider, service = _make()
        started = await service.start(paper_id, OWNER)
        self.assertEqual(started.status, WalkthroughStatus.RUNNING)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        self.assertEqual(done.status, WalkthroughStatus.COMPLETED)
        self.assertEqual(len(done.chapters), 7)
        self.assertTrue(all(chapter.status == ChapterStatus.READY for chapter in done.chapters))
        self.assertTrue(all(chapter.check.status == VerificationStatus.SUPPORTED for chapter in done.chapters))
        self.assertEqual(done, db.get_walkthrough(paper_id, OWNER))

    async def test_second_start_while_running_creates_one_task(self) -> None:
        _, paper_id, provider, service = _make()
        first, second = await asyncio.gather(service.start(paper_id, OWNER), service.start(paper_id, OWNER))
        self.assertEqual(first.cache_key, second.cache_key)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(len(provider.chapter_calls), 7)
        again = await service.start(paper_id, OWNER)
        self.assertEqual(again.status, WalkthroughStatus.COMPLETED)
        self.assertEqual(len(provider.chapter_calls), 7)

    async def test_failed_chapter_makes_partial_and_restart_retries_only_it(self) -> None:
        _, paper_id, provider, service = _make()
        provider.fail_kinds = {"PROBLEM"}
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        partial = service.current(paper_id, OWNER)
        self.assertEqual(partial.status, WalkthroughStatus.PARTIAL)
        failed = [c for c in partial.chapters if c.status == ChapterStatus.FAILED]
        self.assertEqual([c.kind for c in failed], [ChapterKind.PROBLEM])
        self.assertEqual(failed[0].error, "The AI provider request timed out.")
        self.assertEqual(len([c for c in partial.chapters if c.status == ChapterStatus.READY]), 6)
        provider.fail_kinds = set()
        provider.chapter_calls.clear()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(provider.chapter_calls, ["PROBLEM"])
        self.assertEqual(service.current(paper_id, OWNER).status, WalkthroughStatus.COMPLETED)

    async def test_dropped_chapter_is_not_retried(self) -> None:
        _, paper_id, provider, service = _make()
        provider.unknown_evidence_kinds = {"EVIDENCE"}
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        partial = service.current(paper_id, OWNER)
        self.assertEqual(partial.status, WalkthroughStatus.PARTIAL)
        self.assertEqual([c.kind for c in partial.chapters if c.status == ChapterStatus.DROPPED], [ChapterKind.EVIDENCE])
        calls = len(provider.chapter_calls)
        again = await service.start(paper_id, OWNER)
        self.assertEqual(again.status, WalkthroughStatus.PARTIAL)
        self.assertEqual(len(provider.chapter_calls), calls)

    async def test_stale_running_state_without_task_resumes(self) -> None:
        db, paper_id, provider, service = _make()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        stored = db.get_walkthrough(paper_id, OWNER)
        chapters = list(stored.chapters)
        chapters[2] = chapters[2].model_copy(update={"status": ChapterStatus.GENERATING, "simple_text": ""})
        db.save_walkthrough(stored.model_copy(update={"status": WalkthroughStatus.RUNNING, "chapters": chapters}), owner_id=OWNER)
        walkthrough_service.ACTIVE_RUNS.clear()
        provider.chapter_calls.clear()
        orphan = service.current(paper_id, OWNER)
        self.assertEqual(orphan.status, WalkthroughStatus.PARTIAL)
        self.assertFalse([c for c in orphan.chapters if c.status in {ChapterStatus.PLANNED, ChapterStatus.GENERATING}])
        self.assertEqual(orphan.chapters[2].status, ChapterStatus.FAILED)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(provider.chapter_calls, ["INTUITION"])
        self.assertEqual(service.current(paper_id, OWNER).status, WalkthroughStatus.COMPLETED)

    async def test_start_after_reparse_cancels_the_run_for_the_old_document(self) -> None:
        db, paper_id, provider, service = _make()
        provider.gate = asyncio.Event()
        await service.start(paper_id, OWNER)
        while not provider.chapter_calls:
            await asyncio.sleep(0)
        old = walkthrough_service.ACTIVE_RUNS[(OWNER, paper_id)]
        stored = db.get_walkthrough(paper_id, OWNER)
        db.save_walkthrough(stored.model_copy(update={"document_hash": "changed-after-reparse"}), owner_id=OWNER)
        await service.start(paper_id, OWNER)
        provider.gate.set()
        self.assertTrue(old.done())
        self.assertIsNot(walkthrough_service.ACTIVE_RUNS.get((OWNER, paper_id)), old)
        await service.wait_idle(paper_id, OWNER)
        final = service.current(paper_id, OWNER)
        self.assertNotEqual(final.document_hash, "changed-after-reparse")
        self.assertEqual(final.status, WalkthroughStatus.COMPLETED)

    async def test_flag_off_has_no_widgets(self) -> None:
        db, paper_id, _, service = _make()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        self.assertFalse(done.widgets_enabled)
        self.assertTrue(all(chapter.widgets == [] for chapter in done.chapters))

    async def test_flag_on_attaches_widgets_to_ready_chapters(self) -> None:
        db, paper_id, _, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        self.assertTrue(done.widgets_enabled)
        kinds = {chapter.kind: [widget.kind for widget in chapter.widgets] for chapter in done.chapters}
        self.assertEqual(kinds[ChapterKind.HOW_IT_WORKS], ["figure_viewer", "equation_walker", "attention_demo"])
        self.assertEqual(kinds[ChapterKind.EVIDENCE], ["results_explorer"])
        self.assertEqual(kinds[ChapterKind.PROBLEM], [])

    async def test_widget_planning_failure_does_not_fail_the_chapter(self) -> None:
        db, paper_id, _, service = _make(widgets=True)
        with mock.patch.object(walkthrough_service, "plan_widgets", side_effect=RuntimeError("boom")):
            await service.start(paper_id, OWNER)
            await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        self.assertEqual(done.status, WalkthroughStatus.COMPLETED)
        self.assertTrue(all(chapter.widgets == [] for chapter in done.chapters))

    async def test_enabling_flag_makes_old_walkthrough_stale_once(self) -> None:
        db, paper_id, provider, service = _make()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertIsNotNone(service.current(paper_id, OWNER))
        service.settings = Settings(ai_provider="mock", ai_model="fixture-model", walkthrough_widgets_enabled=True)
        self.assertIsNone(service.current(paper_id, OWNER))
        provider.chapter_calls.clear()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(len(provider.chapter_calls), 7)
        self.assertTrue(service.current(paper_id, OWNER).widgets_enabled)
        provider.chapter_calls.clear()
        await service.start(paper_id, OWNER)
        self.assertEqual(provider.chapter_calls, [])

    async def test_flag_off_strips_stored_widgets(self) -> None:
        db, paper_id, _, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        service.settings = Settings(ai_provider="mock", ai_model="fixture-model", walkthrough_widgets_enabled=False)
        shown = service.current(paper_id, OWNER)
        self.assertIsNotNone(shown)
        self.assertTrue(all(chapter.widgets == [] for chapter in shown.chapters))
        self.assertTrue(any(chapter.widgets for chapter in db.get_walkthrough(paper_id, OWNER).chapters))

    async def test_start_with_flag_off_returns_no_widgets(self) -> None:
        db, paper_id, provider, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        service.settings = Settings(ai_provider="mock", ai_model="fixture-model", walkthrough_widgets_enabled=False)
        complete = await service.start(paper_id, OWNER)
        self.assertTrue(all(chapter.widgets == [] for chapter in complete.chapters))
        stored = db.get_walkthrough(paper_id, OWNER)
        failed = stored.chapters[-1].model_copy(update={"status": ChapterStatus.FAILED, "error": "x"})
        partial = stored.model_copy(update={"status": WalkthroughStatus.PARTIAL, "chapters": [*stored.chapters[:-1], failed]})
        db.save_walkthrough(partial, owner_id=OWNER)
        retried = await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertTrue(all(chapter.widgets == [] for chapter in retried.chapters))
        self.assertTrue(all(chapter.widgets == [] for chapter in db.get_walkthrough(paper_id, OWNER).chapters))

    async def test_figure_appears_in_one_chapter_only(self) -> None:
        db, paper_id, _, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        homes = [chapter.kind for chapter in done.chapters if any(w.kind == "figure_viewer" for w in chapter.widgets)]
        self.assertEqual(homes, [ChapterKind.HOW_IT_WORKS])

    async def test_retry_of_partial_run_does_not_repeat_the_figure(self) -> None:
        db, paper_id, provider, service = _make(widgets=True)
        provider.fail_kinds = {"EVIDENCE"}
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        provider.fail_kinds = set()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        figures = [w for chapter in done.chapters for w in chapter.widgets if w.kind == "figure_viewer"]
        self.assertEqual(len(figures), 1)

    async def test_why_note_requested_and_kept_only_with_flag_on(self) -> None:
        db, paper_id, provider, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        notes = {chapter.kind: chapter.why_this_design for chapter in done.chapters}
        self.assertEqual(notes[ChapterKind.HOW_IT_WORKS], "They chose it to keep it simple.")
        self.assertEqual(notes[ChapterKind.EVIDENCE], None)
        off_db, off_id, off_provider, off_service = _make()
        await off_service.start(off_id, OWNER)
        await off_service.wait_idle(off_id, OWNER)
        self.assertFalse(any(off_provider.why_requested))
        self.assertTrue(all(chapter.why_this_design is None for chapter in off_service.current(off_id, OWNER).chapters))

    async def _why_for(self, **provider_flags):
        db, paper_id, provider, service = _make(widgets=True, verify=provider_flags.pop("verify", True))
        for name, value in provider_flags.items():
            setattr(provider, name, value)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        how = next(chapter for chapter in done.chapters if chapter.kind == ChapterKind.HOW_IT_WORKS)
        return done, how

    async def test_supported_why_is_kept_and_marked_checked(self) -> None:
        _, how = await self._why_for()
        self.assertEqual(how.why_this_design, "They chose it to keep it simple.")
        self.assertTrue(how.why_checked)

    async def test_unsupported_why_is_dropped_but_the_chapter_stays(self) -> None:
        done, how = await self._why_for(unsupported_why=True)
        self.assertEqual(how.status, ChapterStatus.READY)
        self.assertIsNone(how.why_this_design)
        self.assertEqual(how.why_evidence_ids, [])
        self.assertFalse(how.why_checked)
        self.assertEqual(done.status, WalkthroughStatus.COMPLETED)

    async def test_why_that_cannot_be_checked_is_dropped(self) -> None:
        _, how = await self._why_for(fail_why_verification=True)
        self.assertIsNone(how.why_this_design)

    async def test_why_kept_but_not_marked_checked_when_verification_is_off(self) -> None:
        _, how = await self._why_for(verify=False)
        self.assertEqual(how.why_this_design, "They chose it to keep it simple.")
        self.assertFalse(how.why_checked)

    async def test_flag_off_hides_stored_why_and_figures(self) -> None:
        db, paper_id, _, service = _make(widgets=True)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        service.settings = Settings(ai_provider="mock", ai_model="fixture-model", walkthrough_widgets_enabled=False)
        for shown in (service.current(paper_id, OWNER), await service.start(paper_id, OWNER)):
            self.assertTrue(all(chapter.why_this_design is None and chapter.why_evidence_ids == [] for chapter in shown.chapters))
            self.assertTrue(all(chapter.widgets == [] for chapter in shown.chapters))

    async def test_fewer_than_three_chapters_raises_insufficient_structure(self) -> None:
        db, paper_id, provider, service = _make(thin=True)
        with self.assertRaises(WalkthroughError) as raised:
            await service.start(paper_id, OWNER)
        self.assertEqual(raised.exception.code, "INSUFFICIENT_STRUCTURE")
        self.assertIsNone(db.get_walkthrough(paper_id, OWNER))
        self.assertEqual(provider.chapter_calls, [])

    async def test_thin_paper_blames_the_ai_model_when_analysis_failed_because_it_was_down(self) -> None:
        db, paper_id, _, service = _make(thin=True)
        document = db.get_document(paper_id, OWNER)
        analysis = PaperIR(paper_id=paper_id, document_id=document.id, metadata=document.metadata, document_hash=document.document_hash)
        analysis.extraction["method"] = ExtractionState(
            status=ExtractionStatus.FAILED,
            error="The local MLX model could not start: python has no mlx-vlm.",
            retryable=True,
        )
        db.save_analysis(analysis, cache_key="k", provider="mock", model="fixture-model", prompt_version="v1", schema_version="v1", owner_id=OWNER)
        with self.assertRaises(WalkthroughError) as raised:
            await service.start(paper_id, OWNER)
        self.assertEqual(raised.exception.code, "INSUFFICIENT_STRUCTURE")
        self.assertIn("AI model", str(raised.exception))
        self.assertIn("mlx-vlm", str(raised.exception))
        self.assertNotIn("enough structure", str(raised.exception))

    async def test_unknown_paper_raises_not_found(self) -> None:
        _, _, _, service = _make(interactive=MissingInteractive())
        with self.assertRaises(WalkthroughError) as raised:
            await service.start("paper_missing", OWNER)
        self.assertEqual(raised.exception.code, "NOT_FOUND")
        self.assertIsNone(service.current("paper_missing", OWNER))

    async def test_current_is_none_after_document_hash_change(self) -> None:
        db, paper_id, _, service = _make()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        stored = db.get_walkthrough(paper_id, OWNER)
        db.save_walkthrough(stored.model_copy(update={"document_hash": "changed-after-reparse"}), owner_id=OWNER)
        self.assertIsNone(service.current(paper_id, OWNER))

    async def test_stale_walkthrough_is_regenerated_on_start(self) -> None:
        db, paper_id, provider, service = _make()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        stored = db.get_walkthrough(paper_id, OWNER)
        db.save_walkthrough(stored.model_copy(update={"document_hash": "changed-after-reparse"}), owner_id=OWNER)
        provider.chapter_calls.clear()
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(len(provider.chapter_calls), 7)
        self.assertNotEqual(service.current(paper_id, OWNER).document_hash, "changed-after-reparse")

    async def test_verification_disabled_skips_checker(self) -> None:
        _, paper_id, provider, service = _make(verify=False)
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertEqual(provider.verify_calls, 0)
        done = service.current(paper_id, OWNER)
        self.assertEqual(done.status, WalkthroughStatus.COMPLETED)
        self.assertTrue(all(chapter.check is None for chapter in done.chapters))

    async def test_verification_failure_does_not_fail_chapter(self) -> None:
        _, paper_id, provider, service = _make()
        provider.fail_verification = True
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        done = service.current(paper_id, OWNER)
        self.assertEqual(done.status, WalkthroughStatus.COMPLETED)
        self.assertTrue(all(chapter.check.status == VerificationStatus.UNVERIFIED for chapter in done.chapters))

    async def test_other_owner_gets_nothing(self) -> None:
        db, paper_id, _, service = _make()
        db.ensure_local_user("user_other", "other@paperlens.invalid")
        await service.start(paper_id, OWNER)
        await service.wait_idle(paper_id, OWNER)
        self.assertIsNone(service.current(paper_id, "user_other"))
        with self.assertRaises(WalkthroughError):
            await service.start(paper_id, "user_other")

    def test_cache_key_changes_with_model(self) -> None:
        base = dict(
            owner_id="u", paper_id="p", document_hash="h", interactive_cache_key="i", provider="mock",
            model="m1", schema_version="s", prompt_version="v", verify_enabled=True,
        )
        self.assertNotEqual(walkthrough_cache_key(**base), walkthrough_cache_key(**{**base, "model": "m2"}))
        self.assertEqual(walkthrough_cache_key(**base), walkthrough_cache_key(**base))


if __name__ == "__main__":
    unittest.main()
