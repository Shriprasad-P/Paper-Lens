"""A reader's own papers and claims, on their own computer, with their own model."""

from __future__ import annotations

import asyncio
import json
import stat
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.app.ai.provider import AIProviderError
from backend.app.core.config import Settings
from backend.app.explain.claims import own_claims
from backend.app.explain.providers import LocalOllamaProvider, PatientProvider
from backend.app.explain.service import ExplainError, ExplainService
from backend.app.explain.setup import SetupError, SetupInput, SetupStore
from backend.app.main import create_app
from backend.tests.launch_fakes import FakeChecker, FakeDatabase, FakeWriter

KEY = "sk-secret-1234567890-abcd"
OWNER = "local"


class OneDatabase(FakeDatabase):
    def __init__(self, text: str | None = None) -> None:
        super().__init__()
        body = self.evidence[0].source_text
        self.evidence[0] = self.evidence[0].model_copy(update={"source_text": text if text is not None else body + " More words about attention." * 80})

    def get_by_id(self, paper_id, owner_id=None):
        return self.papers[0] if paper_id == "paper_1" else None


def choice(**values) -> SetupInput:
    return SetupInput(**{"service": "gemini", "writer_model": "writer-model", "checker_model": "checker-model", "api_key": KEY, **values})


class SetupTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "explain"
        self.store = SetupStore(self.folder)

    def test_the_key_is_sealed_hidden_and_readable_only_by_its_owner(self) -> None:
        shown = self.store.save(choice())
        self.assertNotIn(KEY, shown.model_dump_json())
        for path in self.folder.iterdir():
            self.assertNotIn(KEY.encode(), path.read_bytes())
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        self.assertEqual([provider.api_key for provider in SetupStore(self.folder).providers()], [KEY, KEY])

    def test_the_key_is_kept_for_the_same_address_and_never_sent_to_a_new_one(self) -> None:
        self.store.save(choice())
        self.store.save(choice(api_key=None, writer_model="other"))
        self.assertEqual(self.store.providers()[0].api_key, KEY)
        with self.assertRaisesRegex(SetupError, "Enter your API key"):
            self.store.save(choice(api_key=None, service="compatible", base_url="https://elsewhere.example/v1"))

    def test_a_key_is_never_sent_unprotected(self) -> None:
        for url in ("http://example.com/v1", "http://localhost.example.com/v1", "http://127.0.0.1@example.com/v1", "ftp://example.com", "example.com"):
            with self.subTest(url), self.assertRaises(SetupError):
                self.store.save(choice(service="compatible", base_url=url))

    def test_a_local_model_needs_no_key_and_must_be_on_this_computer(self) -> None:
        shown = self.store.save(choice(service="ollama", api_key=None, checker_model=""))
        self.assertTrue(shown.local)
        self.assertEqual((shown.checker_model, shown.base_url), ("writer-model", "http://127.0.0.1:11434"))
        self.assertIsInstance(self.store.providers()[0], LocalOllamaProvider)
        with self.assertRaisesRegex(SetupError, "on this computer"):
            self.store.save(choice(service="ollama", base_url="http://192.168.1.5:11434"))

    def test_forgetting_removes_the_key(self) -> None:
        self.store.save(choice())
        self.store.forget()
        self.assertEqual(list(self.folder.iterdir()), [])
        self.assertIsNone(self.store.public())


class OwnClaimTests(unittest.TestCase):
    def test_lines_and_sentences_become_separate_claims_once(self) -> None:
        texts = [claim.text for claim in own_claims("It is fast. It reaches 28.4 BLEU.\n\nIt is fast.\nno capital here")]
        self.assertEqual(texts, ["It is fast.", "It reaches 28.4 BLEU.", "no capital here"])


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.writer, self.checker = FakeWriter(), FakeChecker()
        self.service = self.make(Path(folder.name), OneDatabase())

    def make(self, folder: Path, database) -> ExplainService:
        self.folder = folder
        return ExplainService(database, folder, SimpleNamespace(providers=lambda: (self.writer, self.checker)))

    async def finish(self, **options) -> dict:
        await self.service.start("paper_1", OWNER, **options)
        await self.service.wait("paper_1")
        return self.service.current("paper_1", OWNER)

    async def test_a_paper_becomes_seven_checked_chapters(self) -> None:
        before = self.service.current("paper_1", OWNER)
        self.assertEqual((before["state"], before["requests"]), ("NOT_STARTED", {"usual": 14, "most": 42}))
        page = await self.finish()
        self.assertEqual((page["state"], len(page["chapters"])), ("READY", 7))
        first = page["chapters"][0]["simple"][0]
        self.assertNotIn("status", first)
        self.assertIn("28.4 BLEU", page["sources"][first["sourceIds"][0]]["excerpt"])

    async def test_a_sentence_the_paper_does_not_back_is_marked_not_hidden(self) -> None:
        self.checker = FakeChecker(reject=("RESULTS works", "EVIDENCE works", "PROBLEM works"))
        page = await self.finish()
        doubtful = [claim for chapter in page["chapters"] for claim in chapter["simple"] if "status" in claim]
        self.assertTrue(doubtful)
        self.assertEqual({(claim["status"], claim["rationale"], tuple(claim["sourceIds"])) for claim in doubtful}, {("UNSUPPORTED", "because", ())})
        self.assertEqual(page["counts"]["UNSUPPORTED"], len(doubtful))

    async def test_a_stopped_run_keeps_its_reason_and_continues_without_repeating_chapters(self) -> None:
        self.writer = FakeWriter(fail_on="HOW_IT_WORKS")
        page = await self.finish()
        self.assertEqual((page["state"], len(page["chapters"])), ("PAUSED", 3))
        self.assertTrue(page["message"])
        self.writer = FakeWriter()
        page = await self.finish()
        self.assertEqual((page["state"], len(page["chapters"]), len(self.writer.prompts)), ("READY", 7, 4))

    async def test_closing_the_app_mid_run_shows_as_paused(self) -> None:
        await self.finish()
        path = next(self.folder.rglob("*.explanation.json"))
        stored = json.loads(path.read_text())
        path.write_text(json.dumps({**stored, "state": "RUNNING"}))
        self.assertEqual(self.service.current("paper_1", OWNER)["state"], "PAUSED")

    async def test_stop_works_while_the_model_is_thinking(self) -> None:
        started = asyncio.Event()

        class Slow(FakeWriter):
            async def generate_structured(self, prompt, schema):
                started.set()
                await asyncio.sleep(60)

        self.writer = Slow()
        await self.service.start("paper_1", OWNER)
        await started.wait()
        await self.service.start("paper_1", OWNER)  # pressing Start twice does not start twice
        page = await self.service.stop("paper_1", OWNER)
        self.assertEqual((page["state"], page["message"]), ("PAUSED", "You stopped it."))

    async def test_changing_models_halfway_is_refused_but_a_fresh_start_is_not(self) -> None:
        self.writer = FakeWriter(fail_on="HOW_IT_WORKS")
        await self.finish()
        self.writer = FakeWriter()
        self.writer.model = "another"
        with self.assertRaisesRegex(ExplainError, "writer-model"):
            await self.service.start("paper_1", OWNER)
        self.assertEqual((await self.finish(fresh=True))["writerModel"], "another")

    async def test_a_scan_or_unknown_paper_spends_nothing(self) -> None:
        self.service = self.make(self.folder, OneDatabase("Too short."))
        with self.assertRaisesRegex(ExplainError, "scan"):
            await self.service.start("paper_1", OWNER)
        with self.assertRaises(ExplainError) as caught:
            await self.service.start("nope", OWNER)
        self.assertEqual((caught.exception.status, self.writer.prompts), (404, []))

    async def test_own_claims_get_a_verdict_and_are_kept(self) -> None:
        self.checker = FakeChecker(reject=("cooks dinner",))
        items = await self.service.check_own("paper_1", OWNER, "It reaches 28.4 BLEU. It cooks dinner.")
        self.assertEqual([(item.text, item.status.value, len(item.sources)) for item in items], [("It reaches 28.4 BLEU.", "SUPPORTED", 1), ("It cooks dinner.", "UNSUPPORTED", 0)])
        self.assertEqual(items[0].sources[0]["page"], 3)
        await self.service.check_own("paper_1", OWNER, "It cooks dinner.")
        self.assertEqual(len(self.service.own_checks("paper_1", OWNER)), 2)
        with self.assertRaisesRegex(ExplainError, "at most 20"):
            await self.service.check_own("paper_1", OWNER, "\n".join(f"Claim {n}." for n in range(21)))

    async def test_ids_cannot_leave_the_folder(self) -> None:
        path = self.service._path("../../x", "../../../etc/passwd", "claims")
        self.assertTrue(path.resolve().is_relative_to(self.folder.resolve()))


class LocalModelTests(unittest.IsolatedAsyncioTestCase):
    def model(self, handler) -> LocalOllamaProvider:
        return LocalOllamaProvider(api_key="local", model="qwen3:4b", base_url="http://127.0.0.1:11434", transport=httpx.MockTransport(handler))

    async def test_it_asks_for_room_for_the_whole_paper(self) -> None:
        sent = {}

        def reply(request):
            sent.update(json.loads(request.content))
            return httpx.Response(200, json={"message": {"content": "{}"}, "done_reason": "stop"})

        await self.model(reply).generate("x" * 90_000)
        self.assertGreaterEqual(sent["options"]["num_ctx"], 36_000)

    async def test_problems_say_what_to_do(self) -> None:
        def down(request):
            raise httpx.ConnectError("no")

        cases = [(down, "Open Ollama"), (lambda r: httpx.Response(404), "ollama pull qwen3:4b")]
        for handler, message in cases:
            with self.subTest(message), self.assertRaisesRegex(AIProviderError, message):
                await self.model(handler).context_limit()
        with self.assertRaisesRegex(AIProviderError, "cut off"):
            await self.model(lambda r: httpx.Response(200, json={"message": {"content": '{"a'}, "done_reason": "length"})).generate("x")

    async def test_a_paper_too_long_for_the_model_is_refused_before_starting(self) -> None:
        model = self.model(lambda r: httpx.Response(200, json={"model_info": {"qwen3.context_length": 8_192}}))
        with tempfile.TemporaryDirectory() as folder:
            service = ExplainService(OneDatabase(), Path(folder), SimpleNamespace(providers=lambda: (model, model)))
            with self.assertRaisesRegex(ExplainError, "too long for qwen3:4b.*8,192"):
                await service.start("paper_1", OWNER)


class CloudModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_model_that_only_takes_its_own_temperature_still_works(self) -> None:
        bodies = []

        def reply(request):
            bodies.append(json.loads(request.content))
            if "temperature" in bodies[-1]:
                return httpx.Response(400, json={"error": {"message": "Unsupported value: 'temperature' does not support 0"}})
            return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

        provider = PatientProvider(api_key=KEY, model="m", base_url="https://x.example/v1", transport=httpx.MockTransport(reply))
        self.assertEqual(await provider.generate("hi"), "{}")
        self.assertEqual(len(bodies), 2)

    async def test_a_local_openai_style_server_may_write_whole_chapters(self) -> None:
        bodies = []

        def reply(request):
            bodies.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

        await PatientProvider(api_key="local", model="m", base_url="http://127.0.0.1:1234/v1", transport=httpx.MockTransport(reply)).generate("hi")
        self.assertNotIn("max_tokens", bodies[0])


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = Settings(database_url=f"sqlite:///{self.root / 'test.db'}", paper_storage_path=str(self.root / "data" / "papers"))
        self.app = create_app(settings=self.settings)
        self.app.state.explain_service.database = OneDatabase()
        self.client = TestClient(self.app)

    def test_the_example_is_there_without_any_setup(self) -> None:
        page = self.client.get("/api/explain/example").json()
        self.assertEqual((page["title"], len(page["chapters"])), ("Attention Is All You Need", 7))
        self.assertEqual(self.client.get("/api/explain/setup").json(), {"setup": None})

    def test_no_reply_or_log_ever_holds_the_key(self) -> None:
        body = {"service": "openai", "writer_model": "w", "checker_model": "c", "api_key": KEY}
        with self.assertLogs(level="INFO") as logs:
            replies = [self.client.put("/api/explain/setup", json=body), self.client.get("/api/explain/setup")]
            replies.append(self.client.put("/api/explain/setup", json={**body, "service": "nonsense"}))
            replies.append(self.client.put("/api/explain/setup", json={**body, "writer_model": ""}))
        self.assertEqual([reply.status_code for reply in replies], [200, 200, 422, 422])
        self.assertNotIn(KEY, "".join(reply.text for reply in replies) + "".join(logs.output))

    def test_starting_needs_a_deliberate_yes_and_a_setup(self) -> None:
        url = "/api/papers/paper_1/explanation"
        self.assertEqual(self.client.post(url, json={}).status_code, 422)
        self.assertEqual(self.client.post(url, content='{"confirm": true}', headers={"Content-Type": "text/plain"}).status_code, 422)
        reply = self.client.post(url, json={"confirm": True})
        self.assertEqual(reply.status_code, 409)
        self.assertIn("Choose an API key or a local model", reply.text)

    def test_checking_a_claim_through_the_api(self) -> None:
        store = self.app.state.explain_service.setup
        with patch.object(store, "providers", lambda: (FakeWriter(), FakeChecker(reject=("cooks",)))):
            reply = self.client.post("/api/papers/paper_1/claims", json={"confirm": True, "text": "It reaches 28.4 BLEU. It cooks."})
        self.assertEqual([item["status"] for item in reply.json()], ["SUPPORTED", "UNSUPPORTED"])
        self.assertEqual(len(self.client.get("/api/papers/paper_1/claims").json()), 2)

    def test_a_shared_server_refuses(self) -> None:
        with patch.object(type(self.settings), "requires_authentication", property(lambda _: True)):
            self.assertIn(self.client.get("/api/explain/setup").status_code, (401, 403))
            self.assertIn(self.client.post("/api/papers/paper_1/claims", json={"confirm": True, "text": "A."}).status_code, (401, 403))


if __name__ == "__main__":
    unittest.main()
