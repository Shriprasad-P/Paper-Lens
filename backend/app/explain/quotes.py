"""Find a quoted passage in a source, forgiving PDF ligatures, spacing and punctuation but nothing else."""

from __future__ import annotations

import unicodedata

MIN_QUOTE_LETTERS = 8


def flatten(text: str) -> str:
    return " ".join(text.split())


def _letters(text: str) -> tuple[str, list[int]]:
    letters: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(text):
        for part in unicodedata.normalize("NFKC", char).casefold():
            if part.isalnum():
                letters.append(part)
                positions.append(index)
    return "".join(letters), positions


def locate(source: str, quote: str) -> tuple[int, int] | None:
    """Start and end of the quote within ``flatten(source)``, or None if it is not really there."""

    haystack, positions = _letters(flatten(source))
    needle, _ = _letters(quote)
    if not needle or len(needle) < min(MIN_QUOTE_LETTERS, len(haystack)):
        return None
    start = haystack.find(needle)
    if start < 0:
        return None
    return positions[start], positions[start + len(needle) - 1] + 1
