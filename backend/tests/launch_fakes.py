"""Shared stand-ins for the launch tests: a tiny paper, a fake database and scripted models."""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

from backend.app.ai.provider import AIProvider, AIProviderError
from backend.app.models.document import Evidence, EvidenceType
from backend.app.models.paper import IngestedPaper, PaperMetadata
from backend.app.models.walkthrough import ChapterDraft, DraftNode, DraftStep

LONG = "The Transformer relies entirely on attention. " + "Filler about layers and data. " * 20 + "It reaches 28.4 BLEU on English to German."


def _ev(evidence_id: str, text: str, page: int = 1, kind: EvidenceType = EvidenceType.PARAGRAPH) -> Evidence:
    return Evidence(id=evidence_id, paper_id="paper_1", document_id="doc_1", evidence_type=kind, source_text=text, page=page)


class FakeDatabase:
    def __init__(self, arxiv_ids: tuple[str, ...] = ("1706.03762v7",), document_id: str = "doc_1") -> None:
        self.papers = [
            IngestedPaper(id="paper_1", status="COMPLETED", metadata=PaperMetadata(title="Attention Is All You Need", arxiv_id=item, authors=["A. Vaswani"]))
            for item in arxiv_ids
        ]
        self.document = SimpleNamespace(id=document_id)
        self.evidence = [
            _ev("e1", LONG, 3),
            _ev("e2", "Self-attention relates different positions of a single sequence.", 2),
            _ev("ref", "[1] Some reference that must never be shown.", 11, EvidenceType.REFERENCE),
        ]

    def list_papers(self, owner_id=None):
        return self.papers

    def get_document(self, paper_id, owner_id=None):
        return self.document

    def get_evidence_for_document(self, paper_id, document_id, owner_id=None):
        return self.evidence


class FakeWriter(AIProvider):
    model = "writer-model"

    def __init__(self, fail_on: str | None = None) -> None:
        self.prompts: list[str] = []
        self.fail_on = fail_on

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    @staticmethod
    def _kind(prompt: str) -> str:
        return re.search(r"CHAPTER KIND: (\w+)", prompt).group(1)

    def calls_for(self, kind: str) -> int:
        return sum(1 for prompt in self.prompts if self._kind(prompt) == kind)

    async def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        kind = self._kind(prompt)
        if kind == self.fail_on:
            raise AIProviderError("The AI provider request failed.")
        extra = {}
        if kind in {"INTUITION", "HOW_IT_WORKS"}:
            extra = {
                "concept_nodes": [DraftNode(id="a", label="Words"), DraftNode(id="b", label="Attention")],
                "steps": [
                    DraftStep(caption=f"{kind} first step.", highlight_node_ids=["a"], evidence_ids=["e1"]),
                    DraftStep(caption=f"{kind} second step.", highlight_node_ids=["b"], evidence_ids=["e1"]),
                ],
            }
        return ChapterDraft(
            simple_text=f"{kind} works without needing too much data. It reaches 28.4 BLEU.",
            technical_text=f"{kind} uses self-attention.",
            analogy="Like a librarian.",
            takeaway=f"{kind} takeaway.",
            key_points=[f"{kind} point."],
            evidence_ids=["e1"],
            **extra,
        )


class FakeChecker(AIProvider):
    """Supports every claim except those containing one of the rejected phrases."""

    def __init__(self, reject: tuple[str, ...] = (), error: bool = False, fail_on_call: int | None = None, skip: str | None = None, model: str = "checker-model", partly: tuple[str, ...] = ()) -> None:
        self.reject = reject
        self.partly = partly
        self.error = error
        self.fail_on_call = fail_on_call
        self.skip = skip
        self.model = model
        self.prompts: list[str] = []
        self.checked: list[str] = []

    async def generate(self, prompt, system_prompt=None):
        return "{}"

    def _status(self, claim: str) -> str:
        if any(phrase in claim for phrase in self.reject):
            return "UNSUPPORTED"
        return "PARTIALLY_SUPPORTED" if any(phrase in claim for phrase in self.partly) else "SUPPORTED"

    async def generate_structured(self, prompt, schema):
        self.prompts.append(prompt)
        if self.error or len(self.prompts) == self.fail_on_call:
            raise AIProviderError("The AI provider request failed.")
        claims = json.loads(prompt.split("CLAIMS JSON\n", 1)[1].split("\n\nSOURCE EVIDENCE JSON", 1)[0])
        self.checked += [item["claim"] for item in claims]
        return schema.model_validate({
            "verdicts": [
                {
                    "key": item["key"],
                    "status": self._status(item["claim"]),
                    "rationale": "because",
                    "sources": [{"evidence_id": "e1", "quote": "It reaches 28.4 BLEU"}],
                }
                for item in claims if self.skip is None or self.skip not in item["claim"]
            ]
        })
