"""Focused evidence selection for independent extraction stages."""

from __future__ import annotations

from ..evidence.registry import EvidenceRegistry
from ..models.document import Evidence, EvidenceType, StructuredDocument
from .classifier import SectionClassification, SectionType


class EvidenceSelector:
    TARGETS: dict[str, set[SectionType]] = {
        "problem": {SectionType.ABSTRACT, SectionType.INTRODUCTION},
        "motivation": {SectionType.ABSTRACT, SectionType.INTRODUCTION, SectionType.BACKGROUND},
        "research_gap": {SectionType.INTRODUCTION, SectionType.RELATED_WORK, SectionType.DISCUSSION},
        "contributions": {SectionType.ABSTRACT, SectionType.INTRODUCTION, SectionType.CONCLUSION},
        "method": {SectionType.METHOD, SectionType.BACKGROUND},
        # Equations are read from the whole body (see ``_equation_context``); this set is only the fallback.
        "equations": {SectionType.METHOD},
        "dfd": {SectionType.METHOD, SectionType.EXPERIMENTS},  # architecture sections plus the training setup
        "experiments": {SectionType.EXPERIMENTS},
        "results": {SectionType.RESULTS, SectionType.EXPERIMENTS, SectionType.DISCUSSION},
        "limitations": {SectionType.LIMITATIONS, SectionType.DISCUSSION, SectionType.CONCLUSION},
        "future_work": {SectionType.LIMITATIONS, SectionType.DISCUSSION, SectionType.CONCLUSION},
    }

    def __init__(self, *, max_evidence: int = 80) -> None:
        self.max_evidence = max(1, max_evidence)

    def select(
        self,
        document: StructuredDocument,
        classifications: list[SectionClassification],
        target: str,
    ) -> list[Evidence]:
        allowed = self.TARGETS.get(target, set())
        by_section = {item.section_id: item.classification for item in classifications}
        # The registry rewrites the evidence ids of the objects it indexes, so give it a copy:
        # the document's own ids are the persisted ones that every citation must use.
        registry = EvidenceRegistry()
        records = {record.id: record for record in registry.build_for_document(document.model_copy(deep=True))}
        if target == "equations":
            context = self._equation_context(document, by_section, records)
            if context:
                return context
        if target == "results":
            context = self._results_context(document, by_section, records)
            if context:
                return context
        selected: list[Evidence] = []
        sections = [section for section in document.sections if by_section.get(section.id, SectionType.UNKNOWN) in allowed]
        if target == "method" and not sections:
            sections = [section for section in document.sections if by_section.get(section.id) == SectionType.INTRODUCTION]
        limit = min(self.max_evidence, 32 if target == "method" else 40 if target == "dfd" else self.max_evidence)
        for section in sections:
            for paragraph in section.paragraphs:
                if paragraph.evidence_id and paragraph.evidence_id in records:
                    selected.append(records[paragraph.evidence_id])
                    if len(selected) >= limit:
                        return selected
        return selected

    def _equation_context(
        self,
        document: StructuredDocument,
        by_section: dict[str, SectionType],
        records: dict[str, Evidence],
    ) -> list[Evidence]:
        """Every equation, plus the body paragraphs printed on the same pages (symbol definitions live there)."""

        equation_records = [
            Evidence(
                id=equation.evidence_ids[0],
                paper_id=document.paper_id,
                document_id=document.id,
                evidence_type=EvidenceType.EQUATION,
                source_text=equation.raw_text,
                page=equation.page,
                equation_id=equation.id,
                source_region=equation.source_region,
            )
            for equation in document.equations
            if equation.evidence_ids
        ]
        pages = {equation.page for equation in document.equations if equation.page is not None}
        if not equation_records:
            return []
        skipped = {SectionType.REFERENCES}
        selected: list[Evidence] = []
        for section in document.sections:
            if by_section.get(section.id, SectionType.UNKNOWN) in skipped:
                continue
            for paragraph in section.paragraphs:
                if paragraph.page in pages and paragraph.evidence_id and paragraph.evidence_id in records:
                    selected.append(records[paragraph.evidence_id])
        room = max(0, self.max_evidence - len(equation_records))
        return [*selected[:room], *equation_records][: self.max_evidence]

    def _results_context(
        self,
        document: StructuredDocument,
        by_section: dict[str, SectionType],
        records: dict[str, Evidence],
    ) -> list[Evidence]:
        """Tables first (the numbers live there), then the body text of every RESULTS section.

        A subsection such as "6.1 Machine Translation" is classified RESULTS through its parent,
        so text under a heading that has no paragraphs of its own is still found.  Returns [] when
        no RESULTS text exists so the broader selection can run.
        """

        paragraphs = [
            records[paragraph.evidence_id]
            for section in document.sections
            if by_section.get(section.id) == SectionType.RESULTS
            for paragraph in section.paragraphs
            if paragraph.evidence_id and paragraph.evidence_id in records
        ]
        if not paragraphs:
            return []
        tables = [
            Evidence(
                id=table.evidence_ids[0],
                paper_id=document.paper_id,
                document_id=document.id,
                evidence_type=EvidenceType.TABLE,
                source_text=table.raw_text or table.caption or table.label or "",
                page=table.page,
                table_id=table.id,
                source_region=table.source_region,
            )
            for table in document.tables
            if table.evidence_ids
        ]
        return [*tables, *paragraphs][: self.max_evidence]
