import dataclasses
import time
import unittest

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.core.hardening import _rate_bucket
from backend.app.main import create_app
from backend.app.models.walkthrough import ChapterKind, ChapterStatus, Walkthrough, WalkthroughChapter, WalkthroughStatus
from backend.app.walkthrough import service as walkthrough_service
from backend.app.walkthrough.service import WalkthroughService
from backend.tests.test_extraction import _document_fixture
from backend.tests.test_phase13a_auth import _paper
from backend.tests.test_walkthrough_service import ChapterProvider, StubInteractive, _interactive_paper, _with_results_table


def _client(*, thin: bool = False, settings: Settings | None = None):
    walkthrough_service.ACTIVE_RUNS.clear()
    walkthrough_service.START_LOCKS.clear()
    db, paper_id = _document_fixture()
    _with_results_table(db, paper_id)
    settings = settings or Settings(ai_provider="mock", ai_model="fixture-model", database_url="sqlite:///:memory:")
    provider = ChapterProvider()
    service = WalkthroughService(db, provider, StubInteractive(_interactive_paper(paper_id, thin=thin)), settings=settings)
    app = create_app(settings=settings, database=db, walkthrough_service=service)
    return TestClient(app), paper_id, provider, db


def _wait_for(client: TestClient, paper_id: str, status: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    body = None
    while time.time() < deadline:
        body = client.get(f"/api/papers/{paper_id}/walkthrough").json()
        if body and body["status"] == status:
            return body
        time.sleep(0.05)
    raise AssertionError(f"walkthrough never reached {status}: {body}")


class WalkthroughApiTests(unittest.TestCase):
    def test_get_before_post_is_null(self) -> None:
        client, paper_id, _, _ = _client()
        with client:
            response = client.get(f"/api/papers/{paper_id}/walkthrough")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json())

    def test_post_returns_202_running_then_get_completes(self) -> None:
        client, paper_id, _, _ = _client()
        with client:
            started = client.post(f"/api/papers/{paper_id}/walkthrough")
            self.assertEqual(started.status_code, 202)
            self.assertEqual(started.json()["status"], "RUNNING")
            self.assertEqual(len(started.json()["chapters"]), 7)
            done = _wait_for(client, paper_id, "COMPLETED")
        self.assertTrue(all(chapter["status"] == "READY" for chapter in done["chapters"]))
        self.assertEqual(done["chapters"][0]["kind"], "BIG_PICTURE")

    def test_get_walkthrough_includes_widgets_when_enabled(self) -> None:
        settings = Settings(ai_provider="mock", ai_model="fixture-model", database_url="sqlite:///:memory:", walkthrough_widgets_enabled=True)
        client, paper_id, _, _ = _client(settings=settings)
        with client:
            client.post(f"/api/papers/{paper_id}/walkthrough")
            done = _wait_for(client, paper_id, "COMPLETED")
        kinds = [widget["kind"] for chapter in done["chapters"] for widget in chapter["widgets"]]
        self.assertEqual(kinds, ["figure_viewer", "equation_walker", "attention_demo", "results_explorer"])
        self.assertTrue(done["widgets_enabled"])

    def test_double_post_returns_same_run(self) -> None:
        client, paper_id, provider, _ = _client()
        with client:
            first = client.post(f"/api/papers/{paper_id}/walkthrough")
            second = client.post(f"/api/papers/{paper_id}/walkthrough")
            _wait_for(client, paper_id, "COMPLETED")
            third = client.post(f"/api/papers/{paper_id}/walkthrough")
        self.assertEqual(first.json()["cache_key"], second.json()["cache_key"])
        self.assertEqual(third.status_code, 202)
        self.assertEqual(third.json()["status"], "COMPLETED")
        self.assertEqual(len(provider.chapter_calls), 7)

    def test_unknown_paper_404(self) -> None:
        client, _, _, _ = _client()
        with client:
            self.assertEqual(client.post("/api/papers/paper_missing/walkthrough").status_code, 404)
            self.assertEqual(client.get("/api/papers/paper_missing/walkthrough").status_code, 404)

    def test_insufficient_structure_409_has_message(self) -> None:
        client, paper_id, provider, _ = _client(thin=True)
        with client:
            response = client.post(f"/api/papers/{paper_id}/walkthrough")
        self.assertEqual(response.status_code, 409)
        self.assertIn("does not have enough structure for a walkthrough yet", response.json()["detail"])
        self.assertEqual(provider.chapter_calls, [])

    def test_production_without_ai_flag_503(self) -> None:
        client, paper_id, provider, _ = _client()
        with client:
            client.app.state.settings = dataclasses.replace(
                client.app.state.settings, environment="production", ai_analysis_enabled=False
            )
            response = client.post(f"/api/papers/{paper_id}/walkthrough")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(provider.chapter_calls, [])

    def test_walkthrough_post_uses_the_ai_rate_bucket(self) -> None:
        self.assertEqual(_rate_bucket("/api/papers/p1/walkthrough", "POST"), "ai")
        self.assertIsNone(_rate_bucket("/api/papers/p1/walkthrough", "GET"))


class WalkthroughOwnershipTests(unittest.TestCase):
    def test_other_user_cannot_read(self) -> None:
        walkthrough_service.ACTIVE_RUNS.clear()
        db_settings = Settings(environment="test", auth_required=True, database_url="sqlite:///:memory:", ai_provider="none")
        from backend.app.db.database import SQLDatabase

        db = SQLDatabase("sqlite:///:memory:")
        app = create_app(settings=db_settings, database=db)
        a, b = TestClient(app), TestClient(app)
        password = "correct horse battery staple"
        user_a = a.post("/api/auth/register", json={"email": "a@example.com", "password": password}).json()["user"]["id"]
        b.post("/api/auth/register", json={"email": "b@example.com", "password": password})
        _paper(db, user_a, "paper_a", "1111.11111")
        db.save_walkthrough(
            Walkthrough(
                paper_id="paper_a",
                document_id=db.get_document("paper_a", user_a).id,
                document_hash=db.get_document("paper_a", user_a).document_hash,
                interactive_cache_key="ick",
                cache_key="ck",
                status=WalkthroughStatus.COMPLETED,
                chapters=[
                    WalkthroughChapter(id="chapter_00_big_picture", kind=ChapterKind.BIG_PICTURE, title="T", status=ChapterStatus.READY)
                ],
            ),
            owner_id=user_a,
        )
        own = a.get("/api/papers/paper_a/walkthrough")
        self.assertEqual(own.status_code, 200)
        self.assertEqual(own.json()["status"], "COMPLETED")
        self.assertEqual(b.get("/api/papers/paper_a/walkthrough").status_code, 404)
        self.assertEqual(b.post("/api/papers/paper_a/walkthrough").status_code, 404)


if __name__ == "__main__":
    unittest.main()
