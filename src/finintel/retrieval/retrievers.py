"""BM25, dense, hybrid (RRF) retrievers and rerankers.

Each retriever is independently usable so it can be benchmarked in isolation.
"""

from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from typing import Protocol

import numpy as np
from sqlalchemy import Float, and_, bindparam, cast, select

from finintel.embeddings.providers import Embedder
from finintel.processing.text import lexical_tokens
from finintel.retrieval.base import ChunkCorpus, RetrievalFilters, ScoredChunk
from finintel.storage import db
from finintel.storage.repository import Repository


class Retriever(Protocol):
    name: str

    def search(self, query: str, filters: RetrievalFilters | None, k: int) -> list[ScoredChunk]: ...


# --------------------------------------------------------------------------- BM25
class BM25Retriever:
    """Okapi BM25 over contextual chunk text with an inverted index.

    k1 controls term-frequency saturation, b controls length normalization. Financial
    numbers are tokens too ("60,922" -> "60922"), which matters for exact-figure queries.
    """

    name = "bm25"

    def __init__(self, corpus: ChunkCorpus, k1: float = 1.5, b: float = 0.75):
        self.corpus = corpus
        self.k1 = k1
        self.b = b
        self.doc_len: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for i, c in enumerate(corpus.chunks):
            toks = lexical_tokens(c.indexed_text)
            self.doc_len.append(len(toks))
            for term, tf in Counter(toks).items():
                self.postings[term].append((i, tf))
        self.n_docs = len(corpus.chunks)
        self.avgdl = (sum(self.doc_len) / self.n_docs) if self.n_docs else 0.0
        self.idf = {t: math.log(1 + (self.n_docs - len(p) + 0.5) / (len(p) + 0.5)) for t, p in self.postings.items()}

    def scores(self, query: str, allowed: set[int] | None = None) -> dict[int, float]:
        scores: dict[int, float] = defaultdict(float)
        for term, qtf in Counter(lexical_tokens(query)).items():
            if term not in self.postings:
                continue
            idf = self.idf[term]
            for doc, tf in self.postings[term]:
                if allowed is not None and doc not in allowed:
                    continue
                dl = self.doc_len[doc]
                denom = tf + self.k1 * (1 - self.b + self.b * dl / (self.avgdl or 1))
                scores[doc] += idf * (tf * (self.k1 + 1)) / denom * (1 + 0.1 * (qtf - 1))
        return scores

    def search(self, query: str, filters: RetrievalFilters | None, k: int) -> list[ScoredChunk]:
        allowed = None if filters is None or filters.is_empty() else set(self.corpus.mask(filters))
        scores = self.scores(query, allowed)
        top = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
        return [ScoredChunk(self.corpus.chunks[i], s, {"bm25": s}, {"bm25": r + 1}) for r, (i, s) in enumerate(top)]


# --------------------------------------------------------------------------- dense
class NumpyDenseRetriever:
    """Exact cosine search over in-memory normalized embeddings (SQLite backend)."""

    name = "dense"

    def __init__(self, corpus: ChunkCorpus, embedder: Embedder, repo: Repository):
        self.corpus = corpus
        self.embedder = embedder
        ids, mat = repo.load_embeddings(embedder.name)
        order = [(corpus.index_of[i], j) for j, i in enumerate(ids) if i in corpus.index_of]
        self.rows = np.array([o[0] for o in order], dtype=np.int64)
        self.matrix = mat[[o[1] for o in order]] if order else np.zeros((0, embedder.dim), dtype=np.float32)

    @property
    def coverage(self) -> float:
        return len(self.rows) / max(len(self.corpus), 1)

    def search(self, query: str, filters: RetrievalFilters | None, k: int) -> list[ScoredChunk]:
        if len(self.rows) == 0:
            return []
        q = self.embedder.embed_query(query)
        sims = self.matrix @ q
        if filters is not None and not filters.is_empty():
            allowed = set(self.corpus.mask(filters))
            keep = np.array([r in allowed for r in self.rows])
            sims = np.where(keep, sims, -np.inf)
        k_eff = min(k, int(np.isfinite(sims).sum()))
        if k_eff <= 0:
            return []
        idx = np.argpartition(-sims, k_eff - 1)[:k_eff]
        idx = idx[np.argsort(-sims[idx])]
        out = []
        for r, j in enumerate(idx):
            chunk = self.corpus.chunks[int(self.rows[j])]
            s = float(sims[j])
            out.append(ScoredChunk(chunk, s, {"dense": s}, {"dense": r + 1}))
        return out


class PgVectorRetriever:
    """Approximate cosine search in PostgreSQL with pgvector (HNSW) + SQL metadata filters."""

    name = "dense"

    def __init__(self, corpus: ChunkCorpus, embedder: Embedder, repo: Repository, ef_search: int = 100):
        self.corpus = corpus
        self.embedder = embedder
        self.repo = repo
        self.ef_search = ef_search

    def search(self, query: str, filters: RetrievalFilters | None, k: int) -> list[ScoredChunk]:
        from pgvector.sqlalchemy import Vector

        q = self.embedder.embed_query(query)
        emb = db.embedding_table()
        qvec = cast(bindparam("qvec", value=[float(x) for x in q], type_=Vector(self.embedder.dim)), Vector(self.embedder.dim))
        distance = emb.c.embedding.op("<=>", return_type=Float())(qvec)  # cosine distance (HNSW vector_cosine_ops)
        conds = [emb.c.model == self.embedder.name]
        if filters:
            if filters.tickers:
                conds.append(db.chunks.c.ticker.in_(filters.tickers))
            if filters.fiscal_years:
                conds.append(db.chunks.c.fiscal_year.in_(filters.fiscal_years))
            if filters.form_types:
                conds.append(db.chunks.c.form.in_(filters.form_types))
            if filters.section_keys:
                conds.append(db.chunks.c.section_key.in_(filters.section_keys))
            if filters.accessions:
                conds.append(db.chunks.c.accession.in_(filters.accessions))
        stmt = (
            select(emb.c.chunk_id, distance.label("distance"))
            .join(db.chunks, db.chunks.c.id == emb.c.chunk_id)
            .where(and_(*conds))
            .order_by(distance)
            .limit(k)
        )
        with self.repo.engine.begin() as conn:
            conn.exec_driver_sql(f"SET LOCAL hnsw.ef_search = {int(self.ef_search)}")
            # pgvector >= 0.8: keep scanning the HNSW graph when filters remove candidates.
            try:
                with conn.begin_nested():
                    conn.exec_driver_sql("SET LOCAL hnsw.iterative_scan = relaxed_order")
            except Exception:  # older pgvector: parameter unknown
                pass
            rows = conn.execute(stmt).all()
        out = []
        for r, row in enumerate(rows):
            chunk = self.corpus.by_id.get(row.chunk_id)
            if chunk is None:
                continue
            s = 1.0 - float(row.distance)
            out.append(ScoredChunk(chunk, s, {"dense": s}, {"dense": r + 1}))
        return out


# --------------------------------------------------------------------------- hybrid
def reciprocal_rank_fusion(result_lists: dict[str, list[ScoredChunk]], k: int, rrf_k: int = 60) -> list[ScoredChunk]:
    """RRF: score(d) = sum_r 1 / (rrf_k + rank_r(d)).

    Rank-based, so BM25 scores (unbounded) and cosine similarities (bounded) need no
    calibration. ``rrf_k`` dampens the advantage of top ranks (60 is the value from
    Cormack et al., 2009).
    """
    fused: dict[str, ScoredChunk] = {}
    for name, results in result_lists.items():
        for rank, sc in enumerate(results, start=1):
            entry = fused.get(sc.chunk.id)
            if entry is None:
                entry = ScoredChunk(sc.chunk, 0.0)
                fused[sc.chunk.id] = entry
            entry.score += 1.0 / (rrf_k + rank)
            entry.stage_scores.update(sc.stage_scores)
            entry.stage_ranks[name] = rank
    ranked = sorted(fused.values(), key=lambda s: (-s.score, s.chunk.id))[:k]
    for r, sc in enumerate(ranked, start=1):
        sc.stage_scores["rrf"] = sc.score
        sc.stage_ranks["rrf"] = r
    return ranked


class HybridRetriever:
    name = "hybrid"

    def __init__(self, retrievers: list[Retriever], rrf_k: int = 60, candidate_k: int = 40):
        self.retrievers = retrievers
        self.rrf_k = rrf_k
        self.candidate_k = candidate_k
        self.last_components: dict[str, list[ScoredChunk]] = {}

    def search(self, query: str, filters: RetrievalFilters | None, k: int) -> list[ScoredChunk]:
        lists = {r.name: r.search(query, filters, max(k, self.candidate_k)) for r in self.retrievers}
        self.last_components = lists
        return reciprocal_rank_fusion(lists, k, self.rrf_k)


# --------------------------------------------------------------------------- rerankers
class Reranker(Protocol):
    name: str

    def rerank(self, query: str, candidates: list[ScoredChunk], k: int) -> list[ScoredChunk]: ...


class LexicalReranker:
    """Cheap deterministic reranker: query-term coverage + phrase bigram bonus.

    Used in mock mode / CI. Unlike BM25 it rewards covering *all* query concepts in one
    chunk, which is what a cross-encoder mostly learns for keyword-heavy financial queries.
    """

    name = "lexical_rerank"

    def rerank(self, query: str, candidates: list[ScoredChunk], k: int) -> list[ScoredChunk]:
        q = lexical_tokens(query)
        qset = set(q)
        qbigrams = set(itertools.pairwise(q))
        scored = []
        for sc in candidates:
            toks = lexical_tokens(sc.chunk.indexed_text)
            tset = set(toks)
            coverage = len(qset & tset) / max(len(qset), 1)
            bigrams = set(itertools.pairwise(toks))
            phrase = len(qbigrams & bigrams) / max(len(qbigrams), 1)
            s = coverage + 0.5 * phrase + 0.05 * sc.score
            new = ScoredChunk(sc.chunk, s, dict(sc.stage_scores), dict(sc.stage_ranks))
            new.stage_scores["rerank"] = s
            scored.append(new)
        scored.sort(key=lambda x: (-x.score, x.chunk.id))
        for r, sc in enumerate(scored[:k], start=1):
            sc.stage_ranks["rerank"] = r
        return scored[:k]


class CrossEncoderReranker:
    """Cross-encoder (query, passage) relevance scoring, e.g. ms-marco-MiniLM-L-6-v2 on CPU."""

    name = "cross_encoder"

    def __init__(self, model: str, cache_dir: str | None = None, batch_size: int = 16):
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model = TextCrossEncoder(model_name=model, cache_dir=cache_dir)
        self.model_name = model
        self.batch_size = batch_size

    def rerank(self, query: str, candidates: list[ScoredChunk], k: int) -> list[ScoredChunk]:
        if not candidates:
            return []
        docs = [c.chunk.indexed_text for c in candidates]
        scores = list(self._model.rerank(query, docs, batch_size=self.batch_size))
        out = []
        for sc, s in zip(candidates, scores, strict=True):
            new = ScoredChunk(sc.chunk, float(s), dict(sc.stage_scores), dict(sc.stage_ranks))
            new.stage_scores["rerank"] = float(s)
            out.append(new)
        out.sort(key=lambda x: (-x.score, x.chunk.id))
        for r, sc in enumerate(out[:k], start=1):
            sc.stage_ranks["rerank"] = r
        return out[:k]
