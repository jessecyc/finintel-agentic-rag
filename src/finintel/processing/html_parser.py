"""EDGAR HTML (incl. inline XBRL) -> ordered text and table blocks.

Design notes
------------
* Inline-XBRL filings embed a hidden ``ix:header`` with thousands of machine-readable facts
  inside ``display:none`` containers. Those are removed: structured facts come from the
  Company Facts API instead, and the hidden text would pollute retrieval.
* Financial tables are "linearized" so that every value carries its row label and column
  header, e.g. ``Revenue | Jan 28, 2024: $60,922 | Jan 29, 2023: $26,974``.
  A bare grid of numbers loses that association once chunked, which hurts both retrieval
  and any reader (LLM or extractive) that must pick the right fiscal-year column.
* Presentation artifacts common in EDGAR tables are repaired: separate ``$`` cells,
  negative numbers split as ``(1,234`` + ``)``, ``%`` cells, spacer columns.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, NavigableString, Tag, XMLParsedAsHTMLWarning

from finintel.errors import ParsingError
from finintel.processing.text import normalize_whitespace

BLOCK_TAGS = {
    "p",
    "div",
    "li",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "blockquote",
    "section",
    "article",
    "ul",
    "ol",
    "center",
    "pre",
    "body",
    "html",
    "font",
    "tr",
    "td",
}
LEAF_BLOCK_TAGS = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "center", "pre"}

_HIDDEN_STYLE = re.compile(r"display\s*:\s*none", re.I)
_BOLD_STYLE = re.compile(r"font-weight\s*:\s*(bold|[6-9]00)", re.I)
_NUMERIC_CELL = re.compile(r"^\(?-?\$?\s*\d[\d,]*(\.\d+)?\)?%?$|^[—–-]+$")
_SCALE_RE = re.compile(r"\(\s*in\s+(millions|thousands|billions)", re.I)
_PAGE_NOISE = re.compile(r"^(\d{1,3}|[ivxlc]{1,6}|table of contents|page \d+)$", re.I)


@dataclass
class Block:
    kind: str  # "text" | "table"
    text: str
    is_heading: bool = False
    scale: str | None = None  # for tables: "millions" | "thousands" | "billions"
    rows: list[list[str]] = field(default_factory=list)


def _is_hidden(tag: Tag) -> bool:
    style = str(tag.get("style") or "")
    return bool(_HIDDEN_STYLE.search(style)) or tag.name in {"script", "style", "head", "title"}


def _looks_bold(tag: Tag) -> bool:
    if tag.name in {"b", "strong", "h1", "h2", "h3", "h4", "h5", "h6"}:
        return True
    if _BOLD_STYLE.search(str(tag.get("style") or "")):
        return True
    # A block whose text is entirely inside bold spans.
    texts = [t for t in tag.find_all(string=True) if t.strip()]
    if not texts:
        return False
    bold_chars = 0
    total = 0
    for t in texts:
        total += len(t.strip())
        parent = t.parent
        while parent is not None and parent is not tag:
            if parent.name in {"b", "strong"} or _BOLD_STYLE.search(str(parent.get("style") or "")):
                bold_chars += len(t.strip())
                break
            parent = parent.parent
    return total > 0 and bold_chars / total > 0.9


def _has_block_child(tag: Tag) -> bool:
    return any(isinstance(child, Tag) and (child.name in BLOCK_TAGS or child.name == "table") for child in tag.children)


_BREAK_TAGS = {"br", "p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "table", "blockquote"}


def element_text(el: Tag) -> str:
    """Text as a browser would render it.

    Adjacent inline elements are concatenated without a separator (EDGAR filings often split one
    word across several ``<span>``s, e.g. Microsoft's "PR"+"OPERTIES"), while block elements and
    ``<br>`` separate words. Comments and other non-text nodes are ignored.
    """
    parts: list[str] = []
    for node in el.descendants:
        if type(node) is NavigableString:
            parts.append(str(node))
        elif isinstance(node, Tag) and node.name in _BREAK_TAGS:
            parts.append(" ")
    return "".join(parts)


def _clean_cell(text: str) -> str:
    return normalize_whitespace(text.replace("\xa0", " "))


def _merge_cells(cells: list[str]) -> list[str]:
    """Repair EDGAR presentation splits: '$' | '1,234' ; '(1,234' | ')' ; '12.3' | '%'."""
    out: list[str] = []
    i = 0
    while i < len(cells):
        c = cells[i]
        if c in {"$", "$(", "("} and i + 1 < len(cells) and cells[i + 1]:
            prefix = "$" if "$" in c else ""
            nxt = cells[i + 1]
            if c.endswith("(") and not nxt.startswith("("):
                nxt = "(" + nxt
            out.append(prefix + nxt)
            out.append("")
            i += 2
            continue
        if c in {")", "%", ")%", "%)"} and out:
            j = len(out) - 1
            while j >= 0 and not out[j]:
                j -= 1
            if j >= 0:
                out[j] = out[j] + c
                out.append("")
                i += 1
                continue
        out.append(c)
        i += 1
    return out


def _is_numeric(cell: str) -> bool:
    return bool(_NUMERIC_CELL.match(cell.replace(" ", "")))


def table_to_rows(table: Tag) -> list[list[str]]:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells: list[str] = []
        for td in tr.find_all(["td", "th"]):
            text = _clean_cell(element_text(td))
            try:
                span = max(1, min(int(str(td.get("colspan") or 1)), 50))
            except (TypeError, ValueError):
                span = 1
            cells.append(text)
            cells.extend([""] * (span - 1))
        cells = _merge_cells(cells)
        if any(cells):
            rows.append(cells)
    if not rows:
        return []
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    # Drop columns that are empty in every row (spacers).
    keep = [j for j in range(width) if any(r[j] for r in rows)]
    return [[r[j] for j in keep] for r in rows]


def linearize_table(rows: list[list[str]]) -> str:
    """Turn a table grid into lines where each value is tagged with its column header."""
    if not rows:
        return ""
    numeric_rows = [i for i, r in enumerate(rows) if sum(_is_numeric(c) for c in r[1:] if c) >= 1 and r[0]]
    if not numeric_rows:
        return "\n".join(" | ".join(c for c in r if c) for r in rows)

    first_data = numeric_rows[0]
    header_rows = rows[:first_data]
    width = len(rows[0])
    headers: list[str] = []
    for j in range(width):
        parts = [hr[j] for hr in header_rows if j < len(hr) and hr[j]]
        headers.append(" ".join(parts))
    # Header cells often sit over the '$' column or a neighbour: propagate to empty headers
    # of numeric columns from the nearest non-empty header to the left.
    for j in range(1, width):
        if not headers[j] and headers[j - 1] and j - 1 > 0:
            col_numeric = any(_is_numeric(r[j]) for r in rows[first_data:] if r[j])
            if col_numeric:
                headers[j] = headers[j - 1]

    lines: list[str] = []
    if header_rows:
        caption = " ".join(" ".join(c for c in hr if c) for hr in header_rows if hr[0] and not any(hr[1:]))
        if caption:
            lines.append(caption)
    for r in rows[first_data:]:
        label = r[0]
        values = [(headers[j], r[j]) for j in range(1, width) if r[j]]
        if not values:
            if label:
                lines.append(f"{label}:")
            continue
        rendered = " | ".join(f"{h}: {v}" if h else v for h, v in values)
        lines.append(f"{label} | {rendered}" if label else rendered)
    return "\n".join(lines)


def _detect_scale(text: str) -> str | None:
    m = _SCALE_RE.search(text)
    return m.group(1).lower() if m else None


def parse_html(html: str | bytes) -> list[Block]:
    """Parse an EDGAR HTML document into ordered blocks."""
    try:
        with warnings.catch_warnings():
            # EDGAR inline-XBRL documents are XHTML with an XML declaration; the HTML parser is intended.
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(html, "lxml")
    except Exception as exc:  # pragma: no cover - lxml is very tolerant
        raise ParsingError(f"Unparseable HTML: {exc}") from exc

    for tag in soup.find_all(True):
        if tag.decomposed:
            continue
        if tag.name in {"ix:header", "script", "style", "head"} or _is_hidden(tag):
            tag.decompose()

    body = soup.body or soup
    blocks: list[Block] = []
    pending_inline: list[str] = []
    last_text_for_scale = ""

    def flush_inline() -> None:
        if pending_inline:
            txt = normalize_whitespace("".join(pending_inline))
            pending_inline.clear()
            if txt and not _PAGE_NOISE.match(txt):
                blocks.append(Block("text", txt))

    def walk(node: Tag) -> None:
        nonlocal last_text_for_scale
        for child in node.children:
            if isinstance(child, NavigableString):
                s = str(child)
                if s.strip():
                    pending_inline.append(s)
                continue
            if not isinstance(child, Tag):
                continue
            if child.name == "table":
                flush_inline()
                rows = table_to_rows(child)
                if not rows:
                    continue
                numeric_cells = sum(_is_numeric(c) for r in rows for c in r if c)
                flat = " ".join(c for r in rows for c in r if c)
                if numeric_cells == 0:
                    # Layout table (very common in EDGAR for headings / bullet lists).
                    txt = normalize_whitespace(flat)
                    if txt and not _PAGE_NOISE.match(txt):
                        blocks.append(Block("text", txt, is_heading=_looks_bold(child) and len(txt) < 200))
                    continue
                scale = _detect_scale(flat) or _detect_scale(last_text_for_scale)
                text = linearize_table(rows)
                if scale and f"in {scale}" not in text.lower():
                    text = f"[Amounts in {scale}]\n{text}"
                blocks.append(Block("table", text, scale=scale, rows=rows))
                continue
            if child.name in BLOCK_TAGS and not _has_block_child(child):
                flush_inline()
                txt = normalize_whitespace(element_text(child))
                if txt and not _PAGE_NOISE.match(txt):
                    heading = len(txt) < 200 and _looks_bold(child)
                    blocks.append(Block("text", txt, is_heading=heading))
                    last_text_for_scale = txt[-300:]
                continue
            if child.name in BLOCK_TAGS:
                flush_inline()
                walk(child)
                flush_inline()
                continue
            if child.name == "br":
                pending_inline.append(" ")
                continue
            if child.name == "hr":
                flush_inline()
                continue
            # Inline element (span, a, ix:nonfraction, font, b ...)
            pending_inline.append(element_text(child))
        return None

    walk(body)
    flush_inline()
    if not blocks:
        raise ParsingError("Document contained no extractable text")
    return blocks


def parse_pdf(data: bytes) -> list[Block]:
    """Parse a PDF into page-level text blocks (used for PDF exhibits / FinanceBench docs)."""
    import io

    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ParsingError(f"Unreadable PDF: {exc}") from exc
    blocks: list[Block] = []
    for page in reader.pages:
        try:
            raw = page.extract_text() or ""
        except Exception:  # malformed page: skip, keep the rest
            continue
        for para in re.split(r"\n\s*\n", raw):
            txt = normalize_whitespace(para)
            if txt and not _PAGE_NOISE.match(txt):
                blocks.append(Block("text", txt, is_heading=len(txt) < 120 and txt.isupper()))
    if not blocks:
        raise ParsingError("PDF contained no extractable text (scanned image?)")
    return blocks
