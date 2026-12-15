"""FastAPI service.

Endpoints
---------
GET  /health                 liveness
GET  /ready                  readiness (DB reachable, index loaded)
GET  /v1/companies           ingested companies
GET  /v1/filings             ingested filings (?ticker=)
GET  /v1/metrics/{ticker}    metric time series (?metric=revenue&years=2022,2023&policy=latest)
POST /v1/search              retrieval only, with stage trace
POST /v1/query               full answer (agent or a baseline RAG system)
GET  /v1/config              available systems / retrieval modes / models

Cross-cutting: request IDs (``X-Request-ID``), structured access logs, per-client rate
limiting, response caching, and a uniform error contract from ``finintel.errors``.
"""

from __future__ import annotations

import hmac
import json
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from finintel import __version__
from finintel.agent.planner import AgentOptions
from finintel.agent.schemas import AnswerResponse
from finintel.cache import cache_key, make_cache, make_rate_limiter
from finintel.config import Settings, get_settings
from finintel.errors import FinIntelError, NotFoundError, ValidationError, classify_exception
from finintel.evaluation.systems import SYSTEMS, AgentSystem, build_system
from finintel.llm.providers import get_llm
from finintel.logging_utils import configure_logging, get_logger, new_request_id, request_id_var
from finintel.observability import setup_tracing, span
from finintel.retrieval.base import RetrievalFilters
from finintel.retrieval.pipeline import MODES
from finintel.runtime import Runtime, build_runtime

log = get_logger("finintel.api")


class QueryRequest(BaseModel):
    question: str = Field(min_length=3, max_length=4000)
    system: str = Field(default="agent", description=f"One of {list(SYSTEMS)}")
    tickers: list[str] | None = None
    fiscal_years: list[int] | None = None
    form_types: list[str] | None = None
    retrieval_mode: Literal["dense", "bm25", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    use_sql_tools: bool = True
    use_calculator: bool = True
    verify_citations: bool = True
    llm_provider: Literal["mock", "anthropic"] | None = None
    llm_model: str | None = None
    use_cache: bool = True
    conversation_id: str | None = Field(
        default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]+$", description="Enables follow-up questions (agent only)"
    )


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=2000)
    mode: Literal["dense", "bm25", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    tickers: list[str] | None = None
    fiscal_years: list[int] | None = None
    form_types: list[str] | None = None
    section_keys: list[str] | None = None
    k: int = Field(default=8, ge=1, le=50)


def create_app(settings: Settings | None = None, runtime: Runtime | None = None, redis_client: Any = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    setup_tracing(settings)
    state: dict[str, Any] = {"runtime": runtime}
    cache = make_cache(settings, redis_client)
    limiter = make_rate_limiter(settings, redis_client)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # type: ignore[no-untyped-def]
        if state["runtime"] is None:
            state["runtime"] = build_runtime(settings)
        log.info("api_ready", extra={"chunks": len(state["runtime"].retrieval.corpus)})
        yield

    app = FastAPI(title="FinIntel API", version=__version__, lifespan=lifespan)

    def rt() -> Runtime:
        if state["runtime"] is None:
            state["runtime"] = build_runtime(settings)
        return state["runtime"]

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get("x-request-id") or new_request_id()
        token = request_id_var.set(rid)
        started = time.perf_counter()
        try:
            if request.url.path.startswith("/v1/") and settings.api_keys:
                supplied = request.headers.get("x-api-key", "")
                if not any(hmac.compare_digest(supplied, k) for k in settings.api_keys):
                    resp = JSONResponse(
                        {
                            "error": {
                                "category": "security",
                                "code": "unauthorized",
                                "message": "Missing or invalid API key",
                                "retryable": False,
                            },
                            "request_id": rid,
                        },
                        status_code=401,
                    )
                    resp.headers["X-Request-ID"] = rid
                    return resp
            if request.url.path.startswith("/v1/"):
                client = request.headers.get("x-api-client") or (request.client.host if request.client else "anon")
                allowed, retry_after = limiter.allow(client)
                if not allowed:
                    resp = JSONResponse(
                        {
                            "error": {
                                "category": "rate_limited",
                                "code": "rate_limited",
                                "message": "Too many requests",
                                "retryable": True,
                            },
                            "request_id": rid,
                        },
                        status_code=429,
                        headers={"Retry-After": str(retry_after)},
                    )
                    resp.headers["X-Request-ID"] = rid
                    return resp
            with span(f"http {request.method} {request.url.path}", {"http.request_id": rid}):
                response = await call_next(request)
            response.headers["X-Request-ID"] = rid
            log.info(
                "http_request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                },
            )
            return response
        finally:
            request_id_var.reset(token)

    @app.exception_handler(FinIntelError)
    async def finintel_error(request: Request, exc: FinIntelError):  # type: ignore[no-untyped-def]
        info = classify_exception(exc)
        return JSONResponse({"error": info.to_dict(), "request_id": request_id_var.get()}, status_code=info.http_status)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # type: ignore[no-untyped-def]
        log.exception("unhandled_error")
        info = classify_exception(exc)
        return JSONResponse({"error": info.to_dict(), "request_id": request_id_var.get()}, status_code=info.http_status)

    # ------------------------------------------------------------------ routes
    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/ready")
    def ready() -> JSONResponse:
        try:
            stats = rt().repo.stats()
            ok = stats["chunks"] > 0 or stats["financial_facts"] > 0
            return JSONResponse({"ready": ok, "stats": stats}, status_code=200 if ok else 503)
        except Exception as exc:  # DB unavailable
            return JSONResponse({"ready": False, "error": classify_exception(exc).to_dict()}, status_code=503)

    @app.get("/v1/config")
    def config() -> dict:
        return {
            "systems": list(SYSTEMS),
            "retrieval_modes": list(MODES),
            "llm_providers": ["mock"] + (["anthropic"] if settings.allow_paid_apis else []),
            "default_llm_provider": settings.llm_provider,
            "default_model": settings.llm_model,
            "embedding_model": rt().retrieval.embedder.name,
            "reranker": settings.reranker_provider,
            "paid_apis_enabled": settings.allow_paid_apis,
            "max_cost_usd_per_query": settings.max_cost_usd_per_query,
        }

    @app.get("/v1/companies")
    def companies() -> list[dict]:
        return rt().repo.list_companies()

    @app.get("/v1/filings")
    def filings(ticker: str | None = None) -> list[dict]:
        rows = rt().repo.list_filings(ticker)
        return [
            {
                k: (str(v) if v is not None and not isinstance(v, (int, float, bool)) else v)
                for k, v in r.items()
                if k not in ("error",)
            }
            for r in rows
        ]

    @app.get("/v1/metrics/{ticker}")
    def metric_series(
        ticker: str,
        metric: str = "revenue",
        years: str | None = Query(default=None),
        policy: Literal["latest", "original"] = "latest",
    ) -> dict:
        if rt().repo.company_by_ticker(ticker) is None:
            raise NotFoundError(f"company {ticker} not ingested")
        fys = [int(y) for y in years.split(",")] if years else None
        from finintel.financial.metrics import BASE_METRICS, DERIVED_METRICS

        if metric in BASE_METRICS:
            return rt().facts.get_metric(ticker.upper(), metric, fys, policy=policy).to_dict()
        if metric in DERIVED_METRICS:
            fys = fys or rt().facts.latest_years(ticker.upper(), 5)
            out = []
            for fy in fys:
                try:
                    out.append(rt().facts.compute_derived(ticker.upper(), metric, fy, policy=policy).to_dict())
                except FinIntelError:
                    continue
            return {"ticker": ticker.upper(), "metric": metric, "values": out}
        raise ValidationError(f"unknown metric {metric}")

    @app.post("/v1/search")
    def search(req: SearchRequest) -> dict:
        filters = RetrievalFilters(
            tickers=[t.upper() for t in req.tickers] if req.tickers else None,
            fiscal_years=req.fiscal_years,
            form_types=req.form_types,
            section_keys=req.section_keys,
        )
        res = rt().retrieval.search(req.query, mode=req.mode, filters=filters, k=req.k, infer_filters=filters.is_empty())
        return res.to_dict(max_chars=1500)

    @app.post("/v1/query", response_model=AnswerResponse)
    def query(req: QueryRequest) -> AnswerResponse:
        if len(req.question) > settings.max_question_chars:
            raise ValidationError(f"question longer than {settings.max_question_chars} characters")
        if req.system not in SYSTEMS:
            raise ValidationError(f"unknown system {req.system}; expected one of {list(SYSTEMS)}")
        key = cache_key("query", req.model_dump(exclude={"use_cache"}), rt().repo.stats()["chunks"])
        use_cache = req.use_cache and req.conversation_id is None
        if use_cache:
            hit = cache.get(key)
            if hit:
                resp = AnswerResponse.model_validate(hit)
                resp.request_id = request_id_var.get()
                resp.config = {**resp.config, "cache": "hit"}
                return resp
        llm = get_llm(settings, req.llm_provider, req.llm_model) if req.llm_provider else rt().llm
        options = AgentOptions(
            use_sql_tools=req.use_sql_tools,
            use_calculator=req.use_calculator,
            verify_citations=req.verify_citations,
            retrieval_mode=req.retrieval_mode,
        )
        system = build_system(req.system, rt(), llm=llm, options=options)
        question = req.question
        if req.tickers and req.system == "agent":
            # Explicit UI filters are appended as structured hints rather than trusting free text.
            question = f"{question} (companies: {', '.join(t.upper() for t in req.tickers)})"
        filters = RetrievalFilters(
            tickers=[t.upper() for t in req.tickers] if req.tickers else None,
            fiscal_years=req.fiscal_years,
            form_types=req.form_types,
        )
        if isinstance(system, AgentSystem):
            resp = system.answer(question, filters=filters, conversation_id=req.conversation_id)
        else:
            resp = system.answer(question, filters=filters)
        resp.question = req.question
        resp.request_id = request_id_var.get()
        if use_cache and not resp.abstained:
            cache.set(key, resp.model_dump(mode="json"), settings.cache_ttl_seconds)
        return resp

    @app.post("/v1/query/stream")
    def query_stream(req: QueryRequest) -> StreamingResponse:
        """Server-sent events: one ``node`` event per agent step, then the final ``answer``."""
        if req.system != "agent":
            raise ValidationError("streaming is available for the agent system only")
        llm = get_llm(settings, req.llm_provider, req.llm_model) if req.llm_provider else rt().llm
        options = AgentOptions(
            use_sql_tools=req.use_sql_tools,
            use_calculator=req.use_calculator,
            verify_citations=req.verify_citations,
            retrieval_mode=req.retrieval_mode,
        )
        system = AgentSystem(rt(), llm, options)
        rid = request_id_var.get()

        def events():  # type: ignore[no-untyped-def]
            try:
                for event in system.stream(req.question, conversation_id=req.conversation_id):
                    if event["type"] == "answer":
                        resp = event["response"]
                        resp.request_id = rid
                        yield f"event: answer\ndata: {resp.model_dump_json()}\n\n"
                    else:
                        yield f"event: node\ndata: {json.dumps(event, default=str)}\n\n"
            except Exception as exc:  # report, do not drop the connection silently
                yield f"event: error\ndata: {json.dumps({'error': classify_exception(exc).to_dict()})}\n\n"

        return StreamingResponse(events(), media_type="text/event-stream", headers={"X-Request-ID": rid or ""})

    return app


def app_factory() -> FastAPI:
    """Entry point for ``uvicorn finintel.api.app:app_factory --factory``."""
    return create_app()
