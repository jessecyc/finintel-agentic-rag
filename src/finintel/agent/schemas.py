"""Structured response contract shared by the agent, RAG baselines, API and UI.

The response separates four kinds of content, as required for auditability:
``facts`` (retrieved, cited values), ``calculations`` (deterministic results with formula
and inputs), ``interpretations`` (rule- or model-generated commentary, explicitly labelled)
and ``unavailable`` (what could not be answered and why).
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class Citation(BaseModel):
    id: str
    number: int
    kind: Literal["xbrl_fact", "document", "calculation", "sql"]
    ticker: str | None = None
    label: str
    accession: str | None = None
    form: str | None = None
    fiscal_year: int | None = None
    section: str | None = None
    source_url: str | None = None
    quote: str | None = None
    value: str | None = None
    concept: str | None = None
    period_end: str | None = None


class FactItem(BaseModel):
    citation_id: str
    ticker: str
    metric: str
    label: str
    fiscal_year: int
    value: float
    unit: str
    display: str
    concept: str | None = None
    source: Literal["xbrl", "document"] = "xbrl"
    restated: bool = False
    fiscal_period: str = "FY"


class CalculationItem(BaseModel):
    citation_id: str
    ticker: str
    metric: str
    label: str
    fiscal_year: int
    value: float
    unit: str
    display: str
    expression: str
    inputs: dict[str, str]
    input_citations: list[str]
    steps: list[str] = Field(default_factory=list)
    fiscal_period: str = "FY"


ClaimKind = Literal["fact", "calculation", "interpretation", "document"]


class Claim(BaseModel):
    text: str
    citation_ids: list[str]
    kind: ClaimKind = "fact"
    # Set when the claim reproduces filing text verbatim; the verifier then requires an exact
    # (whitespace-normalized) match in the cited source.
    quote: str | None = None


class ToolCallRecord(BaseModel):
    step: int
    tool: str
    args: dict[str, Any]
    status: Literal["ok", "error", "skipped"]
    latency_ms: float
    attempts: int = 1
    error: str | None = None
    summary: str | None = None


class TraceEvent(BaseModel):
    node: str
    latency_ms: float
    detail: dict[str, Any] = Field(default_factory=dict)


class Table(BaseModel):
    title: str
    columns: list[str]
    rows: list[list[str]]


class AnswerResponse(BaseModel):
    question: str
    system: str
    intent: str
    answer_markdown: str
    abstained: bool = False
    abstain_reason: str | None = None
    facts: list[FactItem] = Field(default_factory=list)
    calculations: list[CalculationItem] = Field(default_factory=list)
    interpretations: list[str] = Field(default_factory=list)
    unavailable: list[str] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    chart_series: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    trace: list[TraceEvent] = Field(default_factory=list)
    verification: dict[str, Any] = Field(default_factory=dict)
    usage: dict[str, Any] = Field(default_factory=dict)
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    estimated_context_tokens: int = 0
    request_id: str | None = None
    config: dict[str, Any] = Field(default_factory=dict)
