"""Write, check and rewrite the launch chapters, saving after each one so a run can resume."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal, TypeVar

import httpx
from pydantic import BaseModel, ConfigDict, Field

from ..app.ai.provider import AIProvider, AIProviderError, OpenAICompatibleProvider
from ..app.db.database import SQLDatabase
from ..app.models.document import Evidence
from ..app.models.paper import IngestedPaper
from ..app.models.verification import VerificationStatus
from ..app.models.walkthrough import ChapterStatus, WalkthroughChapter
from ..app.walkthrough.planner import ChapterPlan
from ..app.walkthrough.validator import MAX_SIMPLE_TEXT_CHARS
from ..app.walkthrough.writer import ChapterWriter
from .claims import ClaimCheck, chapter_claims, check_claims
from .evidence import launch_plans, select_evidence

PAPERS = {"attention": "1706.03762", "lora": "2106.09685", "qlora": "2305.14314"}
MAX_REWRITES = 2
MAX_HAND_FIXES = 2
BUSY_WAITS = (10, 30, 60, 120, 120)
# For leaving it running: each refusal may use up free quota, so try rarely for about three hours.
PATIENT_WAITS = (60, 600, 1200, 1800, 3600, 3600)
logger = logging.getLogger("paperlens.launch")
T = TypeVar("T", bound=BaseModel)


# The validator cuts simple_text at MAX_SIMPLE_TEXT_CHARS, which can end a chapter halfway through an explanation.
_LAUNCH_RULES = f"""LIMITS FOR THIS CHAPTER:
- simple_text: at most {MAX_SIMPLE_TEXT_CHARS - 300} characters. Cover fewer things rather than stopping partway through one.
- In simple_text give only the few numbers a newcomer needs. Put the rest in technical_text.
- Every sentence outside analogy is checked against the paper. Put general background only in the glossary, as GENERAL_KNOWLEDGE."""


class LaunchWriter(ChapterWriter):
    def _system_prompt(self) -> str:
        return f"{super()._system_prompt()}\n\n{_LAUNCH_RULES}"


class LaunchDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str
    paper_id: str
    document_id: str
    writer_model: str
    checker_model: str
    chapters: list[WalkthroughChapter] = Field(default_factory=list)


class ChecksFile(BaseModel):
    """Verdicts, with the paper text and model they were made with. They mean nothing for any other."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    checker_model: str
    checks: dict[str, ClaimCheck] = Field(default_factory=dict)


class Attempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chapter: WalkthroughChapter
    checks: dict[str, ClaimCheck] | None = None


class Pending(BaseModel):
    """Paid-for versions of the chapter in progress, kept until one of them is chosen."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    writer_model: str
    checker_model: str
    chapter_id: str
    attempts: list[Attempt] = Field(default_factory=list)


def _daily_quota_used(error: AIProviderError) -> bool:
    """Google names the exhausted quota in the reply, for example GenerateRequestsPerDayPerProjectPerModel-FreeTier."""

    cause = error.__cause__
    return error.code == "RATE_LIMIT" and isinstance(cause, httpx.HTTPStatusError) and "PerDay" in cause.response.text


def _refusal(response: httpx.Response, key: str | None) -> str:
    """The service's own reason, such as an invalid key, with anything that looks like a key removed."""

    try:
        body = response.json()
        reason = str((body[0] if isinstance(body, list) else body)["error"]["message"])
    except (ValueError, KeyError, IndexError, TypeError):
        reason = ""
    if key:
        reason = reason.replace(key, "[key]")
    reason = " ".join(re.sub(r"AIza[\w-]+", "[key]", reason).split())[:300]
    return f"refused the request ({response.status_code})" + (f": {reason}" if reason else ".")


class LaunchProvider(OpenAICompatibleProvider):
    """The app's adapter only shows the schema after a failure; here every request is paid for, so show it first."""

    wait = staticmethod(asyncio.sleep)
    busy_waits: tuple[int, ...] = BUSY_WAITS
    _gave_up: AIProviderError | None = None

    def _stop(self, message: str, code: str) -> AIProviderError:
        # The chapter writer retries once on any error. Remembering this one keeps that from spending more requests.
        self._gave_up = AIProviderError(message, retryable=False, code=code)
        return self._gave_up

    async def generate(self, prompt: str, system_prompt: str | None = None) -> str:
        """Free models are often busy for minutes, far longer than the app's own quick retries allow for."""

        if self._gave_up is not None:
            raise self._gave_up
        for seconds in (*self.busy_waits, None):
            try:
                return await super().generate(prompt, system_prompt)
            except AIProviderError as exc:
                if not exc.retryable:
                    if isinstance(exc.__cause__, httpx.HTTPStatusError):
                        raise self._stop(f"{self.model} {_refusal(exc.__cause__.response, self.api_key)}", exc.code) from exc
                    raise
                if _daily_quota_used(exc):
                    raise self._stop(f"{self.model} has used up today's quota.", exc.code) from exc
                if seconds is None:
                    raise self._stop(f"{self.model} is busy or over its limit ({exc.code}).", exc.code) from exc
                again = f"{seconds} seconds" if seconds <= 120 else f"{seconds // 60} minutes"
                logger.warning("%s is busy (%s). Trying again in %s.", self.model, exc.code, again)
                await self.wait(seconds)
        raise AssertionError("unreachable")

    async def generate_structured(self, prompt: str, schema: type[T]) -> T:
        shown = f"{prompt}\n\nJSON SCHEMA FOR YOUR REPLY\n{json.dumps(schema.model_json_schema())}"
        return await super().generate_structured(shown, schema)


def launch_provider(role: Literal["writer", "checker"], env: Mapping[str, str]) -> LaunchProvider:
    def setting(name: str) -> str:
        value = env.get(name, "").strip()
        if not value:
            raise SystemExit(f"Set {name} in this terminal first.")
        return value

    key, base_url, model = setting("LAUNCH_API_KEY"), setting("LAUNCH_BASE_URL"), setting(f"LAUNCH_{role.upper()}_MODEL")
    if not base_url.startswith("https://"):
        raise SystemExit("LAUNCH_BASE_URL must start with https:// so the key is never sent in the clear.")
    provider = LaunchProvider(api_key=key, model=model, base_url=base_url, timeout=300)
    if env.get("LAUNCH_PATIENT"):
        provider.busy_waits = PATIENT_WAITS
    return provider


def ensure_two_models(env: Mapping[str, str]) -> None:
    writer, checker = env.get("LAUNCH_WRITER_MODEL", "").strip(), env.get("LAUNCH_CHECKER_MODEL", "").strip()
    if writer and writer == checker:
        raise SystemExit("LAUNCH_CHECKER_MODEL must name a different model from LAUNCH_WRITER_MODEL, so they do not share mistakes.")


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    temporary.replace(path)


def load_draft(slug: str, root: Path) -> LaunchDraft:
    path = root / slug / "draft.json"
    if not path.exists():
        raise SystemExit(f"There is no draft for {slug} yet. Run: python -m backend.launch draft {slug}")
    return LaunchDraft.model_validate_json(path.read_text(encoding="utf-8"))


def _save_draft(draft: LaunchDraft, root: Path) -> None:
    _save(root / draft.slug / "draft.json", draft.model_dump_json(indent=2))


def load_checks(draft: LaunchDraft, root: Path) -> dict[str, ClaimCheck]:
    path = root / draft.slug / "checks.json"
    if not path.exists():
        return {}
    stored = ChecksFile.model_validate_json(path.read_text(encoding="utf-8"))
    if (stored.document_id, stored.checker_model) != (draft.document_id, draft.checker_model):
        return {}
    return stored.checks


def _save_checks(draft: LaunchDraft, checks: dict[str, ClaimCheck], root: Path) -> None:
    ordered = {key: checks[key] for key in sorted(checks)}
    stored = ChecksFile(document_id=draft.document_id, checker_model=draft.checker_model, checks=ordered)
    _save(root / draft.slug / "checks.json", stored.model_dump_json(indent=2))


def _load_pending(draft: LaunchDraft, chapter_id: str, root: Path) -> Pending:
    fresh = Pending(
        document_id=draft.document_id, writer_model=draft.writer_model, checker_model=draft.checker_model, chapter_id=chapter_id
    )
    path = root / draft.slug / "pending.json"
    if not path.exists():
        return fresh
    stored = Pending.model_validate_json(path.read_text(encoding="utf-8"))
    same = stored.model_copy(update={"attempts": []}) == fresh
    return stored if same else fresh


def find_paper(slug: str, database: SQLDatabase) -> IngestedPaper:
    arxiv_id = PAPERS[slug]
    matches = [paper for paper in database.list_papers() if re.sub(r"v\d+$", "", paper.metadata.arxiv_id) == arxiv_id]
    if not matches:
        raise SystemExit(f"Import {arxiv_id} in PaperLens first, then run this again.")
    return max(matches, key=lambda paper: paper.last_opened_at.timestamp() if paper.last_opened_at else 0.0)


def load_evidence(slug: str, database: SQLDatabase) -> tuple[IngestedPaper, str, list[Evidence]]:
    paper = find_paper(slug, database)
    document = database.get_document(paper.id)
    if document is None:
        raise SystemExit(f"{PAPERS[slug]} has no parsed text. Import it again in PaperLens.")
    return paper, document.id, select_evidence(database.get_evidence_for_document(paper.id, document.id))


def ensure_same_document(draft: LaunchDraft, document_id: str) -> None:
    if draft.document_id != document_id:
        raise SystemExit(
            f"{draft.slug} was imported again after this draft was written, so its sources no longer match. "
            f"Move launch/papers/{draft.slug}/draft.json away and draft it again."
        )


def _ensure_same_model(role: str, recorded: str, current: str) -> None:
    if recorded != current:
        raise SystemExit(f"This draft was {role} with {recorded}, but {current} is configured. Keep one model per paper.")


def _rejected(attempt: Attempt) -> list[str]:
    """Claims the checker judged and did not support. One it could not judge says nothing about the writing."""

    rejected = []
    for claim in chapter_claims(attempt.chapter):
        check = (attempt.checks or {})[claim.key]
        if check.status not in {VerificationStatus.SUPPORTED, VerificationStatus.UNVERIFIED}:
            rejected.append(f'"{claim.text}" was {check.status.value}: {check.rationale}')
    return rejected


def _faults(attempt: Attempt) -> tuple[int, int]:
    """How many claims are wrong or unsupported, then how many are only partly supported. Fewer is better."""

    statuses = [(attempt.checks or {})[claim.key].status for claim in chapter_claims(attempt.chapter)]
    partly = statuses.count(VerificationStatus.PARTIALLY_SUPPORTED)
    fine = statuses.count(VerificationStatus.SUPPORTED) + statuses.count(VerificationStatus.UNVERIFIED)
    return len(statuses) - fine - partly, partly


def _worth_keeping(attempt: Attempt) -> bool:
    """A sentence or two that overreaches is quicker to fix by hand. Export refuses the chapter until it is."""

    wrong, partly = _faults(attempt)
    return wrong == 0 and partly <= MAX_HAND_FIXES


async def _write_checked(
    plan: ChapterPlan, writer: ChapterWriter, checker: AIProvider, evidence: list[Evidence], pending: Pending, path: Path
) -> Attempt:
    by_id = {item.id: item for item in evidence}
    attempts = pending.attempts

    def keep() -> None:
        _save(path, pending.model_dump_json(indent=2))

    while True:
        if attempts and attempts[-1].checks is None:
            attempts[-1].checks = await check_claims(checker, chapter_claims(attempts[-1].chapter), evidence)
            keep()
        if attempts and (_worth_keeping(attempts[-1]) or len(attempts) > MAX_REWRITES):
            return min(attempts, key=_faults)
        feedback = _rejected(attempts[-1]) if attempts else None
        chapter = await writer.write(plan, by_id, set(by_id), feedback=feedback)
        if chapter.status != ChapterStatus.READY:
            raise AIProviderError(f"{plan.title}: {chapter.error}")
        attempts.append(Attempt(chapter=chapter))
        keep()


async def build_draft(
    slug: str, database: SQLDatabase, writer_provider: AIProvider, checker_provider: AIProvider, root: Path
) -> LaunchDraft:
    paper, document_id, evidence = load_evidence(slug, database)
    draft = load_draft(slug, root) if (root / slug / "draft.json").exists() else None
    # A run that stopped before the first chapter was written leaves nothing worth keeping, so the models may still change.
    if draft is not None and (draft.chapters or (root / slug / "pending.json").exists()):
        ensure_same_document(draft, document_id)
        _ensure_same_model("written", draft.writer_model, writer_provider.model)
        _ensure_same_model("checked", draft.checker_model, checker_provider.model)
    else:
        draft = LaunchDraft(
            slug=slug, paper_id=paper.id, document_id=document_id,
            writer_model=writer_provider.model, checker_model=checker_provider.model,
        )
        _save_draft(draft, root)
    writer = LaunchWriter(writer_provider, evidence_limit=100_000, evidence_chars=2_000_000, snippet_chars=20_000)
    done = {chapter.id for chapter in draft.chapters}
    for plan in launch_plans([item.id for item in evidence]):
        if plan.id in done:
            continue
        path = root / slug / "pending.json"
        best = await _write_checked(plan, writer, checker_provider, evidence, _load_pending(draft, plan.id, root), path)
        # Checks first: a chapter in the draft always has its verdicts on disk.
        _save_checks(draft, {**load_checks(draft, root), **(best.checks or {})}, root)
        chapters = sorted([*draft.chapters, best.chapter], key=lambda item: item.id)
        draft = draft.model_copy(update={"chapters": chapters})
        _save_draft(draft, root)
        path.unlink(missing_ok=True)
        logger.warning("Chapter %d of 7 saved: %s", len(chapters), plan.title)
    return draft


async def check_draft(slug: str, database: SQLDatabase, checker_provider: AIProvider, root: Path) -> dict[str, ClaimCheck]:
    """Judge only claims without a clear verdict, so a hand edit costs one request per changed chapter."""

    _, document_id, evidence = load_evidence(slug, database)
    draft = load_draft(slug, root)
    ensure_same_document(draft, document_id)
    _ensure_same_model("checked", draft.checker_model, checker_provider.model)
    checks = load_checks(draft, root)

    def settled(key: str) -> bool:
        return key in checks and checks[key].status != VerificationStatus.UNVERIFIED

    for chapter in draft.chapters:
        fresh = [claim for claim in chapter_claims(chapter) if not settled(claim.key)]
        if fresh:
            checks.update(await check_claims(checker_provider, fresh, evidence))
            _save_checks(draft, checks, root)
    return checks


def failing_claims(draft: LaunchDraft, checks: dict[str, ClaimCheck]) -> dict[str, list[str]]:
    failing: dict[str, list[str]] = {}
    for chapter in draft.chapters:
        for claim in chapter_claims(chapter):
            check = checks.get(claim.key)
            if check is None or check.status != VerificationStatus.SUPPORTED:
                failing.setdefault(chapter.id, []).append(claim.text)
    return failing
