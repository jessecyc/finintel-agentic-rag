"""Configurable retrieval pipeline with full trace.

modes: ``dense`` (B) | ``bm25`` (C) | ``hybrid`` (D) | ``hybrid_rerank`` (E)
stages: query rewrite -> candidate retrieval -> (RRF) -> (rerank) -> dedup -> top-k
"""

from __future__ import annotations

from dataclasses import dataclass, field

from finintel.config import Settings
from finintel.embeddings.providers import Embedder, get_embedder
from finintel.logging_utils import get_logger
from finintel.nlu import CompanyRegistry, extract_entities, rewrite_for_retrieval
from finintel.observability import span
from finintel.processing.text import jaccard, shingles
from finintel.retrieval.base import ChunkCorpus, RetrievalFilters, ScoredChunk, StageTrace, Timer
from finintel.retrieval.retrievers import (
    BM25Retriever,
    CrossEncoderReranker,
    HybridRetriever,
    LexicalReranker,
    NumpyDenseRetriever,
    PgVectorRetriever,
    Reranker,
    Retriever,
)
from finintel.storage.repository import Repository

log = get_logger(__name__)
MODES = ("dense", "bm25", "hybrid", "hybrid_rerank")


@dataclass
class RetrievalResult:
    query: str
    rewritten_query: str
    mode: str
    filters: RetrievalFilters
    results: list[ScoredChunk]
    trace: list[StageTrace] = field(default_factory=list)

    def to_dict(self, max_chars: int | None = 600) -> dict:
        return {
            "query": self.query,
            "rewritten_query": self.rewritten_query,
            "mode": self.mode,
            "filters": self.filters.to_dict(),
            "results": [r.to_dict(max_chars) for r in self.results],
            "trace": [t.__dict__ for t in self.trace],
        }


def dedupe(results: list[ScoredChunk], threshold: float) -> tuple[list[ScoredChunk], int]:
    """Drop near-duplicate chunks (5-gram shingle Jaccard >= threshold), keeping the best."""
    kept: list[tuple[ScoredChunk, set]] = []
    dropped = 0
    for sc in results:
        sh = shingles(sc.chunk.text)
        if any(jaccard(sh, other) >= threshold for _, other in kept):
            dropped += 1
            continue
        kept.append((sc, sh))
    return [k for k, _ in kept], dropped


class RetrievalService:
    """Owns the in-memory indexes; build once per process and reuse."""

    def __init__(
        self, settings: Settings, repo: Repository, *, embedder: Embedder | None = None, reranker: Reranker | None = None
    ):
        self.settings = settings
        self.repo = repo
        self.corpus = ChunkCorpus.from_repository(repo)
        self.embedder = embedder or get_embedder(settings)
        self.bm25 = BM25Retriever(self.corpus)
        if repo.dialect == "postgresql":
            self.dense: Retriever = PgVectorRetriever(self.corpus, self.embedder, repo)
        else:
            self.dense = NumpyDenseRetriever(self.corpus, self.embedder, repo)
        self._reranker = reranker
        self.registry = CompanyRegistry(repo.list_companies())

    @property
    def reranker(self) -> Reranker:
        if self._reranker is None:
            if self.settings.reranker_provider == "cross_encoder":
                cache = str(self.settings.model_cache_dir) if self.settings.model_cache_dir else None
                self._reranker = CrossEncoderReranker(self.settings.reranker_model, cache)
            else:
                self._reranker = LexicalReranker()
        return self._reranker

    def retriever_for(self, mode: str) -> Retriever:
        if mode == "dense":
            return self.dense
        if mode == "bm25":
            return self.bm25
        if mode in ("hybrid", "hybrid_rerank"):
            return HybridRetriever([self.bm25, self.dense], self.settings.rrf_k, self.settings.retrieval_candidate_k)
        raise ValueError(f"unknown retrieval mode {mode!r}; expected one of {MODES}")

    def search(
        self,
        query: str,
        *,
        mode: str = "hybrid_rerank",
        filters: RetrievalFilters | None = None,
        k: int | None = None,
        infer_filters: bool = True,
        rewrite: bool | None = None,
        dedup: bool = True,
    ) -> RetrievalResult:
        k = k or self.settings.retrieval_top_k
        rewrite = self.settings.query_rewrite if rewrite is None else rewrite
        filters = filters or RetrievalFilters()
        trace: list[StageTrace] = []
        with span("retrieval.search", {"retrieval.mode": mode, "retrieval.k": k}):
            with Timer() as t:
                ents = extract_entities(query, self.registry)
                rewritten = rewrite_for_retrieval(query, ents) if rewrite else query
                if infer_filters and filters.is_empty():
                    tickers = ents.tickers or (self.registry.tickers_for_sics(ents.sector_sics) if ents.sector_sics else None)
                    years = list(ents.fiscal_years)
                    if years and ents.metrics:
                        # A FY-t figure is also re-reported (possibly restated) as a comparative in the FY t+1 10-K.
                        years = sorted(set(years) | {y + 1 for y in years})
                    filters = RetrievalFilters(tickers=tickers or None, fiscal_years=years or None)
            trace.append(StageTrace("query_understanding", {"rewritten": rewritten, "filters": filters.to_dict()}, t.ms))

            retriever = self.retriever_for(mode)
            cand_k = self.settings.retrieval_candidate_k if mode == "hybrid_rerank" else max(k * 2, k)
            with Timer() as t:
                results = retriever.search(rewritten, filters, cand_k)
                # Filters can be too strict (e.g. fiscal year inferred from a date in the
                # question). Relax year filters once before giving up.
                if not results and filters.fiscal_years:
                    filters = RetrievalFilters(
                        tickers=filters.tickers, form_types=filters.form_types, section_keys=filters.section_keys
                    )
                    results = retriever.search(rewritten, filters, cand_k)
                    trace.append(StageTrace("relax_filters", {"filters": filters.to_dict()}, 0.0))
            detail: dict = {"retriever": retriever.name, "candidates": len(results)}
            if isinstance(retriever, HybridRetriever):
                detail["components"] = {n: [s.chunk.id for s in lst[:10]] for n, lst in retriever.last_components.items()}
            trace.append(StageTrace("retrieve", detail, t.ms, [r.chunk.id for r in results[:20]]))

            if mode == "hybrid_rerank" and results:
                with Timer() as t:
                    results = self.reranker.rerank(rewritten, results, max(k * 2, k))
                trace.append(StageTrace("rerank", {"reranker": self.reranker.name}, t.ms, [r.chunk.id for r in results]))

            if dedup and results:
                with Timer() as t:
                    results, dropped = dedupe(results, self.settings.dedup_threshold)
                trace.append(StageTrace("dedup", {"dropped": dropped, "threshold": self.settings.dedup_threshold}, t.ms))
            results = results[:k]
        return RetrievalResult(query, rewritten, mode, filters, results, trace)
