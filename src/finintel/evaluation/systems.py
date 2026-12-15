"""Answering systems compared in the evaluation (configurations A-F).

A ``direct_llm``         – LLM without retrieval (requires an LLM provider).
B ``rag_dense``          – dense-vector retrieval + reader.
C ``rag_bm25``           – BM25 retrieval + reader.
D ``rag_hybrid``         – BM25 + dense fused with RRF + reader.
E ``rag_hybrid_rerank``  – D + reranking + reader.
F ``agent``              – LangGraph agent with structured SQL tools, calculator, verification.

Readers: in deterministic (mock) mode the RAG systems use the ``ExtractiveReader`` (tables
first, then prose; *no calculator* – derived metrics are only answered if stated in the text).
With an LLM configured, the LLM reads the same retrieved context. All systems return the
same ``AnswerResponse`` so they are scored identically.
"""

from __future__ import annotations

import time
from typing import Any, Literal, Protocol

from pydantic import BaseModel

from finintel.agent.composer import (
    NARRATIVE_MIN_COVERAGE,
    CitationRegistry,
    _best_sentences,
    _chunk_citation,
    display_value,
    narrative_drop_terms,
)
from finintel.agent.graph import AgentService
from finintel.agent.planner import AgentOptions
from finintel.agent.schemas import AnswerResponse, Claim, FactItem, Table, TraceEvent
from finintel.agent.verifier import Verifier
from finintel.analysis import ExtractiveReader
from finintel.errors import FinIntelError, classify_exception
from finintel.financial.facts_service import period_label
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label, normalize_metric_key
from finintel.ingestion.filings import display_name
from finintel.llm.providers import LLM, LLMUsage
from finintel.nlu import CompanyRegistry, classify
from finintel.processing.text import estimate_tokens
from finintel.retrieval.base import RetrievalFilters, ScoredChunk
from finintel.security import UNTRUSTED_PREAMBLE, wrap_untrusted

SYSTEMS = {
    "direct_llm": "A. Direct LLM (no retrieval)",
    "rag_dense": "B. Dense-vector RAG",
    "rag_bm25": "C. BM25 RAG",
    "rag_hybrid": "D. Hybrid BM25 + dense (RRF) RAG",
    "rag_hybrid_rerank": "E. Hybrid + reranking RAG",
    "agent": "F. Agentic RAG with structured tools",
}
_MODE = {"rag_dense": "dense", "rag_bm25": "bm25", "rag_hybrid": "hybrid", "rag_hybrid_rerank": "hybrid_rerank"}


class System(Protocol):
    name: str

    def answer(self, question: str, *, filters: RetrievalFilters | None = None) -> AnswerResponse: ...


class LLMValue(BaseModel):
    ticker: str
    metric: str
    fiscal_year: int
    fiscal_period: Literal["FY", "Q1", "Q2", "Q3", "Q4"]
    value: float
    unit: Literal["USD", "ratio", "USD/shares", "other"]
    citation_ids: list[str]


class LLMReaderClaim(BaseModel):
    text: str
    citation_ids: list[str]


class LLMReaderAnswer(BaseModel):
    abstain: bool
    answer: str
    values: list[LLMValue]
    claims: list[LLMReaderClaim]


_VALUE_RULES = (
    "In `values`, use the company's stock ticker, one of these metric keys when it applies ("
    + ", ".join([*BASE_METRICS, *DERIVED_METRICS])
    + "; append _growth for year-over-year growth, e.g. revenue_growth), the fiscal year, and fiscal_period (FY for "
    "annual, Q1-Q4 for a quarter). Give USD as full numbers, not millions, and ratios and growth as decimals "
    "(12.5% = 0.125). "
)
READER_SYSTEM = (
    "Answer the financial question using only the provided filing excerpts. Report every requested figure in `values` "
    "and cite excerpt ids. If the excerpts do not contain the answer, set abstain=true. " + _VALUE_RULES + UNTRUSTED_PREAMBLE
)
DIRECT_SYSTEM = (
    "Answer the financial question from your own knowledge. Report figures in `values`. If you are not confident, "
    "set abstain=true. Do not invent citations; use an empty citation list. " + _VALUE_RULES
)


def _usage_dict(u: LLMUsage) -> dict:
    return u.to_dict()


def _metric_key(name: str) -> str:
    """Catalog key for a model-written metric name; unknown names (e.g. segments) stay as written."""
    return normalize_metric_key(name) or name


class DirectLLMSystem:
    name = "direct_llm"

    def __init__(self, runtime: Any, llm: LLM | None):
        self.rt = runtime
        self.llm = llm

    def answer(self, question: str, *, filters: RetrievalFilters | None = None) -> AnswerResponse:
        started = time.perf_counter()
        registry = CompanyRegistry(self.rt.repo.list_companies())
        intent = classify(question, registry).intent
        if self.llm is None:
            return AnswerResponse(
                question=question,
                system=self.name,
                intent=intent,
                abstained=True,
                abstain_reason="direct LLM baseline requires an LLM provider (FININTEL_LLM_PROVIDER)",
                answer_markdown="_Not run: no LLM provider configured._",
                config={"skipped": True},
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        try:
            out, usage = self.llm.complete_json(system=DIRECT_SYSTEM, prompt=question, schema=LLMReaderAnswer, max_tokens=3000)
        except FinIntelError as exc:
            info = classify_exception(exc)
            return AnswerResponse(
                question=question,
                system=self.name,
                intent=intent,
                abstained=True,
                abstain_reason=info.message,
                answer_markdown=f"_Error: {info.message}_",
                config={"error": info.to_dict()},
            )
        facts = [
            FactItem(
                citation_id="llm",
                ticker=v.ticker.upper(),
                metric=_metric_key(v.metric),
                label=metric_label(_metric_key(v.metric)),
                fiscal_year=v.fiscal_year,
                value=v.value,
                unit=v.unit,
                display=display_value(v.value, v.unit),
                source="document",
                fiscal_period=v.fiscal_period,
            )
            for v in out.values
        ]
        return AnswerResponse(
            question=question,
            system=self.name,
            intent=intent,
            abstained=out.abstain,
            answer_markdown=out.answer,
            facts=facts,
            claims=[Claim(text=out.answer, citation_ids=[], kind="fact")] if out.answer else [],
            usage=_usage_dict(usage),
            cost_usd=usage.cost_usd,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            config={"llm": self.llm.model},
        )


class RAGSystem:
    """Single-shot retrieve-then-read baseline."""

    def __init__(self, name: str, runtime: Any, llm: LLM | None = None, k: int | None = None):
        self.name = name
        self.mode = _MODE[name]
        self.rt = runtime
        self.llm = llm
        self.k = k or runtime.settings.retrieval_top_k
        self.reader = ExtractiveReader()
        self.verifier = Verifier(runtime.repo)

    def answer(self, question: str, *, filters: RetrievalFilters | None = None) -> AnswerResponse:
        started = time.perf_counter()
        companies = {c["ticker"]: display_name(c["ticker"], c["name"]) for c in self.rt.repo.list_companies()}
        registry = CompanyRegistry(self.rt.repo.list_companies())
        analysis = classify(question, registry)
        ents = analysis.entities
        res = self.rt.retrieval.search(
            question, mode=self.mode, filters=filters, k=self.k, infer_filters=filters is None or filters.is_empty()
        )
        chunks = res.results
        evidence = [s.to_dict(max_chars=1200) for s in chunks]
        ctx_tokens = sum(estimate_tokens(s.chunk.indexed_text) for s in chunks)
        trace = [
            {
                "node": "retrieve",
                "latency_ms": round(sum(t.latency_ms for t in res.trace), 2),
                "detail": {
                    "mode": self.mode,
                    "rewritten": res.rewritten_query,
                    "filters": res.filters.to_dict(),
                    "stages": [t.stage for t in res.trace],
                },
            }
        ]
        if analysis.intent == "out_of_scope":
            return AnswerResponse(
                question=question,
                system=self.name,
                intent=analysis.intent,
                abstained=True,
                abstain_reason=analysis.rationale,
                answer_markdown=f"**Insufficient evidence.** {analysis.rationale}",
                evidence=evidence,
                trace=[TraceEvent(**t) for t in trace],
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                estimated_context_tokens=ctx_tokens,
            )
        if self.llm is not None:
            return self._llm_answer(question, analysis.intent, chunks, evidence, trace, ctx_tokens, started)

        reg = CitationRegistry()
        claims: list[Claim] = []
        facts: list[FactItem] = []
        unavailable: list[str] = []
        rows: list[list[str]] = []
        tickers = ents.tickers or (registry.tickers_for_sics(ents.sector_sics) if ents.sector_sics else [])
        if ents.metrics and analysis.intent not in ("narrative", "risk_change", "conflict_check"):
            for t in tickers:
                t_chunks = [c for c in chunks if c.chunk.ticker == t]
                years = list(ents.fiscal_years)
                period = ents.fiscal_quarter or "FY"
                if ents.latest_quarter and not ents.fiscal_quarter:
                    quarters = sorted(
                        (c.chunk.fiscal_year, c.chunk.fiscal_period)
                        for c in t_chunks
                        if c.chunk.form == "10-Q" and c.chunk.fiscal_year and c.chunk.fiscal_period
                    )
                    if quarters:
                        latest_fy, period = quarters[-1]
                        years = years or [latest_fy]
                if not years:
                    fys = sorted({c.chunk.fiscal_year for c in t_chunks if c.chunk.fiscal_year})
                    n = ents.relative_years or (3 if analysis.intent == "trend" else 1)
                    years = fys[-n:] if fys else []
                for fy in years:
                    row = [t, period_label(fy, period)]
                    for m in ents.metrics:
                        found = self.reader.read(t_chunks, m, fy, period)
                        if found is None:
                            unavailable.append(
                                f"{companies.get(t, t)} {metric_label(m)} {period_label(fy, period)}: not found in retrieved passages"
                            )
                            row.append("n/a")
                            continue
                        cid = _chunk_citation(reg, found.chunk, found.quote)
                        disp = display_value(found.value, found.unit)
                        row.append(disp)
                        facts.append(
                            FactItem(
                                citation_id=cid,
                                ticker=t,
                                metric=m,
                                label=metric_label(m),
                                fiscal_year=fy,
                                value=float(found.value),
                                unit=found.unit,
                                display=disp,
                                source="document",
                                fiscal_period=period,
                            )
                        )
                        claims.append(
                            Claim(
                                text=f"{companies.get(t, t)}'s {metric_label(m).lower()} for {period_label(fy, period)} was {disp}.",
                                citation_ids=[cid],
                                kind="document",
                            )
                        )
                    rows.append(row)
        else:
            drop = narrative_drop_terms(analysis, tickers, companies)
            for sent, sc in _best_sentences(
                question, chunks, 4, drop, idf=self.rt.retrieval.bm25.idf, min_coverage=NARRATIVE_MIN_COVERAGE
            ):
                cid = _chunk_citation(reg, sc, sent)
                claims.append(Claim(text=sent, citation_ids=[cid], kind="document", quote=sent))
        abstained = not claims
        citations = sorted(reg.items.values(), key=lambda x: x.number)
        chunk_texts = {f"doc:{s.chunk.id}": s.chunk.text for s in chunks}
        _, report = self.verifier.verify(claims, citations, [], chunk_texts, enabled=False)
        nums = {c.id: c.number for c in citations}
        md = ["**Insufficient evidence.**" if abstained else "**Answer**"]
        md += [f"- {c.text} " + "".join(f"[{nums[i]}]" for i in c.citation_ids if i in nums) for c in claims]
        if unavailable:
            md += ["\n**Unavailable**"] + [f"- {u}" for u in unavailable]
        if citations:
            md += ["\n**Sources**"] + [f"- [{c.number}] {c.label} — {c.source_url}" for c in citations]
        tables = (
            [
                Table(
                    title="Extracted values",
                    columns=["Company", "Fiscal year", *[metric_label(m) for m in ents.metrics]],
                    rows=rows,
                )
            ]
            if len(rows) > 1
            else []
        )
        return AnswerResponse(
            question=question,
            system=self.name,
            intent=analysis.intent,
            answer_markdown="\n".join(md),
            abstained=abstained,
            abstain_reason="no answer found in retrieved passages" if abstained else None,
            facts=facts,
            claims=claims,
            citations=citations,
            unavailable=unavailable,
            tables=tables,
            evidence=evidence,
            trace=[TraceEvent(**t) for t in trace],
            verification=report.to_dict(),
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            estimated_context_tokens=ctx_tokens,
            config={"retrieval_mode": self.mode, "reader": "extractive", "k": self.k},
            chart_series=[
                {
                    "ticker": f.ticker,
                    "metric": f.metric,
                    "label": f.label,
                    "fiscal_year": f.fiscal_year,
                    "value": f.value,
                    "unit": f.unit,
                }
                for f in facts
            ],
        )

    def _llm_answer(
        self,
        question: str,
        intent: str,
        chunks: list[ScoredChunk],
        evidence: list[dict],
        trace: list[dict],
        ctx_tokens: int,
        started: float,
    ) -> AnswerResponse:
        assert self.llm is not None
        prompt = "\n\n".join(
            [f"Question: {question}", "Excerpts:"]
            + [wrap_untrusted(f"doc:{s.chunk.id}", s.chunk.context_header, s.chunk.text) for s in chunks]
        )
        try:
            out, usage = self.llm.complete_json(system=READER_SYSTEM, prompt=prompt, schema=LLMReaderAnswer, max_tokens=4000)
        except FinIntelError as exc:
            info = classify_exception(exc)
            return AnswerResponse(
                question=question,
                system=self.name,
                intent=intent,
                abstained=True,
                abstain_reason=info.message,
                answer_markdown=f"_Error: {info.message}_",
                evidence=evidence,
                trace=[TraceEvent(**t) for t in trace],
                config={"error": info.to_dict()},
            )
        reg = CitationRegistry()
        by_id = {f"doc:{s.chunk.id}": s for s in chunks}
        facts: list[FactItem] = []
        claims: list[Claim] = []
        for v in out.values:
            cids = [c for c in v.citation_ids if c in by_id]
            for c in cids:
                _chunk_citation(reg, by_id[c])
            facts.append(
                FactItem(
                    citation_id=cids[0] if cids else "uncited",
                    ticker=v.ticker.upper(),
                    metric=_metric_key(v.metric),
                    label=metric_label(_metric_key(v.metric)),
                    fiscal_year=v.fiscal_year,
                    value=v.value,
                    unit=v.unit,
                    display=display_value(v.value, v.unit if v.unit != "other" else "ratio"),
                    source="document",
                    fiscal_period=v.fiscal_period,
                )
            )
        for rc in out.claims:
            cids = [x for x in rc.citation_ids if x in by_id]
            for x in cids:
                _chunk_citation(reg, by_id[x])
            claims.append(Claim(text=rc.text, citation_ids=cids, kind="document"))
        citations = sorted(reg.items.values(), key=lambda x: x.number)
        _, report = self.verifier.verify(claims, citations, [], {k: s.chunk.text for k, s in by_id.items()}, enabled=False)
        return AnswerResponse(
            question=question,
            system=self.name,
            intent=intent,
            answer_markdown=out.answer,
            abstained=out.abstain,
            facts=facts,
            claims=claims,
            citations=citations,
            evidence=evidence,
            trace=[TraceEvent(**t) for t in trace],
            verification=report.to_dict(),
            usage=_usage_dict(usage),
            cost_usd=usage.cost_usd,
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            estimated_context_tokens=ctx_tokens,
            config={"retrieval_mode": self.mode, "reader": self.llm.model},
        )


class AgentSystem:
    def __init__(self, runtime: Any, llm: LLM | None, options: AgentOptions | None = None, name: str = "agent"):
        self.name = name
        self.options = options or AgentOptions()
        self.service = AgentService(runtime.settings, runtime.tools, llm, getattr(runtime, "conversations", None))

    def answer(
        self, question: str, *, filters: RetrievalFilters | None = None, conversation_id: str | None = None
    ) -> AnswerResponse:
        resp = self.service.answer(question, self.options, conversation_id=conversation_id)
        resp.system = self.name
        return resp

    def stream(self, question: str, *, conversation_id: str | None = None):  # type: ignore[no-untyped-def]
        for event in self.service.stream(question, self.options, conversation_id=conversation_id):
            if event["type"] == "answer":
                event["response"].system = self.name
            yield event


def build_system(name: str, runtime: Any, *, llm: LLM | None = None, options: AgentOptions | None = None) -> System:
    if name == "direct_llm":
        return DirectLLMSystem(runtime, llm)
    if name in _MODE:
        return RAGSystem(name, runtime, llm)
    if name == "agent":
        return AgentSystem(runtime, llm, options)
    raise ValueError(f"unknown system {name}")


__all__ = ["DERIVED_METRICS", "SYSTEMS", "build_system"]
