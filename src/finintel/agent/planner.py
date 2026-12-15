"""Task decomposition: question analysis -> tool-call plan.

The deterministic planner covers the supported question types and is always available.
An LLM planner can propose a plan instead; its output is validated against the tool
registry (unknown tools / bad arguments are dropped) and falls back to the deterministic
plan on any failure. In both cases the plan is derived from the *question only* —
retrieved documents can never add tool calls (prompt-injection containment).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, Field

from finintel.analysis import ExtractedValue
from finintel.financial.facts_service import DerivedValue, FactsService, MetricValue
from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS, metric_label, normalize_metric_key
from finintel.nlu import QueryAnalysis
from finintel.retrieval.base import ScoredChunk


@dataclass
class AgentOptions:
    use_sql_tools: bool = True
    use_calculator: bool = True
    verify_citations: bool = True
    # Hybrid without reranking: on the real-filing benchmark the cross-encoder was ~100x slower and
    # did not improve retrieval (see docs/evaluation-report.md).
    retrieval_mode: str = "hybrid"
    use_llm: bool = True  # only has an effect when an LLM provider is configured
    supporting_search: bool = True

    def allowed_tools(self) -> set[str]:
        tools = {"search_documents", "read_metric_from_documents", "compare_risk_factors"}
        if self.use_sql_tools:
            tools |= {"get_financial_metric", "run_sql", "detect_fact_conflicts"}
        if self.use_calculator:
            tools.add("calculate")
        return tools

    def to_dict(self) -> dict:
        return self.__dict__.copy()


@dataclass
class PlannedStep:
    tool: str
    args: dict[str, Any]
    purpose: str
    key: tuple | None = None


@dataclass
class ResolvedScope:
    tickers: list[str]
    years: dict[str, list[int]]  # ticker -> fiscal years to report
    fetch_years: dict[str, list[int]]  # ticker -> years needed (incl. prior year for growth)
    base_metrics: list[str]
    derived_metrics: list[str]
    growth_metrics: list[str]  # base or derived metric keys whose YoY growth is requested
    notes: list[str] = field(default_factory=list)
    periods: dict[str, str] = field(default_factory=dict)  # ticker -> "FY" or "Q1".."Q4"

    def period(self, ticker: str) -> str:
        return self.periods.get(ticker, "FY")


@dataclass
class Evidence:
    metric_values: dict[tuple[str, str, int], MetricValue] = field(default_factory=dict)
    missing: dict[tuple[str, str, int], str] = field(default_factory=dict)
    doc_values: dict[tuple[str, str, int], ExtractedValue] = field(default_factory=dict)
    calculations: dict[tuple[str, str, int], DerivedValue | dict] = field(default_factory=dict)
    chunks: dict[str, ScoredChunk] = field(default_factory=dict)
    retrievals: list[dict] = field(default_factory=list)
    diffs: dict[str, dict] = field(default_factory=dict)
    conflicts: dict[str, dict] = field(default_factory=dict)
    sql_results: list[dict] = field(default_factory=list)
    fallback_attempted: set[tuple] = field(default_factory=set)
    calc_attempted: set[tuple] = field(default_factory=set)

    def add_chunks(self, results: list[ScoredChunk]) -> None:
        for sc in results:
            prev = self.chunks.get(sc.chunk.id)
            if prev is None or sc.score > prev.score:
                self.chunks[sc.chunk.id] = sc

    def value_for(self, ticker: str, metric: str, fy: int) -> tuple[Decimal, str] | None:
        """Best available value (structured first, then calculations, then documents)."""
        key = (ticker, metric, fy)
        if key in self.metric_values:
            return self.metric_values[key].value, self.metric_values[key].citation_id
        if key in self.calculations:
            c = self.calculations[key]
            if isinstance(c, DerivedValue):
                return c.value, c.citation_id
            return Decimal(str(c["value"])), c["citation_id"]
        if key in self.doc_values:
            return self.doc_values[key].value, f"doc:{self.doc_values[key].chunk.chunk.id}"
        return None


def resolve_scope(
    analysis: QueryAnalysis, facts: FactsService, registry_tickers: list[str], sector_tickers: list[str]
) -> ResolvedScope:
    ents = analysis.entities
    tickers = list(ents.tickers)
    if not tickers and ents.sector_sics:
        tickers = sector_tickers
    if not tickers and ents.all_companies:
        tickers = registry_tickers
    base: list[str] = []
    derived: list[str] = []
    growth: list[str] = []
    for m in ents.metrics:
        if m.endswith("_growth"):
            g = m.removesuffix("_growth")
            growth.append(g)
            (base if g in BASE_METRICS else derived).append(g)
        elif m in DERIVED_METRICS:
            derived.append(m)
        else:
            base.append(m)
    if analysis.intent == "profitability_analysis":
        for m in ("revenue", "operating_income"):
            if m not in base:
                base.append(m)
        if "operating_margin" not in derived:
            derived.append("operating_margin")
        if "revenue" not in growth:
            growth.append("revenue")
        if "operating_income" not in growth:
            growth.append("operating_income")
    for d in derived:
        for inp in DERIVED_METRICS[d].inputs:
            if inp not in base:
                base.append(inp)
    base = list(dict.fromkeys(base))
    derived = list(dict.fromkeys(derived))
    growth = list(dict.fromkeys(growth))

    default_n = 3 if analysis.intent in ("trend", "profitability_analysis") else 1
    if growth and analysis.intent not in ("trend", "profitability_analysis") and not ents.relative_years:
        default_n = 1
    years: dict[str, list[int]] = {}
    fetch: dict[str, list[int]] = {}
    notes: list[str] = []
    periods: dict[str, str] = {}
    lead_metric = base[0] if base else "revenue"
    for t in tickers:
        period = ents.fiscal_quarter or "FY"
        ys: list[int] = []
        if ents.latest_quarter and not ents.fiscal_quarter:
            latest = facts.latest_quarter(t, lead_metric)
            if latest is not None:
                period = latest[1]
                if not ents.fiscal_years:
                    ys = [latest[0]]
                    notes.append(f"Using {t}'s latest reported quarter: {period} FY{latest[0]}")
        periods[t] = period
        if ys:
            pass
        elif ents.fiscal_years:
            ys = sorted(ents.fiscal_years)
        elif period != "FY":
            quarter_years = {fy for fy, q in facts.available_quarters(t, lead_metric) if q == period}
            if period == "Q4":  # derivable as FY - 9M YTD for every reported fiscal year
                quarter_years |= set(facts.available_years(t, lead_metric))
            ys = sorted(quarter_years)[-(ents.relative_years or default_n) :]
            if ys:
                notes.append(f"No fiscal year specified for {t}; using {period} FY{ys[-1]}")
        else:
            n = ents.relative_years or default_n
            ys = facts.latest_years(t, n, lead_metric)
            if ys and not ents.relative_years and analysis.intent not in ("narrative", "risk_change", "conflict_check"):
                notes.append(
                    f"No fiscal year specified for {t}; using latest available FY{ys[-1]}"
                    if len(ys) == 1
                    else f"Using {t}'s latest {len(ys)} fiscal years: FY{ys[0]}-FY{ys[-1]}"
                )
        years[t] = ys
        fy_set = set(ys)
        if growth:
            fy_set |= {y - 1 for y in ys}
        fetch[t] = sorted(fy_set)
    return ResolvedScope(tickers, years, fetch, base, derived, growth, notes, periods)


def deterministic_plan(analysis: QueryAnalysis, scope: ResolvedScope, options: AgentOptions) -> list[PlannedStep]:
    steps: list[PlannedStep] = []
    intent = analysis.intent
    mode = options.retrieval_mode
    if intent in ("metric_lookup", "calculation", "comparison", "trend", "profitability_analysis"):
        for t in scope.tickers:
            for m in scope.base_metrics:
                if options.use_sql_tools:
                    steps.append(
                        PlannedStep(
                            "get_financial_metric",
                            {
                                "ticker": t,
                                "metric": m,
                                "fiscal_years": scope.fetch_years[t],
                                "fiscal_period": scope.period(t),
                                "policy": analysis.entities.value_policy,
                                "as_of": analysis.entities.as_of.isoformat() if analysis.entities.as_of else None,
                            },
                            f"{metric_label(m)} for {t}",
                            ("metric", t, m),
                        )
                    )
                else:
                    for fy in scope.fetch_years[t]:
                        steps.append(
                            PlannedStep(
                                "read_metric_from_documents",
                                {"ticker": t, "metric": m, "fiscal_year": fy, "mode": mode},
                                f"{metric_label(m)} FY{fy} for {t} from filing text",
                                ("docmetric", t, m, fy),
                            )
                        )
            if options.supporting_search:
                labels = ", ".join(metric_label(m) for m in (scope.derived_metrics or scope.base_metrics)[:3])
                steps.append(
                    PlannedStep(
                        "search_documents",
                        {
                            "query": f"{labels} drivers results of operations",
                            "tickers": [t],
                            "fiscal_years": scope.years.get(t) or None,
                            "section_keys": ["mdna"],
                            "k": 3,
                            "mode": mode,
                        },
                        f"Supporting MD&A context for {t}",
                        ("context", t),
                    )
                )
    elif intent == "narrative":
        ents = analysis.entities
        steps.append(
            PlannedStep(
                "search_documents",
                {
                    "query": analysis.retrieval_question or analysis.question,
                    "tickers": scope.tickers or None,
                    "fiscal_years": ents.fiscal_years or None,
                    "section_keys": ents.section_keys or None,
                    "k": 6,
                    "mode": mode,
                },
                "Find passages answering the question",
                ("narrative",),
            )
        )
    elif intent == "risk_change":
        for t in scope.tickers:
            ys = sorted(analysis.entities.fiscal_years)
            old: int | None
            new: int | None
            if len(ys) >= 2:
                old, new = ys[0], ys[-1]
            else:
                avail = scope.years.get(t) or []
                new = ys[-1] if ys else (avail[-1] if avail else None)
                old = new - 1 if new else None
            if new is None:
                continue
            steps.append(
                PlannedStep(
                    "compare_risk_factors",
                    {"ticker": t, "fiscal_year_old": old, "fiscal_year_new": new},
                    f"Diff risk factors FY{old} vs FY{new} for {t}",
                    ("riskdiff", t),
                )
            )
    elif intent == "conflict_check":
        for t in scope.tickers:
            if options.use_sql_tools:
                steps.append(
                    PlannedStep(
                        "detect_fact_conflicts",
                        {"ticker": t, "metrics": scope.base_metrics or None},
                        f"Find restated or conflicting values for {t}",
                        ("conflicts", t),
                    )
                )
            steps.append(
                PlannedStep(
                    "search_documents",
                    {"query": "revised restated prior period amounts reclassification", "tickers": [t], "k": 4, "mode": mode},
                    f"Find restatement disclosures for {t}",
                    ("context", t),
                )
            )
    return steps


# ----------------------------------------------------------------------------- LLM planner
class LLMPlanStep(BaseModel):
    tool: str
    args_json: str = Field(description="JSON object with the tool arguments")
    purpose: str


class LLMPlan(BaseModel):
    steps: list[LLMPlanStep]


PLANNER_SYSTEM = (
    "You are the planning component of a financial analysis agent over SEC filings. Decompose the user's question "
    "into tool calls. Rules: "
    "(1) For every company figure call get_financial_metric with the tickers, base_metrics and fetch_years from "
    "resolved_scope, and set fiscal_period exactly as given in resolved_scope.periods (FY or Q1-Q4). "
    "(2) Margins, free cash flow and growth are computed automatically from those base metrics: fetch them and do "
    "not plan calculate steps. "
    "(3) Changes in risk disclosures: compare_risk_factors with both fiscal years. "
    "(4) Conflicting, restated or revised figures: detect_fact_conflicts. "
    "(5) read_metric_from_documents only as a fallback when structured data may be missing. "
    "(6) search_documents for narrative questions or supporting context. "
    "args_json must match the tool's args schema exactly; omit optional arguments you do not need. "
    "Only use the listed tools. Return at most 12 steps."
)


def _compact_args(schema: dict) -> dict:
    """Argument names, types, enums and descriptions from a JSON schema (prompt-sized)."""
    defs = schema.get("$defs", {})
    out: dict[str, Any] = {}
    required = set(schema.get("required", []))
    for name, spec in schema.get("properties", {}).items():
        if name == "mode":  # retrieval mode is fixed by the configuration being run
            continue
        spec = defs.get(spec["$ref"].split("/")[-1], spec) if "$ref" in spec else spec
        kinds = [o.get("type") for o in spec.get("anyOf", []) if o.get("type") != "null"] or [spec.get("type", "string")]
        info: dict[str, Any] = {"type": "|".join(k for k in kinds if k)}
        enum = spec.get("enum") or next((o.get("enum") for o in spec.get("anyOf", []) if o.get("enum")), None)
        if enum:
            info["enum"] = enum
        if spec.get("description"):
            info["description"] = spec["description"]
        if name in required:
            info["required"] = True
        out[name] = info
    return out


def clean_plan_args(tool: str, args: dict) -> dict:
    """Tolerate harmless variations in model-written arguments before strict validation."""
    cleaned = {k: v for k, v in args.items() if v is not None and k != "mode"}
    if tool == "get_financial_metric" and "fiscal_year" in cleaned and "fiscal_years" not in cleaned:
        fy = cleaned.pop("fiscal_year")
        cleaned["fiscal_years"] = fy if isinstance(fy, list) else [fy]
    if "metric" in cleaned and isinstance(cleaned["metric"], str):
        cleaned["metric"] = normalize_metric_key(cleaned["metric"]) or cleaned["metric"]
    return cleaned


def covers(proposed: PlannedStep, required: PlannedStep) -> bool:
    """Whether an LLM-proposed step already provides what a required deterministic step provides."""
    if proposed.tool != required.tool:
        return False
    p, r = proposed.args, required.args
    if str(p.get("ticker", "")).upper() != str(r.get("ticker", "")).upper():
        return required.tool == "search_documents" and bool(set(p.get("tickers") or []) & set(r.get("tickers") or []))
    if required.tool == "get_financial_metric":
        return (
            p.get("metric") == r.get("metric")
            and set(r.get("fiscal_years") or []) <= set(p.get("fiscal_years") or [])
            and p.get("fiscal_period", "FY") == r.get("fiscal_period", "FY")
        )
    if required.tool == "compare_risk_factors":
        return (p.get("fiscal_year_old"), p.get("fiscal_year_new")) == (r.get("fiscal_year_old"), r.get("fiscal_year_new"))
    return True


def llm_plan(
    llm: Any, analysis: QueryAnalysis, scope: ResolvedScope, tool_catalog: list[dict], budget_usd: float | None
) -> tuple[list[PlannedStep], Any]:
    prompt = json.dumps(
        {
            "question": analysis.question,
            "intent": analysis.intent,
            "resolved_scope": {
                "tickers": scope.tickers,
                "years": scope.years,
                "fetch_years": scope.fetch_years,
                "base_metrics": scope.base_metrics,
                "derived_metrics": scope.derived_metrics,
                "growth_metrics": scope.growth_metrics,
                "periods": scope.periods,
            },
            "tools": [
                {"name": t["name"], "description": t["description"], "args": _compact_args(t["args_schema"])}
                for t in tool_catalog
            ],
        },
        default=str,
    )
    plan, usage = llm.complete_json(system=PLANNER_SYSTEM, prompt=prompt, schema=LLMPlan, max_tokens=4000, budget_usd=budget_usd)
    steps = []
    for s in plan.steps[:12]:
        try:
            args = json.loads(s.args_json)
        except json.JSONDecodeError:
            continue
        if isinstance(args, dict):
            steps.append(PlannedStep(s.tool, clean_plan_args(s.tool, args), s.purpose))
    return steps, usage
