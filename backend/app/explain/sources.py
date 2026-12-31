"""Numbered excerpts for the site. One paragraph can back several claims through different passages."""

from __future__ import annotations

from typing import Any

from ..models.document import Evidence
from .claims import ClaimCheck
from .excerpts import best_excerpt, quoted_excerpt


class Sources:
    def __init__(self, evidence: dict[str, Evidence]) -> None:
        self.evidence = evidence
        self.items: dict[str, dict[str, Any]] = {}
        self._ids: dict[tuple[str, str], str] = {}

    def _add(self, evidence_id: str, excerpt: str) -> str:
        key = (evidence_id, excerpt)
        if key not in self._ids:
            self._ids[key] = f"s{len(self._ids) + 1}"
            self.items[self._ids[key]] = {"page": self.evidence[evidence_id].page, "excerpt": excerpt}
        return self._ids[key]

    def for_check(self, check: ClaimCheck) -> list[str]:
        return [
            self._add(source.evidence_id, quoted_excerpt(self.evidence[source.evidence_id].source_text, source.quote))
            for source in check.sources
        ]

    def in_json(self, value: Any, context: str) -> Any:
        """Replace the evidence ids inside a widget or diagram with site source ids."""

        if isinstance(value, dict):
            # The nearest text beside the ids says which passage of the source matters.
            near = " ".join(str(value[key]) for key in ("symbol", "meaning", "text", "caption", "explanation", "label") if value.get(key)) or context
            return {
                key: [self._add(item_id, best_excerpt(self.evidence[item_id].source_text, near)) for item_id in item if item_id in self.evidence]
                if key == "evidence_ids" else self.in_json(item, near)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [self.in_json(item, context) for item in value]
        return value


def evidence_ids_in(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [found for key, item in value.items() for found in (item if key == "evidence_ids" else evidence_ids_in(item))]
    if isinstance(value, list):
        return [found for item in value for found in evidence_ids_in(item)]
    return []
