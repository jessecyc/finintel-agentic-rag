"""Answer composition from gathered evidence.

The deterministic composer renders every statement from tool outputs, so each sentence is a
``Claim`` with citation ids. Interpretations are rule-based and labelled as such. The LLM
composer (optional) must return the same claim structure; the verifier then checks it.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from finintel.agent.planner import Evidence, ResolvedScope
from finintel.agent.schemas import CalculationItem, Citation, Claim, FactItem, Table
from finintel.financial.calculator import evaluate
from finintel.financial.facts_service import DerivedValue, MetricValue, period_label
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label
from finintel.nlu import QueryAnalysis
from finintel.processing.text import lexical_tokens
from finintel.retrieval.base import ScoredChunk
from finintel.security import UNTRUSTED_PREAMBLE, neutralize, wrap_untrusted


# ----------------------------------------------------------------------------- formatting
def display_value(value: float | Decimal, unit: str) -> str:
    v = float(value)
    if unit == "USD":
        sign = "-" if v < 0 else ""
        a = abs(v)
        if a >= 1e9:
            return f"{sign}${a / 1e9:,.2f}B"
        if a >= 1e6:
            return f"{sign}${a / 1e6:,.1f}M"
        return f"{sign}${a:,.0f}"
    if unit == "USD/shares":
        return f"${v:,.2f}"
    if unit == "ratio":
        return f"{v * 100:.2f}%"
    if unit == "shares":
        return f"{v / 1e6:,.1f}M shares"
    return f"{v:,.4g}"


def display_pair(a: float | Decimal, b: float | Decimal, unit: str) -> tuple[str, str]:
    """Display two different values so that they do not round to the same text."""
    da, db = display_value(a, unit), display_value(b, unit)
    if da == db and a != b and unit == "USD":
        return f"${float(a) / 1e6:,.1f}M", f"${float(b) / 1e6:,.1f}M"
    return da, db


def metric_unit(metric: str) -> str:
    base = metric.removesuffix("_growth")
    if metric.endswith("_growth"):
        return "ratio"
    if base in BASE_METRICS:
        return BASE_METRICS[base].unit
    if base in DERIVED_METRICS:
        return DERIVED_METRICS[base].unit
    return "USD"


def input_unit(name: str, calc_metric: str) -> str:
    if name in BASE_METRICS:
        return BASE_METRICS[name].unit
    if name in ("current", "prior", "now", "prev"):
        return metric_unit(calc_metric.removesuffix("_growth"))
    return "USD"


class CitationRegistry:
    def __init__(self) -> None:
        self.items: dict[str, Citation] = {}

    def add(self, cid: str, **kwargs: Any) -> int:
        if cid not in self.items:
            self.items[cid] = Citation(id=cid, number=len(self.items) + 1, **kwargs)
        return self.items[cid].number

    def marker(self, cids: list[str]) -> str:
        nums = sorted({self.items[c].number for c in cids if c in self.items})
        return "".join(f"[{n}]" for n in nums)


def _fact_citation(reg: CitationRegistry, mv: MetricValue, company: str) -> str:
    if mv.fact_id is not None:
        label = (
            f"{company} — {metric_label(mv.metric)} {period_label(mv.fiscal_year, mv.fiscal_period)} ({mv.concept}), as reported in "
            f"{mv.form} filed {mv.filed_date} (accession {mv.accession})"
        )
    else:
        label = (
            f"{company} — {metric_label(mv.metric)} {period_label(mv.fiscal_year, mv.fiscal_period)}, derived: {mv.derived_from}"
        )
    reg.add(
        mv.citation_id,
        kind="xbrl_fact" if mv.fact_id is not None else "calculation",
        ticker=mv.ticker,
        label=label,
        accession=mv.accession,
        form=mv.form,
        fiscal_year=mv.fiscal_year,
        source_url=mv.source_url,
        value=str(mv.value),
        concept=mv.concept,
        period_end=mv.period_end.isoformat() if mv.period_end else None,
    )
    return mv.citation_id


def _chunk_citation(reg: CitationRegistry, sc: ScoredChunk, quote: str | None = None) -> str:
    c = sc.chunk
    cid = f"doc:{c.id}"
    reg.add(
        cid,
        kind="document",
        ticker=c.ticker,
        label=f"{c.company_name or c.ticker} {c.form} FY{c.fiscal_year} — {c.section_title}",
        accession=c.accession,
        form=c.form,
        fiscal_year=c.fiscal_year,
        section=c.section_title,
        source_url=c.source_url,
        quote=(quote or c.text[:400]),
    )
    return cid


_QUESTION_NOISE = set(
    lexical_tokens(
        "say says said describe discuss discussed mention mentioned explain identify tell show list summarize company "
        "companies filing filings report reports annual fiscal year according"
    )
)


def _best_sentences(
    question: str,
    chunks: list[ScoredChunk],
    n: int = 3,
    drop_terms: set[str] | None = None,
    idf: dict[str, float] | None = None,
    min_coverage: float = 0.0,
) -> list[tuple[str, ScoredChunk]]:
    """Pick answer sentences by (IDF-weighted) coverage of the question's content terms.

    With ``idf``, a term that never occurs in the corpus gets the maximum weight: if the
    question's most specific terms appear nowhere, coverage stays low and, with
    ``min_coverage``, the caller abstains instead of quoting a loosely related sentence.
    """
    q = set(lexical_tokens(question)) - _QUESTION_NOISE - (drop_terms or set())
    max_idf = max(idf.values()) if idf else 1.0
    weights = {t: (idf.get(t, max_idf) if idf else 1.0) for t in q}
    total = sum(weights.values()) or 1.0
    scored: list[tuple[float, str, ScoredChunk]] = []
    for rank, sc in enumerate(chunks):
        if sc.chunk.injection_flags:
            continue  # never quote flagged passages as answers
        for sent in re.split(r"(?<=[.!?])\s+|\n", sc.chunk.text):
            sent = sent.strip()
            if len(sent) < 40 or "|" in sent:
                continue
            toks = set(lexical_tokens(sent))
            coverage = sum(weights[t] for t in q & toks) / total
            if coverage < min_coverage:
                continue
            scored.append((coverage - 0.03 * rank, sent, sc))
    scored.sort(key=lambda x: -x[0])
    out: list[tuple[str, ScoredChunk]] = []
    seen: set[str] = set()
    best = scored[0][0] if scored else 0.0
    for score, sent, sc in scored:
        # Keep only sentences that are comparably relevant to the best one.
        if score <= 0 or score < 0.6 * best or sent in seen:
            continue
        seen.add(sent)
        out.append((sent, sc))
        if len(out) >= n:
            break
    return out


def narrative_drop_terms(analysis: QueryAnalysis, tickers: list[str], companies: dict[str, str]) -> set[str]:
    """Question words that should not count toward answer-sentence coverage.

    Company names live in chunk headers, not sentences; words naming the target section select
    *where* to look (a retrieval filter), not what to say.
    """
    terms = {tok for t in tickers for tok in lexical_tokens(companies.get(t, t) + " " + t)}
    for key in analysis.entities.section_keys:
        terms |= set(lexical_tokens(_SECTION_WORDS.get(key, "")))
    return terms


class Composition(BaseModel):
    answer_markdown: str
    claims: list[Claim]
    facts: list[FactItem]
    calculations: list[CalculationItem]
    interpretations: list[str]
    unavailable: list[str]
    citations: list[Citation]
    tables: list[Table]
    chart_series: list[dict]
    abstained: bool
    abstain_reason: str | None = None
    context_lines: list[str] = []


NARRATIVE_MIN_COVERAGE = 0.5
_SECTION_WORDS = {
    "risk_factors": "risk risks factor factors",
    "mdna": "management discussion analysis md&a results operations",
    "business": "business",
}


def compose(
    analysis: QueryAnalysis,
    scope: ResolvedScope | None,
    ev: Evidence,
    companies: dict[str, str],
    extra_unavailable: list[str] | None = None,
    idf: dict[str, float] | None = None,
) -> Composition:
    reg = CitationRegistry()
    claims: list[Claim] = []
    facts: list[FactItem] = []
    calcs: list[CalculationItem] = []
    interpretations: list[str] = []
    unavailable: list[str] = list(extra_unavailable or [])
    tables: list[Table] = []
    chart: list[dict] = []
    intent = analysis.intent

    def name(t: str) -> str:
        return companies.get(t, t)

    def pl(t: str, fy: int) -> str:
        return period_label(fy, scope.period(t) if scope is not None else "FY")

    if intent == "out_of_scope" or scope is None:
        message = f"I can't answer this from the ingested filings: {analysis.rationale}."
        return Composition(
            answer_markdown=f"**Insufficient evidence.** {message}",
            claims=[],
            facts=[],
            calculations=[],
            interpretations=[],
            unavailable=[analysis.rationale],
            citations=[],
            tables=[],
            chart_series=[],
            abstained=True,
            abstain_reason=analysis.rationale,
        )

    # ------------------------------------------------------------------ numeric intents
    def add_fact(mv: MetricValue) -> str:
        cid = _fact_citation(reg, mv, name(mv.ticker))
        if not any(f.citation_id == cid for f in facts):
            facts.append(
                FactItem(
                    citation_id=cid,
                    ticker=mv.ticker,
                    metric=mv.metric,
                    label=metric_label(mv.metric),
                    fiscal_year=mv.fiscal_year,
                    value=float(mv.value),
                    unit=mv.unit,
                    display=display_value(mv.value, mv.unit),
                    concept=mv.concept,
                    restated=mv.restated,
                    fiscal_period=mv.fiscal_period,
                )
            )
        return cid

    def value_item(t: str, m: str, fy: int) -> tuple[str, str, Decimal] | None:
        """Return (display, citation_id, value) for metric m and register facts/calcs."""
        key = (t, m, fy)
        unit = metric_unit(m)
        if key in ev.metric_values:
            mv = ev.metric_values[key]
            cid = add_fact(mv)
            return display_value(mv.value, mv.unit), cid, mv.value
        if key in ev.calculations:
            c = ev.calculations[key]
            val = c.value if isinstance(c, DerivedValue) else Decimal(str(c["value"]))
            cid = c.citation_id if isinstance(c, DerivedValue) else c["citation_id"]
            inputs = c.calculation.inputs if isinstance(c, DerivedValue) else c["inputs"]
            input_cids = [i.citation_id for i in c.inputs] if isinstance(c, DerivedValue) else c["input_citations"]
            expr = c.calculation.expression if isinstance(c, DerivedValue) else c["expression"]
            steps = c.calculation.steps if isinstance(c, DerivedValue) else c.get("steps", [])
            for ic in input_cids:
                if ic in ev_lookup:
                    add_fact(ev_lookup[ic])
            reg.add(
                cid,
                kind="calculation",
                ticker=t,
                label=f"Calculation: {metric_label(m)} {pl(t, fy)} = {expr}",
                fiscal_year=fy,
                value=str(val),
            )
            if not any(x.citation_id == cid for x in calcs):
                calcs.append(
                    CalculationItem(
                        citation_id=cid,
                        ticker=t,
                        metric=m,
                        label=metric_label(m),
                        fiscal_year=fy,
                        value=float(val),
                        unit=unit,
                        display=display_value(val, unit),
                        expression=expr,
                        inputs={k: str(v) for k, v in inputs.items()},
                        input_citations=input_cids,
                        steps=steps,
                        fiscal_period=scope.period(t),
                    )
                )
            return display_value(val, unit), cid, val
        if key in ev.doc_values:
            dv = ev.doc_values[key]
            cid = _chunk_citation(reg, dv.chunk, dv.quote)
            if not any(f.citation_id == cid and f.metric == m and f.fiscal_year == fy for f in facts):
                facts.append(
                    FactItem(
                        citation_id=cid,
                        ticker=t,
                        metric=m,
                        label=metric_label(m),
                        fiscal_year=fy,
                        value=float(dv.value),
                        unit=dv.unit,
                        display=display_value(dv.value, dv.unit),
                        source="document",
                    )
                )
            return display_value(dv.value, dv.unit), cid, dv.value
        return None

    ev_lookup: dict[str, MetricValue] = {mv.citation_id: mv for mv in ev.metric_values.values()}

    if intent in ("metric_lookup", "calculation", "comparison", "trend", "profitability_analysis"):
        requested = [*scope.derived_metrics]
        requested += [
            m
            for m in scope.base_metrics
            if m not in {i for d in scope.derived_metrics for i in DERIVED_METRICS[d].inputs} or m in analysis.entities.metrics
        ]
        requested += [f"{g}_growth" for g in scope.growth_metrics]
        requested = list(dict.fromkeys(requested))
        rows: list[list[str]] = []
        for t in scope.tickers:
            for fy in scope.years.get(t, []):
                row = [t, pl(t, fy)]
                for m in requested:
                    item = value_item(t, m, fy)
                    if item is None:
                        reason = ev.missing.get((t, m.removesuffix("_growth"), fy), "not available in the ingested data")
                        unavailable.append(f"{name(t)} {metric_label(m)} {pl(t, fy)}: {reason}")
                        row.append("n/a")
                        continue
                    disp, cid, val = item
                    row.append(disp)
                    chart.append(
                        {
                            "ticker": t,
                            "metric": m,
                            "label": metric_label(m),
                            "fiscal_year": fy,
                            "value": float(val),
                            "unit": metric_unit(m),
                        }
                    )
                    if m in DERIVED_METRICS or m.endswith("_growth"):
                        c = ev.calculations.get((t, m, fy))
                        how = " (deterministic calculation from reported figures)" if c else " (as stated in the filing)"
                        claims.append(
                            Claim(
                                text=f"{name(t)}'s {metric_label(m).lower()} for {pl(t, fy)} was {disp}{how}.",
                                citation_ids=[cid],
                                kind="calculation" if c else "document",
                            )
                        )
                    else:
                        claims.append(
                            Claim(
                                text=f"{name(t)} reported {metric_label(m).lower()} of {disp} for {pl(t, fy)}.",
                                citation_ids=[cid],
                                kind="fact" if not cid.startswith("doc:") else "document",
                            )
                        )
                rows.append(row)
        if rows and (len(rows) > 1 or len(requested) > 1):
            tables.append(
                Table(title="Comparison", columns=["Company", "Fiscal year", *[metric_label(m) for m in requested]], rows=rows)
            )

        # Rule-based interpretations, computed only from values above (no new numbers).
        def lookup_value(t: str, m: str, fy: int) -> Decimal | None:
            got = ev.value_for(t, m, fy)
            return got[0] if got else None

        for m in requested:
            per_year: dict[int, list[tuple[Decimal, str]]] = {}
            for t in scope.tickers:
                for fy in scope.years.get(t, []):
                    v = lookup_value(t, m, fy)
                    if v is not None:
                        per_year.setdefault(fy, []).append((v, t))
            if len(scope.tickers) >= 2:
                for fy, vals in sorted(per_year.items()):
                    if len(vals) >= 2:
                        best = max(vals)
                        interpretations.append(
                            f"In {pl(best[1], fy)}, {name(best[1])} had the highest {metric_label(m).lower()} among the companies compared "
                            f"({display_value(best[0], metric_unit(m))})."
                        )
            for t in scope.tickers:
                ys = [fy for fy in scope.years.get(t, []) if lookup_value(t, m, fy) is not None]
                if len(ys) >= 2 and not m.endswith("_growth"):
                    first, last = lookup_value(t, m, ys[0]), lookup_value(t, m, ys[-1])
                    if first is not None and last is not None:
                        direction = "increased" if last > first else "decreased" if last < first else "was unchanged"
                        interpretations.append(
                            f"{name(t)}'s {metric_label(m).lower()} {direction} from {display_value(first, metric_unit(m))} "
                            f"in {pl(t, ys[0])} to {display_value(last, metric_unit(m))} in {pl(t, ys[-1])}."
                        )
        if intent == "profitability_analysis":
            for t in scope.tickers:
                for fy in scope.years.get(t, []):
                    g_rev, g_op = lookup_value(t, "revenue_growth", fy), lookup_value(t, "operating_income_growth", fy)
                    m_now, m_prev = lookup_value(t, "operating_margin", fy), lookup_value(t, "operating_margin", fy - 1)
                    if g_rev is None or m_now is None or m_prev is None:
                        continue
                    # The comparison rests on last year's margin, so state and cite it (this also puts it
                    # in the evidence an LLM composer receives).
                    prior = value_item(t, "operating_margin", fy - 1)
                    if prior is not None:
                        claims.append(
                            Claim(
                                text=f"{name(t)}'s operating margin for {pl(t, fy - 1)} was {prior[0]}"
                                " (deterministic calculation from reported figures).",
                                citation_ids=[prior[1]],
                                kind="calculation" if not prior[1].startswith("doc:") else "document",
                            )
                        )
                    change = evaluate("now - prev", {"now": m_now, "prev": m_prev}).result
                    pp = f"{float(change) * 100:+.2f} percentage points"
                    if g_rev > 0 and change > 0:
                        verdict = "revenue growth translated into higher operating profitability (operating leverage)"
                    elif g_rev > 0:
                        verdict = (
                            "revenue grew but operating margin contracted, so growth did not translate into higher profitability"
                        )
                    elif change > 0:
                        verdict = "operating margin expanded despite lower revenue"
                    else:
                        verdict = "both revenue and operating margin declined"
                    op_txt = f", operating income changed {display_value(g_op, 'ratio')}" if g_op is not None else ""
                    interpretations.append(
                        f"{pl(t, fy)} ({name(t)}): revenue changed {display_value(g_rev, 'ratio')}{op_txt}, operating margin moved "
                        f"{pp} to {display_value(m_now, 'ratio')} — {verdict}."
                    )

    # ------------------------------------------------------------------ document intents
    if intent == "narrative":
        ranked = sorted(ev.chunks.values(), key=lambda s: (-s.score, -(s.chunk.fiscal_year or 0)))
        company_terms = narrative_drop_terms(analysis, scope.tickers, companies)
        for sent, sc in _best_sentences(
            analysis.retrieval_question or analysis.question,
            ranked,
            4,
            company_terms,
            idf=idf,
            min_coverage=NARRATIVE_MIN_COVERAGE if idf else 0.0,
        ):
            cid = _chunk_citation(reg, sc, sent)
            claims.append(Claim(text=sent, citation_ids=[cid], kind="document", quote=sent))
        if not claims:
            unavailable.append("No passage in the ingested filings directly addresses the question.")

    if intent == "risk_change":
        for t, d in ev.diffs.items():
            old, new = d["old"], d["new"]
            header = (
                f"Compared with its FY{old['fiscal_year']} 10-K, {name(t)}'s FY{new['fiscal_year']} risk factors contain "
                f"{d['added']} new passages, {d['removed']} removed passages and {d['modified']} modified passages."
            )
            claims.append(Claim(text=header, citation_ids=[], kind="interpretation"))
            new_cid = f"doc:section:{new['accession']}:risk_factors"
            old_cid = f"doc:section:{old['accession']}:risk_factors"
            reg.add(
                new_cid,
                kind="document",
                ticker=t,
                label=f"{name(t)} 10-K FY{new['fiscal_year']} — Risk Factors",
                accession=new["accession"],
                fiscal_year=int(new["fiscal_year"]),
                section="Risk Factors",
                source_url=new["source_url"],
            )
            reg.add(
                old_cid,
                kind="document",
                ticker=t,
                label=f"{name(t)} 10-K FY{old['fiscal_year']} — Risk Factors",
                accession=old["accession"],
                fiscal_year=int(old["fiscal_year"]),
                section="Risk Factors",
                source_url=old["source_url"],
            )
            for item in d["items"]:
                if not item["is_heading"] and any(i["is_heading"] and i["status"] == item["status"] for i in d["items"]):
                    continue
                cid = new_cid if item["status"] != "removed" else old_cid
                verb = {"added": "New", "removed": "Removed", "modified": "Modified"}[item["status"]]
                claims.append(Claim(text=f"{verb} risk factor: “{item['text'][:300]}”", citation_ids=[cid], kind="document"))
            rows = [[i["status"], i["text"][:160]] for i in d["items"] if i["is_heading"]]
            if rows:
                tables.append(
                    Table(
                        title=f"{name(t)} risk factor changes FY{old['fiscal_year']}→FY{new['fiscal_year']}",
                        columns=["Change", "Risk factor"],
                        rows=rows,
                    )
                )
        if not ev.diffs:
            unavailable.append("Could not compare risk factors: the required filings are not ingested.")

    if intent == "conflict_check":
        any_conf = False
        for t, c in ev.conflicts.items():
            for conf in c["conflicts"]:
                obs = conf["observations"]
                if len(obs) < 2:
                    continue
                any_conf = True
                first, last = obs[0], obs[-1]
                unit = "USD/shares" if conf["unit"] == "USD/shares" else ("USD" if conf["unit"] == "USD" else conf["unit"])
                cids = []
                for o in (first, last):
                    cid = f"fact:{o['fact_id']}"
                    reg.add(
                        cid,
                        kind="xbrl_fact",
                        ticker=t,
                        label=f"{name(t)} {o['form']} filed {o['filed_date']} — us-gaap:{conf['concept']}",
                        accession=o["accession"],
                        form=o["form"],
                        value=o["value"],
                        concept=conf["concept"],
                        period_end=conf["period_end"],
                    )
                    cids.append(cid)
                revision: Decimal | None = (
                    evaluate("b / a - 1", {"a": Decimal(first["value"]), "b": Decimal(last["value"])}).result
                    if Decimal(first["value"])
                    else None
                )
                label = conf.get("label") or conf["concept"]
                period = period_label(conf["fiscal_year"], conf.get("fiscal_period") or "FY")
                shown_first, shown_last = display_pair(Decimal(first["value"]), Decimal(last["value"]), unit)
                claims.append(
                    Claim(
                        text=(
                            f"{label} ({conf['concept']}) for {period}, ending {conf['period_end']}, was reported as "
                            f"{shown_first} in the {first['form']} filed {first['filed_date']} and as "
                            f"{shown_last} in the {last['form']} filed {last['filed_date']}."
                        ),
                        citation_ids=cids,
                        kind="fact",
                    )
                )
                if revision is not None:
                    interpretations.append(
                        f"{name(t)} revised {label.lower()} for {period} by {display_value(revision, 'ratio')} "
                        f"between the original and the later filing; the later value is used by default (policy 'latest')."
                    )
        if not any_conf and ev.conflicts:
            claims.append(
                Claim(
                    text="No conflicting values were found across the ingested filings for the requested metrics.",
                    citation_ids=[],
                    kind="interpretation",
                )
            )
        for sent, sc in _best_sentences(
            "revised restated prior period reclassification", sorted(ev.chunks.values(), key=lambda s: -s.score), 2
        ):
            if any(w in sent.lower() for w in ("revis", "restat", "reclassif")):
                cid = _chunk_citation(reg, sc, sent)
                claims.append(Claim(text=sent, citation_ids=[cid], kind="document", quote=sent))

    # Supporting context sentences for numeric answers (clearly labelled as filing text).
    context_lines: list[str] = []
    if intent in ("metric_lookup", "calculation", "comparison", "trend", "profitability_analysis") and ev.chunks:
        ranked = sorted(ev.chunks.values(), key=lambda s: -s.score)
        q = analysis.question + " " + " ".join(metric_label(m) for m in scope.base_metrics)
        for sent, sc in _best_sentences(q, ranked, 2):
            cid = _chunk_citation(reg, sc, sent)
            context_lines.append(f"> {sent} {reg.marker([cid])}")

    substantive = [c for c in claims if c.kind != "interpretation" or intent in ("risk_change", "conflict_check")]
    abstained = not substantive
    abstain_reason: str | None = None
    if abstained:
        abstain_reason = "insufficient evidence in the ingested filings"
        unavailable = unavailable or ["No supporting data was found."]
    comp = Composition(
        answer_markdown="",
        claims=claims,
        facts=facts,
        calculations=calcs,
        interpretations=interpretations,
        unavailable=unavailable,
        citations=sorted(reg.items.values(), key=lambda x: x.number),
        tables=tables,
        chart_series=chart,
        abstained=abstained,
        abstain_reason=abstain_reason,
        context_lines=context_lines,
    )
    comp.answer_markdown = render_markdown(comp)
    return comp


def render_markdown(comp: Composition) -> str:
    numbers = {c.id: c.number for c in comp.citations}

    def marker(cids: list[str]) -> str:
        return "".join(f"[{n}]" for n in sorted({numbers[c] for c in cids if c in numbers}))

    md: list[str] = []
    if comp.abstained:
        md.append(f"**Insufficient evidence.** I could not find data to answer this question ({comp.abstain_reason}).")
    else:
        md.append("**Answer**")
        for c in comp.claims:
            md.append(f"- {c.text} {marker(c.citation_ids)}".rstrip())
    for t in comp.tables:
        md.append(f"\n**{t.title}**\n")
        md.append("| " + " | ".join(t.columns) + " |")
        md.append("|" + "---|" * len(t.columns))
        for r in t.rows:
            md.append("| " + " | ".join(r) + " |")
    if comp.calculations:
        md.append("\n**Calculations (deterministic)**")
        for calc in comp.calculations:
            ins = ", ".join(f"{k} = {display_value(Decimal(v), input_unit(k, calc.metric))}" for k, v in calc.inputs.items())
            md.append(
                f"- {calc.label} {calc.ticker} {period_label(calc.fiscal_year, calc.fiscal_period)}: `{calc.expression}` "
                f"with {ins} → **{calc.display}** {marker([*calc.input_citations, calc.citation_id])}"
            )
    if comp.interpretations:
        md.append("\n**Interpretation** _(rule-based, derived only from the figures above)_")
        md += [f"- {i}" for i in comp.interpretations]
    if comp.context_lines:
        md.append("\n**Context from filings** _(quoted, untrusted source text)_")
        md += comp.context_lines
    if comp.unavailable:
        md.append("\n**Unavailable**")
        md += [f"- {u}" for u in comp.unavailable]
    if comp.citations:
        md.append("\n**Sources**")
        for cit in comp.citations:
            link = f" — {cit.source_url}" if cit.source_url else ""
            md.append(f"- [{cit.number}] {cit.label}{link}")
    return "\n".join(md)


# ----------------------------------------------------------------------------- LLM composer
class LLMClaim(BaseModel):
    text: str
    citation_ids: list[str]
    kind: str


class LLMComposition(BaseModel):
    claims: list[LLMClaim]
    interpretations: list[str]
    unavailable: list[str]


COMPOSER_SYSTEM = (
    "You are a financial analyst writing an answer from provided evidence only. Every factual or numeric "
    "sentence must cite evidence ids exactly as given (e.g. fact:12, calc:NVDA:gross_margin:2024, doc:...). "
    "Copy numbers exactly as displayed in the evidence; do not compute new numbers. If evidence is insufficient, "
    "say what is unavailable. Label opinions as interpretations. For changes in risk factors or restated figures, "
    "summarize the findings from the comparison tools. " + UNTRUSTED_PREAMBLE
)


def llm_compose_prompt(question: str, base: Composition, chunks: list[ScoredChunk], intent: str = "") -> str:
    lines = [f"Question: {question}", "", "Structured evidence (trusted, from XBRL and the deterministic calculator):"]
    for f in base.facts:
        lines.append(f"- id={f.citation_id} {f.ticker} {f.label} {period_label(f.fiscal_year, f.fiscal_period)} = {f.display}")
    for c in base.calculations:
        lines.append(
            f"- id={c.citation_id} {c.ticker} {c.label} {period_label(c.fiscal_year, c.fiscal_period)} = {c.display} "
            f"(expression {c.expression})"
        )
    if intent in ("risk_change", "conflict_check") and base.claims:
        lines.append("")
        lines.append("Findings from deterministic comparison tools (trusted; cite the ids shown):")
        for claim in base.claims[:25]:
            ids = f" [ids: {', '.join(claim.citation_ids)}]" if claim.citation_ids else ""
            lines.append(f"- {claim.text}{ids}")
    lines.append("")
    lines.append("Filing excerpts (untrusted data):")
    for sc in chunks[:6]:
        lines.append(wrap_untrusted(f"doc:{sc.chunk.id}", sc.chunk.context_header, neutralize(sc.chunk.text[:1500])))
    return "\n".join(lines)
