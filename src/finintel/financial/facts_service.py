"""Point-in-time metric resolution and derived-metric calculation with provenance.

Periods: ``FY`` (annual duration / fiscal-year-end instant) or ``Q1``..``Q4`` (three-month
duration / quarter-end instant). Companies rarely tag a standalone fourth quarter: the 10-K
reports the year and the Q3 10-Q reports nine months year-to-date, so Q4 duration values are
derived as ``FY - 9M YTD`` and flagged as derived.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal

from finintel.errors import NotFoundError, ValidationError
from finintel.financial.calculator import Calculation, evaluate
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label
from finintel.ingestion.sec_client import filing_index_url
from finintel.storage.repository import FactRecord, Repository

POLICIES = ("latest", "original", "as_of")
PERIODS = ("FY", "Q1", "Q2", "Q3", "Q4")


def period_label(fiscal_year: int, fiscal_period: str = "FY") -> str:
    return f"FY{fiscal_year}" if fiscal_period == "FY" else f"{fiscal_period} FY{fiscal_year}"


def _suffix(fiscal_period: str) -> str:
    return "" if fiscal_period == "FY" else f":{fiscal_period}"


@dataclass
class MetricValue:
    ticker: str
    metric: str
    fiscal_year: int
    value: Decimal
    unit: str
    concept: str
    fact_id: int | None
    accession: str | None
    form: str | None
    filed_date: dt.date | None
    period_start: dt.date | None
    period_end: dt.date | None
    source_url: str | None
    policy: str
    derived_from: str | None = None  # expression if derived from other facts
    restated: bool = False
    fiscal_period: str = "FY"

    @property
    def citation_id(self) -> str:
        if self.fact_id is not None:
            return f"fact:{self.fact_id}"
        return f"calc:{self.ticker}:{self.metric}:{self.fiscal_year}{_suffix(self.fiscal_period)}"

    def to_dict(self) -> dict:
        return {
            "citation_id": self.citation_id,
            "ticker": self.ticker,
            "metric": self.metric,
            "label": metric_label(self.metric),
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "value": str(self.value),
            "unit": self.unit,
            "concept": self.concept,
            "accession": self.accession,
            "form": self.form,
            "filed_date": self.filed_date.isoformat() if self.filed_date else None,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "source_url": self.source_url,
            "policy": self.policy,
            "derived_from": self.derived_from,
            "restated": self.restated,
        }


@dataclass
class MetricSeries:
    ticker: str
    metric: str
    values: dict[int, MetricValue] = field(default_factory=dict)
    missing_years: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    fiscal_period: str = "FY"

    def to_dict(self) -> dict:
        return {
            "ticker": self.ticker,
            "metric": self.metric,
            "fiscal_period": self.fiscal_period,
            "values": [v.to_dict() for _, v in sorted(self.values.items())],
            "missing_years": self.missing_years,
            "notes": self.notes,
        }


@dataclass
class DerivedValue:
    ticker: str
    metric: str
    fiscal_year: int
    value: Decimal
    unit: str
    calculation: Calculation
    inputs: list[MetricValue]
    fiscal_period: str = "FY"

    @property
    def citation_id(self) -> str:
        return f"calc:{self.ticker}:{self.metric}:{self.fiscal_year}{_suffix(self.fiscal_period)}"

    def to_dict(self) -> dict:
        return {
            "citation_id": self.citation_id,
            "ticker": self.ticker,
            "metric": self.metric,
            "label": metric_label(self.metric),
            "fiscal_year": self.fiscal_year,
            "fiscal_period": self.fiscal_period,
            "value": str(self.value),
            "unit": self.unit,
            "calculation": self.calculation.to_dict(),
            "inputs": [i.citation_id for i in self.inputs],
        }


class FactsService:
    def __init__(self, repo: Repository):
        self.repo = repo
        self._filing_urls: dict[str, str] = {}

    def _source_url(self, ticker: str, accession: str) -> str:
        if accession not in self._filing_urls:
            f = self.repo.get_filing(accession)
            if f and f.get("source_url"):
                self._filing_urls[accession] = f["source_url"]
            else:
                company = self.repo.company_by_ticker(ticker)
                self._filing_urls[accession] = filing_index_url(company["cik"] if company else 0, accession)
        return self._filing_urls[accession]

    def available_years(self, ticker: str, metric: str = "revenue") -> list[int]:
        base = metric.removesuffix("_growth")
        concepts = BASE_METRICS[base].concepts if base in BASE_METRICS else None
        return self.repo.available_fiscal_years(ticker, concepts)

    def latest_years(self, ticker: str, n: int, metric: str = "revenue") -> list[int]:
        years = self.available_years(ticker, metric)
        return years[-n:] if years else []

    def available_quarters(self, ticker: str, metric: str = "revenue") -> list[tuple[int, str]]:
        """(fiscal_year, "Qn") pairs with a reported three-month value, oldest first."""
        base = metric.removesuffix("_growth")
        mdef = BASE_METRICS.get(base) or BASE_METRICS["revenue"]
        facts = self.repo.query_facts(ticker=ticker, concepts=mdef.concepts, period_kinds=("quarterly",), units=(mdef.unit,))
        return sorted({(f.fiscal_year, f.fiscal_period) for f in facts})

    def latest_quarter(self, ticker: str, metric: str = "revenue") -> tuple[int, str] | None:
        """Most recent fiscal quarter, counting Q4s that can be derived from a 10-K."""
        quarters = set(self.available_quarters(ticker, metric))
        for fy in self.available_years(ticker, metric):
            if (fy, "Q3") in quarters:
                quarters.add((fy, "Q4"))
        return max(quarters, key=lambda x: (x[0], x[1])) if quarters else None

    def _select(
        self, ticker: str, metric: str, obs_by_year: dict[int, list[FactRecord]], policy: str, period: str, series: MetricSeries
    ) -> None:
        mdef = BASE_METRICS[metric]
        priority = {c: i for i, c in enumerate(mdef.concepts)}
        for fy, obs in obs_by_year.items():
            best_concept = min({o.concept for o in obs}, key=lambda c: priority.get(c, 99))
            cands = [o for o in obs if o.concept == best_concept]
            # The period that ends last within the fiscal year (or quarter).
            period_end = max(o.period_end for o in cands)
            same_period = sorted((o for o in cands if o.period_end == period_end), key=lambda o: (o.filed_date, o.accession))
            chosen = same_period[0] if policy == "original" else same_period[-1]
            restated = len({o.value for o in same_period}) > 1
            series.values[fy] = MetricValue(
                ticker=ticker.upper(),
                metric=metric,
                fiscal_year=fy,
                value=chosen.value,
                unit=chosen.unit,
                concept=f"{chosen.taxonomy}:{chosen.concept}",
                fact_id=chosen.id,
                accession=chosen.accession,
                form=chosen.form,
                filed_date=chosen.filed_date,
                period_start=chosen.period_start,
                period_end=chosen.period_end,
                source_url=self._source_url(ticker, chosen.accession),
                policy=policy,
                restated=restated,
                fiscal_period=period,
            )
            if restated:
                vals = ", ".join(f"{o.value} ({o.form} filed {o.filed_date})" for o in same_period)
                series.notes.append(
                    f"{metric} {period_label(fy, period)} was reported with different values across filings: {vals}"
                )

    def get_metric(
        self,
        ticker: str,
        metric: str,
        fiscal_years: list[int] | None = None,
        *,
        policy: str = "latest",
        as_of: dt.date | None = None,
        fiscal_period: str = "FY",
    ) -> MetricSeries:
        if metric not in BASE_METRICS:
            raise ValidationError(f"unknown base metric '{metric}'")
        if policy not in POLICIES:
            raise ValidationError(f"unknown policy '{policy}'")
        if fiscal_period not in PERIODS:
            raise ValidationError(f"unknown fiscal period '{fiscal_period}'")
        if policy == "as_of" and as_of is None:
            raise ValidationError("policy 'as_of' requires as_of date")
        mdef = BASE_METRICS[metric]
        if self.repo.company_by_ticker(ticker) is None:
            raise NotFoundError(f"company {ticker} is not in the database")
        filed_cap = as_of if policy == "as_of" else None
        if mdef.kind == "instant":
            kinds: tuple[str, ...] = ("instant",)
        else:
            kinds = ("annual",) if fiscal_period == "FY" else ("quarterly",)
        facts = self.repo.query_facts(
            ticker=ticker,
            concepts=mdef.concepts,
            period_kinds=kinds,
            fiscal_years=fiscal_years,
            units=(mdef.unit,),
            filed_on_or_before=filed_cap,
        )
        facts = [f for f in facts if f.fiscal_period == fiscal_period]
        series = MetricSeries(ticker.upper(), metric, fiscal_period=fiscal_period)
        by_year: dict[int, list[FactRecord]] = defaultdict(list)
        for f in facts:
            by_year[f.fiscal_year].append(f)
        self._select(ticker, metric, by_year, policy, fiscal_period, series)

        want = fiscal_years or sorted(set(self.available_years(ticker, "revenue")))
        # Q4 (duration metrics): FY minus nine-month year-to-date, when Q4 is not tagged.
        if mdef.kind == "duration" and fiscal_period == "Q4":
            for fy in want:
                if fy in series.values:
                    continue
                annual = self.get_metric(ticker, metric, [fy], policy=policy, as_of=as_of).values.get(fy)
                ytd_facts = self.repo.query_facts(
                    ticker=ticker,
                    concepts=mdef.concepts,
                    period_kinds=("ytd_9m",),
                    fiscal_years=[fy],
                    units=(mdef.unit,),
                    filed_on_or_before=filed_cap,
                )
                ytd: dict[int, list[FactRecord]] = defaultdict(list)
                for f in ytd_facts:
                    ytd[f.fiscal_year].append(f)
                ytd_series = MetricSeries(ticker.upper(), metric, fiscal_period="9M")
                self._select(ticker, metric, ytd, policy, "9M", ytd_series)
                nine = ytd_series.values.get(fy)
                if annual is None or nine is None:
                    continue
                calc = evaluate("annual - ytd_9m", {"annual": annual.value, "ytd_9m": nine.value})
                series.values[fy] = MetricValue(
                    ticker=ticker.upper(),
                    metric=metric,
                    fiscal_year=fy,
                    value=calc.result,
                    unit=annual.unit,
                    concept="derived",
                    fact_id=None,
                    accession=annual.accession,
                    form=annual.form,
                    filed_date=annual.filed_date,
                    period_start=(nine.period_end + dt.timedelta(days=1)) if nine.period_end else None,
                    period_end=annual.period_end,
                    source_url=annual.source_url,
                    policy=policy,
                    derived_from=f"annual ({annual.citation_id}) - ytd_9m ({nine.citation_id})",
                    fiscal_period="Q4",
                )
                series.notes.append(f"{metric} Q4 FY{fy} derived as FY minus nine-month year-to-date (Q4 not tagged)")
        # Gross profit = revenue - cost of revenue when not tagged directly.
        if metric == "gross_profit":
            for fy in want:
                if fy in series.values:
                    continue
                try:
                    d = self.compute_from_formula(
                        ticker,
                        "gross_profit",
                        "revenue - cost_of_revenue",
                        ("revenue", "cost_of_revenue"),
                        fy,
                        "USD",
                        policy=policy,
                        as_of=as_of,
                        fiscal_period=fiscal_period,
                    )
                except NotFoundError:
                    continue
                series.values[fy] = MetricValue(
                    ticker=ticker.upper(),
                    metric=metric,
                    fiscal_year=fy,
                    value=d.value,
                    unit="USD",
                    concept="derived",
                    fact_id=None,
                    accession=None,
                    form=None,
                    filed_date=None,
                    period_start=None,
                    period_end=None,
                    source_url=None,
                    policy=policy,
                    derived_from=d.calculation.expression,
                    fiscal_period=fiscal_period,
                )
                series.notes.append(
                    f"gross_profit {period_label(fy, fiscal_period)} derived as revenue - cost_of_revenue (not tagged directly)"
                )
        if fiscal_years:
            series.missing_years = sorted(set(fiscal_years) - set(series.values))
        return series

    def material_restatements(
        self, ticker: str, metrics: list[str], *, min_rel_change: float = 0.001, min_usd_change: float = 1e6
    ) -> tuple[list[dict], int]:
        """Periods whose reported value changed materially between filings, newest first.

        Rounding differences (e.g. $498.6M re-reported as $499M) are excluded and only counted:
        a change is material when it is at least ``min_rel_change`` relative and, for USD values,
        at least ``min_usd_change``. Year-to-date periods are ignored (they duplicate quarters).
        """
        concept_to_metric = {c: m for m in metrics if m in BASE_METRICS for c in BASE_METRICS[m].concepts}
        periods = self.repo.restated_periods(ticker, list(concept_to_metric))
        facts: dict[str, list[FactRecord]] = {}
        out: list[dict] = []
        trivial = 0
        for p in periods:
            concept = p["concept"]
            if concept not in facts:
                facts[concept] = self.repo.query_facts(
                    ticker=ticker, concepts=[concept], period_kinds=("annual", "instant", "quarterly")
                )
            obs = sorted(
                (
                    f
                    for f in facts[concept]
                    if f.period_end == p["period_end"] and f.period_start == p["period_start"] and f.unit == p["unit"]
                ),
                key=lambda o: (o.filed_date, o.accession),
            )
            if len(obs) < 2:
                continue
            first, last = obs[0].value, obs[-1].value
            change = abs(last - first)
            rel = float(change / abs(first)) if first else float("inf")
            if rel < min_rel_change or (p["unit"] == "USD" and float(change) < min_usd_change):
                trivial += 1
                continue
            metric = concept_to_metric[concept]
            out.append(
                {
                    "concept": concept,
                    "metric": metric,
                    "label": metric_label(metric),
                    "unit": p["unit"],
                    "fiscal_year": obs[0].fiscal_year,
                    "fiscal_period": obs[0].fiscal_period,
                    "period_start": str(p["period_start"]) if p["period_start"] else None,
                    "period_end": str(p["period_end"]),
                    "rel_change": round(float(last / first - 1), 6) if first else None,
                    "observations": [
                        {
                            "fact_id": o.id,
                            "value": str(o.value),
                            "accession": o.accession,
                            "form": o.form,
                            "filed_date": str(o.filed_date),
                        }
                        for o in obs
                    ],
                }
            )
        out.sort(key=lambda c: (c["period_end"], abs(c["rel_change"] or 0)), reverse=True)
        return out, trivial

    def compute_from_formula(
        self,
        ticker: str,
        metric: str,
        formula: str,
        inputs: tuple[str, ...],
        fiscal_year: int,
        unit: str,
        *,
        policy: str = "latest",
        as_of: dt.date | None = None,
        fiscal_period: str = "FY",
    ) -> DerivedValue:
        values: dict[str, Decimal] = {}
        used: list[MetricValue] = []
        for inp in inputs:
            s = self.get_metric(ticker, inp, [fiscal_year], policy=policy, as_of=as_of, fiscal_period=fiscal_period)
            if fiscal_year not in s.values:
                raise NotFoundError(f"{inp} {period_label(fiscal_year, fiscal_period)} not available for {ticker}")
            values[inp] = s.values[fiscal_year].value
            used.append(s.values[fiscal_year])
        calc = evaluate(formula, values)
        return DerivedValue(ticker.upper(), metric, fiscal_year, calc.result, unit, calc, used, fiscal_period)

    def compute_derived(
        self,
        ticker: str,
        metric: str,
        fiscal_year: int,
        *,
        policy: str = "latest",
        as_of: dt.date | None = None,
        fiscal_period: str = "FY",
    ) -> DerivedValue:
        if metric not in DERIVED_METRICS:
            raise ValidationError(f"unknown derived metric '{metric}'")
        d = DERIVED_METRICS[metric]
        return self.compute_from_formula(
            ticker, metric, d.formula, d.inputs, fiscal_year, d.unit, policy=policy, as_of=as_of, fiscal_period=fiscal_period
        )

    def growth(
        self,
        ticker: str,
        metric: str,
        fiscal_year: int,
        *,
        policy: str = "latest",
        as_of: dt.date | None = None,
        fiscal_period: str = "FY",
    ) -> DerivedValue:
        """Year-over-year growth: value_t / value_{t-1} - 1 (same quarter for quarterly periods)."""
        cur_prev: list[MetricValue] = []
        vals: dict[str, Decimal] = {}
        for label, fy in (("current", fiscal_year), ("prior", fiscal_year - 1)):
            if metric in BASE_METRICS:
                s = self.get_metric(ticker, metric, [fy], policy=policy, as_of=as_of, fiscal_period=fiscal_period)
                if fy not in s.values:
                    raise NotFoundError(f"{metric} {period_label(fy, fiscal_period)} not available for {ticker}")
                mv = s.values[fy]
                cur_prev.append(mv)
                vals[label] = mv.value
            else:
                d = self.compute_derived(ticker, metric, fy, policy=policy, as_of=as_of, fiscal_period=fiscal_period)
                cur_prev.extend(d.inputs)
                vals[label] = d.value
        if vals["prior"] == 0:
            raise ValidationError("prior-period value is zero; growth undefined")
        calc = evaluate("current / prior - 1", vals)
        return DerivedValue(ticker.upper(), f"{metric}_growth", fiscal_year, calc.result, "ratio", calc, cur_prev, fiscal_period)
