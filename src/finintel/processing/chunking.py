"""Section-aware chunking.

Rules
-----
1. Chunks never cross section boundaries (a Risk Factors chunk never contains MD&A text).
2. Tables are kept whole when they fit; oversized tables are split by rows and every piece
   repeats the table's caption/scale line so values keep their units.
3. Text chunks are packed from whole blocks up to ``chunk_size`` tokens; oversized blocks are
   split on sentence boundaries. ``overlap`` tokens of trailing prose are carried into the
   next chunk so facts that straddle a boundary remain retrievable.
4. Every chunk gets a *contextual header* (company, form, fiscal year, section) that is
   embedded and indexed with the text but stored separately, so citations quote only the
   filing's own words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from finintel.processing.html_parser import Block
from finintel.processing.sections import Section
from finintel.processing.text import estimate_tokens, sha256_text

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"“])")


@dataclass
class ChunkDraft:
    section_key: str
    section_title: str
    chunk_index: int
    text: str
    token_count: int
    has_table: bool
    content_sha256: str


def _split_sentences(text: str, max_tokens: int) -> list[str]:
    sentences = _SENTENCE_RE.split(text)
    pieces: list[str] = []
    buf: list[str] = []
    size = 0
    for s in sentences:
        t = estimate_tokens(s)
        if t > max_tokens:  # pathological run-on sentence: hard split on words
            words = s.split()
            step = max(1, int(len(words) * max_tokens / max(t, 1)))
            for i in range(0, len(words), step):
                pieces.append(" ".join(words[i : i + step]))
            continue
        if size + t > max_tokens and buf:
            pieces.append(" ".join(buf))
            buf, size = [], 0
        buf.append(s)
        size += t
    if buf:
        pieces.append(" ".join(buf))
    return pieces


def _split_table(block: Block, max_tokens: int) -> list[str]:
    lines = block.text.split("\n")
    head: list[str] = []
    while lines and (lines[0].startswith("[Amounts in") or "|" not in lines[0]):
        head.append(lines.pop(0))
        if len(head) >= 2:
            break
    head_txt = "\n".join(head)
    pieces: list[str] = []
    buf: list[str] = []
    size = estimate_tokens(head_txt)
    for line in lines:
        t = estimate_tokens(line)
        if buf and size + t > max_tokens:
            pieces.append("\n".join(([head_txt] if head_txt else []) + buf))
            buf, size = [], estimate_tokens(head_txt)
        buf.append(line)
        size += t
    if buf:
        pieces.append("\n".join(([head_txt] if head_txt else []) + buf))
    return pieces


def _tail_tokens(text: str, n: int) -> str:
    if n <= 0:
        return ""
    words = text.split()
    # ~1.2 tokens per word on average in filings
    keep = max(1, int(n / 1.2))
    return " ".join(words[-keep:])


def chunk_section(section: Section, chunk_size: int, overlap: int, min_tokens: int = 30) -> list[ChunkDraft]:
    units: list[tuple[str, bool]] = []  # (text, is_table)
    for b in section.blocks:
        t = estimate_tokens(b.text)
        if b.kind == "table":
            if t <= chunk_size:
                units.append((b.text, True))
            else:
                units.extend((p, True) for p in _split_table(b, chunk_size))
        elif t > chunk_size:
            units.extend((p, False) for p in _split_sentences(b.text, chunk_size))
        else:
            units.append((b.text, False))

    chunks: list[ChunkDraft] = []
    buf: list[str] = []
    buf_tokens = 0
    buf_has_table = False

    def emit() -> None:
        nonlocal buf, buf_tokens, buf_has_table
        text = "\n".join(buf).strip()
        if text:
            chunks.append(
                ChunkDraft(section.key, section.title, len(chunks), text, estimate_tokens(text), buf_has_table, sha256_text(text))
            )
        buf, buf_tokens, buf_has_table = [], 0, False

    for text, is_table in units:
        t = estimate_tokens(text)
        if buf and buf_tokens + t > chunk_size:
            prev_text = "\n".join(buf)
            prev_was_table_only = buf_has_table and len(buf) == 1
            emit()
            if overlap and not is_table and not prev_was_table_only:
                carry = _tail_tokens(prev_text, overlap)
                if carry:
                    buf = [carry]
                    buf_tokens = estimate_tokens(carry)
        buf.append(text)
        buf_tokens += t
        buf_has_table = buf_has_table or is_table
    emit()

    # Merge a tiny trailing chunk into its predecessor.
    if len(chunks) >= 2 and chunks[-1].token_count < min_tokens:
        last = chunks.pop()
        prev = chunks[-1]
        merged = prev.text + "\n" + last.text
        chunks[-1] = ChunkDraft(
            prev.section_key,
            prev.section_title,
            prev.chunk_index,
            merged,
            estimate_tokens(merged),
            prev.has_table or last.has_table,
            sha256_text(merged),
        )
    return chunks


def chunk_sections(sections: list[Section], chunk_size: int, overlap: int, min_tokens: int = 30) -> list[ChunkDraft]:
    out: list[ChunkDraft] = []
    for section in sections:
        for c in chunk_section(section, chunk_size, overlap, min_tokens):
            out.append(ChunkDraft(c.section_key, c.section_title, len(out), c.text, c.token_count, c.has_table, c.content_sha256))
    # Exact-duplicate removal inside one filing (repeated legends / boilerplate tables).
    seen: set[str] = set()
    deduped: list[ChunkDraft] = []
    for c in out:
        if c.content_sha256 in seen:
            continue
        seen.add(c.content_sha256)
        deduped.append(
            ChunkDraft(c.section_key, c.section_title, len(deduped), c.text, c.token_count, c.has_table, c.content_sha256)
        )
    return deduped


def context_header(
    *,
    ticker: str,
    company: str,
    form: str,
    fiscal_year: int | None,
    fiscal_period: str | None,
    section_title: str,
    filing_date: str | None,
) -> str:
    period = f"FY{fiscal_year}" if fiscal_year else "unknown period"
    if fiscal_period and fiscal_period not in ("FY", None):
        period = f"{fiscal_period} FY{fiscal_year}"
    filed = f", filed {filing_date}" if filing_date else ""
    return f"{company} ({ticker}) {form} {period}{filed} — {section_title}"
