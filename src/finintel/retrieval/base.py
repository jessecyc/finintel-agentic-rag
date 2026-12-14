"""Shared retrieval types: filters, scored results, trace records, chunk corpus."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from finintel.storage.repository import ChunkRecord, Repository


@dataclass
class RetrievalFilters:
    tickers: list[str] | None = None
    fiscal_years: list[int] | None = None
    form_types: list[str] | None = None
    section_keys: list[str] | None = None
    accessions: list[str] | None = None

    def matches(self, c: ChunkRecord) -> bool:
        if self.tickers and c.ticker not in self.tickers:
            return False
        if self.fiscal_years and c.fiscal_year not in self.fiscal_years:
            return False
        if self.form_types and c.form not in self.form_types:
            return False
        if self.section_keys and c.section_key not in self.section_keys:
            return False
        return not (self.accessions and c.accession not in self.accessions)

    def is_empty(self) -> bool:
        return not any([self.tickers, self.fiscal_years, self.form_types, self.section_keys, self.accessions])

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v}


@dataclass
class ScoredChunk:
    chunk: ChunkRecord
    score: float
    stage_scores: dict[str, float] = field(default_factory=dict)
    stage_ranks: dict[str, int] = field(default_factory=dict)

    def to_dict(self, max_chars: int | None = None) -> dict:
        text = self.chunk.text if max_chars is None else self.chunk.text[:max_chars]
        return {
            "chunk_id": self.chunk.id,
            "ticker": self.chunk.ticker,
            "form": self.chunk.form,
            "fiscal_year": self.chunk.fiscal_year,
            "section": self.chunk.section_title,
            "section_key": self.chunk.section_key,
            "accession": self.chunk.accession,
            "source_url": self.chunk.source_url,
            "score": round(self.score, 6),
            "stage_scores": {k: round(v, 6) for k, v in self.stage_scores.items()},
            "stage_ranks": self.stage_ranks,
            "injection_flags": self.chunk.injection_flags or [],
            "text": text,
        }


@dataclass
class StageTrace:
    stage: str
    detail: dict
    latency_ms: float
    top_ids: list[str] = field(default_factory=list)


class Timer:
    def __enter__(self) -> Timer:
        self.start = time.perf_counter()
        return self

    def __exit__(self, *exc: object) -> None:
        self.ms = (time.perf_counter() - self.start) * 1000


class ChunkCorpus:
    """In-memory view of all chunks; shared by BM25 and NumPy dense search."""

    def __init__(self, chunks: list[ChunkRecord]):
        self.chunks = chunks
        self.by_id = {c.id: c for c in chunks}
        self.index_of = {c.id: i for i, c in enumerate(chunks)}

    @classmethod
    def from_repository(cls, repo: Repository) -> ChunkCorpus:
        return cls(repo.load_chunks())

    def __len__(self) -> int:
        return len(self.chunks)

    def mask(self, filters: RetrievalFilters | None) -> list[int]:
        if filters is None or filters.is_empty():
            return list(range(len(self.chunks)))
        return [i for i, c in enumerate(self.chunks) if filters.matches(c)]
