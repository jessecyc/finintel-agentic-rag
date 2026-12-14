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
    return re.sub(r"[^a-z& ]", "", s.lower().replace("’", "'")).strip()


def _scale_of(text: str) -> Decimal:
    m = _SCALE_HINT.search(text)
    if not m:
        return Decimal(1)
    return {"millions": Decimal(10) ** 6, "thousands": Decimal(10) ** 3, "billions": Decimal(10) ** 9}[m.group(1).lower()]


class ExtractiveReader:
    """Find a reported value for (metric, fiscal_year) in retrieved chunks."""

    def read(self, chunks: list[ScoredChunk], metric: str, fiscal_year: int) -> ExtractedValue | None:
        cands: list[ExtractedValue] = []
        for rank, sc in enumerate(chunks):
            rank_bonus = 0.02 * (len(chunks) - rank) / max(len(chunks), 1)
            if metric in BASE_METRICS:
                cands += self._from_table(sc, metric, fiscal_year, rank_bonus)
                cands += self._from_prose_amount(sc, metric, fiscal_year, rank_bonus)
            elif metric in DERIVED_METRICS or metric.endswith("_growth"):
                cands += self._from_prose_percent(sc, metric, fiscal_year, rank_bonus)
        if not cands:
            return None
        return max(cands, key=lambda c: c.confidence)

    def _from_table(self, sc: ScoredChunk, metric: str, fy: int, bonus: float) -> list[ExtractedValue]:
        mdef = BASE_METRICS[metric]
        labels = {_norm_label(lbl) for lbl in mdef.table_labels}
        scale = _scale_of(sc.chunk.text)
        out: list[ExtractedValue] = []
        for line in sc.chunk.text.split("\n"):
            if "|" not in line:
                continue
            label, *cells = [p.strip() for p in line.split("|")]
            if _norm_label(label) not in labels:
                continue
            for cell in cells:
                if ":" not in cell:
                    continue
                header, raw = cell.rsplit(":", 1)
                years = _YEAR_IN.findall(header)
                if str(fy) not in years:
                    continue
                if "%" in raw or "change" in header.lower():
                    continue
                num = parse_number(raw)
                if num is None:
                    continue
                if mdef.unit == "USD":
                    # Cash-flow statements show outflows (capex) in parentheses: report magnitude.
                    value = abs(num) * scale if metric == "capex" else num * scale
                else:
                    value = num
                exact_label = 0.1 if _norm_label(label) == _norm_label(mdef.table_labels[0]) else 0.0
                out.append(ExtractedValue(metric, fy, value, mdef.unit, sc, line[:300], "table", 0.8 + exact_label + bonus))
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
                    if num is None:
                        continue
                    scale = SCALE_WORDS.get(m.group(2) or "", Decimal(1))
                    conf = 0.6 + (0.1 if str(fy) in sent else 0.0) + bonus
                    out.append(ExtractedValue(metric, fy, num * scale, "USD", sc, sent[:300], "prose", conf))
                    break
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
        for sent in self._sentences(sc.chunk.text):
            low = sent.lower()
            if not any(s in low for s in syns):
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
                    if m:
                        out.append(
                            ExtractedValue(metric, fy, Decimal(m.group(1)) / 100, "ratio", sc, sent[:300], "prose", 0.6 + bonus)
                        )
                        break
        return out
