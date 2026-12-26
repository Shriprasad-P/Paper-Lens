"""Typed Guided Walkthrough schema: simple chapters with evidence-bound steps."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .interactive_paper import ValidatorStatus, VisualDiagram
from .verification import VerificationStatus


WALKTHROUGH_SCHEMA_VERSION = "walkthrough-v4"
WALKTHROUGH_PROMPT_VERSION = "v1"

_FORBIDDEN_MARKUP = ("<script", "<html", "</html>", "javascript:")


def reject_markup(value: str | None) -> str | None:
    """Generated text is plain text; markup or script is never accepted."""
    if value is None:
        return value
    lowered = value.lower()
    if any(token in lowered for token in _FORBIDDEN_MARKUP):
        raise ValueError("Generated text must not contain markup or script.")
    return value


PlainText = Annotated[str, Field(min_length=1)]


class ChapterKind(str, Enum):
    BIG_PICTURE = "BIG_PICTURE"
    PROBLEM = "PROBLEM"
    INTUITION = "INTUITION"
    HOW_IT_WORKS = "HOW_IT_WORKS"
    WHY_IT_WORKS = "WHY_IT_WORKS"
    EVIDENCE = "EVIDENCE"
    LIMITS_TAKEAWAYS = "LIMITS_TAKEAWAYS"


class ChapterStatus(str, Enum):
    PLANNED = "PLANNED"
    GENERATING = "GENERATING"
    READY = "READY"
    FAILED = "FAILED"
    DROPPED = "DROPPED"


class WalkthroughStatus(str, Enum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"


class GlossaryOrigin(str, Enum):
    PAPER = "PAPER"
    GENERAL_KNOWLEDGE = "GENERAL_KNOWLEDGE"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GlossaryTerm(_Strict):
    term: PlainText
    definition: PlainText
    origin: GlossaryOrigin
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("term", "definition")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class WalkthroughStep(_Strict):
    index: int = Field(ge=0)
    caption: PlainText
    highlight_node_ids: list[str] = Field(default_factory=list)
    highlight_edge_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("caption")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class ChapterCheck(_Strict):
    status: VerificationStatus
    rationale: str | None = None


MAX_WIDGETS_PER_CHAPTER = 6
MAX_RESULT_ROWS = 40


class EquationWalkerTerm(_Strict):
    symbol: PlainText
    meaning: PlainText
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("meaning")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class EquationWalkerWidget(_Strict):
    """Step through an equation term by term. Built from extracted terms, never by the model."""

    kind: Literal["equation_walker"] = "equation_walker"
    equation_id: str | None = None
    latex: PlainText
    terms: list[EquationWalkerTerm] = Field(min_length=1)
    explanation: str | None = None
    purpose: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("explanation", "purpose")
    @classmethod
    def _plain_lines(cls, value: str | None) -> str | None:
        return reject_markup(value)


class ResultsExplorerWidget(_Strict):
    """A paper table with cells exactly as parsed; the numeric columns can be charted."""

    kind: Literal["results_explorer"] = "results_explorer"
    table_id: PlainText
    caption: str | None = None
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list, max_length=MAX_RESULT_ROWS)
    numeric_columns: list[int] = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("caption")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)


class AttentionDemoWidget(_Strict):
    """Marker for the browser-side illustrative attention demo; it carries no data."""

    kind: Literal["attention_demo"] = "attention_demo"
    equation_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)


class FigureViewerWidget(_Strict):
    """One of the paper's own figures. The browser loads the image from the paper's figure endpoint."""

    kind: Literal["figure_viewer"] = "figure_viewer"
    figure_id: PlainText
    label: str | None = None
    caption: str | None = None
    explanation: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("label", "caption", "explanation")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)


class AlgorithmStep(_Strict):
    number: str | None = None
    text: PlainText
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("text")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class AlgorithmCardWidget(_Strict):
    """An algorithm or procedure block copied from the paper, line by line. Never written by the model."""

    kind: Literal["algorithm_card"] = "algorithm_card"
    label: PlainText
    title: str | None = None
    steps: list[AlgorithmStep] = Field(min_length=2, max_length=40)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("label", "title")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)


class WorkedExampleValue(_Strict):
    name: PlainText
    value: PlainText


class WorkedExampleStep(_Strict):
    label: PlainText
    expression: PlainText
    result: PlainText


class WorkedExampleWidget(_Strict):
    """A step-by-step calculation of a standard formula on fixed illustrative numbers.

    The numbers are computed by PaperLens, not taken from the paper and not written by a model.
    """

    kind: Literal["worked_example"] = "worked_example"
    equation_id: str | None = None
    family: PlainText
    generic_latex: PlainText
    inputs: list[WorkedExampleValue] = Field(min_length=1)
    steps: list[WorkedExampleStep] = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)


ChapterWidget = Annotated[
    Union[
        EquationWalkerWidget,
        ResultsExplorerWidget,
        AttentionDemoWidget,
        FigureViewerWidget,
        AlgorithmCardWidget,
        WorkedExampleWidget,
    ],
    Field(discriminator="kind"),
]


class WalkthroughChapter(_Strict):
    id: str = Field(min_length=1)
    kind: ChapterKind
    title: PlainText
    simple_text: str = ""
    technical_text: str = ""
    analogy: str | None = None
    diagram: VisualDiagram | None = None
    diagram_source: Literal["block", "concept", "none"] = "none"
    steps: list[WalkthroughStep] = Field(default_factory=list)
    takeaway: str = ""
    key_points: list[str] = Field(default_factory=list)
    glossary: list[GlossaryTerm] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    source_block_ids: list[str] = Field(default_factory=list)
    status: ChapterStatus = ChapterStatus.PLANNED
    validator_status: ValidatorStatus | None = None
    check: ChapterCheck | None = None
    widgets: list[ChapterWidget] = Field(default_factory=list, max_length=MAX_WIDGETS_PER_CHAPTER)
    why_this_design: str | None = None
    why_evidence_ids: list[str] = Field(default_factory=list)
    why_checked: bool = False
    error: str | None = None

    @field_validator("title", "simple_text", "technical_text", "analogy", "takeaway", "why_this_design")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)

    @field_validator("key_points")
    @classmethod
    def _plain_points(cls, value: list[str]) -> list[str]:
        for item in value:
            reject_markup(item)
        return value


class Walkthrough(_Strict):
    schema_version: str = WALKTHROUGH_SCHEMA_VERSION
    prompt_version: str = WALKTHROUGH_PROMPT_VERSION
    paper_id: str
    document_id: str
    document_hash: str | None = None
    interactive_cache_key: str
    cache_key: str
    provider: str | None = None
    model: str | None = None
    status: WalkthroughStatus = WalkthroughStatus.RUNNING
    widgets_enabled: bool = False
    chapters: list[WalkthroughChapter] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# --- Model output schema (what the provider is asked to produce) -------------


class DraftStep(_Strict):
    caption: PlainText
    highlight_node_ids: list[str] = Field(default_factory=list)
    highlight_edge_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("caption")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class DraftTerm(_Strict):
    term: PlainText
    definition: PlainText
    origin: GlossaryOrigin = GlossaryOrigin.GENERAL_KNOWLEDGE
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("term", "definition")
    @classmethod
    def _plain(cls, value: str) -> str:
        return reject_markup(value)  # type: ignore[return-value]


class DraftNode(_Strict):
    id: PlainText
    label: PlainText
    description: str | None = None

    @field_validator("label", "description")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)


class DraftEdge(_Strict):
    source: PlainText
    target: PlainText
    label: str | None = None

    @field_validator("label")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)


class ChapterDraft(_Strict):
    simple_text: PlainText
    technical_text: PlainText
    analogy: str | None = None
    takeaway: PlainText
    key_points: list[str] = Field(default_factory=list)
    steps: list[DraftStep] = Field(default_factory=list)
    glossary: list[DraftTerm] = Field(default_factory=list)
    concept_nodes: list[DraftNode] = Field(default_factory=list, max_length=6)
    concept_edges: list[DraftEdge] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    why_this_design: str | None = None
    why_evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("simple_text", "technical_text", "takeaway", "analogy")
    @classmethod
    def _plain(cls, value: str | None) -> str | None:
        return reject_markup(value)

    @field_validator("why_this_design", mode="before")
    @classmethod
    def _plain_why(cls, value: object) -> object:
        """The note is optional, so markup costs only the note, never the whole chapter."""

        if isinstance(value, str):
            try:
                reject_markup(value)
            except ValueError:
                return None
        return value

    @field_validator("key_points")
    @classmethod
    def _plain_points(cls, value: list[str]) -> list[str]:
        for item in value:
            reject_markup(item)
        return value
