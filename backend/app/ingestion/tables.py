"""Rebuild a table's grid from the position of the words printed under its caption.

Many papers typeset tables with horizontal rules only, so ruling-line detection
merges the columns.  Here the grid comes from where the words actually sit: words
are grouped into rows by height, split into cells by horizontal gaps, and cells
are aligned to column bands shared by the rows.  Cell text is copied from the
page exactly; nothing is normalised, rounded or re-typed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = re.compile(r"^[-+−]?\d[\d,]*(?:\.\d+)?\s*[%KMBkmb]?$")
_OTHER_CAPTION = re.compile(r"^\s*(?:table|figure|fig\.?)\s*[A-Za-z]?\d+\s*[:.]", re.IGNORECASE)
_MAX_COLUMNS = 20
_MAX_ROWS = 100


@dataclass
class TableGrid:
    headers: list[str]
    rows: list[list[str]]
    bbox: tuple[float, float, float, float]


@dataclass
class _Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2


def extract_table_grid(page: object, caption_bbox: tuple[float, float, float, float], blocks: list[tuple]) -> TableGrid | None:
    """Return the grid printed beneath a caption, or ``None`` when it is unclear."""

    page_height = float(page.rect.height)  # type: ignore[attr-defined]
    cx0, _cy0, cx1, cy1 = caption_bbox
    stop = _stop_y(blocks, cy1, page_height)
    if stop <= cy1 + 4:
        return None
    left, right = _horizontal_extent(blocks, caption_bbox, stop)

    words = [
        _Word(x0=w[0], y0=w[1], x1=w[2], y1=w[3], text=str(w[4]))
        for w in page.get_text("words")  # type: ignore[attr-defined]
        if str(w[4]).strip() and w[1] >= cy1 - 1 and (w[1] + w[3]) / 2 < stop and w[0] >= left and w[2] <= right
    ]
    if len(words) < 4:
        return None

    rows = _group_rows(words)
    heights = sorted(w.y1 - w.y0 for w in words)
    gap = max(4.0, 0.5 * heights[len(heights) // 2])
    row_segments = [_segments(row, gap) for row in rows]
    bands = _column_bands([segment for segments in row_segments for segment in segments])
    if not 2 <= len(bands) <= _MAX_COLUMNS:
        return None

    grid = [_place(segments, bands) for segments in row_segments]
    ys = [(min(w.y0 for w in row), max(w.y1 for w in row)) for row in rows]
    header_count = _header_row_count(page, grid, ys, (left, right))
    data = [row for row in grid[header_count:] if any(cell for cell in row)]
    if not data or len(data) > _MAX_ROWS:
        return None
    header_rows = grid[:header_count]
    headers = [" ".join(part for part in (row[index] for row in header_rows) if part).strip() for index in range(len(bands))]
    if not any(headers):
        # No distinct header: keep the first row as the header rather than invent one.
        return None
    bbox = (min(w.x0 for w in words), min(w.y0 for w in words), max(w.x1 for w in words), max(w.y1 for w in words))
    return TableGrid(headers=headers, rows=data, bbox=bbox)


def _horizontal_extent(blocks: list[tuple], caption_bbox: tuple[float, float, float, float], stop: float) -> tuple[float, float]:
    """The caption's span, widened by table blocks that touch it (never the other text column)."""

    left, right = caption_bbox[0] - 5, caption_bbox[2] + 5
    inside = [b for b in blocks if len(b) >= 7 and b[6] == 0 and caption_bbox[3] - 1 <= b[1] < stop]
    changed = True
    while changed:
        changed = False
        for block in inside:
            if block[0] < right and block[2] > left and (block[0] < left - 1 or block[2] > right + 1):
                left, right = min(left, block[0] - 2), max(right, block[2] + 2)
                changed = True
    return left, right


def _is_section_heading(text: str) -> bool:
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    if not 1 <= len(lines) <= 2:
        return False
    first = lines[0]
    title = lines[1] if len(lines) == 2 else first.partition(" ")[2]
    number = first if len(lines) == 2 else first.partition(" ")[0]
    return bool(
        re.fullmatch(r"\d{1,2}(?:\.\d{1,2}){0,3}[.)]?", number)
        and title
        and title[0].isupper()
        and not any(char.isdigit() for char in title)
        and not title.endswith(".")
    )


def _stop_y(blocks: list[tuple], caption_bottom: float, page_height: float) -> float:
    """The top of the first block under the caption that is not part of the table."""

    text_blocks = [b for b in blocks if len(b) >= 7 and b[6] == 0]
    paragraph_widths = [b[2] - b[0] for b in text_blocks if str(b[4]).strip().count("\n") >= 2 and len(str(b[4])) / max(1, str(b[4]).count("\n")) >= 55]
    body_width = max(paragraph_widths) if paragraph_widths else 0.6 * float(max((b[2] for b in text_blocks), default=500))
    limit = page_height * 0.93
    for block in sorted(text_blocks, key=lambda b: b[1]):
        if block[1] < caption_bottom - 1:
            continue
        text = str(block[4])
        lines = [line for line in text.split("\n") if line.strip()]
        if _OTHER_CAPTION.match(text) or _is_section_heading(text):
            return float(block[1])
        average = sum(len(line) for line in lines) / max(1, len(lines))
        if (block[2] - block[0]) >= 0.85 * body_width and average >= 55 and len(lines) >= 1:
            return float(block[1])
        if block[1] >= limit:
            return float(block[1])
    return limit


def _group_rows(words: list[_Word]) -> list[list[_Word]]:
    heights = sorted(w.y1 - w.y0 for w in words)
    tolerance = max(2.0, 0.45 * heights[len(heights) // 2])
    rows: list[list[_Word]] = []
    centers: list[float] = []
    for word in sorted(words, key=lambda item: item.yc):
        if rows and abs(word.yc - centers[-1]) <= tolerance:
            rows[-1].append(word)
            centers[-1] = sum(item.yc for item in rows[-1]) / len(rows[-1])
        else:
            rows.append([word])
            centers.append(word.yc)
    return rows


@dataclass
class _Segment:
    x0: float
    x1: float
    text: str


def _segments(row: list[_Word], gap: float) -> list[_Segment]:
    segments: list[_Segment] = []
    for word in sorted(row, key=lambda item: item.x0):
        if segments and word.x0 - segments[-1].x1 <= gap:
            last = segments[-1]
            last.text = f"{last.text} {word.text}"
            last.x1 = max(last.x1, word.x1)
        else:
            segments.append(_Segment(word.x0, word.x1, word.text))
    return segments


def _column_bands(segments: list[_Segment]) -> list[list[float]]:
    """Column x-ranges; wide cells that span several columns do not define any."""

    bands: list[list[float]] = []
    for segment in sorted(segments, key=lambda item: item.x1 - item.x0):
        overlapping = [band for band in bands if segment.x0 < band[1] and segment.x1 > band[0]]
        if len(overlapping) >= 2:
            continue  # spans columns that narrower cells already established
        if overlapping:
            overlapping[0][0] = min(overlapping[0][0], segment.x0)
            overlapping[0][1] = max(overlapping[0][1], segment.x1)
        else:
            bands.append([segment.x0, segment.x1])
    bands.sort()
    # Bands that grew into each other belong together.
    merged: list[list[float]] = []
    for band in bands:
        if merged and band[0] < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], band[1])
        else:
            merged.append(band)
    return merged


def _place(segments: list[_Segment], bands: list[list[float]]) -> list[str]:
    cells = [""] * len(bands)
    for segment in segments:
        indexes = [i for i, band in enumerate(bands) if segment.x0 < band[1] and segment.x1 > band[0]]
        if not indexes:
            indexes = [min(range(len(bands)), key=lambda i: abs((bands[i][0] + bands[i][1]) / 2 - (segment.x0 + segment.x1) / 2))]
        for index in indexes:  # a cell that spans columns is repeated over each of them
            cells[index] = f"{cells[index]} {segment.text}".strip()
    return cells


def _is_numeric(cell: str) -> bool:
    return bool(_NUMBER.match(cell.strip()))


def _header_row_count(page: object, grid: list[list[str]], ys: list[tuple[float, float]], span: tuple[float, float]) -> int:
    """Rows above the first horizontal rule that separates header from body.

    Without a usable rule, the header is every row before the first row that
    holds a number outside the first column.
    """

    rules = _horizontal_rules(page, ys[0][0], ys[-1][1], span)
    for rule in rules:
        above = sum(1 for _top, bottom in ys if bottom <= rule + 1)
        if 1 <= above < len(grid):
            return above
    for index, row in enumerate(grid):
        if any(_is_numeric(cell) for cell in row[1:]) and index >= 1:
            return index
    return 1 if len(grid) > 1 else 0


def _horizontal_rules(page: object, top: float, bottom: float, span: tuple[float, float]) -> list[float]:
    rules: list[float] = []
    try:
        drawings = page.get_drawings()  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 - rules are only a hint
        return rules
    for drawing in drawings:
        rect = drawing.get("rect")
        if rect is None:
            continue
        if rect.height <= 1.5 and rect.width >= 0.5 * (span[1] - span[0]) and rect.x0 >= span[0] - 5 and rect.x1 <= span[1] + 5:
            y = (rect.y0 + rect.y1) / 2
            if top + 2 < y < bottom - 2:
                rules.append(y)
    return sorted(set(round(y, 1) for y in rules))
