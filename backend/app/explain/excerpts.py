"""Pick the short passage of a source that a reader needs to see for one claim."""

from __future__ import annotations

import re

from .claims import split_sentences
from .quotes import flatten, locate

MAX_EXCERPT_CHARS = 300
_WORD = re.compile(r"\d+(?:\.\d+)?|[^\W\d_]{4,}")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _score(text: str, wanted: set[str]) -> int:
    # A matching number says far more than a matching word.
    return sum(5 if word[0].isdigit() else 1 for word in _words(text) & wanted)


def _cut(sentence: str, wanted: set[str]) -> str:
    size = MAX_EXCERPT_CHARS - 2
    starts = [0, *(match.end() for match in re.finditer(r"\s+", sentence))]
    start = max(starts, key=lambda index: (_score(sentence[index:index + size], wanted), -index))
    piece = sentence[start:start + size]
    ends_early = start + size < len(sentence)
    if ends_early and " " in piece:
        piece = piece.rsplit(" ", 1)[0]
    return f"{'…' if start else ''}{piece.strip()}{'…' if ends_early else ''}"


def quoted_excerpt(source: str, quote: str) -> str:
    """The quoted passage with as much of its surroundings as fits."""

    span = locate(source, quote)
    if span is None:
        raise ValueError("The quote is not in this source.")
    source = flatten(source)
    if len(source) <= MAX_EXCERPT_CHARS:
        return source
    size = MAX_EXCERPT_CHARS - 2
    start, end = span
    left = max(0, start - max(0, size - (end - start)) // 2)
    right = min(len(source), left + size)
    left = max(0, min(left, right - size))
    # Trim to whole words, but never into the quote's own start.
    while 0 < left < start and source[left - 1] != " ":
        left += 1
    while right < len(source) and right > left + 1 and source[right] != " " and source[right - 1] != " ":
        right -= 1
    return f"{'…' if left else ''}{source[left:right].strip()}{'…' if right < len(source) else ''}"


def best_excerpt(source: str, claim: str) -> str:
    """For hand-entered widgets, which carry no quote: the passage that shares most with the text beside it."""

    source = flatten(source)
    if len(source) <= MAX_EXCERPT_CHARS:
        return source
    wanted = _words(claim)
    sentences = split_sentences(source)
    best = max(range(len(sentences)), key=lambda index: (_score(sentences[index], wanted), -index))
    if len(sentences[best]) > MAX_EXCERPT_CHARS - 2:
        return _cut(sentences[best], wanted)
    first = last = best
    while True:
        if last + 1 < len(sentences) and len(" ".join(sentences[first:last + 2])) <= MAX_EXCERPT_CHARS - 2:
            last += 1
        elif first > 0 and len(" ".join(sentences[first - 1:last + 1])) <= MAX_EXCERPT_CHARS - 2:
            first -= 1
        else:
            break
    return f"{'…' if first else ''}{' '.join(sentences[first:last + 1])}{'…' if last + 1 < len(sentences) else ''}"
