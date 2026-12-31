"""Explain an imported paper, or check a reader's own claims against it, on the reader's computer."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from ..ai.provider import AIProvider, AIProviderError
from ..db.database import SQLDatabase
from ..models.document import Evidence
from ..models.verification import VerificationStatus
from ..models.walkthrough import ChapterKind, WalkthroughChapter
from .claims import ClaimCheck, chapter_claims, check_claims, own_claims
from .evidence import launch_plans, select_evidence
from .payload import chapter_payload
from .providers import LocalOllamaProvider
from .setup import SetupError, SetupStore
from .sources import Sources
from .writing import MAX_REWRITES, LaunchWriter, Pending, save_text, write_checked

CHAPTERS = len(ChapterKind)
MAX_OWN_CLAIMS = 20
MAX_OWN_CHARS = 4_000
KEPT_OWN_CLAIMS = 100
MIN_PAPER_CHARS = 2_000
logger = logging.getLogger("paperlens.explain")

State = Literal["RUNNING", "PAUSED", "READY"]


class ExplainError(Exception):
    """Something the reader can act on, with the status the API should give."""

    def __init__(self, message: str, status: int = 409) -> None:
        super().__init__(message)
        self.status = status


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paper_id: str
    document_id: str
    writer_model: str
    checker_model: str
    state: State = "RUNNING"
    message: str = ""
    chapters: list[WalkthroughChapter] = Field(default_factory=list)
    checks: dict[str, ClaimCheck] = Field(default_factory=dict)


class OwnCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str
    status: VerificationStatus
    rationale: str
    sources: list[dict[str, Any]]
    checked_by: str
    checked_at: datetime


class OwnChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    items: list[OwnCheck] = Field(default_factory=list)


class ExplainService:
    def __init__(self, database: SQLDatabase, folder: Path, setup: SetupStore | None = None) -> None:
        self.database = database
        self.folder = folder
        self.setup = setup or SetupStore(folder)
        self._runs: dict[str, asyncio.Task[None]] = {}
        self._starting = asyncio.Lock()

    # Files -----------------------------------------------------------------

    def _path(self, owner_id: str, paper_id: str, suffix: str) -> Path:
        # Ids come from our own database, but they end up in a file name, so never trust their shape.
        safe = [re.sub(r"[^A-Za-z0-9_-]", "_", part) for part in (owner_id, paper_id)]
        return self.folder / safe[0] / f"{safe[1]}.{suffix}.json"

    def _paper(self, paper_id: str, owner_id: str) -> tuple[Any, str, list[Evidence]]:
        paper = self.database.get_by_id(paper_id, owner_id)
        document = self.database.get_document(paper_id, owner_id)
        if paper is None or document is None:
            raise ExplainError("Paper not found.", 404)
        return paper, document.id, select_evidence(self.database.get_evidence_for_document(paper_id, document.id, owner_id))

    @staticmethod
    def _readable(evidence: list[Evidence]) -> None:
        if sum(len(item.source_text) for item in evidence) < MIN_PAPER_CHARS:
            raise ExplainError("PaperLens found almost no text in this PDF. It may be a scan, which PaperLens can't read yet.")

    def _load(self, paper_id: str, owner_id: str, document_id: str) -> Explanation | None:
        path = self._path(owner_id, paper_id, "explanation")
        if not path.exists():
            return None
        stored = Explanation.model_validate_json(path.read_text(encoding="utf-8"))
        # The paper was imported again, so the old sources no longer match it.
        return stored if stored.document_id == document_id else None

    def _save(self, explanation: Explanation, owner_id: str) -> None:
        save_text(self._path(owner_id, explanation.paper_id, "explanation"), explanation.model_dump_json(indent=2))

    # Reading ---------------------------------------------------------------

    def running(self, paper_id: str) -> bool:
        task = self._runs.get(paper_id)
        return task is not None and not task.done()

    def current(self, paper_id: str, owner_id: str) -> dict[str, Any]:
        paper, document_id, evidence = self._paper(paper_id, owner_id)
        size = sum(len(item.source_text) for item in evidence)
        about = {
            "paperId": paper_id, "title": paper.metadata.title, "authors": paper.metadata.authors,
            "arxivUrl": f"https://arxiv.org/abs/{paper.metadata.arxiv_id}" if paper.metadata.arxiv_id else None,
            "characters": size, "totalChapters": CHAPTERS,
            "requests": {"usual": CHAPTERS * 2, "most": CHAPTERS * 2 * (MAX_REWRITES + 1)},
        }
        stored = self._load(paper_id, owner_id, document_id)
        if stored is None:
            return {**about, "state": "NOT_STARTED", "message": "", "chapters": [], "sources": {}, "counts": {}}
        state, message = stored.state, stored.message
        if state == "RUNNING" and not self.running(paper_id):
            state, message = "PAUSED", "PaperLens was closed before this finished."
        sources = Sources({item.id: item for item in evidence})
        chapters = [chapter_payload(chapter, chapter.widgets, stored.checks, sources) for chapter in stored.chapters]
        statuses = [stored.checks[claim.key].status for chapter in stored.chapters for claim in chapter_claims(chapter)]
        return {
            **about, "state": state, "message": message, "writerModel": stored.writer_model, "checkerModel": stored.checker_model,
            "chapters": chapters, "sources": sources.items, "counts": {status.value: statuses.count(status) for status in VerificationStatus},
        }

    # Writing ---------------------------------------------------------------

    async def _ready(self, evidence: list[Evidence]) -> tuple[AIProvider, AIProvider]:
        self._readable(evidence)
        try:
            writer, checker = self.setup.providers()
        except SetupError as exc:
            raise ExplainError(str(exc)) from exc
        # Everything sent around the paper: instructions, reply format and, when checking, a chapter's sentences.
        size = sum(len(item.source_text) + 120 for item in evidence) + 24_000
        for provider in {writer.model: writer, checker.model: checker}.values():
            if isinstance(provider, LocalOllamaProvider):
                try:
                    limit = await provider.context_limit()
                except AIProviderError as exc:
                    raise ExplainError(str(exc)) from exc
                needed = provider.tokens_for("x" * size)
                if limit is not None and needed > limit:
                    raise ExplainError(f"This paper is too long for {provider.model}. It needs room for about {needed:,} tokens and the model has {limit:,}. Choose a model with a longer context.")
        return writer, checker

    async def start(self, paper_id: str, owner_id: str, *, fresh: bool = False) -> dict[str, Any]:
        async with self._starting:
            if self.running(paper_id):
                return self.current(paper_id, owner_id)
            _, document_id, evidence = self._paper(paper_id, owner_id)
            writer, checker = await self._ready(evidence)
            stored = None if fresh else self._load(paper_id, owner_id, document_id)
            if stored is not None and stored.state == "READY":
                return self.current(paper_id, owner_id)
            if stored is not None and stored.chapters and (stored.writer_model, stored.checker_model) != (writer.model, checker.model):
                raise ExplainError(f"This page was started with {stored.writer_model} and {stored.checker_model}. Switch back to those models to continue, or start again.")
            if stored is None or not stored.chapters:
                stored = Explanation(paper_id=paper_id, document_id=document_id, writer_model=writer.model, checker_model=checker.model)
            stored = stored.model_copy(update={"state": "RUNNING", "message": ""})
            if fresh:
                self._path(owner_id, paper_id, "pending").unlink(missing_ok=True)
            self._save(stored, owner_id)
            self._runs[paper_id] = asyncio.create_task(self._run(stored, owner_id, writer, checker, evidence))
        return self.current(paper_id, owner_id)

    async def stop(self, paper_id: str, owner_id: str) -> dict[str, Any]:
        self._paper(paper_id, owner_id)
        task = self._runs.get(paper_id)
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        return self.current(paper_id, owner_id)

    async def wait(self, paper_id: str) -> None:
        if paper_id in self._runs:
            await asyncio.gather(self._runs[paper_id], return_exceptions=True)

    def _pending(self, explanation: Explanation, chapter_id: str, path: Path) -> Pending:
        fresh = Pending(
            document_id=explanation.document_id, writer_model=explanation.writer_model,
            checker_model=explanation.checker_model, chapter_id=chapter_id,
        )
        if not path.exists():
            return fresh
        stored = Pending.model_validate_json(path.read_text(encoding="utf-8"))
        return stored if stored.model_copy(update={"attempts": []}) == fresh else fresh

    async def _run(self, explanation: Explanation, owner_id: str, writer: AIProvider, checker: AIProvider, evidence: list[Evidence]) -> None:
        def pause(message: str) -> None:
            self._save(explanation.model_copy(update={"state": "PAUSED", "message": message}), owner_id)

        path = self._path(owner_id, explanation.paper_id, "pending")
        try:
            chapter_writer = LaunchWriter(writer, evidence_limit=100_000, evidence_chars=2_000_000, snippet_chars=20_000)
            for plan in launch_plans([item.id for item in evidence]):
                if plan.id in {chapter.id for chapter in explanation.chapters}:
                    continue
                best = await write_checked(plan, chapter_writer, checker, evidence, self._pending(explanation, plan.id, path), path)
                explanation = explanation.model_copy(update={
                    "chapters": [*explanation.chapters, best.chapter], "checks": {**explanation.checks, **(best.checks or {})},
                })
                self._save(explanation, owner_id)
                path.unlink(missing_ok=True)
            self._save(explanation.model_copy(update={"state": "READY"}), owner_id)
        except asyncio.CancelledError:
            pause("You stopped it.")
            raise
        except AIProviderError as exc:
            pause(str(exc))
        except Exception:  # noqa: BLE001 - a background task has nobody else to tell
            logger.exception("Explaining a paper failed")
            pause("Something went wrong inside PaperLens.")

    # A reader's own claims ---------------------------------------------------

    def _own(self, paper_id: str, owner_id: str, document_id: str) -> OwnChecks:
        path = self._path(owner_id, paper_id, "claims")
        stored = OwnChecks.model_validate_json(path.read_text(encoding="utf-8")) if path.exists() else None
        return stored if stored and stored.document_id == document_id else OwnChecks(document_id=document_id)

    def own_checks(self, paper_id: str, owner_id: str) -> list[OwnCheck]:
        _, document_id, _ = self._paper(paper_id, owner_id)
        return self._own(paper_id, owner_id, document_id).items

    async def check_own(self, paper_id: str, owner_id: str, text: str) -> list[OwnCheck]:
        claims = own_claims(text)
        if not claims:
            raise ExplainError("Type at least one claim.", 422)
        if len(claims) > MAX_OWN_CLAIMS or len(text) > MAX_OWN_CHARS:
            raise ExplainError(f"Check at most {MAX_OWN_CLAIMS} sentences at a time.", 422)
        _, document_id, evidence = self._paper(paper_id, owner_id)
        _, checker = await self._ready(evidence)
        try:
            checks = await check_claims(checker, claims, evidence)
        except AIProviderError as exc:
            raise ExplainError(str(exc), 502) from exc
        now, items = datetime.now(timezone.utc), []
        for claim in claims:
            sources = Sources({item.id: item for item in evidence})
            check = checks[claim.key]
            sources.for_check(check)
            items.append(OwnCheck(text=claim.text, status=check.status, rationale=check.rationale, sources=list(sources.items.values()), checked_by=checker.model, checked_at=now))
        stored = self._own(paper_id, owner_id, document_id)
        kept = [item for item in stored.items if item.text not in {new.text for new in items}]
        stored = stored.model_copy(update={"items": [*items, *kept][:KEPT_OWN_CLAIMS]})
        save_text(self._path(owner_id, paper_id, "claims"), stored.model_dump_json(indent=2))
        return stored.items
