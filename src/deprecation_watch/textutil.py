"""Small, dependency-free helpers: Markdown tables, English dates and backtick ids."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_MONTH_RE = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|"
    r"Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
)
_DATE_PATTERNS = [
    re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"),  # also matches RFC 3339 "2026-11-15T00:00:00Z"
    re.compile(rf"\b({_MONTH_RE})\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I),
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_RE}),?\s+(\d{{4}})\b", re.I),
]
_BACKTICK = re.compile(r"`([^`\n]+)`")
_HEADING = re.compile(r"^\s{0,3}#{1,4}\s+(.*)$")
_MARKDOC_TAG = re.compile(r"\{%.*?%\}")
_TABLE_OPEN = re.compile(r"^\s*\{%\s*table\b[^%]*%\}\s*$", re.I)
_TABLE_CLOSE = re.compile(r"^\s*\{%\s*/table\s*%\}\s*$", re.I)
_MARKDOC_SEP = re.compile(r"^\s*-{3,}\s*$")
_BULLET = re.compile(r"^[-*+]\s+(.*)$")
_SEP = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")


def _mk(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str) -> list[tuple[int, date]]:
    """All dates in the text with their position, in order of appearance."""
    out: list[tuple[int, date]] = []
    for i, pat in enumerate(_DATE_PATTERNS):
        for m in pat.finditer(text):
            if i == 0:
                d = _mk(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            elif i == 1:
                d = _mk(int(m.group(3)), MONTHS[m.group(1).lower().rstrip(".")], int(m.group(2)))
            else:
                d = _mk(int(m.group(3)), MONTHS[m.group(2).lower().rstrip(".")], int(m.group(1)))
            if d:
                out.append((m.start(), d))
    out.sort(key=lambda t: t[0])
    return out


def parse_date(text: str | None) -> str | None:
    """First date in the text as YYYY-MM-DD, or None."""
    if not text:
        return None
    found = find_dates(text)
    return found[0][1].isoformat() if found else None


def backtick_ids(text: str) -> list[str]:
    seen: list[str] = []
    for raw in _BACKTICK.findall(text or ""):
        v = raw.strip()
        if v and v not in seen:
            seen.append(v)
    return seen


def strip_md(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = _MARKDOC_TAG.sub("", text)
    return text.replace("**", "").replace("__", "").strip()


def _heading_text(raw: str) -> str:
    return _MARKDOC_TAG.sub("", raw).strip()


@dataclass
class MdTable:
    heading: str
    headers: list[str]
    rows: list[dict[str, str]]

    def column(self, *keywords: str, exclude: tuple[str, ...] = ()) -> str | None:
        for h in self.headers:
            low = h.lower()
            if any(k in low for k in keywords) and not any(x in low for x in exclude):
                return h
        return None


def _split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    cells, buf, in_tick = [], "", False
    for ch in line:
        if ch == "`":
            in_tick = not in_tick
        if ch == "|" and not in_tick:
            cells.append(buf.strip())
            buf = ""
        else:
            buf += ch
    cells.append(buf.strip())
    return cells


def _markdoc_cells(chunk_lines: list[str]) -> list[str]:
    """Bullets in one Markdoc table chunk (header or a single row). Blank lines are ignored."""
    cells: list[str] = []
    for line in chunk_lines:
        s = line.strip()
        if not s:
            continue
        m = _BULLET.match(s)
        if m:
            cells.append(m.group(1).strip())
        elif cells:
            cells[-1] = f"{cells[-1]} {s}"
    return cells


def _parse_markdoc_block(heading: str, body: list[str]) -> MdTable | None:
    chunks: list[list[str]] = [[]]
    for line in body:
        if _MARKDOC_SEP.match(line.strip()):
            chunks.append([])
        else:
            chunks[-1].append(line)
    parsed = [c for c in (_markdoc_cells(chunk) for chunk in chunks) if c]
    if not parsed:
        return None
    headers = [strip_md(h) for h in parsed[0]]
    if not headers:
        return None
    rows: list[dict[str, str]] = []
    for cells in parsed[1:]:
        padded = list(cells) + [""] * (len(headers) - len(cells))
        rows.append(dict(zip(headers, padded[: len(headers)], strict=True)))
    return MdTable(heading, headers, rows)


def parse_tables(md: str) -> list[MdTable]:
    """Every pipe Markdown table and every Markdoc ``{% table %}`` block, in document order.

    Each table is tagged with the closest heading above it (h1–h4). Markdoc tags such as
    ``{% id="..." %}`` are stripped from headings and cell text.
    """
    lines = (md or "").splitlines()
    tables: list[MdTable] = []
    heading = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        hm = _HEADING.match(line)
        if hm:
            heading = _heading_text(hm.group(1))
            i += 1
            continue
        if _TABLE_OPEN.match(line):
            body: list[str] = []
            i += 1
            while i < len(lines) and not _TABLE_CLOSE.match(lines[i]):
                body.append(lines[i])
                i += 1
            if i < len(lines) and _TABLE_CLOSE.match(lines[i]):
                i += 1
            table = _parse_markdoc_block(heading, body)
            if table:
                tables.append(table)
            continue
        if "|" in line and i + 1 < len(lines) and _SEP.match(lines[i + 1]):
            headers = [strip_md(h) for h in _split_row(line)]
            rows: list[dict[str, str]] = []
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = _split_row(lines[i])
                cells += [""] * (len(headers) - len(cells))
                rows.append(dict(zip(headers, cells[: len(headers)], strict=True)))
                i += 1
            tables.append(MdTable(heading, headers, rows))
            continue
        i += 1
    return tables


def sections(md: str, level: int = 2) -> list[tuple[str, str]]:
    """Split a Markdown document into (heading, body) blocks at the given heading level."""
    pat = re.compile(rf"^{'#' * level}\s+(.*)$", re.M)
    matches = list(pat.finditer(md or ""))
    out = []
    for idx, m in enumerate(matches):
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(md)
        out.append((_heading_text(m.group(1)), md[m.end() : end]))
    return out


def paragraphs(md: str) -> list[str]:
    """Bullets and paragraphs as separate text blocks (tables and headings excluded)."""
    blocks: list[str] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            blocks.append(" ".join(s.strip() for s in buf).strip())
            buf.clear()

    in_markdoc_table = False
    for line in (md or "").splitlines():
        if _TABLE_OPEN.match(line):
            flush()
            in_markdoc_table = True
            continue
        if _TABLE_CLOSE.match(line):
            in_markdoc_table = False
            continue
        if in_markdoc_table:
            continue
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("|") or s.startswith("{%"):
            flush()
            continue
        if re.match(r"^([-*+]|\d+\.)\s+", s):
            flush()
            buf.append(re.sub(r"^([-*+]|\d+\.)\s+", "", s))
            continue
        buf.append(s)
    flush()
    return [b for b in blocks if b]
