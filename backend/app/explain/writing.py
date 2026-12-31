"""Write one chapter, check every sentence, and rewrite it when the paper does not back it."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..ai.provider import AIProvider, AIProviderError
from ..models.document import Evidence
from ..models.verification import VerificationStatus
from ..models.walkthrough import ChapterStatus, WalkthroughChapter
from ..walkthrough.planner import ChapterPlan
from ..walkthrough.validator import MAX_SIMPLE_TEXT_CHARS
from ..walkthrough.writer import ChapterWriter
from .claims import ClaimCheck, chapter_claims, check_claims

MAX_REWRITES = 2
MAX_HAND_FIXES = 2

# The validator cuts simple_text at MAX_SIMPLE_TEXT_CHARS, which can end a chapter halfway through an explanation.
_LAUNCH_RULES = f"""LIMITS FOR THIS CHAPTER:
- simple_text: at most {MAX_SIMPLE_TEXT_CHARS - 300} characters. Cover fewer things rather than stopping partway through one.
- In simple_text give only the few numbers a newcomer needs. Put the rest in technical_text.
- Every sentence outside analogy is checked against the paper. Put general background only in the glossary, as GENERAL_KNOWLEDGE."""


class LaunchWriter(ChapterWriter):
    def _system_prompt(self) -> str:
        return f"{super()._system_prompt()}\n\n{_LAUNCH_RULES}"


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


def save_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    temporary.replace(path)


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


async def write_checked(
    plan: ChapterPlan, writer: ChapterWriter, checker: AIProvider, evidence: list[Evidence], pending: Pending, path: Path
) -> Attempt:
    by_id = {item.id: item for item in evidence}
    attempts = pending.attempts

    def keep() -> None:
        save_text(path, pending.model_dump_json(indent=2))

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
