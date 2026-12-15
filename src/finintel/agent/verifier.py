"""Citation and claim verification.

Checks performed on every answer (deterministic or LLM-written):

1. **Citation existence** – every cited id is in the evidence registry.
2. **Fact integrity** – XBRL citations are re-read from the database and must match.
3. **Calculation integrity** – calculations are re-evaluated from their inputs.
4. **Numeric support** – every number in a claim must equal (within display rounding) a value
   from its cited evidence: a fact, a calculation result/input, or a number in the quoted
   document text. Otherwise the claim is *unsupported*.
5. **Quote support** – document claims must be verbatim (whitespace-normalized) substrings of
   the cited chunk/section.

With verification enabled, unsupported claims are removed and reported; an answer with no
remaining substantive claims becomes an abstention.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from decimal import Decimal

from finintel.agent.schemas import CalculationItem, Citation, Claim
from finintel.financial.calculator import evaluate
from finintel.processing.text import SCALE_WORDS, extract_numbers, lexical_tokens, normalize_whitespace
from finintel.storage.repository import Repository

_PCT_ABS_TOL = Decimal("0.051")  # percentage points
_PARAPHRASE_MIN_COVERAGE = 0.6
_REL_TOL = Decimal("0.006")  # displayed amounts are rounded to 3-4 significant digits
_FY_LABEL = re.compile(
    r"\b(?:FY|Q[1-4])\s?\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b|\[\d+\]|\b\d{1,2}-[KQ]s?(?:/A)?\b|\b(?:Item|Note|Part)\s+\d+[A-C]?\b",
    re.I,
)


@dataclass
class VerificationReport:
    enabled: bool
    claims_total: int = 0
    claims_supported: int = 0
    numeric_claims: int = 0
    citations_checked: int = 0
    citations_valid: int = 0
    unsupported: list[dict] = field(default_factory=list)
    integrity_failures: list[dict] = field(default_factory=list)
    removed_claims: list[str] = field(default_factory=list)

    @property
    def unsupported_rate(self) -> float:
        return len(self.unsupported) / self.claims_total if self.claims_total else 0.0

    @property
    def citation_coverage(self) -> float:
        cited = self.claims_total - sum(1 for u in self.unsupported if u.get("reason") == "no_citation")
        return cited / self.claims_total if self.claims_total else 1.0

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "claims_total": self.claims_total,
            "claims_supported": self.claims_supported,
            "numeric_claims": self.numeric_claims,
            "citations_checked": self.citations_checked,
            "citations_valid": self.citations_valid,
            "unsupported": self.unsupported,
            "integrity_failures": self.integrity_failures,
            "removed_claims": self.removed_claims,
            "unsupported_rate": round(self.unsupported_rate, 4),
            "passed": not self.unsupported and not self.integrity_failures,
        }


def _claim_numbers(text: str, formulas: Iterable[str] = ()) -> list[tuple[Decimal, str | None]]:
    """Figures asserted by a claim. A formula it repeats ("current / prior - 1") asserts none."""
    for formula in formulas:
        text = text.replace(formula, " ")
    cleaned = _FY_LABEL.sub(" ", text)
    # Quoted filing text inside a claim is checked by quote support, not number support.
    cleaned = re.sub(r"“[^”]*”|\"[^\"]*\"", " ", cleaned)
    out = []
    for value, unit, _raw in extract_numbers(cleaned):
        out.append((value, unit))
    return out


def _evidence_values(
    citation: Citation | None, calc: CalculationItem | None, chunk_text: str | None
) -> list[tuple[Decimal, str]]:
    vals: list[tuple[Decimal, str]] = []
    if citation is not None and citation.value is not None:
        with contextlib.suppress(Exception):
            vals.append((Decimal(citation.value), "abs"))
    if calc is not None:
        vals.append((Decimal(str(calc.value)), "ratio" if calc.unit == "ratio" else "abs"))
        for v in calc.inputs.values():
            vals.append((Decimal(v), "any"))
    if chunk_text:
        scale = Decimal(1)
        m = re.search(r"in (millions|thousands|billions)", chunk_text, re.I)
        if m:
            scale = SCALE_WORDS[m.group(1).lower()[:-1]]  # "millions" -> "million"
        for num, unit, _ in extract_numbers(chunk_text):
            if unit == "%":
                vals.append((num / 100, "ratio"))
            elif unit in SCALE_WORDS:
                vals.append((num * SCALE_WORDS[unit], "abs"))
            else:
                vals.append((num, "abs"))
                if scale != 1:
                    vals.append((num * scale, "abs"))
        if scale == 1 and "$" in chunk_text:
            # A dollar table without stated units (they are elsewhere in the filing): "$149 million"
            # matches the digits of a "149" cell and contradicts nothing the passage says.
            cells = "\n".join(line.split("|", 1)[1] for line in chunk_text.split("\n") if "|" in line)
            for num, unit, _ in extract_numbers(cells):
                if unit is None:
                    vals += [(num * s, "abs") for s in (Decimal(10) ** 3, Decimal(10) ** 6)]
    return vals


def _number_supported(n: Decimal, unit: str | None, evidence: list[tuple[Decimal, str]]) -> bool:
    for ev, kind in evidence:
        if unit == "%":
            for candidate in (ev * 100,) if kind in ("ratio", "any") else (ev,):
                if abs(candidate - n) <= _PCT_ABS_TOL:
                    return True
            continue
        scaled = n * SCALE_WORDS[unit] if unit in SCALE_WORDS else n
        for target in (ev, abs(ev)):
            if target == 0:
                if scaled == 0:
                    return True
                continue
            if abs(scaled - target) / abs(target) <= _REL_TOL:
                return True
    return False


def _norm(s: str) -> str:
    return normalize_whitespace(s).lower().replace("’", "'").replace("“", '"').replace("”", '"')


class Verifier:
    def __init__(self, repo: Repository | None):
        self.repo = repo

    def verify(
        self,
        claims: list[Claim],
        citations: list[Citation],
        calculations: list[CalculationItem],
        chunk_texts: dict[str, str],
        *,
        enabled: bool = True,
        tool_values: dict[str, list[Decimal]] | None = None,
    ) -> tuple[list[Claim], VerificationReport]:
        """``tool_values``: figures a deterministic tool computed about a cited source, by citation id
        (e.g. how many risk-factor passages were added), which the source text itself cannot contain."""
        report = VerificationReport(enabled=enabled)
        by_id = {c.id: c for c in citations}
        calcs = {c.citation_id: c for c in calculations}

        # Integrity of cited facts and calculations (independent of claims).
        for c in citations:
            report.citations_checked += 1
            ok = True
            if c.kind == "xbrl_fact" and self.repo is not None and c.id.startswith("fact:"):
                fact = self.repo.get_fact(int(c.id.split(":")[1]))
                if fact is None or c.value is None or Decimal(c.value) != fact.value:
                    ok = False
                    report.integrity_failures.append({"citation": c.id, "reason": "fact value does not match database"})
            if c.kind == "calculation" and c.id in calcs:
                calc = calcs[c.id]
                try:
                    recomputed = evaluate(calc.expression, {k: Decimal(v) for k, v in calc.inputs.items()}).result
                    if abs(recomputed - Decimal(str(calc.value))) > Decimal("1e-9") * max(Decimal(1), abs(recomputed)):
                        ok = False
                except Exception:
                    ok = False
                if not ok:
                    report.integrity_failures.append({"citation": c.id, "reason": "calculation does not reproduce"})
            if c.kind == "document" and c.quote:
                src = chunk_texts.get(c.id)
                if src is not None and _norm(c.quote) not in _norm(src):
                    ok = False
                    report.integrity_failures.append({"citation": c.id, "reason": "quote not found in source chunk"})
            report.citations_valid += int(ok)

        kept: list[Claim] = []
        for claim in claims:
            report.claims_total += 1
            problems: list[str] = []
            missing = [cid for cid in claim.citation_ids if cid not in by_id]
            if missing:
                problems.append(f"unknown citation ids {missing}")
            numbers = _claim_numbers(claim.text, [calcs[c].expression for c in claim.citation_ids if c in calcs])
            if numbers:
                report.numeric_claims += 1
            if claim.kind in ("fact", "calculation", "document") and not claim.citation_ids:
                problems.append("no_citation")
            evidence: list[tuple[Decimal, str]] = []
            for cid in claim.citation_ids:
                cit = by_id.get(cid)
                evidence += [(v, "abs") for v in (tool_values or {}).get(cid, [])]
                evidence += _evidence_values(cit, calcs.get(cid), chunk_texts.get(cid) or (cit.quote if cit else None))
                if cit is not None and cit.kind == "calculation" and cid in calcs:
                    for icid in calcs[cid].input_citations:
                        evidence += _evidence_values(by_id.get(icid), None, None)
            if claim.kind != "interpretation":
                unsupported_nums = [str(n) + (u or "") for n, u in numbers if not _number_supported(n, u, evidence)]
                if unsupported_nums:
                    problems.append(f"numbers not supported by cited evidence: {unsupported_nums}")
            if claim.kind == "document" and claim.citation_ids:
                quoted = re.findall(r"“([^”]{20,})”", claim.text)
                if claim.quote is not None:
                    # A verbatim claim must match its source exactly; compare the text as stated.
                    quoted.append(claim.text)
                elif not quoted and not numbers:
                    # Paraphrase (typically LLM-written): require most content words in the source.
                    words = set(lexical_tokens(claim.text))
                    sources = " ".join(
                        chunk_texts.get(cid) or (by_id[cid].quote if cid in by_id else "") or "" for cid in claim.citation_ids
                    )
                    coverage = len(words & set(lexical_tokens(sources))) / len(words) if words else 1.0
                    if coverage < _PARAPHRASE_MIN_COVERAGE:
                        problems.append(f"only {coverage:.0%} of the claim's words appear in the cited source")
                for q in quoted:
                    srcs = [chunk_texts.get(cid) or (by_id[cid].quote if cid in by_id else "") for cid in claim.citation_ids]
                    if not any(_norm(q.rstrip("…")) in _norm(s or "") for s in srcs):
                        problems.append("quoted text not found in cited source")
                        break
            if problems:
                reason = "no_citation" if problems == ["no_citation"] else "; ".join(problems)
                report.unsupported.append({"claim": claim.text, "reason": reason})
                if enabled:
                    report.removed_claims.append(claim.text)
                    continue
            else:
                report.claims_supported += 1
            kept.append(claim)
        return (kept if enabled else claims), report
