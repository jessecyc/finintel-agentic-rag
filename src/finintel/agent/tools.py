"""Agent tools: typed arguments, bounded execution, retries and timeouts.

Tools are the only way the agent touches data. Each has a Pydantic argument model, so an
LLM-proposed call is validated before execution, and every execution is recorded.
"""

from __future__ import annotations

import concurrent.futures as cf
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field
from pydantic import ValidationError as PydanticValidationError

from finintel.agent.sql_guard import execute_readonly, validate_sql
from finintel.analysis import ExtractiveReader, diff_section
from finintel.config import Settings
from finintel.errors import FinIntelError, OperationTimeout, ValidationError, classify_exception
from finintel.financial.calculator import evaluate
from finintel.financial.facts_service import FactsService
from finintel.financial.metrics import BASE_METRICS
from finintel.observability import span
from finintel.retrieval.base import RetrievalFilters
from finintel.retrieval.pipeline import RetrievalService
from finintel.storage.repository import Repository


# ----------------------------------------------------------------------------- arg models
class GetMetricArgs(BaseModel):
    ticker: str = Field(description="Company ticker, e.g. NVDA")
    metric: str = Field(description=f"One of: {', '.join(BASE_METRICS)}")
    fiscal_years: list[int] = Field(description="Fiscal years to fetch")
    fiscal_period: Literal["FY", "Q1", "Q2", "Q3", "Q4"] = Field(default="FY", description="FY or a fiscal quarter")
    policy: Literal["latest", "original", "as_of"] = "latest"
    as_of: date | None = None


class CalculateArgs(BaseModel):
    expression: str = Field(description="Arithmetic expression over variable names, e.g. 'a / b - 1'")
    variables: dict[str, float | str] = Field(description="Variable name -> numeric value")
    label: str = ""
    citations: dict[str, str] = Field(default_factory=dict, description="variable -> citation id of its source")


class SearchArgs(BaseModel):
    query: str
    tickers: list[str] | None = None
    fiscal_years: list[int] | None = None
    section_keys: list[str] | None = None
    k: int = Field(default=5, ge=1, le=20)
    mode: Literal["dense", "bm25", "hybrid", "hybrid_rerank"] = "hybrid_rerank"


class ReadMetricArgs(BaseModel):
    ticker: str
    metric: str
    fiscal_year: int
    k: int = Field(default=8, ge=1, le=20)
    mode: Literal["dense", "bm25", "hybrid", "hybrid_rerank"] = "hybrid_rerank"


class SQLArgs(BaseModel):
    sql: str = Field(description="A single SELECT over v_companies, v_filings or v_financial_facts with :named params")
    params: dict[str, str | int | float] = Field(default_factory=dict)


class RiskDiffArgs(BaseModel):
    ticker: str
    fiscal_year_old: int
    fiscal_year_new: int
    section_key: str = "risk_factors"


class ConflictArgs(BaseModel):
    ticker: str
    metrics: list[str] | None = None


@dataclass
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    fn: Callable[[Any], dict]
    category: Literal["structured", "retrieval", "calculator", "analysis"]


@dataclass
class ToolResult:
    ok: bool
    data: dict = field(default_factory=dict)
    error: str | None = None
    attempts: int = 1
    latency_ms: float = 0.0


class ToolRegistry:
    def __init__(
        self,
        settings: Settings,
        repo: Repository,
        retrieval: RetrievalService,
        facts: FactsService,
        readonly_engine: Any | None = None,
    ):
        self.settings = settings
        self.repo = repo
        self.retrieval = retrieval
        self.facts = facts
        self.readonly_engine = readonly_engine
        self.reader = ExtractiveReader()
        self.specs: dict[str, ToolSpec] = {}
        self._register()

    # ------------------------------------------------------------------ implementations
    def _get_metric(self, a: GetMetricArgs) -> dict:
        series = self.facts.get_metric(
            a.ticker.upper(), a.metric, a.fiscal_years, policy=a.policy, as_of=a.as_of, fiscal_period=a.fiscal_period
        )
        return {"series": series}

    def _calculate(self, a: CalculateArgs) -> dict:
        calc = evaluate(a.expression, a.variables)
        return {"label": a.label, **calc.to_dict(), "citations": a.citations}

    def _search(self, a: SearchArgs) -> dict:
        filters = RetrievalFilters(
            tickers=[t.upper() for t in a.tickers] if a.tickers else None,
            fiscal_years=a.fiscal_years,
            section_keys=a.section_keys,
        )
        res = self.retrieval.search(a.query, mode=a.mode, filters=filters, k=a.k, infer_filters=filters.is_empty())
        return {"result": res}

    def _read_metric(self, a: ReadMetricArgs) -> dict:
        from finintel.financial.metrics import DERIVED_METRICS
        from finintel.nlu import QueryEntities, rewrite_for_retrieval

        metric_label = BASE_METRICS.get(a.metric) or DERIVED_METRICS.get(a.metric.removesuffix("_growth"))
        label = metric_label.label if metric_label else a.metric
        query = rewrite_for_retrieval(
            f"{label} fiscal year {a.fiscal_year}", QueryEntities(metrics=[a.metric], fiscal_years=[a.fiscal_year])
        )
        # A fiscal year's figures are reported in that year's 10-K and the following ones.
        filters = RetrievalFilters(tickers=[a.ticker.upper()], fiscal_years=[a.fiscal_year, a.fiscal_year + 1])
        res = self.retrieval.search(query, mode=a.mode, filters=filters, k=a.k, infer_filters=False)
        found = self.reader.read(res.results, a.metric, a.fiscal_year)
        return {"result": res, "extracted": found}

    def _sql(self, a: SQLArgs) -> dict:
        if self.readonly_engine is None:
            raise ValidationError("SQL tool is not configured with a read-only engine")
        dialect = "postgres" if self.readonly_engine.dialect.name == "postgresql" else "sqlite"
        validated = validate_sql(a.sql, a.params, dialect=dialect, max_rows=self.settings.sql_max_rows)
        out = execute_readonly(self.readonly_engine, validated)
        out["sql"] = validated.sql
        return out

    def _risk_diff(self, a: RiskDiffArgs) -> dict:
        old = self.repo.find_annual_filing(a.ticker, a.fiscal_year_old)
        new = self.repo.find_annual_filing(a.ticker, a.fiscal_year_new)
        if not old or not new:
            missing = [str(y) for y, f in ((a.fiscal_year_old, old), (a.fiscal_year_new, new)) if not f]
            raise ValidationError(f"10-K for FY{', FY'.join(missing)} not ingested for {a.ticker}", code="not_ingested")
        old_text = self.repo.get_section_text(old["accession"], a.section_key)
        new_text = self.repo.get_section_text(new["accession"], a.section_key)
        if not old_text or not new_text:
            raise ValidationError(f"section {a.section_key} not found in one of the filings", code="section_missing")
        diff = diff_section(old_text, new_text)
        diff.update(
            {
                "ticker": a.ticker.upper(),
                "old": {k: str(old[k]) for k in ("accession", "fiscal_year", "source_url")},
                "new": {k: str(new[k]) for k in ("accession", "fiscal_year", "source_url")},
            }
        )
        return diff

    def _conflicts(self, a: ConflictArgs) -> dict:
        metrics = a.metrics or ["revenue", "net_income", "operating_income", "gross_profit", "cost_of_revenue"]
        concepts = [c for m in metrics if m in BASE_METRICS for c in BASE_METRICS[m].concepts]
        periods = self.repo.restated_periods(a.ticker, concepts)
        details = []
        for p in periods[:20]:
            obs = [
                f
                for f in self.repo.query_facts(
                    ticker=a.ticker, concepts=[p["concept"]], period_kinds=("annual", "instant", "quarterly")
                )
                if f.period_end == p["period_end"] and f.period_start == p["period_start"] and f.unit == p["unit"]
            ]
            details.append(
                {
                    "concept": p["concept"],
                    "unit": p["unit"],
                    "fiscal_year": obs[0].fiscal_year if obs else None,
                    "period_start": str(p["period_start"]) if p["period_start"] else None,
                    "period_end": str(p["period_end"]),
                    "observations": [
                        {
                            "fact_id": o.id,
                            "value": str(o.value),
                            "accession": o.accession,
                            "form": o.form,
                            "filed_date": str(o.filed_date),
                        }
                        for o in sorted(obs, key=lambda x: x.filed_date)
                    ],
                }
            )
        return {"ticker": a.ticker.upper(), "conflicts": details, "count": len(periods)}

    def _register(self) -> None:
        for spec in [
            ToolSpec(
                "get_financial_metric",
                "Fetch reported annual values of a standardized metric from XBRL facts "
                "(structured SQL, bound parameters). Returns values with accession numbers.",
                GetMetricArgs,
                self._get_metric,
                "structured",
            ),
            ToolSpec(
                "run_sql",
                "Run one read-only SELECT over v_companies, v_filings, v_financial_facts with :named "
                "bound parameters. Use for rankings or ad-hoc screens.",
                SQLArgs,
                self._sql,
                "structured",
            ),
            ToolSpec(
                "calculate",
                "Deterministic Decimal calculator. Never do arithmetic yourself; pass an expression and named variables.",
                CalculateArgs,
                self._calculate,
                "calculator",
            ),
            ToolSpec(
                "search_documents",
                "Hybrid search over SEC filing text with metadata filters.",
                SearchArgs,
                self._search,
                "retrieval",
            ),
            ToolSpec(
                "read_metric_from_documents",
                "Retrieve filing passages and extract a reported value for a metric "
                "and fiscal year from tables or prose (fallback when structured data is missing).",
                ReadMetricArgs,
                self._read_metric,
                "retrieval",
            ),
            ToolSpec(
                "compare_risk_factors",
                "Diff a section (default Risk Factors) between two annual filings.",
                RiskDiffArgs,
                self._risk_diff,
                "analysis",
            ),
            ToolSpec(
                "detect_fact_conflicts",
                "Find periods where filings report different values for the same concept (restatements / revisions).",
                ConflictArgs,
                self._conflicts,
                "structured",
            ),
        ]:
            self.specs[spec.name] = spec

    # ------------------------------------------------------------------ execution
    def describe(self, allowed: set[str] | None = None) -> list[dict]:
        return [
            {"name": s.name, "description": s.description, "args_schema": s.args_model.model_json_schema()}
            for s in self.specs.values()
            if allowed is None or s.name in allowed
        ]

    def validate(self, tool: str, args: dict, allowed: set[str] | None = None) -> BaseModel:
        if tool not in self.specs or (allowed is not None and tool not in allowed):
            raise ValidationError(f"tool '{tool}' is not available", code="tool_not_allowed")
        try:
            return self.specs[tool].args_model.model_validate(args)
        except PydanticValidationError as exc:
            raise ValidationError(f"invalid arguments for {tool}: {exc.errors()[:2]}", code="bad_tool_args") from exc

    def execute(
        self,
        tool: str,
        args: dict,
        *,
        allowed: set[str] | None = None,
        timeout_s: float | None = None,
        max_retries: int | None = None,
    ) -> ToolResult:
        timeout_s = timeout_s or self.settings.tool_timeout_seconds
        max_retries = self.settings.tool_max_retries if max_retries is None else max_retries
        started = time.perf_counter()
        try:
            parsed = self.validate(tool, args, allowed)
        except FinIntelError as exc:
            return ToolResult(False, error=classify_exception(exc).message, latency_ms=0.0)
        attempts = 0
        last_error = "unknown error"
        with span(f"tool.{tool}", {"tool.name": tool}):
            while attempts <= max_retries:
                attempts += 1
                pool = cf.ThreadPoolExecutor(max_workers=1)
                future = pool.submit(self.specs[tool].fn, parsed)
                try:
                    data = future.result(timeout=timeout_s)
                    pool.shutdown(wait=False)
                    return ToolResult(True, data, None, attempts, (time.perf_counter() - started) * 1000)
                except cf.TimeoutError:
                    pool.shutdown(wait=False, cancel_futures=True)
                    info = classify_exception(OperationTimeout(f"{tool} exceeded {timeout_s}s"))
                except Exception as exc:  # classified below; never crash the agent loop
                    pool.shutdown(wait=False)
                    info = classify_exception(exc)
                last_error = info.message
                if not info.retryable:
                    break
        return ToolResult(False, error=last_error, attempts=attempts, latency_ms=(time.perf_counter() - started) * 1000)
