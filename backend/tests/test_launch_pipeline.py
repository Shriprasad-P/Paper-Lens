import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from backend.app.ai.provider import AIProviderError
from backend.app.models.walkthrough import ChapterKind
from backend.launch.__main__ import main
from backend.app.explain.claims import _Verdicts, chapter_claims
from backend.launch.pipeline import build_draft, check_draft, ensure_two_models, failing_claims, launch_provider, load_checks, load_draft
from backend.tests.launch_fakes import FakeChecker, FakeDatabase, FakeWriter

ENV = {
    "LAUNCH_API_KEY": "secret-value",
    "LAUNCH_BASE_URL": "https://models.example/v1",
    "LAUNCH_WRITER_MODEL": "writer-model",
    "LAUNCH_CHECKER_MODEL": "checker-model",
}


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    async def test_clean_run_writes_seven_chapters_and_a_check_for_every_claim(self) -> None:
        draft = await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(), self.root)
        self.assertEqual([chapter.kind for chapter in draft.chapters], list(ChapterKind))
        self.assertEqual((draft.writer_model, draft.checker_model), ("writer-model", "checker-model"))
        self.assertEqual(load_draft("attention", self.root), draft)
        keys = {claim.key for chapter in draft.chapters for claim in chapter_claims(chapter)}
        self.assertEqual(set(load_checks(draft, self.root)), keys)

    async def test_failed_claim_is_sent_back_at_most_twice(self) -> None:
        writer = FakeWriter()
        await build_draft("attention", FakeDatabase(), writer, FakeChecker(reject=("BIG_PICTURE works",)), self.root)
        self.assertEqual(writer.calls_for("BIG_PICTURE"), 3)
        self.assertEqual(writer.calls_for("PROBLEM"), 1)
        last = [prompt for prompt in writer.prompts if "CHAPTER KIND: BIG_PICTURE" in prompt][-1]
        self.assertIn("without needing too much data", last)
        self.assertIn("UNSUPPORTED: because", last)

    async def test_one_or_two_partly_supported_claims_are_left_for_a_hand_edit(self) -> None:
        for partly, calls in [
            (("BIG_PICTURE point.",), 1),
            (("BIG_PICTURE point.", "BIG_PICTURE takeaway."), 1),
            (("BIG_PICTURE point.", "BIG_PICTURE takeaway.", "BIG_PICTURE uses"), 3),
        ]:
            with self.subTest(len(partly)):
                writer, root = FakeWriter(), self.root / str(len(partly))
                draft = await build_draft("attention", FakeDatabase(), writer, FakeChecker(partly=partly), root)
                self.assertEqual(writer.calls_for("BIG_PICTURE"), calls)
                self.assertEqual(len(failing_claims(draft, load_checks(draft, root))["chapter_00_big_picture"]), len(partly))

    async def test_one_unsupported_claim_still_forces_a_rewrite(self) -> None:
        writer = FakeWriter()
        await build_draft("attention", FakeDatabase(), writer, FakeChecker(reject=("BIG_PICTURE point.",)), self.root)
        self.assertEqual(writer.calls_for("BIG_PICTURE"), 3)

    async def test_writer_is_told_the_length_limit_and_to_stay_with_the_paper(self) -> None:
        writer = FakeWriter()
        await build_draft("attention", FakeDatabase(), writer, FakeChecker(), self.root)
        for prompt in writer.prompts:
            self.assertIn("simple_text: at most 1500 characters", prompt)
            self.assertIn("general background only in the glossary", prompt)

    async def test_references_are_never_shown(self) -> None:
        writer, checker = FakeWriter(), FakeChecker()
        await build_draft("attention", FakeDatabase(), writer, checker, self.root)
        self.assertNotIn("must never be shown", " ".join(writer.prompts + checker.prompts))

    async def test_rerun_keeps_finished_chapters(self) -> None:
        with self.assertRaises(AIProviderError):
            await build_draft("attention", FakeDatabase(), FakeWriter(fail_on="HOW_IT_WORKS"), FakeChecker(), self.root)
        self.assertEqual(len(load_draft("attention", self.root).chapters), 3)
        writer = FakeWriter()
        draft = await build_draft("attention", FakeDatabase(), writer, FakeChecker(), self.root)
        self.assertEqual(writer.calls_for("BIG_PICTURE"), 0)
        self.assertEqual([chapter.kind for chapter in draft.chapters], list(ChapterKind))

    async def test_checker_outage_is_not_recorded_as_a_finished_chapter(self) -> None:
        with self.assertRaises(AIProviderError):
            await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(error=True), self.root)
        self.assertEqual(load_draft("attention", self.root).chapters, [])

    async def test_outage_inside_a_chapter_keeps_the_paid_drafts(self) -> None:
        reject = ("BIG_PICTURE works",)
        first = FakeWriter()
        with self.assertRaises(AIProviderError):
            await build_draft("attention", FakeDatabase(), first, FakeChecker(reject=reject, fail_on_call=3), self.root)
        self.assertEqual(first.calls_for("BIG_PICTURE"), 3)
        again = FakeWriter()
        checker = FakeChecker(reject=reject)
        draft = await build_draft("attention", FakeDatabase(), again, checker, self.root)
        self.assertEqual(again.calls_for("BIG_PICTURE"), 0)
        self.assertEqual(len(draft.chapters), 7)
        self.assertFalse((self.root / "attention" / "pending.json").exists())

    async def test_the_attempt_with_fewest_failures_is_kept(self) -> None:
        class Worsening(FakeWriter):
            async def generate_structured(self, prompt, schema):
                draft = await super().generate_structured(prompt, schema)
                if "BIG_PICTURE" in draft.takeaway:
                    draft.key_points = [f"bad {i}" for i in range(self.calls_for("BIG_PICTURE"))]
                return draft

        draft = await build_draft("attention", FakeDatabase(), Worsening(), FakeChecker(reject=("bad",)), self.root)
        self.assertEqual(draft.chapters[0].key_points, ["bad 0"])

    async def test_a_skipped_claim_costs_no_rewrite_and_can_be_retried(self) -> None:
        writer = FakeWriter()
        await build_draft("attention", FakeDatabase(), writer, FakeChecker(skip="BIG_PICTURE point."), self.root)
        self.assertEqual(writer.calls_for("BIG_PICTURE"), 1)
        healthy = FakeChecker()
        checks = await check_draft("attention", FakeDatabase(), healthy, self.root)
        self.assertEqual(healthy.checked, ["BIG_PICTURE point."])
        self.assertEqual({check.status.value for check in checks.values()}, {"SUPPORTED"})

    async def test_old_verdicts_do_not_survive_a_redraft(self) -> None:
        await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(), self.root)
        (self.root / "attention" / "draft.json").unlink()
        checker = FakeChecker(model="checker-2")
        draft = await build_draft("attention", FakeDatabase(document_id="doc_2"), FakeWriter(), checker, self.root)
        self.assertEqual(len(checker.prompts), 7)
        self.assertEqual(set(load_checks(draft, self.root)), {claim.key for chapter in draft.chapters for claim in chapter_claims(chapter)})
        self.assertEqual(load_checks(draft.model_copy(update={"checker_model": "checker-3"}), self.root), {})

    async def test_check_judges_only_the_edited_passage(self) -> None:
        draft = await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(), self.root)
        path = self.root / "attention" / "draft.json"
        data = json.loads(path.read_text())
        data["chapters"][0]["simple_text"] = "A new first sentence. It reaches 28.4 BLEU."
        path.write_text(json.dumps(data))
        checker = FakeChecker()
        await check_draft("attention", FakeDatabase(), checker, self.root)
        self.assertEqual(checker.checked, ["A new first sentence.", "It reaches 28.4 BLEU."])
        self.assertEqual(len(draft.chapters), 7)

    async def test_changed_model_or_reimported_paper_is_refused(self) -> None:
        await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(), self.root)
        other = FakeWriter()
        other.model = "another-model"
        with self.assertRaisesRegex(SystemExit, "written with writer-model"):
            await build_draft("attention", FakeDatabase(), other, FakeChecker(), self.root)
        with self.assertRaisesRegex(SystemExit, "imported again"):
            await build_draft("attention", FakeDatabase(document_id="doc_2"), FakeWriter(), FakeChecker(), self.root)

    async def test_a_draft_with_no_work_in_it_does_not_lock_the_models(self) -> None:
        with self.assertRaises(AIProviderError):
            await build_draft("attention", FakeDatabase(), FakeWriter(fail_on="BIG_PICTURE"), FakeChecker(), self.root)
        draft = await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(model="checker-2"), self.root)
        self.assertEqual((draft.checker_model, len(draft.chapters)), ("checker-2", 7))

    async def test_an_unfinished_paid_chapter_still_locks_the_models(self) -> None:
        with self.assertRaises(AIProviderError):
            await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(error=True), self.root)
        with self.assertRaisesRegex(SystemExit, "checked with checker-model"):
            await build_draft("attention", FakeDatabase(), FakeWriter(), FakeChecker(model="checker-2"), self.root)

    async def test_unimported_paper_says_how_to_import(self) -> None:
        with self.assertRaisesRegex(SystemExit, "Import 2106.09685 in PaperLens first"):
            await build_draft("lora", FakeDatabase(()), FakeWriter(), FakeChecker(), self.root)


class ProviderTests(unittest.TestCase):
    def test_missing_setting_names_the_variable_not_the_key(self) -> None:
        with self.assertRaisesRegex(SystemExit, "LAUNCH_API_KEY"):
            launch_provider("writer", {})
        with self.assertRaises(SystemExit) as caught:
            launch_provider("writer", {**ENV, "LAUNCH_WRITER_MODEL": ""})
        self.assertIn("LAUNCH_WRITER_MODEL", str(caught.exception))
        self.assertNotIn("secret-value", str(caught.exception))

    def test_writer_and_checker_must_differ(self) -> None:
        with self.assertRaisesRegex(SystemExit, "different model"):
            ensure_two_models({**ENV, "LAUNCH_CHECKER_MODEL": "writer-model"})
        ensure_two_models(ENV)

    def test_key_is_never_sent_over_plain_http(self) -> None:
        with self.assertRaisesRegex(SystemExit, "https"):
            launch_provider("writer", {**ENV, "LAUNCH_BASE_URL": "http://models.example/v1"})

    def test_first_request_already_contains_the_schema(self) -> None:
        bodies = []

        def reply(request: httpx.Request) -> httpx.Response:
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"verdicts": []}'}}]})

        provider = launch_provider("checker", ENV)
        provider.transport = httpx.MockTransport(reply)
        asyncio.run(provider.generate_structured("PROMPT", _Verdicts))
        self.assertEqual(bodies[0]["model"], "checker-model")
        self.assertIn("quote", bodies[0]["messages"][0]["content"])


class BusyProviderTests(unittest.IsolatedAsyncioTestCase):
    def provider(self, statuses: list[int]):
        self.waits: list[float] = []
        self.requests = 0

        def reply(request: httpx.Request) -> httpx.Response:
            status = statuses[min(self.requests, len(statuses) - 1)]
            self.requests += 1
            return httpx.Response(status, json={"choices": [{"message": {"content": '{"verdicts": []}'}}]})

        async def wait(seconds: float) -> None:
            self.waits.append(seconds)

        provider = launch_provider("checker", ENV)
        provider.transport = httpx.MockTransport(reply)
        provider.wait = wait
        return provider

    async def test_a_busy_model_gets_minutes_not_moments(self) -> None:
        await self.provider([503, 503, 429, 200]).generate_structured("PROMPT", _Verdicts)
        self.assertEqual(self.waits, [10, 30, 60])

    async def test_patient_mode_waits_longer_between_fewer_tries(self) -> None:
        provider = launch_provider("checker", {**ENV, "LAUNCH_PATIENT": "1"})
        impatient = self.provider([503, 503, 503, 200])
        provider.transport, provider.wait = impatient.transport, impatient.wait
        await provider.generate_structured("PROMPT", _Verdicts)
        self.assertEqual(self.waits, [60, 600, 1200])

    async def test_giving_up_says_the_model_is_busy(self) -> None:
        with self.assertRaisesRegex(AIProviderError, "checker-model is busy or over its limit") as caught:
            await self.provider([503]).generate_structured("PROMPT", _Verdicts)
        self.assertFalse(caught.exception.retryable)
        self.assertEqual((self.requests, sum(self.waits)), (6, 340))

    async def test_a_used_up_daily_quota_stops_at_once_and_says_so(self) -> None:
        provider = self.provider([200])
        body = {"error": {"details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}}

        def refuse(request: httpx.Request) -> httpx.Response:
            self.requests += 1
            return httpx.Response(429, json=[body])

        provider.transport = httpx.MockTransport(refuse)
        with self.assertRaisesRegex(AIProviderError, "used up today's quota"):
            await provider.generate_structured("PROMPT", _Verdicts)
        self.assertEqual((self.requests, self.waits), (1, []))

    async def test_after_giving_up_no_more_requests_are_spent(self) -> None:
        provider = self.provider([503])
        for _ in range(2):
            with self.assertRaisesRegex(AIProviderError, "busy or over its limit"):
                await provider.generate_structured("PROMPT", _Verdicts)
        self.assertEqual(self.requests, 6)

    async def test_a_refused_key_is_not_retried(self) -> None:
        with self.assertRaises(AIProviderError):
            await self.provider([401]).generate_structured("PROMPT", _Verdicts)
        self.assertEqual((self.requests, self.waits), (1, []))

    async def test_a_refusal_gives_the_services_reason_without_the_key(self) -> None:
        provider = self.provider([200])
        reason = f"API key not valid. Consumer 'api_key:{provider.api_key}' and AIza-not-a-real-key."

        def refuse(request: httpx.Request) -> httpx.Response:
            self.requests += 1
            return httpx.Response(400, json=[{"error": {"message": reason}}])

        provider.transport = httpx.MockTransport(refuse)
        with self.assertRaisesRegex(AIProviderError, r"checker-model refused the request \(400\): API key not valid") as caught:
            await provider.generate_structured("PROMPT", _Verdicts)
        self.assertNotIn(f"api_key:{provider.api_key}", str(caught.exception))
        self.assertNotIn("AIza", str(caught.exception))
        self.assertEqual(self.requests, 1)

    async def test_a_refusal_without_a_readable_reason_still_names_the_status(self) -> None:
        with self.assertRaisesRegex(AIProviderError, r"refused the request \(403\)"):
            await self.provider([403]).generate_structured("PROMPT", _Verdicts)


class CommandTests(unittest.TestCase):
    def test_unknown_paper_is_a_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            main(["draft", "resnet"])
        self.assertIn("resnet", err.getvalue())


if __name__ == "__main__":
    unittest.main()
