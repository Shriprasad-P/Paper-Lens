"""Read a paper's title and authors from the text printed on its first page.

Only text that is actually on the page is returned.  When the title block or
the author names cannot be read with confidence the result is empty, and the
caller keeps whatever it already had (never a guess).
"""

from __future__ import annotations

import re

_MARKERS = "∗*†‡§¶‖#•·‡"
_ORG_WORDS = frozenset(
    {
        "university", "institute", "research", "brain", "google", "microsoft", "department", "laboratory", "lab", "labs",
        "school", "college", "inc", "corp", "corporation", "ltd", "centre", "center", "faculty", "academy", "deepmind",
        "openai", "meta", "facebook", "amazon", "apple", "ai", "technologies", "technology", "foundation",
    }
)
_NAME_TOKEN = re.compile(r"^(?:[^\W\d_][\w'’-]*\.?)$", re.UNICODE)
_STOP_LINES = frozenset({"introduction", "1 introduction"})


def _clean(text: str) -> str:
    return " ".join(text.split()).strip()


def _line_records(page: object) -> list[dict[str, object]]:
    """Horizontal text lines with size, boldness and position, in reading order."""

    data = page.get_text("dict")  # type: ignore[attr-defined]
    records: list[dict[str, object]] = []
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            direction = line.get("dir", (1.0, 0.0))
            if abs(direction[0]) < 0.99:  # rotated margin stamps such as the arXiv id
                continue
            spans = [span for span in line.get("spans", []) if _clean(str(span.get("text", "")))]
            if not spans:
                continue
            text = _clean("".join(str(span["text"]) for span in spans))
            size = max(float(span["size"]) for span in spans)
            bold = _is_bold_line(spans)
            x0, y0, x1, y1 = line["bbox"]
            records.append({"text": text, "size": size, "bold": bool(bold), "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    records.sort(key=lambda item: (round(float(item["y0"]), 0), float(item["x0"])))
    return records


def _is_bold_line(spans: list[dict[str, object]]) -> bool:
    """Bold when the spans carrying most of the letters are bold.

    Footnote markers such as the asterisk after an author name usually come from
    a symbol font, so they must not decide the line's weight.
    """

    def letters(span: dict[str, object]) -> int:
        return sum(char.isalpha() for char in str(span.get("text", "")))

    def bold(span: dict[str, object]) -> bool:
        font = str(span.get("font", "")).lower()
        return bool(int(span.get("flags", 0)) & 16) or any(key in font for key in ("bold", "medi", "black", "heavy"))

    total = sum(letters(span) for span in spans)
    return total > 0 and sum(letters(span) for span in spans if bold(span)) * 2 > total


def _is_noise(text: str) -> bool:
    lowered = text.lower()
    return "@" in text or lowered.startswith(("http", "www.", "arxiv")) or not re.search(r"[A-Za-z]", text)


def _person_name(text: str) -> str | None:
    cleaned = text.strip().strip(_MARKERS + ",;").strip()
    cleaned = re.sub(rf"[{re.escape(_MARKERS)}\d]+$", "", cleaned).strip(" ,;")
    tokens = cleaned.split()
    if not 2 <= len(tokens) <= 5 or any(char.isdigit() for char in cleaned):
        return None
    if any(token.lower().strip(".,") in _ORG_WORDS for token in tokens):
        return None
    if not all(_NAME_TOKEN.match(token) and token[0].isupper() for token in tokens):
        return None
    return cleaned


def read_first_page_identity(page: object) -> tuple[str | None, list[str]]:
    records = _line_records(page)
    if not records:
        return None, []
    page_height = float(getattr(getattr(page, "rect", None), "height", 842.0) or 842.0)
    head: list[dict[str, object]] = []
    for record in records:
        lowered = str(record["text"]).lower().rstrip(":. ")
        if lowered in _STOP_LINES or lowered.startswith("abstract"):
            break
        if float(record["y0"]) > page_height * 0.5:
            break
        head.append(record)
    candidates = [item for item in head if not _is_noise(str(item["text"])) and len(str(item["text"])) >= 3]
    if not candidates:
        return None, []

    largest = max(float(item["size"]) for item in candidates)
    title_lines: list[dict[str, object]] = []
    for item in candidates:
        if float(item["size"]) >= largest - 0.5:
            title_lines.append(item)
        elif title_lines:
            break
    title = _clean(" ".join(str(item["text"]) for item in title_lines))
    page_sizes = sorted(float(item["size"]) for item in records)
    median_size = page_sizes[len(page_sizes) // 2]
    # A title must stand out from the body text, be short and read like words.
    if largest < median_size + 1.5 or not 2 <= len(title.split()) <= 30 or len(title) > 250 or not title[0].isalpha():
        title_value: str | None = None
    else:
        title_value = title

    authors: list[str] = []
    if title_value is not None:
        after = head[head.index(title_lines[-1]) + 1 :]
        for item in after:
            if not item["bold"] or float(item["size"]) >= largest - 0.5:
                continue
            name = _person_name(str(item["text"]))
            if name and name not in authors:
                authors.append(name)
    return title_value, authors
