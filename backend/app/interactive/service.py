"""Staged InteractivePaper generation through the existing AIProvider."""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from ..ai.provider import AIProvider, AIProviderError
from ..core.config import Settings
from ..db.database import SQLDatabase
from ..models.document import Evidence, PaperTable, StructuredDocument
from ..models.verification import VerificationStatus
from ..verification.verifier import FaithfulnessVerifier
from .checking import check_statement, rejects_text
from ..models.interactive_paper import (
    BlockSimplification,
    BlockStatus,
    GenerationMode,
    INTERACTIVE_PROMPT_VERSION,
    INTERACTIVE_SCHEMA_VERSION,
    InteractivePaper,
    InteractivePaperBlock,
    ValidatorStatus,
)
from .assembler import analysis_fingerprint, assemble_interactive_paper, interactive_cache_key
from .validator import validate_paper
from ..extraction.vlm import ImageGenerator, analyze_figures_from_pdf


class InteractivePaperError(Exception):
    """Expected interactive-paper orchestration failure."""


class InteractivePaperService:
    PROMPT_VERSION = INTERACTIVE_PROMPT_VERSION
    SCHEMA_VERSION = INTERACTIVE_SCHEMA_VERSION

    def __init__(
        self,
        database: SQLDatabase,
        provider: AIProvider,
        *,
        settings: Settings | None = None,
        prompt_dir: Path | None = None,
    ) -> None:
        self.database = database
        self.provider = provider
        self.settings = settings or Settings.from_env()
        self.prompt_dir = prompt_dir or Path(__file__).parents[1] / "prompts"
        self.verifier = FaithfulnessVerifier(provider, settings=self.settings, prompt_dir=self.prompt_dir)
        # (owner, paper) pairs whose simplification is running in this process right now.
        self._active: set[tuple[str, str]] = set()

    def current(self, paper_id: str, owner_id: str = "user_legacy_local") -> InteractivePaper | None:
        document = self.database.get_document(paper_id, owner_id)
        if document is None:
            return None
        analysis_record = self.database.get_analysis_record(paper_id, owner_id)
        analysis = analysis_record[0] if analysis_record and analysis_record[0].document_hash == document.document_hash else None
        fingerprint = analysis_fingerprint(analysis)
        cached = self.database.get_interactive_paper_record(paper_id, owner_id)
        if cached is None:
            return None
        paper, _cache_key = cached
        if (
            paper.document_hash != document.document_hash
            or paper.source_hash != document.source_hash
            or paper.analysis_fingerprint != fingerprint
            or paper.schema_version != self.SCHEMA_VERSION
        ):
            return None
        if self._is_stuck(paper, owner_id, paper_id):
            return None
        return paper

    def _is_stuck(self, paper: InteractivePaper, owner_id: str, paper_id: str) -> bool:
        """A block "being written" that nothing is writing any more.

        An interrupted run (error, cancelled request, server restart) leaves such a block behind;
        the stored paper is then stale and must be rebuilt, not served.
        """

        return (owner_id, paper_id) not in self._active and any(block.status == BlockStatus.GENERATING for block in paper.blocks)

    async def get_or_assemble(self, paper_id: str, owner_id: str = "user_legacy_local") -> InteractivePaper:
        current = self.current(paper_id, owner_id)
        if current is not None:
            return current
        return await self.generate(paper_id, owner_id, simplify=False, include_vision=False)

    async def generate(self, paper_id: str, owner_id: str = "user_legacy_local", *, simplify: bool = True, include_vision: bool = True) -> InteractivePaper:
        document = self.database.get_document(paper_id, owner_id)
        if document is None:
            raise InteractivePaperError("Structured document not found.")
        analysis_record = self.database.get_analysis_record(paper_id, owner_id)
        analysis = analysis_record[0] if analysis_record and analysis_record[0].document_hash == document.document_hash else None
        evidence = self.database.get_evidence_for_document(paper_id, document.id, owner_id)
        available_ids = {item.id for item in evidence}
        fingerprint = analysis_fingerprint(analysis)
        provider_name = self.settings.ai_provider
        model_name = getattr(self.provider, "model", self.settings.ai_model)
        mode = GenerationMode.SIMPLIFIED if simplify else GenerationMode.ASSEMBLER
        cache_key = interactive_cache_key(
            owner_id=owner_id,
            paper_id=paper_id,
            document_hash=document.document_hash,
            source_hash=document.source_hash,
            analysis_fingerprint_value=fingerprint,
            schema_version=self.SCHEMA_VERSION,
            prompt_version=self.PROMPT_VERSION,
            provider=provider_name,
            model=model_name,
            generation_mode=mode,
            embedding_model=self.settings.embedding_model,
            vlm_model=self.settings.vlm_model if self.settings.vlm_enabled and include_vision else None,
        )
        cached = self.database.get_interactive_paper_record(paper_id, owner_id)
        if cached is not None and cached[1] == cache_key and not self._is_stuck(cached[0], owner_id, paper_id):
            return cached[0]
        visual_analyses = {}
        if self.settings.vlm_enabled and include_vision and analysis is not None:
            source = self.database.get_source_pdf_path(paper_id, owner_id)
            root = Path(self.settings.paper_storage_path).expanduser().resolve()
            if source is not None:
                source = source.expanduser().resolve()
                if source.is_file() and source.is_relative_to(root):
                    try:
                        visual_analyses = await analyze_figures_from_pdf(
                            document,
                            source,
                            model=self.settings.vlm_model,
                            python=self.settings.vlm_python,
                            image_provider=self.provider if isinstance(self.provider, ImageGenerator) else None,
                            max_figures=self.settings.vlm_max_visuals,
                        )
                    except Exception:
                        visual_analyses = {}
        paper = assemble_interactive_paper(
            document,
            analysis,
            available_ids=available_ids,
            cache_key=cache_key,
            provider=provider_name,
            model=model_name,
            generation_mode=mode,
            visual_analyses=visual_analyses,
            vision_pass="complete" if include_vision else "pending",
        )
        self.database.save_interactive_paper(paper, owner_id=owner_id)
        if not simplify:
            return paper
        assembled = paper
        self._active.add((owner_id, paper_id))
        try:
            paper = await self._simplify_blocks(paper, evidence, available_ids, owner_id, document)
            paper = await self._simplify_bindings(paper, document, evidence, available_ids, owner_id)
            paper = validate_paper(
                paper,
                available_ids=available_ids,
                figure_ids={figure.id for figure in document.figures},
                table_ids={table.id for table in document.tables},
            )
            self.database.save_interactive_paper(paper, owner_id=owner_id)
            return paper
        except BaseException:
            # Never leave a half-written paper stored with a block stuck in GENERATING.
            self.database.save_interactive_paper(assembled, owner_id=owner_id)
            raise
        finally:
            self._active.discard((owner_id, paper_id))

    async def _simplify_blocks(
        self,
        paper: InteractivePaper,
        evidence: list[Evidence],
        available_ids: set[str],
        owner_id: str,
        document: StructuredDocument,
    ) -> InteractivePaper:
        prompt_path = self.prompt_dir / "block_simplifier.md"
        system_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
        by_id = {item.id: item for item in evidence}
        blocks: list[InteractivePaperBlock] = []
        for block in paper.blocks:
            if block.status != BlockStatus.READY or not block.simplified_explanation:
                blocks.append(block)
                continue
            generating = paper.model_copy(update={"blocks": [*blocks, block.model_copy(update={"status": BlockStatus.GENERATING}), *paper.blocks[len(blocks) + 1 :]]})
            self.database.save_interactive_paper(generating, owner_id=owner_id)
            try:
                payload = await self.provider.generate_structured(
                    (
                        f"{system_prompt}\n\nBLOCK TYPE: {block.type.value}\nTITLE: {block.title}\n"
                        f"CURRENT TEXT:\n{block.simplified_explanation}\n\n"
                        f"SUPPLIED EVIDENCE IDS: {', '.join(block.evidence_ids)}\n"
                        f"EVIDENCE:\n{_evidence_snippet(block.evidence_ids, by_id)}\n"
                    ),
                    BlockSimplification,
                )
                valid_ids = [item for item in payload.evidence_ids if item in available_ids] or block.evidence_ids
                verdict = await self._check(
                    f"{paper.paper_id}:{block.id}", "INTERACTIVE_BLOCK", payload.simplified_explanation, valid_ids, by_id, document, owner_id,
                )
                if rejects_text(verdict):
                    updated = block  # the model's sentence is not supported: keep the assembled text
                else:
                    updated = block.model_copy(
                        update={
                            "simplified_explanation": payload.simplified_explanation,
                            "key_points": payload.key_points or block.key_points,
                            "evidence_ids": valid_ids,
                            "inferred": payload.inferred or block.inferred,
                            "status": BlockStatus.READY,
                            "validator_status": ValidatorStatus.PASSED,
                            "error": None,
                            "simplified": True,
                            "check_status": verdict,
                        }
                    )
            except (AIProviderError, ValidationError, ValueError, TypeError):
                updated = block
            blocks.append(updated)
            paper = paper.model_copy(update={"blocks": [*blocks, *paper.blocks[len(blocks) :]], "status": BlockStatus.READY})
            self.database.save_interactive_paper(paper, owner_id=owner_id)
        return paper.model_copy(update={"blocks": blocks, "status": BlockStatus.READY})


    async def _simplify_bindings(
        self,
        paper: InteractivePaper,
        document: StructuredDocument,
        evidence: list[Evidence],
        available_ids: set[str],
        owner_id: str,
    ) -> InteractivePaper:
        """One checked plain-language sentence per table and figure card."""

        prompt_path = self.prompt_dir / "block_simplifier.md"
        system_prompt = prompt_path.read_text(encoding="utf-8") if prompt_path.exists() else ""
        by_id = {item.id: item for item in evidence}
        tables = {table.id: table for table in document.tables}
        figures = {figure.id: figure for figure in document.figures}
        blocks: list[InteractivePaperBlock] = []
        for block in paper.blocks:
            new_tables = []
            for binding in block.tables:
                table = tables.get(binding.table_id)
                original = binding.simplified_explanation
                text = await self._one_sentence(
                    system_prompt, "table", table.label if table else binding.table_id, original,
                    _table_snippet(table) if table else "", binding.evidence_ids, by_id, available_ids, document, owner_id, paper.paper_id,
                )
                new_tables.append(binding if text is None else binding.model_copy(update={"simplified_explanation": text[0], "evidence_ids": text[1], "simplified": True, "check_status": text[2]}))
            new_figures = []
            for binding in block.figures:
                figure = figures.get(binding.figure_id)
                caption = figure.caption if figure else binding.simplified_explanation
                text = await self._one_sentence(
                    system_prompt, "figure", (figure.label if figure else binding.figure_id) or binding.figure_id, binding.simplified_explanation,
                    caption or "", binding.evidence_ids, by_id, available_ids, document, owner_id, paper.paper_id,
                )
                new_figures.append(binding if text is None else binding.model_copy(update={"simplified_explanation": text[0], "evidence_ids": text[1], "simplified": True, "check_status": text[2]}))
            blocks.append(block.model_copy(update={"tables": new_tables, "figures": new_figures}) if (block.tables or block.figures) else block)
        updated = paper.model_copy(update={"blocks": blocks})
        self.database.save_interactive_paper(updated, owner_id=owner_id)
        return updated

    async def _one_sentence(
        self,
        system_prompt: str,
        kind: str,
        label: str,
        current: str | None,
        source_text: str,
        evidence_ids: list[str],
        by_id: dict[str, Evidence],
        available_ids: set[str],
        document: StructuredDocument,
        owner_id: str,
        paper_id: str,
    ) -> tuple[str, list[str], VerificationStatus] | None:
        """Ask for one plain sentence, check it, and return it only when it was not rejected."""

        cited = [item for item in evidence_ids if item in available_ids]
        if not cited or not source_text.strip():
            return None
        task = (
            f"Write ONE short plain-language sentence for a non-expert saying what this {kind} shows. "
            "Use only facts and numbers that appear in the source below; do not add background or opinions."
        )
        try:
            payload = await self.provider.generate_structured(
                (
                    f"{system_prompt}\n\nBLOCK TYPE: {kind}_explanation\nTITLE: {label}\nTASK: {task}\n"
                    f"CURRENT TEXT:\n{current or ''}\n\nSUPPLIED EVIDENCE IDS: {', '.join(cited)}\n"
                    f"EVIDENCE:\n{_evidence_snippet(cited, by_id)}\n\nSOURCE {kind.upper()}:\n{source_text}\n"
                ),
                BlockSimplification,
            )
        except (AIProviderError, ValidationError, ValueError, TypeError):
            return None
        used = [item for item in payload.evidence_ids if item in available_ids] or cited
        verdict = await self._check(f"{paper_id}:{kind}:{label}", f"INTERACTIVE_{kind.upper()}", payload.simplified_explanation, used, by_id, document, owner_id)
        if rejects_text(verdict):
            return None
        return payload.simplified_explanation, used, verdict

    async def _check(
        self,
        claim_id: str,
        kind: str,
        statement: str,
        evidence_ids: list[str],
        by_id: dict[str, Evidence],
        document: StructuredDocument,
        owner_id: str,
    ) -> VerificationStatus:
        return await check_statement(
            self.verifier,
            claim_id=claim_id,
            kind=kind,
            statement=statement,
            evidence_ids=evidence_ids,
            evidence_by_id=by_id,
            paper_id=document.paper_id,
            document_id=document.id,
            document_hash=document.document_hash,
            owner_id=owner_id,
            provider_name=self.settings.ai_provider,
            model_name=getattr(self.provider, "model", self.settings.ai_model),
        )


def _table_snippet(table: PaperTable, *, rows: int = 16, chars: int = 1600) -> str:
    """The table as the paper printed it: header line, then rows, cells joined by ' | '."""

    if not table.rows:
        return (table.raw_text or "")[:chars]
    lines = [" | ".join(table.headers)] if table.headers else []
    lines.extend(" | ".join(row) for row in table.rows[:rows])
    return "\n".join(lines)[:chars]


def _evidence_snippet(evidence_ids: list[str], by_id: dict[str, Evidence], *, limit: int = 6, chars: int = 1800) -> str:
    parts: list[str] = []
    used = 0
    for evidence_id in evidence_ids[:limit]:
        record = by_id.get(evidence_id)
        if record is None:
            continue
        chunk = f"[{record.id} p.{record.page or '?'}] {record.source_text[:400]}"
        if used + len(chunk) > chars:
            break
        parts.append(chunk)
        used += len(chunk)
    return "\n".join(parts)
