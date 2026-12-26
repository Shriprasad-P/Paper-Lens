"""Run a Guided Walkthrough in the background, one persisted chapter at a time."""

from __future__ import annotations

import asyncio
import time
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Literal

from ..ai.provider import AIProvider
from ..core.config import Settings
from ..db.database import SQLDatabase
from ..interactive.service import InteractivePaperError, InteractivePaperService
from ..models.document import ExtractionStatus
from ..models.verification import VerificationStatus
from ..models.walkthrough import (
    WALKTHROUGH_PROMPT_VERSION,
    WALKTHROUGH_SCHEMA_VERSION,
    ChapterStatus,
    Walkthrough,
    WalkthroughChapter,
    WalkthroughStatus,
)
from ..verification.verifier import FaithfulnessVerifier
from .checker import check_chapter, check_why
from .planner import ChapterPlan, plan_chapters
from .widgets import plan_widgets
from .writer import ChapterWriter, placeholder_chapter

logger = logging.getLogger("paperlens.walkthrough")

MIN_CHAPTERS = 3
_UNFINISHED = {ChapterStatus.PLANNED, ChapterStatus.GENERATING, ChapterStatus.FAILED}

# One running generation per (owner, paper) in this process.
ACTIVE_RUNS: dict[tuple[str, str], asyncio.Future] = {}
START_LOCKS: dict[tuple[str, str], asyncio.Lock] = {}


class WalkthroughError(Exception):
    """Expected walkthrough failure with a stable code."""

    def __init__(self, code: Literal["NOT_FOUND", "INSUFFICIENT_STRUCTURE"], message: str) -> None:
        super().__init__(message)
        self.code = code


def walkthrough_cache_key(
    *,
    owner_id: str,
    paper_id: str,
    document_hash: str | None,
    interactive_cache_key: str,
    provider: str | None,
    model: str | None,
    schema_version: str,
    prompt_version: str,
    verify_enabled: bool,
) -> str:
    parts = [
        owner_id, paper_id, document_hash or "", interactive_cache_key, provider or "", model or "",
        schema_version, prompt_version, "verify" if verify_enabled else "no-verify",
    ]
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode("utf-8")).hexdigest()


def _unfinished(walkthrough: Walkthrough) -> bool:
    return any(chapter.status in _UNFINISHED for chapter in walkthrough.chapters)


def _final_status(chapters: list[WalkthroughChapter]) -> WalkthroughStatus:
    ready = sum(1 for chapter in chapters if chapter.status == ChapterStatus.READY)
    if ready == 0:
        return WalkthroughStatus.FAILED
    return WalkthroughStatus.COMPLETED if ready == len(chapters) else WalkthroughStatus.PARTIAL


class WalkthroughService:
    PROMPT_VERSION = WALKTHROUGH_PROMPT_VERSION
    SCHEMA_VERSION = WALKTHROUGH_SCHEMA_VERSION

    def __init__(
        self,
        database: SQLDatabase,
        provider: AIProvider,
        interactive: InteractivePaperService,
        *,
        settings: Settings | None = None,
    ) -> None:
        self.database = database
        self.provider = provider
        self.interactive = interactive
        self.settings = settings or Settings.from_env()
        self.writer = ChapterWriter(provider)
        self.verifier = FaithfulnessVerifier(provider, settings=self.settings)

    @property
    def model_name(self) -> str:
        return getattr(self.provider, "model", self.settings.ai_model)

    def _is_active(self, key: tuple[str, str]) -> bool:
        task = ACTIVE_RUNS.get(key)
        return task is not None and not task.done()

    def _stored_if_fresh(self, paper_id: str, owner_id: str) -> Walkthrough | None:
        document = self.database.get_document(paper_id, owner_id)
        if document is None:
            return None
        stored = self.database.get_walkthrough(paper_id, owner_id)
        if stored is None:
            return None
        if (
            stored.document_hash != document.document_hash
            or stored.schema_version != self.SCHEMA_VERSION
            or stored.prompt_version != self.PROMPT_VERSION
            or (self.settings.walkthrough_widgets_enabled and not stored.widgets_enabled)
        ):
            return None
        return stored

    def _visible(self, walkthrough: Walkthrough) -> Walkthrough:
        """With the widgets flag off, a stored walkthrough is shown without its widgets."""

        if self.settings.walkthrough_widgets_enabled or not any(chapter.widgets or chapter.why_this_design for chapter in walkthrough.chapters):
            return walkthrough
        return walkthrough.model_copy(
            update={
                "chapters": [
                    chapter.model_copy(update={"widgets": [], "why_this_design": None, "why_evidence_ids": [], "why_checked": False})
                    for chapter in walkthrough.chapters
                ]
            }
        )

    def current(self, paper_id: str, owner_id: str) -> Walkthrough | None:
        """The stored walkthrough if it still matches the document; never a stale one."""

        stored = self._stored_if_fresh(paper_id, owner_id)
        if stored is None:
            return None
        stored = self._visible(stored)
        if stored.status == WalkthroughStatus.RUNNING and not self._is_active((owner_id, paper_id)):
            # The process stopped mid-run; report what is true so the reader can offer a retry.
            chapters = [
                chapter.model_copy(update={"status": ChapterStatus.FAILED, "error": "This chapter was interrupted. Try again."})
                if chapter.status in {ChapterStatus.PLANNED, ChapterStatus.GENERATING}
                else chapter
                for chapter in stored.chapters
            ]
            return stored.model_copy(update={"status": _final_status(chapters), "chapters": chapters})
        return stored

    def _insufficient_message(self, paper_id: str, owner_id: str) -> str:
        """Say why a thin paper is thin: an AI model that was down is not the paper's fault."""

        record = self.database.get_analysis_record(paper_id, owner_id)
        if record is not None:
            for state in record[0].extraction.values():
                if state.status == ExtractionStatus.FAILED and state.retryable and state.error:
                    return (
                        f"PaperLens could not analyse this paper because its AI model was not available. {state.error} "
                        "Fix that, reopen the paper to re-run the analysis, then try again."
                    )
        return "This paper does not have enough structure for a walkthrough yet."

    async def wait_idle(self, paper_id: str, owner_id: str) -> None:
        task = ACTIVE_RUNS.get((owner_id, paper_id))
        if task is not None:
            await asyncio.shield(task)

    async def start(self, paper_id: str, owner_id: str) -> Walkthrough:
        key = (owner_id, paper_id)
        lock = START_LOCKS.setdefault(key, asyncio.Lock())
        async with lock:
            document = self.database.get_document(paper_id, owner_id)
            if document is None:
                raise WalkthroughError("NOT_FOUND", "Paper not found.")
            stored = self._stored_if_fresh(paper_id, owner_id)
            if self._is_active(key):
                if stored is not None:
                    return self._visible(stored)
                # The document changed under a running task: stop it before starting over.
                old = ACTIVE_RUNS[key]
                old.cancel()
                await asyncio.gather(old, return_exceptions=True)
            if stored is not None and stored.status != WalkthroughStatus.RUNNING and not _unfinished(stored):
                return self._visible(stored)
            try:
                interactive = await self.interactive.get_or_assemble(paper_id, owner_id)
            except InteractivePaperError as exc:
                raise WalkthroughError("NOT_FOUND", "Paper not found.") from exc
            plans = plan_chapters(interactive, max_chapters=self.settings.walkthrough_max_chapters)
            if len(plans) < MIN_CHAPTERS:
                raise WalkthroughError("INSUFFICIENT_STRUCTURE", self._insufficient_message(paper_id, owner_id))
            now = datetime.now(timezone.utc)
            walkthrough = Walkthrough(
                paper_id=paper_id,
                document_id=document.id,
                document_hash=document.document_hash,
                interactive_cache_key=interactive.cache_key,
                cache_key=walkthrough_cache_key(
                    owner_id=owner_id,
                    paper_id=paper_id,
                    document_hash=document.document_hash,
                    interactive_cache_key=interactive.cache_key,
                    provider=self.settings.ai_provider,
                    model=self.model_name,
                    schema_version=self.SCHEMA_VERSION,
                    prompt_version=self.PROMPT_VERSION,
                    verify_enabled=self.settings.walkthrough_verify_enabled,
                ),
                provider=self.settings.ai_provider,
                model=self.model_name,
                status=WalkthroughStatus.RUNNING,
                widgets_enabled=self.settings.walkthrough_widgets_enabled,
                chapters=self._merge(plans, self._visible(stored) if stored else None),
                generated_at=stored.generated_at if stored else now,
                updated_at=now,
            )
            self.database.save_walkthrough(walkthrough, owner_id=owner_id)
            task = asyncio.ensure_future(self._run_guarded(paper_id, owner_id, plans))
            ACTIVE_RUNS[key] = task
            task.add_done_callback(lambda done, k=key: ACTIVE_RUNS.pop(k, None) if ACTIVE_RUNS.get(k) is done else None)
            return walkthrough

    @staticmethod
    def _merge(plans: list[ChapterPlan], stored: Walkthrough | None) -> list[WalkthroughChapter]:
        existing = {chapter.id: chapter for chapter in stored.chapters} if stored else {}
        chapters: list[WalkthroughChapter] = []
        for plan in plans:
            kept = existing.get(plan.id)
            if (
                kept is not None
                and kept.kind == plan.kind
                and kept.source_block_ids == plan.source_block_ids
                and kept.status in {ChapterStatus.READY, ChapterStatus.DROPPED}
            ):
                chapters.append(kept)
                continue
            chapters.append(
                WalkthroughChapter(
                    id=plan.id,
                    kind=plan.kind,
                    title=plan.title,
                    evidence_ids=plan.evidence_ids,
                    source_block_ids=plan.source_block_ids,
                    diagram_source=plan.diagram_source,
                    status=ChapterStatus.PLANNED,
                )
            )
        return chapters

    @staticmethod
    def _widgets_for(plan: ChapterPlan, paper, document, used_figures: set[str] | None = None) -> list:
        try:
            return plan_widgets(plan, paper, document, used_figures=used_figures)
        except Exception:  # noqa: BLE001 - a widget problem must never cost the chapter
            logger.exception("Walkthrough widget planning failed")
            return []

    async def _run_guarded(self, paper_id: str, owner_id: str, plans: list[ChapterPlan]) -> None:
        try:
            await self.run(paper_id, owner_id, plans)
        except Exception:  # noqa: BLE001 - a background run must never raise into the event loop
            logger.exception("Walkthrough run failed")

    async def run(self, paper_id: str, owner_id: str, plans: list[ChapterPlan] | None = None) -> Walkthrough:
        document = self.database.get_document(paper_id, owner_id)
        walkthrough = self.database.get_walkthrough(paper_id, owner_id)
        if document is None or walkthrough is None:
            raise WalkthroughError("NOT_FOUND", "Paper not found.")
        if plans is None:
            interactive = await self.interactive.get_or_assemble(paper_id, owner_id)
            plans = plan_chapters(interactive, max_chapters=self.settings.walkthrough_max_chapters)
        plan_by_id = {plan.id: plan for plan in plans}
        evidence = {item.id: item for item in self.database.get_evidence_for_document(paper_id, document.id, owner_id)}

        def store(updated: Walkthrough) -> Walkthrough:
            updated = updated.model_copy(update={"updated_at": datetime.now(timezone.utc)})
            self.database.save_walkthrough(updated, owner_id=owner_id)
            return updated

        widget_paper = None
        if self.settings.walkthrough_widgets_enabled:
            try:
                widget_paper = await self.interactive.get_or_assemble(paper_id, owner_id)
            except Exception:  # noqa: BLE001 - widgets are optional; chapters still run without them
                logger.exception("Walkthrough widgets unavailable")

        used_figures = {
            widget.figure_id for kept in walkthrough.chapters for widget in kept.widgets if widget.kind == "figure_viewer"
        }
        state_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(max(1, self.settings.walkthrough_concurrency))

        async def set_chapter(index: int, updated: WalkthroughChapter) -> None:
            nonlocal walkthrough
            async with state_lock:
                chapters = list(walkthrough.chapters)
                chapters[index] = updated
                walkthrough = store(walkthrough.model_copy(update={"chapters": chapters}))

        async def process(index: int, chapter: WalkthroughChapter) -> None:
            plan = plan_by_id.get(chapter.id)
            if chapter.status not in _UNFINISHED or plan is None:
                return
            async with semaphore:
                await set_chapter(index, chapter.model_copy(update={"status": ChapterStatus.GENERATING, "error": None}))
                started = time.perf_counter()
                try:
                    written = await self.writer.write(
                        plan, evidence, set(plan.evidence_ids), include_why=self.settings.walkthrough_widgets_enabled
                    )
                    written_at = time.perf_counter()
                    if self.settings.walkthrough_verify_enabled and written.status == ChapterStatus.READY:
                        check = await check_chapter(
                            written,
                            verifier=self.verifier,
                            evidence=evidence,
                            paper_id=paper_id,
                            document_id=document.id,
                            document_hash=document.document_hash,
                            owner_id=owner_id,
                            provider_name=self.settings.ai_provider,
                            model_name=self.model_name,
                        )
                        written = written.model_copy(update={"check": check})
                        if written.why_this_design:
                            why_check = await check_why(
                                written,
                                verifier=self.verifier,
                                evidence=evidence,
                                paper_id=paper_id,
                                document_id=document.id,
                                document_hash=document.document_hash,
                                owner_id=owner_id,
                                provider_name=self.settings.ai_provider,
                                model_name=self.model_name,
                            )
                            # A reason the paper does not clearly state is dropped, never shown.
                            if why_check.status == VerificationStatus.SUPPORTED:
                                written = written.model_copy(update={"why_checked": True})
                            else:
                                written = written.model_copy(update={"why_this_design": None, "why_evidence_ids": []})
                    if widget_paper is not None and written.status == ChapterStatus.READY:
                        written = written.model_copy(update={"widgets": self._widgets_for(plan, widget_paper, document, used_figures)})
                    logger.info(
                        "walkthrough chapter %s: write=%.1fs check+widgets=%.1fs",
                        chapter.id, written_at - started, time.perf_counter() - written_at,
                    )
                except Exception:  # noqa: BLE001 - one bad chapter must not stop the run
                    logger.exception("Walkthrough chapter failed")
                    written = placeholder_chapter(plan, ChapterStatus.FAILED, "This chapter could not be generated.")
                await set_chapter(index, written)

        run_started = time.perf_counter()
        await asyncio.gather(*(process(index, chapter) for index, chapter in enumerate(list(walkthrough.chapters))))
        logger.info("walkthrough run for %s finished in %.1fs", paper_id, time.perf_counter() - run_started)

        walkthrough = store(walkthrough.model_copy(update={"status": _final_status(walkthrough.chapters)}))
        return walkthrough
