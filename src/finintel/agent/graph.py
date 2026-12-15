"""Stateful agent built with LangGraph.

    START -> understand -> plan -> execute <-> reflect -> compose -> verify -> finalize -> END
                  \\______________(out of scope)______________/

* ``understand`` classifies the question and resolves companies / fiscal years.
* ``plan`` decomposes it into tool calls (deterministic, or LLM-proposed and validated).
* ``execute`` runs pending tool calls with timeouts and retries.
* ``reflect`` inspects evidence gaps and schedules follow-ups (document fallback for
  missing facts, deterministic calculations once inputs exist). Bounded by step, tool-call,
  time and cost budgets, so the loop always terminates.
* ``compose`` builds the structured answer; ``verify`` checks citations and numbers;
  ``finalize`` assembles the response (or an explicit abstention).
"""

from __future__ import annotations

import operator
import time
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Annotated, Any, TypedDict, cast

from langgraph.graph import END, START, StateGraph

from finintel.agent.composer import (
    COMPOSER_SYSTEM,
    Composition,
    LLMComposition,
    compose,
    llm_compose_prompt,
    render_markdown,
)
from finintel.agent.planner import (
    AgentOptions,
    Evidence,
    PlannedStep,
    ResolvedScope,
    covers,
    deterministic_plan,
    llm_plan,
    resolve_scope,
)
from finintel.agent.schemas import AnswerResponse, Claim, ClaimKind, ToolCallRecord, TraceEvent
from finintel.agent.tools import ToolRegistry
from finintel.agent.verifier import Verifier
from finintel.config import Settings
from finintel.errors import FinIntelError, classify_exception
from finintel.financial.facts_service import MetricSeries
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label
from finintel.ingestion.filings import display_name
from finintel.llm.providers import LLM, LLMUsage
from finintel.logging_utils import get_logger
from finintel.nlu import CompanyRegistry, PreviousTurn, QueryAnalysis, classify
from finintel.observability import span
from finintel.processing.text import estimate_tokens

log = get_logger(__name__)


@dataclass
class AgentContext:
    question: str
    options: AgentOptions
    started: float
    deadline: float
    llm: LLM | None = None
    analysis: QueryAnalysis | None = None
    scope: ResolvedScope | None = None
    pending: list[PlannedStep] = field(default_factory=list)
    evidence: Evidence = field(default_factory=Evidence)
    records: list[ToolCallRecord] = field(default_factory=list)
    tool_calls: int = 0
    loops: int = 0
    usage: LLMUsage = field(default_factory=lambda: LLMUsage("none"))
    composition: Composition | None = None
    verification: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    extra_unavailable: list[str] = field(default_factory=list)
    planner: str = "deterministic"
    composer: str = "deterministic"
    previous: PreviousTurn | None = None

    def time_left(self) -> float:
        return self.deadline - time.perf_counter()


class AgentState(TypedDict, total=False):
    ctx: AgentContext
    route: str
    trace: Annotated[list[dict], operator.add]


def _ev(node: str, started: float, **detail: Any) -> dict:
    return {"node": node, "latency_ms": round((time.perf_counter() - started) * 1000, 2), "detail": detail}


class FinancialAgent:
    def __init__(self, settings: Settings, tools: ToolRegistry, llm: LLM | None = None):
        self.settings = settings
        self.tools = tools
        self.llm = llm
        self.verifier = Verifier(tools.repo)
        self.graph = self._build()

    # ------------------------------------------------------------------ graph
    def _build(self):  # type: ignore[no-untyped-def]
        g = StateGraph(AgentState)
        g.add_node("understand", self.understand)
        g.add_node("plan", self.plan)
        g.add_node("execute", self.execute)
        g.add_node("reflect", self.reflect)
        g.add_node("compose", self.compose)
        g.add_node("verify", self.verify)
        g.add_node("finalize", self.finalize)
        g.add_edge(START, "understand")
        g.add_conditional_edges("understand", lambda s: s["route"], {"plan": "plan", "compose": "compose"})
        g.add_edge("plan", "execute")
        g.add_edge("execute", "reflect")
        g.add_conditional_edges("reflect", lambda s: s["route"], {"execute": "execute", "compose": "compose"})
        g.add_edge("compose", "verify")
        g.add_edge("verify", "finalize")
        g.add_edge("finalize", END)
        return g.compile()

    def _context(self, question: str, options: AgentOptions | None, previous: PreviousTurn | None) -> AgentContext:
        options = options or AgentOptions()
        now = time.perf_counter()
        return AgentContext(
            question=question,
            options=options,
            started=now,
            deadline=now + self.settings.agent_timeout_seconds,
            llm=self.llm if options.use_llm else None,
            previous=previous,
        )

    def run(
        self, question: str, options: AgentOptions | None = None, previous: PreviousTurn | None = None
    ) -> tuple[AgentContext, list[dict]]:
        ctx = self._context(question, options, previous)
        limit = 4 * self.settings.agent_max_steps + 10
        with span("agent.run", {"agent.question_chars": len(question)}):
            final = self.graph.invoke({"ctx": ctx, "trace": []}, config={"recursion_limit": limit})
        return final["ctx"], final["trace"]

    def stream(self, question: str, options: AgentOptions | None = None, previous: PreviousTurn | None = None):  # type: ignore[no-untyped-def]
        """Yield ("node", event) after each graph node, then ("done", (ctx, trace))."""
        ctx = self._context(question, options, previous)
        limit = 4 * self.settings.agent_max_steps + 10
        trace: list[dict] = []
        with span("agent.stream", {"agent.question_chars": len(question)}):
            for update in self.graph.stream({"ctx": ctx, "trace": []}, config={"recursion_limit": limit}, stream_mode="updates"):
                for _node, delta in update.items():
                    for event in (delta or {}).get("trace", []):
                        trace.append(event)
                        yield "node", event
        yield "done", (ctx, trace)

    # ------------------------------------------------------------------ nodes
    def understand(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        with span("agent.understand"):
            registry = CompanyRegistry(self.tools.repo.list_companies())
            analysis = classify(ctx.question, registry, ctx.previous)
            ctx.analysis = analysis
            if analysis.entities.unknown_company_mentions and analysis.intent != "out_of_scope":
                ctx.extra_unavailable.append(
                    f"Not in the ingested corpus: {', '.join(analysis.entities.unknown_company_mentions[:3])}"
                )
            route = "compose"
            if analysis.intent != "out_of_scope":
                sector = registry.tickers_for_sics(analysis.entities.sector_sics) if analysis.entities.sector_sics else []
                ctx.scope = resolve_scope(analysis, self.tools.facts, sorted(registry.companies), sector)
                ctx.notes += ctx.scope.notes
                route = "plan" if ctx.scope.tickers else "compose"
        return {"route": route, "trace": [_ev("understand", t0, **analysis.to_dict())]}

    def plan(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        assert ctx.analysis is not None and ctx.scope is not None
        allowed = ctx.options.allowed_tools()
        steps: list[PlannedStep] = []
        detail: dict[str, Any] = {}
        if ctx.llm is not None:
            try:
                proposed, usage = llm_plan(ctx.llm, ctx.analysis, ctx.scope, self.tools.describe(allowed), self._budget_left(ctx))
                ctx.usage.add(usage)
                rejected = []
                for s in proposed:
                    try:
                        if s.tool in ("search_documents", "read_metric_from_documents"):
                            s.args["mode"] = ctx.options.retrieval_mode
                        self.tools.validate(s.tool, s.args, allowed)
                        steps.append(s)
                    except FinIntelError as exc:
                        rejected.append({"tool": s.tool, "error": exc.message})
                detail["llm_rejected_steps"] = rejected
                if steps:
                    ctx.planner = "llm"
                    # The steps the question structurally requires are always executed, so an
                    # incomplete model plan can add evidence but never lose the figures.
                    required = [s for s in deterministic_plan(ctx.analysis, ctx.scope, ctx.options) if s.tool in allowed]
                    added = [r for r in required if not any(covers(s, r) for s in steps)]
                    detail["added_required_steps"] = [{"tool": s.tool, "purpose": s.purpose} for s in added]
                    steps = added + steps
            except FinIntelError as exc:
                detail["llm_planner_error"] = classify_exception(exc).to_dict()
        if not steps:
            steps = [s for s in deterministic_plan(ctx.analysis, ctx.scope, ctx.options) if s.tool in allowed]
        ctx.pending = steps
        detail.update(planner=ctx.planner, steps=[{"tool": s.tool, "purpose": s.purpose} for s in steps])
        return {"trace": [_ev("plan", t0, **detail)]}

    def execute(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        executed = 0
        while ctx.pending:
            if ctx.tool_calls >= self.settings.agent_max_tool_calls or ctx.time_left() <= 0:
                skipped = len(ctx.pending)
                ctx.notes.append(f"Execution budget exhausted; {skipped} planned tool call(s) skipped")
                for s in ctx.pending:
                    ctx.records.append(
                        ToolCallRecord(
                            step=len(ctx.records) + 1,
                            tool=s.tool,
                            args=_jsonable(s.args),
                            status="skipped",
                            latency_ms=0.0,
                            summary="budget exhausted",
                        )
                    )
                ctx.pending = []
                break
            step = ctx.pending.pop(0)
            ctx.tool_calls += 1
            executed += 1
            result = self.tools.execute(
                step.tool,
                step.args,
                allowed=ctx.options.allowed_tools(),
                timeout_s=min(self.settings.tool_timeout_seconds, max(ctx.time_left(), 0.1)),
            )
            summary = None
            if result.ok:
                summary = self._absorb(ctx, step, result.data)
            else:
                self._absorb_failure(ctx, step, result.error or "error")
            ctx.records.append(
                ToolCallRecord(
                    step=len(ctx.records) + 1,
                    tool=step.tool,
                    args=_jsonable(step.args),
                    status="ok" if result.ok else "error",
                    latency_ms=round(result.latency_ms, 2),
                    attempts=result.attempts,
                    error=result.error,
                    summary=summary,
                )
            )
        return {"trace": [_ev("execute", t0, executed=executed, total_tool_calls=ctx.tool_calls)]}

    def reflect(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        ctx.loops += 1
        follow: list[PlannedStep] = []
        scope, ev, opts = ctx.scope, ctx.evidence, ctx.options
        allowed = opts.allowed_tools()
        if (
            scope is not None
            and ctx.analysis is not None
            and ctx.analysis.intent in ("metric_lookup", "calculation", "comparison", "trend", "profitability_analysis")
        ):
            for t in scope.tickers:
                # (a) missing base facts -> document fallback (once per item)
                for m in scope.base_metrics:
                    for fy in scope.fetch_years.get(t, []):
                        key = (t, m, fy)
                        if (
                            ev.value_for(t, m, fy) is None
                            and key not in ev.fallback_attempted
                            and "read_metric_from_documents" in allowed
                        ):
                            if opts.use_sql_tools and ("metric", t, m) not in {s.key for s in ctx.pending}:
                                ev.fallback_attempted.add(key)
                                follow.append(
                                    PlannedStep(
                                        "read_metric_from_documents",
                                        {
                                            "ticker": t,
                                            "metric": m,
                                            "fiscal_year": fy,
                                            "fiscal_period": scope.period(t),
                                            "mode": opts.retrieval_mode,
                                        },
                                        f"Fallback: {metric_label(m)} FY{fy} for {t} from text",
                                        ("docmetric", t, m, fy),
                                    )
                                )
                # (b) derived metrics: reported years, plus the prior year when a change is needed
                need_prior = ctx.analysis.intent == "profitability_analysis"
                for d in scope.derived_metrics:
                    years_needed = sorted(
                        set(scope.years.get(t, []))
                        | ({y - 1 for y in scope.years.get(t, [])} if (need_prior or d in scope.growth_metrics) else set())
                    )
                    for fy in years_needed:
                        key = (t, d, fy)
                        if key in ev.calculations or key in ev.calc_attempted or key in ev.doc_values:
                            continue
                        inputs = {i: ev.value_for(t, i, fy) for i in DERIVED_METRICS[d].inputs}
                        if opts.use_calculator and all(inputs.values()):
                            ev.calc_attempted.add(key)
                            follow.append(
                                PlannedStep(
                                    "calculate",
                                    {
                                        "expression": DERIVED_METRICS[d].formula,
                                        "variables": {k: str(v[0]) for k, v in inputs.items() if v},
                                        "citations": {k: v[1] for k, v in inputs.items() if v},
                                        "label": d,
                                    },
                                    f"{metric_label(d)} FY{fy} for {t}",
                                    ("calc", t, d, fy),
                                )
                            )
                        elif not opts.use_calculator and key not in ev.fallback_attempted and fy in scope.years.get(t, []):
                            ev.fallback_attempted.add(key)
                            follow.append(
                                PlannedStep(
                                    "read_metric_from_documents",
                                    {
                                        "ticker": t,
                                        "metric": d,
                                        "fiscal_year": fy,
                                        "fiscal_period": scope.period(t),
                                        "mode": opts.retrieval_mode,
                                    },
                                    f"Stated {metric_label(d)} FY{fy} for {t}",
                                    ("docmetric", t, d, fy),
                                )
                            )
                # (c) growth
                for g in scope.growth_metrics:
                    gm = f"{g}_growth"
                    for fy in scope.years.get(t, []):
                        key = (t, gm, fy)
                        if key in ev.calculations or key in ev.calc_attempted or key in ev.doc_values:
                            continue
                        cur, prev = ev.value_for(t, g, fy), ev.value_for(t, g, fy - 1)
                        if opts.use_calculator and cur and prev and prev[0] != 0:
                            ev.calc_attempted.add(key)
                            follow.append(
                                PlannedStep(
                                    "calculate",
                                    {
                                        "expression": "current / prior - 1",
                                        "variables": {"current": str(cur[0]), "prior": str(prev[0])},
                                        "citations": {"current": cur[1], "prior": prev[1]},
                                        "label": gm,
                                    },
                                    f"{metric_label(gm)} FY{fy} for {t}",
                                    ("calc", t, gm, fy),
                                )
                            )
                        elif not opts.use_calculator and key not in ev.fallback_attempted:
                            ev.fallback_attempted.add(key)
                            follow.append(
                                PlannedStep(
                                    "read_metric_from_documents",
                                    {
                                        "ticker": t,
                                        "metric": gm,
                                        "fiscal_year": fy,
                                        "fiscal_period": scope.period(t),
                                        "mode": opts.retrieval_mode,
                                    },
                                    f"Stated {metric_label(gm)} FY{fy} for {t}",
                                    ("docmetric", t, gm, fy),
                                )
                            )
        within_budget = (
            ctx.loops < self.settings.agent_max_steps
            and ctx.tool_calls < self.settings.agent_max_tool_calls
            and ctx.time_left() > 0
        )
        follow = [s for s in follow if s.tool in allowed]
        if follow and within_budget:
            ctx.pending.extend(follow)
            route = "execute"
        else:
            route = "compose"
            if follow:
                ctx.notes.append("Stopped follow-up steps: agent budget reached")
        return {"route": route, "trace": [_ev("reflect", t0, loop=ctx.loops, follow_ups=[s.purpose for s in follow])]}

    def compose(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        assert ctx.analysis is not None
        companies = {c["ticker"]: display_name(c["ticker"], c["name"]) for c in self.tools.repo.list_companies()}
        comp = compose(ctx.analysis, ctx.scope, ctx.evidence, companies, ctx.extra_unavailable, idf=self.tools.retrieval.bm25.idf)
        detail: dict[str, Any] = {"composer": "deterministic"}
        if ctx.llm is not None and not comp.abstained:
            try:
                chunks = sorted(ctx.evidence.chunks.values(), key=lambda s: -s.score)
                llm_out, usage = ctx.llm.complete_json(
                    system=COMPOSER_SYSTEM,
                    prompt=llm_compose_prompt(ctx.question, comp, chunks, ctx.analysis.intent),
                    schema=LLMComposition,
                    max_tokens=6000,
                    budget_usd=self._budget_left(ctx),
                )
                ctx.usage.add(usage)
                kinds = {"fact", "calculation", "interpretation", "document"}
                comp.claims = [
                    Claim(text=c.text, citation_ids=c.citation_ids, kind=cast(ClaimKind, c.kind if c.kind in kinds else "fact"))
                    for c in llm_out.claims
                ]
                comp.interpretations = llm_out.interpretations
                comp.unavailable = list(dict.fromkeys(comp.unavailable + llm_out.unavailable))
                # LLM may cite evidence the deterministic composer did not surface: register it.
                for c in comp.claims:
                    for cid in c.citation_ids:
                        if cid.startswith("doc:") and cid not in {x.id for x in comp.citations}:
                            sc = ctx.evidence.chunks.get(cid[4:])
                            if sc is not None:
                                from finintel.agent.composer import CitationRegistry, _chunk_citation

                                reg = CitationRegistry()
                                reg.items = {x.id: x for x in comp.citations}
                                _chunk_citation(reg, sc)
                                comp.citations = sorted(reg.items.values(), key=lambda x: x.number)
                ctx.composer = "llm"
                detail["composer"] = "llm"
            except FinIntelError as exc:
                detail["llm_composer_error"] = classify_exception(exc).to_dict()
        if ctx.notes:
            comp.unavailable = list(dict.fromkeys(comp.unavailable + [n for n in ctx.notes if "budget" in n]))
        ctx.composition = comp
        return {"trace": [_ev("compose", t0, claims=len(comp.claims), abstained=comp.abstained, **detail)]}

    def verify(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        ctx = state["ctx"]
        comp = ctx.composition
        assert comp is not None
        chunk_texts = {f"doc:{cid}": sc.chunk.text for cid, sc in ctx.evidence.chunks.items()}
        tool_values: dict[str, list[Decimal]] = {}
        for d in ctx.evidence.diffs.values():
            counts = [Decimal(d[k]) for k in ("added", "removed", "modified")]
            for side in ("old", "new"):
                acc = d[side]["accession"]
                tool_values[f"doc:section:{acc}:risk_factors"] = counts
                text = self.tools.repo.get_section_text(acc, "risk_factors")
                if text:
                    chunk_texts[f"doc:section:{acc}:risk_factors"] = text
        kept, report = self.verifier.verify(
            comp.claims,
            comp.citations,
            comp.calculations,
            chunk_texts,
            enabled=ctx.options.verify_citations,
            tool_values=tool_values,
        )
        comp.claims = kept
        assert ctx.analysis is not None
        if ctx.options.verify_citations and not comp.abstained:
            substantive = [
                c for c in kept if c.kind != "interpretation" or ctx.analysis.intent in ("risk_change", "conflict_check")
            ]
            if not substantive:
                comp.abstained = True
                comp.abstain_reason = "no claim survived citation verification"
        comp.answer_markdown = render_markdown(comp)
        ctx.verification = report.to_dict()
        return {
            "trace": [
                _ev(
                    "verify",
                    t0,
                    passed=ctx.verification["passed"],
                    unsupported=len(report.unsupported),
                    removed=len(report.removed_claims),
                )
            ]
        }

    def finalize(self, state: AgentState) -> dict:
        t0 = time.perf_counter()
        return {"trace": [_ev("finalize", t0)]}

    # ------------------------------------------------------------------ evidence handling
    def _budget_left(self, ctx: AgentContext) -> float:
        return max(self.settings.max_cost_usd_per_query - ctx.usage.cost_usd, 0.0)

    def _absorb(self, ctx: AgentContext, step: PlannedStep, data: dict) -> str:
        ev = ctx.evidence
        tool = step.tool
        if tool == "get_financial_metric":
            series: MetricSeries = data["series"]
            wanted = ctx.scope.period(series.ticker) if ctx.scope else "FY"
            if series.fiscal_period != wanted:
                # Evidence is keyed by fiscal year, so a quarter must never overwrite (or pose as)
                # the annual value the question asked for, and vice versa.
                return f"{series.fiscal_period} values ignored: the question asks for {wanted}"
            for fy, mv in series.values.items():
                ev.metric_values[(series.ticker, series.metric, fy)] = mv
            for fy in series.missing_years:
                ev.missing[(series.ticker, series.metric, fy)] = "no XBRL fact for this fiscal year"
            return f"{len(series.values)} value(s); missing years: {series.missing_years or 'none'}"
        if tool in ("search_documents", "read_metric_from_documents"):
            res = data["result"]
            ev.add_chunks(res.results)
            ev.retrievals.append({"tool": tool, **res.to_dict(max_chars=300)})
            if tool == "read_metric_from_documents":
                found = data.get("extracted")
                a = step.args
                key = (a["ticker"].upper(), a["metric"], int(a["fiscal_year"]))
                if found is not None:
                    ev.doc_values[key] = found
                    return f"extracted {found.value} ({found.method}) from {found.chunk.chunk.id}"
                ev.missing.setdefault(key, "not found in retrieved filing text")
                return "no value found in retrieved passages"
            return f"{len(res.results)} passage(s)"
        if tool == "calculate":
            step_key = step.key
            if step_key and step_key[0] == "calc":
                _, t, metric, fy = step_key
                period = ctx.scope.period(t) if ctx.scope else "FY"
                suffix = "" if period == "FY" else f":{period}"
                ev.calculations[(t, metric, fy)] = {
                    "value": data["result"],
                    "citation_id": f"calc:{t}:{metric}:{fy}{suffix}",
                    "inputs": data["inputs"],
                    "input_citations": [step.args["citations"][k] for k in data["inputs"] if k in step.args.get("citations", {})],
                    "expression": data["expression"],
                    "steps": data["steps"],
                }
            return f"{data['expression']} = {data['result']}"
        if tool == "compare_risk_factors":
            ev.diffs[data["ticker"]] = data
            return f"+{data['added']} / -{data['removed']} / ~{data['modified']}"
        if tool == "detect_fact_conflicts":
            ev.conflicts[data["ticker"]] = data
            return f"{data['count']} conflicting period(s)"
        if tool == "run_sql":
            ev.sql_results.append(data)
            return f"{data['row_count']} row(s)"
        return "ok"

    def _absorb_failure(self, ctx: AgentContext, step: PlannedStep, error: str) -> None:
        a = step.args
        if step.tool == "get_financial_metric":
            for fy in a.get("fiscal_years", []):
                ctx.evidence.missing[(str(a.get("ticker", "")).upper(), a.get("metric", ""), fy)] = error
        if step.tool == "compare_risk_factors":
            ctx.extra_unavailable.append(f"Risk factor comparison failed: {error}")


def _jsonable(args: dict) -> dict:
    out = {}
    for k, v in args.items():
        out[k] = v if isinstance(v, (str, int, float, bool, list, dict, type(None))) else str(v)
    return out


class ConversationStore:
    """Previous-turn memory for follow-up questions, keyed by conversation id.

    Backed by the response-cache interface, so it is in-process by default and shared across
    API replicas when the cache backend is Redis.
    """

    def __init__(self, cache: Any | None = None, ttl_seconds: int = 3600):
        from finintel.cache import MemoryCache

        self.cache = cache or MemoryCache(max_items=2048)
        self.ttl = ttl_seconds

    def get(self, conversation_id: str | None) -> PreviousTurn | None:
        if not conversation_id:
            return None
        raw = self.cache.get(f"conv:{conversation_id}")
        return PreviousTurn.from_dict(raw) if raw else None

    def put(self, conversation_id: str | None, analysis: QueryAnalysis | None) -> None:
        if conversation_id and analysis is not None and analysis.intent != "out_of_scope":
            turn = PreviousTurn(analysis.retrieval_question or analysis.question, analysis.intent, analysis.entities)
            self.cache.set(f"conv:{conversation_id}", turn.to_dict(), self.ttl)


class AgentService:
    """Facade: run the agent and build the API response."""

    def __init__(
        self, settings: Settings, tools: ToolRegistry, llm: LLM | None = None, conversations: ConversationStore | None = None
    ):
        self.settings = settings
        self.agent = FinancialAgent(settings, tools, llm)
        self.conversations = conversations or ConversationStore()

    def answer(
        self,
        question: str,
        options: AgentOptions | None = None,
        *,
        request_id: str | None = None,
        conversation_id: str | None = None,
    ) -> AnswerResponse:
        started = time.perf_counter()
        ctx, trace = self.agent.run(question, options, self.conversations.get(conversation_id))
        self.conversations.put(conversation_id, ctx.analysis)
        return self._response(question, ctx, trace, started, request_id, conversation_id)

    def stream(
        self,
        question: str,
        options: AgentOptions | None = None,
        *,
        request_id: str | None = None,
        conversation_id: str | None = None,
    ):  # type: ignore[no-untyped-def]
        """Yield progress events per graph node, then the final ``AnswerResponse``."""
        started = time.perf_counter()
        for kind, payload in self.agent.stream(question, options, self.conversations.get(conversation_id)):
            if kind == "node":
                yield {"type": "node", **payload}
            else:
                ctx, trace = payload
                self.conversations.put(conversation_id, ctx.analysis)
                yield {"type": "answer", "response": self._response(question, ctx, trace, started, request_id, conversation_id)}

    def _response(
        self,
        question: str,
        ctx: AgentContext,
        trace: list[dict],
        started: float,
        request_id: str | None,
        conversation_id: str | None,
    ) -> AnswerResponse:
        comp = ctx.composition
        assert comp is not None and ctx.analysis is not None
        evidence = sorted(ctx.evidence.chunks.values(), key=lambda s: -s.score)
        context_tokens = sum(estimate_tokens(s.chunk.indexed_text) for s in evidence) + 40 * len(ctx.evidence.metric_values)
        return AnswerResponse(
            question=question,
            system="agent",
            intent=ctx.analysis.intent,
            answer_markdown=comp.answer_markdown,
            abstained=comp.abstained,
            abstain_reason=comp.abstain_reason,
            facts=comp.facts,
            calculations=comp.calculations,
            interpretations=comp.interpretations,
            unavailable=comp.unavailable,
            claims=comp.claims,
            citations=comp.citations,
            tables=comp.tables,
            chart_series=comp.chart_series,
            evidence=[s.to_dict(max_chars=1200) for s in evidence[:12]],
            tool_calls=ctx.records,
            trace=[TraceEvent(**t) for t in trace],
            verification=ctx.verification,
            usage={**ctx.usage.to_dict(), "planner": ctx.planner, "composer": ctx.composer},
            latency_ms=round((time.perf_counter() - started) * 1000, 2),
            cost_usd=round(ctx.usage.cost_usd, 6),
            estimated_context_tokens=context_tokens,
            request_id=request_id,
            config={
                "options": ctx.options.to_dict(),
                "llm": getattr(ctx.llm, "model", None) if ctx.llm else "deterministic",
                "notes": ctx.notes,
                "scope": _scope_dict(ctx.scope),
                "conversation_id": conversation_id,
                "inherited_from_previous_turn": ctx.analysis.inherited,
            },
        )


def _scope_dict(scope: ResolvedScope | None) -> dict | None:
    if scope is None:
        return None
    return {
        "tickers": scope.tickers,
        "years": scope.years,
        "base_metrics": scope.base_metrics,
        "derived_metrics": scope.derived_metrics,
        "growth_metrics": scope.growth_metrics,
    }


__all__ = ["BASE_METRICS", "AgentOptions", "AgentService", "Decimal", "FinancialAgent"]
