"""Section detection for 10-K and 10-Q filings.

Item headings are mapped to *semantic* section keys (``risk_factors``, ``mdna`` …) so that
10-K Item 1A and 10-Q Part II Item 1A can be filtered with one key.

Table-of-contents entries also look like item headings. They are disambiguated by choosing,
for every item, the occurrence that opens the longest span of text (a TOC entry is followed
almost immediately by the next entry). Filings that do not use "Item N." headings (e.g.
Intel's custom layout) fall back to title-only matching ("Risk Factors").
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from finintel.processing.html_parser import Block
from finintel.processing.text import estimate_tokens

TENK_ITEMS: dict[str, tuple[str, str]] = {
    "1": ("business", "Business"),
    "1A": ("risk_factors", "Risk Factors"),
    "1B": ("unresolved_staff_comments", "Unresolved Staff Comments"),
    "1C": ("cybersecurity", "Cybersecurity"),
    "2": ("properties", "Properties"),
    "3": ("legal_proceedings", "Legal Proceedings"),
    "4": ("mine_safety", "Mine Safety Disclosures"),
    "5": ("market_for_equity", "Market for Registrant's Common Equity"),
    "6": ("reserved", "[Reserved]"),
    "7": ("mdna", "Management's Discussion and Analysis"),
    "7A": ("market_risk", "Quantitative and Qualitative Disclosures About Market Risk"),
    "8": ("financial_statements", "Financial Statements and Supplementary Data"),
    "9": ("accountant_changes", "Changes in and Disagreements with Accountants"),
    "9A": ("controls", "Controls and Procedures"),
    "9B": ("other_information", "Other Information"),
    "9C": ("foreign_jurisdictions", "Disclosure Regarding Foreign Jurisdictions"),
    "10": ("directors", "Directors, Executive Officers and Corporate Governance"),
    "11": ("executive_compensation", "Executive Compensation"),
    "12": ("security_ownership", "Security Ownership"),
    "13": ("relationships", "Certain Relationships and Related Transactions"),
    "14": ("accountant_fees", "Principal Accountant Fees and Services"),
    "15": ("exhibits", "Exhibits and Financial Statement Schedules"),
    "16": ("form_summary", "Form 10-K Summary"),
}

TENQ_PART1: dict[str, tuple[str, str]] = {
    "1": ("financial_statements", "Financial Statements"),
    "2": ("mdna", "Management's Discussion and Analysis"),
    "3": ("market_risk", "Quantitative and Qualitative Disclosures About Market Risk"),
    "4": ("controls", "Controls and Procedures"),
}
TENQ_PART2: dict[str, tuple[str, str]] = {
    "1": ("legal_proceedings", "Legal Proceedings"),
    "1A": ("risk_factors", "Risk Factors"),
    "2": ("equity_sales", "Unregistered Sales of Equity Securities"),
    "3": ("defaults", "Defaults Upon Senior Securities"),
    "4": ("mine_safety", "Mine Safety Disclosures"),
    "5": ("other_information", "Other Information"),
    "6": ("exhibits", "Exhibits"),
}

TITLE_FALLBACK = {
    "risk factors": "risk_factors",
    "management's discussion and analysis of financial condition and results of operations": "mdna",
    "management's discussion and analysis": "mdna",  # Intel-style short heading
    "quantitative and qualitative disclosures about market risk": "market_risk",
    "financial statements and supplementary data": "financial_statements",
    "financial statements and supplemental details": "financial_statements",  # Intel
    "consolidated financial statements": "financial_statements",
    "business": "business",
    "legal proceedings": "legal_proceedings",
    "controls and procedures": "controls",
    "cybersecurity": "cybersecurity",
}

SECTION_TITLES = {key: title for key, title in TENK_ITEMS.values()}
SECTION_TITLES.update({key: title for key, title in TENQ_PART1.values()})
SECTION_TITLES.update({key: title for key, title in TENQ_PART2.values()})
SECTION_TITLES.update({"cover": "Cover Page and Forward-Looking Statements", "other": "Other"})

_ITEM_RE = re.compile(r"^\s*item\s*(\d{1,2}\s*[a-c]?)\s*[\.:\-–—]?\s*(.{0,180})$", re.I)
_PART_RE = re.compile(r"^\s*part\s+(iv|iii|ii|i)\b", re.I)


@dataclass
class Section:
    key: str
    item: str | None
    title: str
    blocks: list[Block]
    ordinal: int

    @property
    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks)

    @property
    def token_count(self) -> int:
        return sum(estimate_tokens(b.text) for b in self.blocks)


@dataclass
class _Candidate:
    index: int
    item: str | None
    key: str
    title: str
    part: str | None
    priority: int  # 0 = "Item N." heading, 1 = title-only fallback
    titled: bool = True  # False for a bare "Item 7" (no title text)


_BARE_HEADER_RE = re.compile(r"^\s*(part\s+(iv|iii|ii|i)(\s*,\s*(iv|iii|ii|i))*|item\s*\d{1,2}\s*[a-c]?)\s*\.?\s*$", re.I)


def drop_running_headers(blocks: list[Block], min_repeats: int = 3) -> list[Block]:
    """Remove page furniture such as "PART II" / "Item 7" repeated at the top of every page.

    Some filers (e.g. Microsoft) print the current Part and Item on each page; left in place,
    those lines look like section headings and fragment the text.
    """
    counts = Counter(b.text.strip().lower() for b in blocks if b.kind == "text" and len(b.text) < 40)
    return [
        b
        for b in blocks
        if not (b.kind == "text" and _BARE_HEADER_RE.match(b.text) and counts[b.text.strip().lower()] >= min_repeats)
    ]


def _lookup(form: str, item: str, part: str | None) -> tuple[str, str] | None:
    item = item.replace(" ", "").upper()
    if form.upper().startswith("10-Q"):
        table = TENQ_PART2 if part == "II" else TENQ_PART1
        return table.get(item)
    return TENK_ITEMS.get(item)


def split_sections(blocks: list[Block], form: str = "10-K") -> list[Section]:
    blocks = drop_running_headers(blocks)
    candidates: list[_Candidate] = []
    part: str | None = None
    for i, block in enumerate(blocks):
        if block.kind != "text":
            continue
        text = block.text.strip()
        if len(text) > 220:
            continue
        pm = _PART_RE.match(text)
        if pm:
            part = pm.group(1).upper()
            # "PART I — Item 1. Business" occasionally shares one block.
            rest = text[pm.end() :].strip(" .:-–—")
            im = _ITEM_RE.match(rest) if rest else None
            if not im:
                continue
            text = rest
        im = _ITEM_RE.match(text)
        if im:
            item = im.group(1).replace(" ", "").upper()
            found = _lookup(form, item, part)
            if found:
                title = im.group(2).strip(" .") or found[1]
                candidates.append(_Candidate(i, item, found[0], title, part, 0, bool(im.group(2).strip(" ."))))
            continue
        norm = text.lower().replace("’", "'").strip(" .:")
        if norm in TITLE_FALLBACK and (block.is_heading or len(text) < 90):
            key = TITLE_FALLBACK[norm]
            candidates.append(_Candidate(i, None, key, text.strip(" ."), part, 1))

    if not candidates:
        return [Section("other", None, SECTION_TITLES["other"], blocks, 0)]

    # Token length of the span each candidate would open (until the next candidate).
    def span_tokens(pos: int) -> int:
        start = candidates[pos].index
        end = candidates[pos + 1].index if pos + 1 < len(candidates) else len(blocks)
        return sum(estimate_tokens(b.text) for b in blocks[start + 1 : end])

    best: dict[tuple[str, str | None], tuple[int, int, int, int]] = {}
    for pos, cand in enumerate(candidates):
        # 10-Q: the same item number exists in Part I and II -> key by semantic key.
        k = (cand.key, None)
        # Prefer real headings, then headings with a title, then the longest span.
        score = (1 - cand.priority, int(cand.titled), span_tokens(pos))
        prev = best.get(k)
        if prev is None or score > prev[:3]:
            best[k] = (*score, pos)

    chosen_positions = sorted(v[3] for v in best.values())
    # Drop title-only fallbacks that fall *inside* a chosen numbered section with the same key.
    chosen = [candidates[p] for p in chosen_positions if span_tokens(p) > 0 or candidates[p].priority == 0]
    chosen.sort(key=lambda c: c.index)

    def body(start: int, end: int) -> list[Block]:
        # "PART II" headings are structural separators, not content.
        return [b for b in blocks[start:end] if not (b.kind == "text" and len(b.text) < 40 and _PART_RE.match(b.text))]

    sections: list[Section] = []
    if chosen[0].index > 0:
        sections.append(Section("cover", None, SECTION_TITLES["cover"], body(0, chosen[0].index), 0))
    for n, cand in enumerate(chosen):
        end = chosen[n + 1].index if n + 1 < len(chosen) else len(blocks)
        sections.append(Section(cand.key, cand.item, cand.title, body(cand.index + 1, end), len(sections)))
    sections = [s for s in sections if s.blocks]
    for i, s in enumerate(sections):
        s.ordinal = i
    return sections
