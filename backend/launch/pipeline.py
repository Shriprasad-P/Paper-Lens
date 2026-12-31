"""Write, check and rewrite the launch chapters, saving after each one so a run can resume."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..app.ai.provider import AIProvider
from ..app.db.database import SQLDatabase
from ..app.explain.claims import ClaimCheck, chapter_claims, check_claims
from ..app.explain.evidence import launch_plans, select_evidence
from ..app.explain.providers import PATIENT_WAITS, PatientProvider
from ..app.explain.writing import LaunchWriter, Pending, save_text, write_checked
from ..app.models.document import Evidence
from ..app.models.paper import IngestedPaper
from ..app.models.verification import VerificationStatus
from ..app.models.walkthrough import WalkthroughChapter

PAPERS = {"attention": "1706.03762", "lora": "2106.09685", "qlora": "2305.14314"}
logger = logging.getLogger("paperlens.launch")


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


def launch_provider(role: Literal["writer", "checker"], env: Mapping[str, str]) -> PatientProvider:
    def setting(name: str) -> str:
        value = env.get(name, "").strip()
        if not value:
            raise SystemExit(f"Set {name} in this terminal first.")
        return value

    key, base_url, model = setting("LAUNCH_API_KEY"), setting("LAUNCH_BASE_URL"), setting(f"LAUNCH_{role.upper()}_MODEL")
    if not base_url.startswith("https://"):
        raise SystemExit("LAUNCH_BASE_URL must start with https:// so the key is never sent in the clear.")
    provider = PatientProvider(api_key=key, model=model, base_url=base_url, timeout=300)
    if env.get("LAUNCH_PATIENT"):
        provider.busy_waits = PATIENT_WAITS
    return provider


def ensure_two_models(env: Mapping[str, str]) -> None:
    writer, checker = env.get("LAUNCH_WRITER_MODEL", "").strip(), env.get("LAUNCH_CHECKER_MODEL", "").strip()
    if writer and writer == checker:
        raise SystemExit("LAUNCH_CHECKER_MODEL must name a different model from LAUNCH_WRITER_MODEL, so they do not share mistakes.")


def load_draft(slug: str, root: Path) -> LaunchDraft:
    path = root / slug / "draft.json"
    if not path.exists():
        raise SystemExit(f"There is no draft for {slug} yet. Run: python -m backend.launch draft {slug}")
    return LaunchDraft.model_validate_json(path.read_text(encoding="utf-8"))


def _save_draft(draft: LaunchDraft, root: Path) -> None:
    save_text(root / draft.slug / "draft.json", draft.model_dump_json(indent=2))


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
    save_text(root / draft.slug / "checks.json", stored.model_dump_json(indent=2))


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
        best = await write_checked(plan, writer, checker_provider, evidence, _load_pending(draft, plan.id, root), path)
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
