"""Document analysis helpers: section diffing and extractive reading.

``diff_section`` answers "what changed in the risk factors?" deterministically by aligning
paragraphs of two filings with shingle similarity. ``ExtractiveReader`` pulls a reported
figure out of retrieved chunks (linearized tables first, then prose) and is the reader used
by the non-LLM RAG baselines and by the agent when structured data is unavailable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS
from finintel.processing.text import SCALE_WORDS, jaccard, parse_number, shingles
from finintel.retrieval.base import ScoredChunk


# ----------------------------------------------------------------------------- diff
@dataclass
class DiffItem:
    status: str  # added | removed | modified
    text: str
    is_heading: bool
    similarity: float
    matched_text: str | None = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def _units(section_text: str) -> list[str]:
    return [u.strip() for u in section_text.split("\n") if len(u.strip()) > 25]


def _is_heading(u: str) -> bool:
    return len(u) < 220 and u.rstrip().endswith(".") and u.count(". ") == 0


def diff_section(
    old_text: str, new_text: str, *, match_threshold: float = 0.5, modified_threshold: float = 0.85, max_items: int = 25
) -> dict:
    old_units, new_units = _units(old_text), _units(new_text)
    old_sh = [shingles(u, 3) for u in old_units]
    new_sh = [shingles(u, 3) for u in new_units]
    items: list[DiffItem] = []
    matched_old: set[int] = set()
    for i, u in enumerate(new_units):
        best, best_j = 0.0, -1
        for j, o in enumerate(old_sh):
            s = jaccard(new_sh[i], o)
            if s > best:
                best, best_j = s, j
        if best < match_threshold:
            items.append(DiffItem("added", u, _is_heading(u), best))
        else:
            matched_old.add(best_j)
            if best < modified_threshold:
                items.append(DiffItem("modified", u, _is_heading(u), best, old_units[best_j]))
    for j, u in enumerate(old_units):
        if j not in matched_old:
            best = max((jaccard(old_sh[j], n) for n in new_sh), default=0.0)
            if best < match_threshold:
                items.append(DiffItem("removed", u, _is_heading(u), best))
    # Headings first: they name the risk; then by status.
    order = {"added": 0, "removed": 1, "modified": 2}
    items.sort(key=lambda d: (order[d.status], not d.is_heading))
    return {
        "old_units": len(old_units),
        "new_units": len(new_units),
        "added": sum(1 for d in items if d.status == "added"),
        "removed": sum(1 for d in items if d.status == "removed"),
        "modified": sum(1 for d in items if d.status == "modified"),
        "items": [d.to_dict() for d in items[:max_items]],
    }


# ----------------------------------------------------------------------------- reader
@dataclass
class ExtractedValue:
    metric: str
    fiscal_year: int
    value: Decimal  # USD, USD/share, or ratio (0.661)
    unit: str
    chunk: ScoredChunk
    quote: str
    method: str  # table | prose
    confidence: float

    def to_dict(self) -> dict:
        return {
            "metric": self.metric,
            "fiscal_year": self.fiscal_year,
            "value": str(self.value),
            "unit": self.unit,
            "chunk_id": self.chunk.chunk.id,
            "quote": self.quote,
            "method": self.method,
            "confidence": self.confidence,
        }


_SCALE_HINT = re.compile(r"(?:amounts in|\$?\s*in)\s+(millions|thousands|billions)", re.I)
_YEAR_IN = re.compile(r"(20[0-3]\d)")


def _norm_label(s: str) -> str:
    """Row label without footnote marks and abbreviations: "Total net revenue (1)", "R&D" in "(R&D)"."""
    s = re.sub(r"\((?!loss)[^)]*\)", " ", s.lower().replace("’", "'"))
    return " ".join(re.sub(r"[^a-z& ]", "", s).split())


def _label_matches(label: str, labels: set[str]) -> bool:
    norm = _norm_label(label)
    return norm in labels or norm.removeprefix("total ") in labels


def _scale_of(text: str) -> Decimal:
    m = _SCALE_HINT.search(text)
    if not m:
        return Decimal(1)
    return {"millions": Decimal(10) ** 6, "thousands": Decimal(10) ** 3, "billions": Decimal(10) ** 9}[m.group(1).lower()]


# Column headers that are not the requested fiscal-year value.
_PARTIAL_PERIOD = re.compile(
    r"\b(three|six|nine|3|6|9)[\s-]+months?\b|\bquarters?\b|\bq[1-4]\b|year[\s-]to[\s-]date|\bytd\b", re.I
)
_NON_VALUE_COLUMN = re.compile(r"change|percent|% of|as a percentage|variance", re.I)
_STATEMENT_LABELS = {_norm_label(lbl) for m in BASE_METRICS.values() for lbl in m.table_labels}
_MIN_USD_VALUE = Decimal(10) ** 5  # unscaled fragments such as "1.0" are never company-level amounts


_PLAIN_LEAD = {
    "total",
    "our",
    "the",
    "net",
    "consolidated",
    "in",
    "fiscal",
    "overall",
    "company",
    "and",
    "this",
    "for",
    "while",
    "although",
}


def _is_segment_mention(sentence: str, start: int) -> bool:
    """Whether the metric phrase at ``start`` is qualified by a segment or product name.

    "Data Center net revenue of $16.6 billion" and "Microsoft Cloud gross margin" are not the
    company's revenue or gross margin.
    """
    words = re.findall(r"[\w&’'.-]+", sentence[:start])[-4:]
    while words and words[-1].lower() in _PLAIN_LEAD:
        words.pop()
    return bool(words) and words[-1][:1].isupper() and not re.search(r"[’']s$|\.$", words[-1])


class ExtractiveReader:
    """Find a reported value for (metric, fiscal_year, fiscal_period) in retrieved chunks.

    Annual questions only read annual columns ("Three Months Ended June 28, 2025" is not FY2025)
    and skip 10-Q chunks; quarterly questions read the matching 10-Q. Among candidate tables,
    those that look like a full financial statement (many statement line items) win over segment
    or note tables that repeat a label such as "Total revenues".
    """

    def read(self, chunks: list[ScoredChunk], metric: str, fiscal_year: int, fiscal_period: str = "FY") -> ExtractedValue | None:
        cands: list[ExtractedValue] = []
        for rank, sc in enumerate(chunks):
            form = (sc.chunk.form or "").removesuffix("/A")
            if fiscal_period == "FY":
                if form == "10-Q":
                    continue
            elif not (form == "10-Q" and sc.chunk.fiscal_period == fiscal_period and sc.chunk.fiscal_year == fiscal_year):
                continue
            rank_bonus = 0.02 * (len(chunks) - rank) / max(len(chunks), 1)
            if metric in BASE_METRICS:
                cands += self._from_table(sc, metric, fiscal_year, rank_bonus, fiscal_period)
                if fiscal_period == "FY":
                    cands += self._from_prose_amount(sc, metric, fiscal_year, rank_bonus)
            elif fiscal_period == "FY" and (metric in DERIVED_METRICS or metric.endswith("_growth")):
                cands += self._from_prose_percent(sc, metric, fiscal_year, rank_bonus)
        if not cands:
            return None
        return max(cands, key=lambda c: c.confidence)

    @staticmethod
    def _statement_likeness(text: str) -> float:
        labels = {_norm_label(line.split("|")[0]) for line in text.split("\n") if "|" in line}
        return 0.04 * min(len(labels & _STATEMENT_LABELS), 6)

    def _from_table(self, sc: ScoredChunk, metric: str, fy: int, bonus: float, fiscal_period: str = "FY") -> list[ExtractedValue]:
        mdef = BASE_METRICS[metric]
        labels = {_norm_label(lbl) for lbl in mdef.table_labels}
        scale = _scale_of(sc.chunk.text)
        likeness = self._statement_likeness(sc.chunk.text)
        out: list[ExtractedValue] = []
        for line in sc.chunk.text.split("\n"):
            if "|" not in line:
                continue
            label, *cells = [p.strip() for p in line.split("|")]
            if not _label_matches(label, labels):
                continue
            parsed: list[tuple[str, Decimal]] = []
            for cell in cells:
                if ":" not in cell:
                    continue
                header, raw = cell.rsplit(":", 1)
                if "%" in raw or _NON_VALUE_COLUMN.search(header):
                    continue
                num = parse_number(raw)
                if num is not None:
                    parsed.append((header, num))
            if fiscal_period == "FY":
                picks = [(h, n) for h, n in parsed if str(fy) in _YEAR_IN.findall(h) and not _PARTIAL_PERIOD.search(h)]
            else:
                # In a 10-Q the first three-month column is the current quarter.
                quarter = [(h, n) for h, n in parsed if re.search(r"three months|quarter", h, re.I)] or parsed[:1]
                picks = quarter[:1]
            for _header, num in picks:
                if mdef.unit == "USD":
                    # Cash-flow statements show outflows (capex) in parentheses: report magnitude.
                    value = abs(num) * scale if metric == "capex" else num * scale
                    if abs(value) < _MIN_USD_VALUE:
                        continue
                else:
                    value = num
                exact_label = 0.1 if _norm_label(label) == _norm_label(mdef.table_labels[0]) else 0.0
                out.append(
                    ExtractedValue(metric, fy, value, mdef.unit, sc, line[:300], "table", 0.75 + exact_label + likeness + bonus)
                )
        return out

    def _sentences(self, text: str) -> list[str]:
        return re.split(r"(?<=[.!?])\s+|\n", text)

    def _from_prose_amount(self, sc: ScoredChunk, metric: str, fy: int, bonus: float) -> list[ExtractedValue]:
        mdef = BASE_METRICS[metric]
        if mdef.unit != "USD":
            return []
        out: list[ExtractedValue] = []
        syns = sorted(mdef.synonyms, key=len, reverse=True)
        for sent in self._sentences(sc.chunk.text):
            low = sent.lower()
            if not any(s in low for s in syns):
                continue
            year_ok = str(fy) in sent or (sc.chunk.fiscal_year == fy and not _YEAR_IN.search(sent.replace(str(fy), "")))
            if not year_ok:
                continue
            for syn in syns:
                m = re.search(re.escape(syn) + r"[^.$]{0,60}?\$\s?([\d,]+(?:\.\d+)?)\s*(billion|million|thousand)?", low)
                if m:
                    num = parse_number(m.group(1))
                    if num is None or _is_segment_mention(sent, m.start()):
                        continue
                    scale = SCALE_WORDS.get(m.group(2) or "", Decimal(1))
                    conf = 0.6 + (0.1 if str(fy) in sent else 0.0) + bonus
                    if num * scale < _MIN_USD_VALUE:
                        continue
                    out.append(ExtractedValue(metric, fy, num * scale, "USD", sc, sent[:300], "prose", conf))
                    break
        return out

    def _from_table_percent(self, sc: ScoredChunk, metric: str, fy: int, labels: set[str], bonus: float) -> list[ExtractedValue]:
        """Stated ratios such as ``Gross margin | 2026: 53% | 2025: 55%``, read from the column of ``fy``."""
        out: list[ExtractedValue] = []
        for line in sc.chunk.text.split("\n"):
            if "|" not in line:
                continue
            label, *cells = [p.strip() for p in line.split("|")]
            if not _label_matches(label, labels):
                continue
            for cell in cells:
                header, _, raw = cell.rpartition(":")
                if not raw.strip().endswith("%") or str(fy) not in _YEAR_IN.findall(header):
                    continue
                if _PARTIAL_PERIOD.search(header) or re.search(r"change", header, re.I):
                    continue
                num = parse_number(raw.strip().rstrip("%"))
                if num is not None:
                    out.append(ExtractedValue(metric, fy, num / 100, "ratio", sc, line[:300], "table", 0.7 + bonus))
        return out

    def _from_prose_percent(self, sc: ScoredChunk, metric: str, fy: int, bonus: float) -> list[ExtractedValue]:
        base = metric.removesuffix("_growth")
        if base in DERIVED_METRICS:
            syns = DERIVED_METRICS[base].synonyms
        elif base in BASE_METRICS:
            syns = BASE_METRICS[base].synonyms
        else:
            return []
        out: list[ExtractedValue] = []
        if not metric.endswith("_growth"):
            out += self._from_table_percent(sc, metric, fy, {_norm_label(x) for x in syns}, bonus)
        for sent in self._sentences(sc.chunk.text):
            low = sent.lower()
            if "|" in sent or not any(s in low for s in syns):
                continue
            if not (str(fy) in sent or sc.chunk.fiscal_year == fy):
                continue
            for syn in sorted(syns, key=len, reverse=True):
                if metric.endswith("_growth"):
                    pat = (
                        re.escape(syn)
                        + r"[^.%]{0,80}?\b(up|down|increased|decreased|grew|declined)\b[^.%]{0,20}?(\d+(?:\.\d+)?)\s?%"
                    )
                    m = re.search(pat, low)
                    if m:
                        val = Decimal(m.group(2)) / 100
                        if m.group(1) in ("down", "decreased", "declined"):
                            val = -val
                        out.append(ExtractedValue(metric, fy, val, "ratio", sc, sent[:300], "prose", 0.55 + bonus))
                        break
                else:
                    m = re.search(re.escape(syn) + r"[^.%]{0,40}?(\d+(?:\.\d+)?)\s?%", low)
                    if m and not _is_segment_mention(sent, m.start()):
                        out.append(
                            ExtractedValue(metric, fy, Decimal(m.group(1)) / 100, "ratio", sc, sent[:300], "prose", 0.6 + bonus)
                        )
                        break
        return out
