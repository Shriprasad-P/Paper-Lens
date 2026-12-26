"""Pull algorithm / procedure blocks out of the parsed paper text. Lines are copied, never rewritten."""

from __future__ import annotations

import re

from ..models.document import PaperParagraph, StructuredDocument
from ..models.walkthrough import AlgorithmCardWidget, AlgorithmStep

_HEADING = re.compile(r"^\s*(Algorithm|Procedure)\s+(\d+[A-Za-z]?)\s*[:.\-–—]?\s*(.*)$", re.IGNORECASE | re.DOTALL)
_NUMBERED = re.compile(r"^\s*(\d{1,2})\s*[:.)]\s+(\S.*)$")
_KEYWORD = re.compile(r"^\s*(input|output|require|ensure|return|for|while|if|else|repeat|until|end|initialize|procedure)\b", re.IGNORECASE)
_INLINE_SPLIT = re.compile(r"\s(?=\d{1,2}\s*[:.)]\s+[A-Za-z\\(])")

MAX_STEPS = 40
MAX_LINE_CHARS = 400
MAX_ALGORITHMS = 2


def _lines(paragraph: PaperParagraph) -> list[str]:
    raw = [line.strip() for line in paragraph.text.splitlines() if line.strip()]
    if len(raw) == 1:
        raw = [part.strip() for part in _INLINE_SPLIT.split(raw[0]) if part.strip()]
    return raw


def _looks_like_step(line: str) -> bool:
    return bool(_NUMBERED.match(line) or _KEYWORD.match(line))


def extract_algorithms(document: StructuredDocument, *, limit: int = MAX_ALGORITHMS) -> list[AlgorithmCardWidget]:
    paragraphs = [paragraph for section in document.sections for paragraph in section.paragraphs]
    cards: list[AlgorithmCardWidget] = []
    index = 0
    while index < len(paragraphs) and len(cards) < limit:
        paragraph = paragraphs[index]
        index += 1
        match = _HEADING.match(paragraph.text.strip().splitlines()[0] if paragraph.text.strip() else "")
        if match is None:
            continue
        title = (match.group(3) or "").strip() or None
        collected: list[tuple[PaperParagraph, str]] = []
        # Lines after the heading inside the same paragraph (the heading line itself is never a step).
        head_lines = [line.strip() for line in paragraph.text.splitlines() if line.strip()]
        collected.extend((paragraph, line) for line in head_lines[1:] if _looks_like_step(line))
        # Following paragraphs that are pseudocode lines.
        follow = index
        while follow < len(paragraphs) and len(collected) < MAX_STEPS:
            lines = _lines(paragraphs[follow])
            if not lines or not all(_looks_like_step(line) for line in lines):
                break
            collected.extend((paragraphs[follow], line) for line in lines)
            follow += 1
        if len(collected) < 2:
            continue
        index = max(index, follow)
        steps: list[AlgorithmStep] = []
        for source, line in collected[:MAX_STEPS]:
            numbered = _NUMBERED.match(line)
            steps.append(
                AlgorithmStep(
                    number=numbered.group(1) if numbered else None,
                    text=(numbered.group(2) if numbered else line)[:MAX_LINE_CHARS],
                    evidence_ids=[source.evidence_id] if source.evidence_id else [],
                )
            )
        evidence = sorted({eid for step in steps for eid in step.evidence_ids})
        cards.append(
            AlgorithmCardWidget(
                label=f"{match.group(1).capitalize()} {match.group(2)}",
                title=title[:200] if title else None,
                steps=steps,
                evidence_ids=evidence,
            )
        )
    return cards
