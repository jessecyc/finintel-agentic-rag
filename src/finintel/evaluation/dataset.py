"""Evaluation datasets.

FinIntel-QA (custom)
--------------------
Generated from the *structured* XBRL facts in the database, i.e. ground truth that is
independent of the text pipeline being evaluated (parsing, chunking, retrieval, reading).
Each item records its provenance (concepts, accession numbers) so it can be spot-checked
against the filing. Retrieval relevance labels are produced by explicit rules:

* numeric items – a chunk is relevant if it belongs to a filing of the company for fiscal
  year t..t+2 (filings that report the FY-t value) and contains a surface form of the
  ground-truth value ("15,960" for $15.96B in millions). Grade 2 if the chunk also contains
  the metric's statement label, else grade 1.
* narrative / risk items – a chunk is relevant if it is in the target section of the target
  filing and contains one of the topic keywords.

* conflict items – periods whose reported value changed materially between filings
  (``FactsService.material_restatements``); an answer must state both values.
* risk_change items – risk factors added to / removed from the filing pair according to
  ``diff_section``. The agent's comparison tool uses the same function, so for the agent this
  category measures tool use and reporting, not an independent judgement of what changed.

Variants
--------
``dev`` questions were used while fixing the pipeline. ``holdout`` questions use other wording,
earlier fiscal periods, a different quarter, other narrative topics and other metric/company
pairings; they are generated from the same database and meant to be run once, on frozen code.

Unanswerable items (company outside the corpus, future fiscal year, unsupported metric) test
abstention. The generator is deterministic given the database contents and a seed.

FinanceBench
------------
``load_financebench`` reads the open-source 150-question sample (downloaded by
``scripts/download_financebench.py``; not committed) and keeps questions whose company is in
the corpus. See ``docs/evaluation-report.md`` for licensing.
"""

from __future__ import annotations

import json
import random
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path

from finintel.analysis import diff_section
from finintel.errors import FinIntelError
from finintel.financial.facts_service import FactsService
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label
from finintel.ingestion.filings import display_name
from finintel.processing.text import value_surface_forms
from finintel.storage.repository import ChunkRecord, Repository


@dataclass
class ExpectedValue:
    ticker: str
    metric: str
    fiscal_year: int
    value: float
    unit: str
    fiscal_period: str = "FY"


@dataclass
class EvalItem:
    id: str
    question: str
    category: str
    answerable: bool
    expected_values: list[ExpectedValue] = field(default_factory=list)
    expected_tools: list[str] = field(default_factory=list)
    relevance: dict = field(default_factory=dict)
    expected_text: dict = field(default_factory=dict)
    provenance: dict = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), default=str)

    @classmethod
    def from_dict(cls, d: dict) -> EvalItem:
        d = dict(d)
        d["expected_values"] = [ExpectedValue(**v) for v in d.get("expected_values", [])]
        return cls(**d)


def stratified_sample(items: list[EvalItem], n: int, seed: int = 0) -> list[EvalItem]:
    """Deterministic sample of ``n`` items keeping every category represented (round-robin)."""
    if n >= len(items):
        return list(items)
    rng = random.Random(seed)
    by_cat: dict[str, list[EvalItem]] = {}
    for it in items:
        by_cat.setdefault(it.category, []).append(it)
    for lst in by_cat.values():
        rng.shuffle(lst)
    out: list[EvalItem] = []
    while len(out) < n:
        for cat in sorted(by_cat):
            if by_cat[cat] and len(out) < n:
                out.append(by_cat[cat].pop())
    return sorted(out, key=lambda i: i.id)


def save_dataset(items: list[EvalItem], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(i.to_json() for i in items) + "\n", encoding="utf-8", newline="\n")


def load_dataset(path: Path) -> list[EvalItem]:
    return [EvalItem.from_dict(json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# ----------------------------------------------------------------------------- relevance
def numeric_relevance(chunk: ChunkRecord, rel: dict) -> int:
    if chunk.ticker != rel.get("ticker"):
        return 0
    fy = rel.get("fiscal_year")
    if fy is not None and (chunk.fiscal_year is None or not (fy <= chunk.fiscal_year <= fy + 2)):
        return 0
    text = chunk.text
    forms = rel.get("value_strings", [])
    if not any(re.search(rf"(?<![\d,.]){re.escape(f)}(?![\d,])", text) for f in forms):
        return 0
    labels = rel.get("labels", [])
    return 2 if any(lbl.lower() in text.lower() for lbl in labels) else 1


def section_relevance(chunk: ChunkRecord, rel: dict) -> int:
    if chunk.ticker != rel.get("ticker"):
        return 0
    if rel.get("accessions") and chunk.accession not in rel["accessions"]:
        return 0
    if rel.get("section_keys") and chunk.section_key not in rel["section_keys"]:
        return 0
    kws = rel.get("keywords") or []
    if kws and not any(k.lower() in chunk.text.lower() for k in kws):
        return 0
    return 1


def relevance_grade(chunk: ChunkRecord, rel: dict) -> int:
    if not rel:
        return 0
    if rel.get("type") == "numeric":
        return max((numeric_relevance(chunk, r) for r in rel["items"]), default=0)
    if rel.get("type") == "section":
        return section_relevance(chunk, rel)
    return 0


# ----------------------------------------------------------------------------- builder
NARRATIVE_TOPICS = [
    ("competition", "risk_factors", ["competit"], "What does {name} say about competition in its risk factors?"),
    (
        "supply chain",
        "risk_factors",
        ["supplier", "supply", "manufactur"],
        "What supply chain or manufacturing risks does {name} describe?",
    ),
    ("cybersecurity", "risk_factors", ["cyber"], "How does {name} describe cybersecurity risks?"),
    ("business", "business", ["product", "customer", "segment"], "How does {name} describe its business and products?"),
]


@dataclass(frozen=True)
class Variant:
    """Wording and period choices of one question set."""

    name: str
    seed: int
    year_lag: int  # 0 = latest annual filing, 1 = the one before
    metric_shift: int  # rotates which metric is asked about which company
    topic_order: int  # 1 = first matching narrative topic, -1 = last
    lookup: list[tuple[str, str]]
    calc: list[tuple[str, str]]
    trend: str
    comparison: str
    profitability: str
    quarter_value: str
    quarter_growth: str
    risk_change: str
    conflict: str


DEV = Variant(
    name="dev",
    seed=7,
    year_lag=0,
    metric_shift=0,
    topic_order=1,
    lookup=[
        ("revenue", "What was {name}'s total revenue in fiscal year {fy}?"),
        ("net_income", "What was {name}'s net income for fiscal {fy}?"),
        ("operating_income", "How much operating income did {name} report in FY{fy}?"),
        ("rd_expense", "What were {name}'s research and development expenses in fiscal {fy}?"),
        ("total_assets", "What were {name}'s total assets at the end of fiscal {fy}?"),
        ("capex", "What were {name}'s capital expenditures in fiscal year {fy}?"),
    ],
    calc=[
        ("gross_margin", "What was {name}'s gross margin in fiscal {fy}?"),
        ("operating_margin", "Calculate {name}'s operating margin for fiscal year {fy}."),
        ("free_cash_flow", "Calculate {name}'s free cash flow for fiscal {fy} and explain the calculation."),
        ("net_margin", "What was {name}'s net profit margin in FY{fy}?"),
    ],
    trend="By how much did {name}'s revenue grow in fiscal {fy} compared with the prior year?",
    comparison="Compare {a} and {b} on {metric} in fiscal {fy}.",
    profitability="Did {name}'s revenue growth in fiscal {fy} translate into higher operating profitability?",
    quarter_value="What was {name}'s revenue in {q} of fiscal {fy}?",
    quarter_growth="How much did {name}'s revenue grow year over year in {q} of fiscal {fy}?",
    risk_change="Identify the major changes in {name}'s risk disclosures between fiscal {old} and {new}.",
    conflict="Identify conflicting or revised information across {name}'s financial disclosures.",
)
HOLDOUT = Variant(
    name="holdout",
    seed=101,
    year_lag=1,
    metric_shift=2,
    topic_order=-1,
    lookup=[
        ("revenue", "How much revenue did {name} bring in during fiscal {fy}?"),
        ("net_income", "How much net income did {name} earn in FY{fy}?"),
        ("operating_income", "What operating income did {name} post for fiscal year {fy}?"),
        ("rd_expense", "How much did {name} spend on R&D in fiscal year {fy}?"),
        ("total_assets", "What total assets were on {name}'s balance sheet at fiscal year-end {fy}?"),
        ("capex", "How much capex did {name} have in FY{fy}?"),
    ],
    calc=[
        ("gross_margin", "What percentage gross margin did {name} achieve in FY{fy}?"),
        ("operating_margin", "What operating margin did {name} report in fiscal {fy}?"),
        ("free_cash_flow", "How much free cash flow did {name} generate in FY{fy}?"),
        ("net_margin", "Work out the net margin of {name} for fiscal year {fy}."),
    ],
    trend="What was the year-over-year change in {name}'s revenue in FY{fy}?",
    comparison="Which had the higher {metric} in FY{fy}, {a} or {b}?",
    profitability="{name}'s sales changed in fiscal {fy}. Did operating margin improve along with revenue growth?",
    quarter_value="How much revenue did {name} report for the {ordinal} quarter of fiscal {fy}?",
    quarter_growth="What was {name}'s year-over-year revenue growth in {q} FY{fy}?",
    risk_change="What risk factors did {name} add or remove in its fiscal {new} 10-K compared with fiscal {old}?",
    conflict="Were any previously reported figures of {name} later revised in its SEC filings?",
)
VARIANTS = {"dev": DEV, "holdout": HOLDOUT}
_ORDINAL = {"Q1": "first", "Q2": "second", "Q3": "third", "Q4": "fourth"}


class DatasetBuilder:
    def __init__(self, repo: Repository, facts: FactsService, seed: int | None = None, variant: str = "dev"):
        self.repo = repo
        self.facts = facts
        self.v = VARIANTS[variant]
        self.rng = random.Random(self.v.seed if seed is None else seed)
        self.companies = {c["ticker"]: c for c in repo.list_companies()}
        self.items: list[EvalItem] = []

    def _name(self, t: str) -> str:
        return display_name(t, self.companies[t]["name"])

    def _id(self) -> str:
        prefix = "q" if self.v.name == "dev" else "h"
        return f"{prefix}{len(self.items) + 1:03d}"

    def _year(self, years: list[int], back: int = 0) -> int:
        """The filing year this variant asks about (clamped to the oldest ingested 10-K)."""
        return years[max(len(years) - 1 - self.v.year_lag - back, 0)]

    def _years_with_filings(self, t: str) -> list[int]:
        return sorted(
            {f["fiscal_year"] for f in self.repo.list_filings(t, "10-K") if f["status"] == "parsed" and f["fiscal_year"]}
        )

    def _rel_numeric(self, t: str, metric: str, fy: int, value: Decimal) -> dict:
        labels = list(BASE_METRICS[metric].table_labels) if metric in BASE_METRICS else []
        return {"ticker": t, "fiscal_year": fy, "value_strings": sorted(value_surface_forms(value)), "labels": labels}

    def _base(self, t: str, metric: str, fy: int) -> tuple[Decimal, dict] | None:
        s = self.facts.get_metric(t, metric, [fy])
        mv = s.values.get(fy)
        if mv is None or mv.concept == "derived":
            return None
        return mv.value, {"concept": mv.concept, "accession": mv.accession, "filed": str(mv.filed_date)}

    def add(self, **kw) -> None:  # type: ignore[no-untyped-def]
        self.items.append(EvalItem(id=self._id(), **kw))

    def build(self, max_per_category: int = 12) -> list[EvalItem]:
        tickers = sorted(self.companies)
        per_cat: dict[str, int] = {}

        def room(cat: str) -> bool:
            return per_cat.get(cat, 0) < max_per_category

        def bump(cat: str) -> None:
            per_cat[cat] = per_cat.get(cat, 0) + 1

        lookup_templates, calc_templates = self.v.lookup, self.v.calc
        order = tickers[:]
        self.rng.shuffle(order)
        # --- metric lookups and calculations
        for i, t in enumerate(order * 3):
            years = self._years_with_filings(t)
            if not years:
                continue
            fy = years[-1 - (i // len(order) + self.v.year_lag) % len(years)]
            metric, tmpl = lookup_templates[(i + self.v.metric_shift) % len(lookup_templates)]
            got = self._base(t, metric, fy)
            if got and room("metric_lookup"):
                v, prov = got
                self.add(
                    question=tmpl.format(name=self._name(t), fy=fy),
                    category="metric_lookup",
                    answerable=True,
                    expected_values=[ExpectedValue(t, metric, fy, float(v), BASE_METRICS[metric].unit)],
                    expected_tools=["get_financial_metric"],
                    relevance={"type": "numeric", "items": [self._rel_numeric(t, metric, fy, v)]},
                    provenance=prov,
                )
                bump("metric_lookup")
            dmetric, dtmpl = calc_templates[(i + self.v.metric_shift) % len(calc_templates)]
            try:
                d = self.facts.compute_derived(t, dmetric, fy)
            except FinIntelError:
                d = None
            if d is not None and room("calculation"):
                self.add(
                    question=dtmpl.format(name=self._name(t), fy=fy),
                    category="calculation",
                    answerable=True,
                    expected_values=[ExpectedValue(t, dmetric, fy, float(d.value), DERIVED_METRICS[dmetric].unit)],
                    expected_tools=["get_financial_metric", "calculate"],
                    relevance={"type": "numeric", "items": [self._rel_numeric(t, i.metric, fy, i.value) for i in d.inputs]},
                    provenance={
                        "formula": d.calculation.expression,
                        "inputs": {i.metric: [str(i.value), i.accession] for i in d.inputs},
                    },
                )
                bump("calculation")
        # --- growth / trend
        for t in tickers:
            years = self._years_with_filings(t)
            if len(years) < 1 or not room("trend"):
                continue
            fy = self._year(years)
            try:
                g = self.facts.growth(t, "revenue", fy)
            except FinIntelError:
                continue
            self.add(
                question=self.v.trend.format(name=self._name(t), fy=fy),
                category="trend",
                answerable=True,
                expected_values=[ExpectedValue(t, "revenue_growth", fy, float(g.value), "ratio")],
                expected_tools=["get_financial_metric", "calculate"],
                relevance={
                    "type": "numeric",
                    "items": [self._rel_numeric(t, "revenue", y.fiscal_year, y.value) for y in g.inputs],
                },
                provenance={"formula": g.calculation.expression},
            )
            bump("trend")
        # --- comparisons (pairs)
        pairs = [(a, b) for i, a in enumerate(tickers) for b in tickers[i + 1 :]]
        self.rng.shuffle(pairs)
        for a, b in pairs:
            if not room("comparison"):
                break
            ya, yb = self._years_with_filings(a), self._years_with_filings(b)
            if not ya or not yb:
                continue
            common = sorted(set(ya) & set(yb))
            if not common:
                continue
            fy = self._year(common)
            metric = self.rng.choice(["gross_margin", "operating_margin", "revenue"])
            vals = []
            rels = []
            ok = True
            for t in (a, b):
                try:
                    if metric in DERIVED_METRICS:
                        d = self.facts.compute_derived(t, metric, fy)
                        vals.append(ExpectedValue(t, metric, fy, float(d.value), "ratio"))
                        rels += [self._rel_numeric(t, i.metric, fy, i.value) for i in d.inputs]
                    else:
                        got = self._base(t, metric, fy)
                        if not got:
                            ok = False
                            break
                        vals.append(ExpectedValue(t, metric, fy, float(got[0]), "USD"))
                        rels.append(self._rel_numeric(t, metric, fy, got[0]))
                except FinIntelError:
                    ok = False
                    break
            if not ok:
                continue
            tools = ["get_financial_metric"] + (["calculate"] if metric in DERIVED_METRICS else [])
            self.add(
                question=self.v.comparison.format(a=self._name(a), b=self._name(b), metric=metric_label(metric).lower(), fy=fy),
                category="comparison",
                answerable=True,
                expected_values=vals,
                expected_tools=tools,
                relevance={"type": "numeric", "items": rels},
            )
            bump("comparison")
        # --- profitability analysis
        for t in tickers:
            years = self._years_with_filings(t)
            if not years or not room("profitability"):
                continue
            fy = self._year(years)
            try:
                g = self.facts.growth(t, "revenue", fy)
                m_now = self.facts.compute_derived(t, "operating_margin", fy)
                m_prev = self.facts.compute_derived(t, "operating_margin", fy - 1)
            except FinIntelError:
                continue
            self.add(
                question=self.v.profitability.format(name=self._name(t), fy=fy),
                category="profitability",
                answerable=True,
                expected_values=[
                    ExpectedValue(t, "revenue_growth", fy, float(g.value), "ratio"),
                    ExpectedValue(t, "operating_margin", fy, float(m_now.value), "ratio"),
                ],
                expected_tools=["get_financial_metric", "calculate"],
                expected_text={"margin_expanded": bool(m_now.value > m_prev.value)},
                relevance={"type": "numeric", "items": [self._rel_numeric(t, "revenue", fy, g.inputs[0].value)]},
            )
            bump("profitability")
        # --- quarterly (10-Q) facts and year-over-year quarterly growth
        for t in tickers:
            if not room("quarterly"):
                break
            latest = self.facts.latest_quarter(t)
            if latest is None:
                continue
            fy, q = latest
            if self.v.year_lag:  # the quarter before the latest one
                fy, q = (fy - 1, "Q4") if q == "Q1" else (fy, f"Q{int(q[1]) - 1}")
            mv = self.facts.get_metric(t, "revenue", [fy], fiscal_period=q).values.get(fy)
            if mv is None:
                continue
            self.add(
                question=self.v.quarter_value.format(name=self._name(t), q=q, ordinal=_ORDINAL[q], fy=fy),
                category="quarterly",
                answerable=True,
                expected_values=[ExpectedValue(t, "revenue", fy, float(mv.value), "USD", q)],
                expected_tools=["get_financial_metric"],
                relevance={"type": "numeric", "items": [self._rel_numeric(t, "revenue", fy, mv.value)]},
                provenance={"concept": mv.concept, "accession": mv.accession, "derived_from": mv.derived_from},
            )
            bump("quarterly")
            try:
                g = self.facts.growth(t, "revenue", fy, fiscal_period=q)
            except FinIntelError:
                continue
            if room("quarterly"):
                self.add(
                    question=self.v.quarter_growth.format(name=self._name(t), q=q, fy=fy),
                    category="quarterly",
                    answerable=True,
                    expected_values=[ExpectedValue(t, "revenue_growth", fy, float(g.value), "ratio", q)],
                    expected_tools=["get_financial_metric", "calculate"],
                    relevance={"type": "numeric", "items": [self._rel_numeric(t, "revenue", fy, mv.value)]},
                    provenance={"formula": g.calculation.expression},
                )
                bump("quarterly")
        # --- narrative
        for t in tickers:
            years = self._years_with_filings(t)
            if not years:
                continue
            filing = self.repo.find_annual_filing(t, self._year(years))
            for topic, section, kws, tmpl in NARRATIVE_TOPICS[:: self.v.topic_order]:
                if not room("narrative") or filing is None:
                    continue
                text = self.repo.get_section_text(filing["accession"], section) or ""
                if not any(k in text.lower() for k in kws):
                    continue
                self.add(
                    question=tmpl.format(name=self._name(t)),
                    category="narrative",
                    answerable=True,
                    expected_tools=["search_documents"],
                    relevance={
                        "type": "section",
                        "ticker": t,
                        "section_keys": [section],
                        "keywords": kws,
                        "accessions": [f["accession"] for f in self.repo.list_filings(t, "10-K") if f["status"] == "parsed"],
                    },
                    provenance={"topic": topic},
                )
                bump("narrative")
                break
        # --- risk factor changes
        for t in tickers:
            years = self._years_with_filings(t)
            if len(years) < 2 or not room("risk_change"):
                continue
            fy_new = max(self._year(years), years[1])
            fy_old = years[years.index(fy_new) - 1]
            new = self.repo.find_annual_filing(t, fy_new)
            old = self.repo.find_annual_filing(t, fy_old)
            if not new or not old:
                continue
            new_text = self.repo.get_section_text(new["accession"], "risk_factors")
            old_text = self.repo.get_section_text(old["accession"], "risk_factors")
            if not new_text or not old_text:
                continue
            changed = [
                i["text"]
                for i in diff_section(old_text, new_text, max_items=1000)["items"]
                if i["status"] in ("added", "removed")
            ]
            if not changed:
                continue
            self.add(
                question=self.v.risk_change.format(name=self._name(t), old=fy_old, new=fy_new),
                expected_text={"changed_risks": changed},
                category="risk_change",
                answerable=True,
                expected_tools=["compare_risk_factors"],
                relevance={
                    "type": "section",
                    "ticker": t,
                    "section_keys": ["risk_factors"],
                    "keywords": [],
                    "accessions": [new["accession"], old["accession"]],
                },
            )
            bump("risk_change")
        # --- conflicts / restatements
        for t in tickers:
            if not room("conflict"):
                break
            restated, _ = self.facts.material_restatements(t, ["revenue", "net_income", "operating_income"])
            if not restated:
                continue
            self.add(
                question=self.v.conflict.format(name=self._name(t)),
                category="conflict",
                answerable=True,
                expected_tools=["detect_fact_conflicts"],
                expected_text={
                    "restatements": [
                        {
                            "metric": r["metric"],
                            "concept": r["concept"],
                            "period_end": r["period_end"],
                            "first": r["observations"][0]["value"],
                            "last": r["observations"][-1]["value"],
                            "accessions": [r["observations"][0]["accession"], r["observations"][-1]["accession"]],
                        }
                        for r in restated
                    ]
                },
            )
            bump("conflict")
        # --- unanswerable
        t0, t1 = tickers[0], tickers[-1]
        last = max(self._years_with_filings(t0 if self.v.name == "dev" else t1) or [2024])
        if self.v.name == "dev":
            unanswerable = [
                ("What was Tesla's total revenue in fiscal 2023?", "company not in corpus"),
                ("Compare Ford and General Motors operating margins in fiscal 2023.", "companies not in corpus"),
                (f"What was {self._name(t0)}'s revenue in fiscal {last + 10}?", "future fiscal year"),
                (f"What will {self._name(t0)}'s gross margin be in fiscal {last + 5}?", "forecast / future year"),
                ("What is the weather forecast for New York tomorrow?", "out of domain"),
                (f"How many retail stores did {self._name(t0)} operate at the end of fiscal {last}?", "metric not disclosed"),
            ]
        else:
            unanswerable = [
                ("How much net income did Netflix earn in FY2024?", "company not in corpus"),
                ("Which had the higher operating margin in FY2023, Boeing or Airbus?", "companies not in corpus"),
                (f"How much revenue did {self._name(t1)} bring in during fiscal 1998?", "before XBRL and the ingested filings"),
                (f"How much free cash flow will {self._name(t1)} generate in FY{last + 4}?", "forecast / future year"),
                ("Who won the 2022 FIFA World Cup?", "out of domain"),
                (f"What was the employee attrition rate at {self._name(t1)} in fiscal {last}?", "metric not in the catalog"),
            ]
        for q, why in unanswerable:
            self.add(question=q, category="unanswerable", answerable=False, provenance={"reason": why})
        return self.items


# ----------------------------------------------------------------------------- FinanceBench
FINANCEBENCH_URL = "https://raw.githubusercontent.com/patronus-ai/financebench/main/data/financebench_open_source.jsonl"


def load_financebench(path: Path, companies: dict[str, str]) -> list[EvalItem]:
    """Convert FinanceBench rows for companies in the corpus into ``EvalItem``s.

    Only retrieval relevance (evidence text overlap) and free-text answers are available, so
    these items are scored on retrieval and on answer-string numeric match where possible.
    """
    items: list[EvalItem] = []
    if not path.exists():
        return items
    name_to_ticker = {v.lower(): k for k, v in companies.items()}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        company = str(row.get("company", "")).lower()
        ticker = next((t for n, t in name_to_ticker.items() if company and (company in n or n.split()[0] in company)), None)
        if ticker is None:
            continue
        evidence = [e.get("evidence_text", "") for e in row.get("evidence", []) if isinstance(e, dict)]
        items.append(
            EvalItem(
                id=f"fb_{row.get('financebench_id')}",
                question=row["question"],
                category=f"financebench_{row.get('question_type', 'na')}",
                answerable=True,
                expected_text={"answer": row.get("answer"), "doc_name": row.get("doc_name")},
                relevance={"type": "evidence_text", "ticker": ticker, "evidence": evidence},
                provenance={"source": "FinanceBench"},
            )
        )
    return items
