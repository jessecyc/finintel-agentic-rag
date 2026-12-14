"""Text utilities shared by chunking, BM25, rerankers and verification."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation

_TOKEN_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)
_WORD_RE = re.compile(r"[a-z0-9]+(?:[.,][0-9]+)*")
_WS_RE = re.compile(r"\s+")

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "our",
        "over",
        "per",
        "should",
        "so",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "to",
        "under",
        "up",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "about",
        "also",
        "any",
        "each",
        "other",
        "such",
        "during",
        "including",
    ]
)


def normalize_whitespace(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("​", "")
    return _WS_RE.sub(" ", text).strip()


def estimate_tokens(text: str) -> int:
    """Approximate LLM token count (words + punctuation).

    Within ~10-15% of BPE tokenizers on English financial prose; used for chunk sizing and
    cost estimation where exact tokenizer parity is unnecessary.
    """
    return len(_TOKEN_RE.findall(text))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _stem(token: str) -> str:
    """Very light suffix stripping (keeps numbers intact)."""
    if token.isdigit() or len(token) <= 4:
        return token
    for suffix in ("ations", "ation", "ingly", "ings", "ing", "edly", "ies", "ied", "es", "ed", "ly", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            if suffix in ("ies", "ied"):
                return token[: -len(suffix)] + "y"
            return token[: -len(suffix)]
    return token


def lexical_tokens(text: str, *, stem: bool = True, drop_stopwords: bool = True) -> list[str]:
    """Tokenizer for BM25 / lexical scoring.

    Numbers keep their digits but lose thousands separators, so "60,922" and "60922" match.
    """
    out: list[str] = []
    for raw in _WORD_RE.findall(text.lower()):
        tok = raw.replace(",", "")
        if drop_stopwords and tok in STOPWORDS:
            continue
        out.append(_stem(tok) if stem else tok)
    return out


def shingles(text: str, n: int = 5) -> set[tuple[str, ...]]:
    toks = lexical_tokens(text, stem=False, drop_stopwords=False)
    if len(toks) < n:
        return {tuple(toks)} if toks else set()
    return {tuple(toks[i : i + n]) for i in range(len(toks) - n + 1)}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------------------------------------------------------------------- numbers
_NUM_RE = re.compile(
    r"(?<![\w.])\(?-?\$?\s?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?\)?\s?(%|percent|billion|million|thousand|bn|mm|m|b|k)?(?![\w])",
    re.IGNORECASE,
)

SCALE_WORDS = {
    "billion": Decimal(10) ** 9,
    "bn": Decimal(10) ** 9,
    "b": Decimal(10) ** 9,
    "million": Decimal(10) ** 6,
    "mm": Decimal(10) ** 6,
    "m": Decimal(10) ** 6,
    "thousand": Decimal(10) ** 3,
    "k": Decimal(10) ** 3,
}


def parse_number(token: str) -> Decimal | None:
    """Parse '$(1,234.5)' -> Decimal('-1234.5'). Returns None if not numeric."""
    s = token.strip().replace("$", "").replace(",", "").replace("—", "").replace(" ", "")
    if not s or s in {"-", "—", "–"}:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if s.endswith("%"):
        s = s[:-1]
    try:
        val = Decimal(s)
    except InvalidOperation:
        return None
    return -val if neg else val


def extract_numbers(text: str) -> list[tuple[Decimal, str | None, str]]:
    """Find numbers in prose. Returns (value, unit_word, matched_text).

    Year-like integers (1990-2099) without separators are skipped because they are dates.
    """
    found: list[tuple[Decimal, str | None, str]] = []
    for m in _NUM_RE.finditer(text):
        whole, frac, unit = m.group(1), m.group(2) or "", m.group(3)
        matched = m.group(0)
        if not frac and "," not in whole and unit is None and len(whole) == 4 and 1990 <= int(whole) <= 2099:
            continue
        try:
            val = Decimal(whole.replace(",", "") + frac)
        except InvalidOperation:
            continue
        if (matched.strip().startswith("(") and matched.strip().endswith(")")) or "-" in matched.split(whole)[0]:
            val = -val
        unit_norm = unit.lower() if unit else None
        if unit_norm == "percent":
            unit_norm = "%"
        found.append((val, unit_norm, matched.strip()))
    return found


def numbers_close(a: float | Decimal, b: float | Decimal, rel_tol: float = 0.005, abs_tol: float = 1e-9) -> bool:
    return math.isclose(float(a), float(b), rel_tol=rel_tol, abs_tol=abs_tol)


def format_usd(value: float | Decimal, *, scale: str = "auto") -> str:
    v = float(value)
    sign = "-" if v < 0 else ""
    v = abs(v)
    if scale == "auto":
        if v >= 1e9:
            return f"{sign}${v / 1e9:,.2f}B"
        if v >= 1e6:
            return f"{sign}${v / 1e6:,.1f}M"
        return f"{sign}${v:,.2f}"
    raise ValueError(scale)


def value_surface_forms(value: float | Decimal) -> set[str]:
    """Strings under which a USD amount may appear in a filing table/prose.

    Filings usually present amounts in millions (sometimes thousands) with thousands
    separators, so 60_922_000_000 -> {"60,922", "60.9 billion", ...}.
    """
    v = abs(float(value))
    forms: set[str] = set()
    for divisor in (1e6, 1e3):
        scaled = v / divisor
        if scaled >= 1 and abs(scaled - round(scaled)) < 1e-6:
            forms.add(f"{round(scaled):,}")
    if v >= 1e9:
        forms.add(f"{v / 1e9:.1f} billion")
        forms.add(f"{v / 1e9:.2f} billion")
    return forms
