"""Deterministic query understanding: entities, intent and retrieval rewrites.

Used by the agent's classifier (with or without an LLM) and by the retrieval pipeline for
query rewriting and metadata-filter inference. Being rule-based keeps it testable and
lets the whole system run without a model; an LLM planner can override its output.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, GROWTH_WORDS, MARGIN_KEYS
from finintel.ingestion.filings import COMPANY_ALIASES

_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_YEAR_RE = re.compile(r"\b(?:fy|fiscal(?:\s+year)?)\s*'?(\d{4}|\d{2})\b|\b(19[5-9]\d|20[0-9]\d)\b", re.I)
# "the change in Texas Instruments's revenue": the growth word may be a long company name away.
_CHANGE_IN_RE = re.compile(
    r"\b(?:growth|increase|decrease|decline|change|rise|drop|fall)\s+(?:in|of)\s+(?:(?!(?:and|or|what|was|were|is)\b)[\w&.'’-]+\s+){0,6}$",
    re.I,
)
_DIRECTION_RE = re.compile(
    r"\b(?:improv|expand|widen|narrow|deteriorat|contract|compress|shrink|shrank|squeez|better|worse)\w*|\b(?:go|went|gone)\s+(?:up|down)\b"
    r"|\b(?:did|has|have|does|is|was)\b[^?]*\bmargins?\b[^?]*\b(?:rise|risen|rising|fall|fallen|falling|increase|decrease|decline)\w*",
    re.I,
)
_RANGE_RE = re.compile(
    r"\b(?:from\s+)?(?:fy|fiscal(?:\s+year)?)?\s*(20[0-3]\d)\s*(?:-|–|to|through)\s*(?:fy|fiscal(?:\s+year)?)?\s*(20[0-3]\d)\b",
    re.I,
)
_RELATIVE_RE = re.compile(
    r"\b(?:past|last|previous|prior|recent|over the)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)?\s*(?:fiscal\s+)?(years?)\b",
    re.I,
)
_QUARTER_RE = re.compile(r"\b(?:fiscal\s+)?Q([1-4])\b", re.I)
_ORDINALS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4}
_ORDINAL_QUARTER_RE = re.compile(r"\b(first|1st|second|2nd|third|3rd|fourth|4th)\s+(?:fiscal\s+)?quarter\b")
_LATEST_QUARTER_RE = re.compile(r"\b(?:latest|most recent|last|recent|current)\s+(?:fiscal\s+)?quarter\b|\bquarterly\b")
_ASOF_RE = re.compile(r"\bas of\s+(\d{4}-\d{2}-\d{2})", re.I)
_SECTOR_WORDS = {
    "semiconductor": {"3674"},
    "chip": {"3674"},
    "chipmaker": {"3674"},
    "software": {"7372"},
}

INTENTS = (
    "metric_lookup",
    "calculation",
    "comparison",
    "trend",
    "profitability_analysis",
    "narrative",
    "risk_change",
    "conflict_check",
    "out_of_scope",
)


@dataclass
class QueryEntities:
    tickers: list[str] = field(default_factory=list)
    unknown_company_mentions: list[str] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)  # base, derived or "<metric>_growth"
    fiscal_years: list[int] = field(default_factory=list)
    relative_years: int | None = None
    as_of: date | None = None
    value_policy: str = "latest"
    sector_sics: set[str] = field(default_factory=set)
    all_companies: bool = False
    section_keys: list[str] = field(default_factory=list)
    fiscal_quarter: str | None = None  # "Q1".."Q4" when a specific fiscal quarter is requested
    latest_quarter: bool = False  # "latest/most recent quarter", "quarterly"

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["as_of"] = self.as_of.isoformat() if self.as_of else None
        d["sector_sics"] = sorted(self.sector_sics)
        return d


@dataclass
class QueryAnalysis:
    question: str
    intent: str
    entities: QueryEntities
    rationale: str
    inherited: list[str] = field(default_factory=list)  # entity types taken from the previous turn
    retrieval_question: str | None = None  # text to retrieve with (follow-ups reuse the previous question)

    def to_dict(self) -> dict:
        return {
            "intent": self.intent,
            "entities": self.entities.to_dict(),
            "rationale": self.rationale,
            "inherited": self.inherited,
        }


class CompanyRegistry:
    def __init__(self, companies: list[dict]):
        self.companies = {c["ticker"].upper(): c for c in companies}
        self.aliases: dict[str, str] = {}
        for ticker, c in self.companies.items():
            for a in COMPANY_ALIASES.get(ticker, []):
                self.aliases[a] = ticker
            name = (c.get("name") or "").lower()
            name = re.sub(r"[,.]", "", name)
            first = name.split()[0] if name.split() else ""
            if first and len(first) > 3 and first not in {"the", "international", "american", "united", "general"}:
                self.aliases.setdefault(first, ticker)
            stripped = re.sub(r"\b(inc|corp|corporation|incorporated|co|ltd|plc|holdings|company)\b", "", name).strip()
            if stripped:
                self.aliases.setdefault(stripped, ticker)

    def tickers_for_sics(self, sics: set[str]) -> list[str]:
        return sorted(t for t, c in self.companies.items() if str(c.get("sic")) in sics)


# Words that often appear capitalized in questions but are not company names.
_NOT_COMPANIES = {
    "what",
    "which",
    "how",
    "compare",
    "calculate",
    "identify",
    "explain",
    "did",
    "does",
    "is",
    "was",
    "were",
    "show",
    "list",
    "give",
    "the",
    "fy",
    "fiscal",
    "revenue",
    "q1",
    "q2",
    "q3",
    "q4",
    "and",
    "between",
    "for",
    "in",
    "of",
    "sec",
    "gaap",
    "eps",
    "r&d",
    "usd",
    "ai",
    "ceo",
    "cfo",
    "who",
    "why",
    "when",
    "where",
    "please",
    "across",
    "over",
    "past",
    "free",
    "cash",
    "flow",
    "gross",
    "operating",
    "net",
    "margin",
    "margins",
    "growth",
    "risk",
    "risks",
    "item",
    "form",
    "annual",
    "report",
    "reports",
    "company",
    "companies",
    "tell",
    "me",
    "describe",
    "summarize",
    "find",
    "according",
    "during",
    "both",
    "from",
    "to",
    "versus",
    "vs",
    "has",
    "have",
    "its",
    "their",
    "total",
    "three",
    "five",
    "two",
    "four",
    "last",
    "major",
    "changes",
    "conflicting",
    "information",
    "disclosures",
    "financial",
}
_CAP_WORD_RE = re.compile(r"\b([A-Z][A-Za-z&\-]{2,}(?:\s+[A-Z][A-Za-z&\-]+){0,2})(?:'s|’s)?\b")


def _match_metrics(q: str) -> list[str]:
    found: list[tuple[int, str]] = []
    lowered = q.lower()
    taken: list[tuple[int, int]] = []

    def take(start: int, end: int) -> bool:
        for s, e in taken:
            if start < e and end > s:
                return False
        taken.append((start, end))
        return True

    synonyms: list[tuple[str, str]] = []
    for key, d in DERIVED_METRICS.items():
        synonyms += [(s, key) for s in d.synonyms]
    for key, mdef in BASE_METRICS.items():
        synonyms += [(s, key) for s in mdef.synonyms]
    synonyms.sort(key=lambda x: -len(x[0]))  # longest match first ("gross margin" before "margin")
    for syn, key in synonyms:
        for m in re.finditer(rf"(?<![a-z]){re.escape(syn)}(?![a-z])", lowered):
            if take(m.start(), m.end()):
                found.append((m.start(), key))
    found.sort()
    out: list[str] = []
    for pos, key in found:
        window = lowered[max(0, pos - 25) : pos + 40]
        is_growth = key in BASE_METRICS and (
            any(w in window for w in GROWTH_WORDS) or bool(_CHANGE_IN_RE.search(lowered[max(0, pos - 90) : pos]))
        )
        k = f"{key}_growth" if is_growth and "margin" not in key else key
        if k not in out:
            out.append(k)
    return out


def extract_entities(question: str, registry: CompanyRegistry) -> QueryEntities:
    ents = QueryEntities()
    lowered = question.lower()

    # Companies: aliases (longest first) and explicit tickers.
    for alias in sorted(registry.aliases, key=len, reverse=True):
        if re.search(rf"(?<![a-z]){re.escape(alias)}(?![a-z])", lowered):
            t = registry.aliases[alias]
            if t not in ents.tickers:
                ents.tickers.append(t)
    for tok in re.findall(r"\b[A-Z]{2,5}\b", question):
        if tok in registry.companies and tok not in ents.tickers:
            ents.tickers.append(tok)

    def first_pos(t: str) -> int:
        names = [a for a, tk in registry.aliases.items() if tk == t] + [t.lower()]
        hits = [m.start() for n in names for m in re.finditer(rf"(?<![a-z]){re.escape(n)}(?![a-z])", lowered)]
        return min(hits) if hits else 10**6

    ents.tickers.sort(key=first_pos)
    for word, sics in _SECTOR_WORDS.items():
        if re.search(rf"\b{word}s?\b", lowered):
            ents.sector_sics |= sics
    if re.search(r"\ball (?:the )?companies\b|\beach company\b|\bevery company\b", lowered):
        ents.all_companies = True

    # Capitalized names we do not know -> likely companies outside the corpus.
    known_words = set(" ".join(registry.aliases).split()) | {t.lower() for t in registry.companies}
    for m in _CAP_WORD_RE.finditer(question):
        phrase = m.group(1)
        words = [w.lower() for w in phrase.split()]
        if all(w in _NOT_COMPANIES or w in known_words for w in words):
            continue
        if words[0] in _NOT_COMPANIES:
            continue
        if m.start() == 0 and len(words) == 1:
            continue  # sentence-initial capital
        ents.unknown_company_mentions.append(phrase)

    ents.metrics = _match_metrics(question)

    # Years
    rng = _RANGE_RE.search(question)
    if rng:
        a, b = sorted((int(rng.group(1)), int(rng.group(2))))
        ents.fiscal_years = list(range(a, b + 1))
    else:
        for m in _YEAR_RE.finditer(question):
            raw = m.group(1) or m.group(2)
            y = int(raw)
            if y < 100:
                y += 1900 if y >= 50 else 2000
            # Keep years the corpus cannot cover: the answer must say so, not use another year.
            if 1950 <= y <= 2099 and y not in ents.fiscal_years:
                ents.fiscal_years.append(y)
    rel = _RELATIVE_RE.search(question)
    if rel and not ents.fiscal_years:
        n = rel.group(1)
        if n is None:
            ents.relative_years = 1 if rel.group(2) == "year" else 3
        else:
            ents.relative_years = int(n) if n.isdigit() else _NUM_WORDS.get(n.lower(), 3)
    qm = _QUARTER_RE.search(question)
    if qm:
        ents.fiscal_quarter = f"Q{qm.group(1)}"
    else:
        om = _ORDINAL_QUARTER_RE.search(lowered)
        if om:
            ents.fiscal_quarter = f"Q{_ORDINALS[om.group(1)]}"
        elif _LATEST_QUARTER_RE.search(lowered):
            ents.latest_quarter = True
    asof = _ASOF_RE.search(question)
    if asof:
        ents.as_of = date.fromisoformat(asof.group(1))
        ents.value_policy = "as_of"
    elif re.search(r"\b(as originally reported|originally reported|original(ly)? filed)\b", lowered):
        ents.value_policy = "original"

    if "risk" in lowered:
        ents.section_keys.append("risk_factors")
    if re.search(r"\b(md&a|management'?s discussion|results of operations)\b", lowered):
        ents.section_keys.append("mdna")
    if re.search(r"\b(business|products|segments?|customers)\b", lowered) and not ents.metrics:
        ents.section_keys.append("business")
    return ents


@dataclass
class PreviousTurn:
    """What a follow-up question may inherit from the previous turn of a conversation."""

    question: str
    intent: str
    entities: QueryEntities

    def to_dict(self) -> dict:
        return {"question": self.question, "intent": self.intent, "entities": self.entities.to_dict()}

    @classmethod
    def from_dict(cls, d: dict) -> PreviousTurn:
        e = dict(d["entities"])
        e["as_of"] = date.fromisoformat(e["as_of"]) if e.get("as_of") else None
        e["sector_sics"] = set(e.get("sector_sics") or [])
        return cls(d["question"], d["intent"], QueryEntities(**e))


_FOLLOWUP_MAX_WORDS = 12


def merge_followup(question: str, ents: QueryEntities, prev: PreviousTurn | None) -> list[str]:
    """Fill entity types a short follow-up leaves out ("What about AMD?", "And in fiscal 2023?").

    Only short questions inherit, and a new unknown company is never replaced by an old one.
    Returns the list of inherited entity types (shown in the trace).
    """
    if prev is None or len(question.split()) > _FOLLOWUP_MAX_WORDS:
        return []
    inherited: list[str] = []
    has_company = bool(ents.tickers or ents.sector_sics or ents.all_companies)
    if not has_company and not ents.unknown_company_mentions and (prev.entities.tickers or prev.entities.sector_sics):
        ents.tickers = list(prev.entities.tickers)
        ents.sector_sics = set(prev.entities.sector_sics)
        inherited.append("companies")
    if not ents.metrics and prev.entities.metrics and not ents.section_keys:
        ents.metrics = list(prev.entities.metrics)
        inherited.append("metrics")
    if not (ents.fiscal_years or ents.relative_years or ents.fiscal_quarter or ents.latest_quarter):
        if (
            prev.entities.fiscal_years
            or prev.entities.relative_years
            or prev.entities.fiscal_quarter
            or prev.entities.latest_quarter
        ):
            ents.fiscal_years = list(prev.entities.fiscal_years)
            ents.relative_years = prev.entities.relative_years
            ents.fiscal_quarter = prev.entities.fiscal_quarter
            ents.latest_quarter = prev.entities.latest_quarter
            inherited.append("period")
    if not ents.section_keys and prev.entities.section_keys and "metrics" not in inherited and not ents.metrics:
        ents.section_keys = list(prev.entities.section_keys)
        inherited.append("sections")
    return inherited


def classify(question: str, registry: CompanyRegistry, previous: PreviousTurn | None = None) -> QueryAnalysis:
    ents = extract_entities(question, registry)
    inherited = merge_followup(question, ents, previous)
    q = question.lower()
    # A follow-up such as "What about Intel?" keeps the previous task type when it adds no new topic.
    if (
        previous is not None
        and "companies" not in inherited
        and not ents.metrics
        and len(question.split()) <= _FOLLOWUP_MAX_WORDS
    ):
        if previous.intent in ("risk_change", "conflict_check", "narrative"):
            q = previous.question.lower()
            if previous.intent == "narrative":
                ents.section_keys = ents.section_keys or list(previous.entities.section_keys)
    analysis = _classify(question, q, ents, registry)
    analysis.inherited = inherited
    if previous is not None and analysis.intent == "narrative" and not ents.metrics and q != question.lower():
        analysis.retrieval_question = previous.question
    return analysis


def _classify(question: str, q: str, ents: QueryEntities, registry: CompanyRegistry) -> QueryAnalysis:
    n_companies = len(ents.tickers) or (len(registry.tickers_for_sics(ents.sector_sics)) if ents.sector_sics else 0)
    if ents.all_companies:
        n_companies = len(registry.companies)

    if not ents.tickers and not ents.sector_sics and not ents.all_companies:
        why = "no company from the ingested corpus was recognized"
        if ents.unknown_company_mentions:
            why += f" (mentioned: {', '.join(ents.unknown_company_mentions[:3])})"
        return QueryAnalysis(question, "out_of_scope", ents, why)

    if "risk" in q and re.search(r"\b(chang|new|added|removed|differ|evolv|compare|update)", q):
        return QueryAnalysis(question, "risk_change", ents, "asks how risk disclosures changed between filings")
    if re.search(r"\b(conflict|inconsisten|discrepan|restat|contradict|revised|revision)", q):
        return QueryAnalysis(question, "conflict_check", ents, "asks for conflicting / restated information")
    if not ents.metrics:
        return QueryAnalysis(question, "narrative", ents, "no quantitative metric requested; answer from filing text")
    if re.search(r"\btranslat|\boperating leverage\b|\bconvert(ed)? into\b|\bled to (higher|better)\b", q):
        return QueryAnalysis(question, "profitability_analysis", ents, "relates growth to profitability")
    margins = [m for m in ents.metrics if m in MARGIN_KEYS]
    asks_direction = bool(margins) and n_companies == 1 and bool(_DIRECTION_RE.search(q))
    if asks_direction and "operating_margin" in margins:
        return QueryAnalysis(question, "profitability_analysis", ents, "asks whether operating margin improved")
    if n_companies >= 2:
        return QueryAnalysis(question, "comparison", ents, f"{n_companies} companies requested")
    if asks_direction and len(ents.fiscal_years) == 1 and not ents.fiscal_quarter:
        ents.fiscal_years = [ents.fiscal_years[0] - 1, ents.fiscal_years[0]]
        return QueryAnalysis(question, "trend", ents, "asks whether a margin changed; compared with the prior year")
    if any(m.endswith("_growth") for m in ents.metrics) or len(ents.fiscal_years) >= 2 or ents.relative_years:
        return QueryAnalysis(question, "trend", ents, "multi-period metric request")
    if any(m in DERIVED_METRICS for m in ents.metrics):
        return QueryAnalysis(question, "calculation", ents, "derived metric requires calculation")
    return QueryAnalysis(question, "metric_lookup", ents, "single reported metric")


def rewrite_for_retrieval(question: str, ents: QueryEntities) -> str:
    """Expand a question with financial-statement vocabulary for lexical/dense retrieval."""
    extra: list[str] = []
    for m in ents.metrics:
        base = m.removesuffix("_growth")
        if base in BASE_METRICS:
            extra += list(BASE_METRICS[base].table_labels[:3])
        elif base in DERIVED_METRICS:
            for inp in DERIVED_METRICS[base].inputs:
                extra += list(BASE_METRICS[inp].table_labels[:2])
    if ents.fiscal_years:
        extra += [f"fiscal year {y}" for y in ents.fiscal_years]
    if "risk_factors" in ents.section_keys:
        extra += ["risk factors"]
    terms = list(dict.fromkeys(extra))
    return question if not terms else f"{question} {' '.join(terms)}"
