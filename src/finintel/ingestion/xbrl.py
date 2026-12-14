"""Normalization of SEC Company Facts (XBRL) into point-in-time financial facts.

Key correctness issues handled here
-----------------------------------
* **Fiscal years.** In Company Facts, ``fy``/``fp`` describe the *filing* a value came from,
  not the value's own period: the FY2024 10-K also reports FY2023 and FY2022 revenue, all
  tagged ``fy=2024``. The fact's own fiscal year is derived from its period end date and the
  company's fiscal-year-end (``FiscalCalendar``), which also handles 52/53-week years
  (NVIDIA ends on the last Sunday of January, Apple on the last Saturday of September).
* **Period kinds.** Durations are classified as annual / quarterly / year-to-date by length;
  balance-sheet items are instants. Year-to-date values are never mixed with quarters.
* **Units are preserved** (``USD``, ``USD/shares``, ``shares``, ``pure``) — no silent scaling.
* **Duplicates and restatements.** The same (concept, unit, period) is reported by several
  filings. Every observation is kept with its accession number and filing date; consumers
  pick a value with an explicit policy (latest, original, or as-of a date — which prevents
  look-ahead bias in historical analysis). Restatements are detected when filings disagree.
* **Amendments** (10-K/A, 10-Q/A) are retained and flagged.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from finintel.logging_utils import get_logger

log = get_logger(__name__)

ALLOWED_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "20-F", "40-F", "8-K"}
TAXONOMIES = ("us-gaap", "dei", "srt", "ifrs-full")


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


@dataclass(frozen=True)
class FiscalCalendar:
    """Company fiscal calendar derived from SEC's ``fiscalYearEnd`` (MMDD)."""

    fye_month: int
    fye_day: int
    tolerance_days: int = 10  # 52/53-week years drift a few days around the nominal date

    @classmethod
    def from_mmdd(cls, mmdd: str | None) -> FiscalCalendar:
        if not mmdd or len(mmdd) != 4 or not mmdd.isdigit():
            return cls(12, 31)
        month, day = int(mmdd[:2]), int(mmdd[2:])
        if not 1 <= month <= 12:
            return cls(12, 31)
        day = min(max(day, 1), calendar.monthrange(2001, month)[1])
        return cls(month, day)

    def _fye(self, year: int) -> date:
        day = min(self.fye_day, calendar.monthrange(year, self.fye_month)[1])
        return date(year, self.fye_month, day)

    def fiscal_year_end_for(self, d: date) -> date:
        """Nominal fiscal-year-end date of the fiscal year containing ``d``."""
        for year in (d.year - 1, d.year, d.year + 1):
            fye = self._fye(year)
            if fye >= d - timedelta(days=self.tolerance_days):
                return fye
        return self._fye(d.year + 1)

    def fiscal_year(self, period_end: date) -> int:
        fye = self.fiscal_year_end_for(period_end)
        # Convention: a fiscal year that ends in the first week of January is labelled by
        # the prior calendar year (e.g. a 52-week year ending Jan 2, 2022 is "fiscal 2021").
        if fye.month == 1 and fye.day <= 7:
            return fye.year - 1
        return fye.year

    def fiscal_quarter(self, period_end: date) -> int:
        fye = self.fiscal_year_end_for(period_end)
        days_before = (fye - period_end).days
        quarters_before = round(days_before / 91.3)
        return max(1, min(4, 4 - quarters_before))


def classify_period(start: date | None, end: date) -> tuple[str, int | None]:
    if start is None:
        return "instant", None
    days = (end - start).days + 1
    if 350 <= days <= 380:
        return "annual", days
    if 80 <= days <= 100:
        return "quarterly", days
    if 170 <= days <= 195:
        return "ytd_6m", days
    if 260 <= days <= 285:
        return "ytd_9m", days
    return "other", days


@dataclass
class NormalizedFact:
    cik: int
    ticker: str
    taxonomy: str
    concept: str
    label: str | None
    unit: str
    value: Decimal
    period_start: date | None
    period_end: date
    period_kind: str
    duration_days: int | None
    fiscal_year: int
    fiscal_period: str  # FY, Q1..Q4, H1, 9M, or "I" suffix for instants e.g. "FY", "Q2"
    accession: str
    form: str
    filed_date: date
    filing_fy: int | None
    filing_fp: str | None
    frame: str | None
    is_amendment: bool

    def key(self) -> tuple:
        return (self.taxonomy, self.concept, self.unit, self.period_start, self.period_end)


@dataclass
class NormalizationReport:
    observations: int = 0
    kept: int = 0
    skipped_form: int = 0
    skipped_bad_value: int = 0
    skipped_bad_date: int = 0
    exact_duplicates: int = 0
    restated_periods: int = 0
    fy_mismatches: int = 0
    concepts: int = 0
    restatement_examples: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["restatement_examples"] = self.restatement_examples[:10]
        return d


def normalize_company_facts(
    payload: dict,
    *,
    ticker: str,
    calendar_: FiscalCalendar,
    concepts: set[str] | None = None,
) -> tuple[list[NormalizedFact], NormalizationReport]:
    """Flatten a Company Facts payload into ``NormalizedFact`` rows.

    ``concepts`` optionally restricts the output to a set of ``taxonomy:Concept`` or bare
    concept names to keep the demo database small.
    """
    report = NormalizationReport()
    cik = int(payload.get("cik", 0))
    out: list[NormalizedFact] = []
    seen: set[tuple] = set()

    for taxonomy, concept_map in (payload.get("facts") or {}).items():
        if taxonomy not in TAXONOMIES:
            continue
        for concept, body in concept_map.items():
            if concepts is not None and concept not in concepts and f"{taxonomy}:{concept}" not in concepts:
                continue
            report.concepts += 1
            label = body.get("label")
            for unit, observations in (body.get("units") or {}).items():
                for obs in observations:
                    report.observations += 1
                    form = obs.get("form", "")
                    if form not in ALLOWED_FORMS:
                        report.skipped_form += 1
                        continue
                    end = _parse_date(obs.get("end"))
                    filed = _parse_date(obs.get("filed"))
                    start = _parse_date(obs.get("start"))
                    if end is None or filed is None or (obs.get("start") and start is None):
                        report.skipped_bad_date += 1
                        continue
                    if start is not None and start > end:
                        report.skipped_bad_date += 1
                        continue
                    try:
                        value = Decimal(str(obs.get("val")))
                    except (InvalidOperation, TypeError):
                        report.skipped_bad_value += 1
                        continue
                    if not value.is_finite():
                        report.skipped_bad_value += 1
                        continue
                    accn = obs.get("accn", "")
                    dedup_key = (taxonomy, concept, unit, start, end, accn)
                    if dedup_key in seen:
                        report.exact_duplicates += 1
                        continue
                    seen.add(dedup_key)

                    kind, days = classify_period(start, end)
                    fy = calendar_.fiscal_year(end)
                    if kind == "annual":
                        fp = "FY"
                    elif kind == "quarterly":
                        fp = f"Q{calendar_.fiscal_quarter(end)}"
                    elif kind == "instant":
                        q = calendar_.fiscal_quarter(end)
                        fp = "FY" if q == 4 and abs((calendar_.fiscal_year_end_for(end) - end).days) <= 10 else f"Q{q}"
                    elif kind == "ytd_6m":
                        fp = "H1"
                    elif kind == "ytd_9m":
                        fp = "9M"
                    else:
                        fp = "OTHER"

                    filing_fy = obs.get("fy")
                    filing_fp = obs.get("fp")
                    # Sanity check: the current-period annual value of a 10-K should carry the
                    # same fiscal year as the filing itself.
                    if form == "10-K" and kind == "annual" and filing_fp == "FY" and filing_fy:
                        if end >= filed - timedelta(days=120) and int(filing_fy) != fy:
                            report.fy_mismatches += 1

                    out.append(
                        NormalizedFact(
                            cik=cik,
                            ticker=ticker,
                            taxonomy=taxonomy,
                            concept=concept,
                            label=label,
                            unit=unit,
                            value=value,
                            period_start=start,
                            period_end=end,
                            period_kind=kind,
                            duration_days=days,
                            fiscal_year=fy,
                            fiscal_period=fp,
                            accession=accn,
                            form=form,
                            filed_date=filed,
                            filing_fy=int(filing_fy) if filing_fy else None,
                            filing_fp=filing_fp,
                            frame=obs.get("frame"),
                            is_amendment=form.endswith("/A"),
                        )
                    )
    # Restatement detection: same period reported with different values by different filings.
    by_key: dict[tuple, set[Decimal]] = defaultdict(set)
    examples: dict[tuple, list[NormalizedFact]] = defaultdict(list)
    for f in out:
        by_key[f.key()].add(f.value)
        examples[f.key()].append(f)
    for key, values in by_key.items():
        if len(values) > 1:
            report.restated_periods += 1
            if len(report.restatement_examples) < 10:
                obs = sorted(examples[key], key=lambda x: x.filed_date)
                report.restatement_examples.append(
                    {
                        "concept": key[1],
                        "period_end": str(key[4]),
                        "values": [(str(o.value), o.accession, str(o.filed_date)) for o in obs],
                    }
                )
    report.kept = len(out)
    if report.fy_mismatches:
        log.info("xbrl_fy_mismatch", extra={"ticker": ticker, "count": report.fy_mismatches})
    return out, report


def select_point_in_time(facts: list[NormalizedFact], policy: str = "latest", as_of: date | None = None) -> list[NormalizedFact]:
    """Pick one observation per (concept, unit, period).

    * ``latest``   – most recently filed value (reflects restatements).
    * ``original`` – first filed value (as originally reported).
    * ``as_of``    – latest value filed on or before ``as_of`` (no look-ahead).
    """
    if policy not in {"latest", "original", "as_of"}:
        raise ValueError(f"unknown policy {policy}")
    if policy == "as_of" and as_of is None:
        raise ValueError("as_of policy requires a date")
    grouped: dict[tuple, list[NormalizedFact]] = defaultdict(list)
    for f in facts:
        if as_of is not None and f.filed_date > as_of:
            continue
        grouped[f.key()].append(f)
    chosen: list[NormalizedFact] = []
    for obs in grouped.values():
        obs.sort(key=lambda x: (x.filed_date, x.accession))
        chosen.append(obs[0] if policy == "original" else obs[-1])
    return chosen
