"""Data access layer. All SQL that touches base tables lives here and uses bound parameters."""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

import numpy as np
from sqlalchemy import and_, delete, func, insert, select, update
from sqlalchemy.engine import Engine

from finintel.storage import db


@dataclass
class ChunkRecord:
    id: str
    accession: str
    ticker: str
    company_name: str | None
    form: str
    fiscal_year: int | None
    fiscal_period: str | None
    filing_date: dt.date | None
    section_key: str
    section_title: str | None
    chunk_index: int
    context_header: str
    text: str
    token_count: int
    has_table: bool
    source_url: str | None
    injection_flags: list | None = None

    @property
    def indexed_text(self) -> str:
        """Text used for indexing/embedding: contextual header + body."""
        return f"{self.context_header}\n{self.text}"

    def to_dict(self) -> dict:
        d = self.__dict__.copy()
        d["filing_date"] = self.filing_date.isoformat() if self.filing_date else None
        return d


@dataclass
class FactRecord:
    id: int
    ticker: str
    taxonomy: str
    concept: str
    label: str | None
    unit: str
    value: Decimal
    period_start: dt.date | None
    period_end: dt.date
    period_kind: str
    fiscal_year: int
    fiscal_period: str
    accession: str
    form: str
    filed_date: dt.date
    is_amendment: bool


def _row_to_chunk(r) -> ChunkRecord:  # type: ignore[no-untyped-def]
    return ChunkRecord(
        id=r.id,
        accession=r.accession,
        ticker=r.ticker,
        company_name=r.company_name,
        form=r.form,
        fiscal_year=r.fiscal_year,
        fiscal_period=r.fiscal_period,
        filing_date=r.filing_date,
        section_key=r.section_key,
        section_title=r.section_title,
        chunk_index=r.chunk_index,
        context_header=r.context_header,
        text=r.text,
        token_count=r.token_count,
        has_table=bool(r.has_table),
        source_url=r.source_url,
        injection_flags=r.injection_flags,
    )


def _row_to_fact(r) -> FactRecord:  # type: ignore[no-untyped-def]
    return FactRecord(
        id=r.id,
        ticker=r.ticker,
        taxonomy=r.taxonomy,
        concept=r.concept,
        label=r.label,
        unit=r.unit,
        value=r.value,
        period_start=r.period_start,
        period_end=r.period_end,
        period_kind=r.period_kind,
        fiscal_year=r.fiscal_year,
        fiscal_period=r.fiscal_period,
        accession=r.accession,
        form=r.form,
        filed_date=r.filed_date,
        is_amendment=bool(r.is_amendment),
    )


class Repository:
    def __init__(self, engine: Engine, batch_size: int = 500):
        self.engine = engine
        self.batch_size = batch_size

    def _insert_batched(self, conn, table, rows: list[dict]) -> None:  # type: ignore[no-untyped-def]
        for i in range(0, len(rows), self.batch_size):
            conn.execute(insert(table), rows[i : i + self.batch_size])

    @property
    def dialect(self) -> str:
        return self.engine.dialect.name

    # ------------------------------------------------------------------ companies
    def upsert_company(
        self,
        *,
        cik: int,
        ticker: str,
        name: str,
        sic: str | None,
        sic_description: str | None,
        fiscal_year_end: str | None,
        exchange: str | None,
    ) -> None:
        values = dict(
            cik=cik,
            ticker=ticker,
            name=name,
            sic=sic,
            sic_description=sic_description,
            fiscal_year_end=fiscal_year_end,
            exchange=exchange,
        )
        with self.engine.begin() as conn:
            exists = conn.execute(select(db.companies.c.cik).where(db.companies.c.cik == cik)).first()
            if exists:
                conn.execute(update(db.companies).where(db.companies.c.cik == cik).values(**values))
            else:
                conn.execute(insert(db.companies).values(**values))

    def list_companies(self) -> list[dict]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(db.companies).order_by(db.companies.c.ticker)).mappings().all()
        return [dict(r) for r in rows]

    def company_by_ticker(self, ticker: str) -> dict | None:
        with self.engine.connect() as conn:
            r = conn.execute(select(db.companies).where(db.companies.c.ticker == ticker.upper())).mappings().first()
        return dict(r) if r else None

    # ------------------------------------------------------------------ filings
    def get_filing(self, accession: str) -> dict | None:
        with self.engine.connect() as conn:
            r = conn.execute(select(db.filings).where(db.filings.c.accession == accession)).mappings().first()
        return dict(r) if r else None

    def find_filing_by_hash(self, sha: str) -> dict | None:
        with self.engine.connect() as conn:
            r = (
                conn.execute(select(db.filings).where(and_(db.filings.c.content_sha256 == sha, db.filings.c.status == "parsed")))
                .mappings()
                .first()
            )
        return dict(r) if r else None

    def upsert_filing(self, **values) -> None:  # type: ignore[no-untyped-def]
        with self.engine.begin() as conn:
            exists = conn.execute(select(db.filings.c.accession).where(db.filings.c.accession == values["accession"])).first()
            if exists:
                conn.execute(update(db.filings).where(db.filings.c.accession == values["accession"]).values(**values))
            else:
                conn.execute(insert(db.filings).values(**values))

    def list_filings(self, ticker: str | None = None, form: str | None = None) -> list[dict]:
        q = select(db.filings).order_by(db.filings.c.ticker, db.filings.c.filing_date.desc())
        if ticker:
            q = q.where(db.filings.c.ticker == ticker.upper())
        if form:
            q = q.where(db.filings.c.form == form)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(q).mappings().all()]

    # ------------------------------------------------------------------ sections / chunks
    def replace_filing_content(self, accession: str, section_rows: list[dict], chunk_rows: list[dict]) -> None:
        """Atomically replace sections+chunks of a filing (re-parse is idempotent)."""
        with self.engine.begin() as conn:
            chunk_ids = select(db.chunks.c.id).where(db.chunks.c.accession == accession)
            conn.execute(delete(db.chunk_embeddings).where(db.chunk_embeddings.c.chunk_id.in_(chunk_ids)))
            conn.execute(delete(db.chunks).where(db.chunks.c.accession == accession))
            conn.execute(delete(db.sections).where(db.sections.c.accession == accession))
            if section_rows:
                self._insert_batched(conn, db.sections, section_rows)
            if chunk_rows:
                self._insert_batched(conn, db.chunks, chunk_rows)

    def get_section_text(self, accession: str, section_key: str) -> str | None:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(db.sections.c.text)
                .where(and_(db.sections.c.accession == accession, db.sections.c.section_key == section_key))
                .order_by(db.sections.c.ordinal)
            ).all()
        return "\n".join(r.text for r in rows) if rows else None

    def find_annual_filing(self, ticker: str, fiscal_year: int, form: str = "10-K") -> dict | None:
        with self.engine.connect() as conn:
            r = (
                conn.execute(
                    select(db.filings)
                    .where(
                        and_(
                            db.filings.c.ticker == ticker.upper(),
                            db.filings.c.fiscal_year == fiscal_year,
                            db.filings.c.form == form,
                            db.filings.c.status == "parsed",
                        )
                    )
                    .order_by(db.filings.c.filing_date.desc())
                )
                .mappings()
                .first()
            )
        return dict(r) if r else None

    def load_chunks(self, chunk_ids: Sequence[str] | None = None) -> list[ChunkRecord]:
        q = select(db.chunks).order_by(db.chunks.c.accession, db.chunks.c.chunk_index)
        if chunk_ids is not None:
            if not chunk_ids:
                return []
            q = q.where(db.chunks.c.id.in_(list(chunk_ids)))
        with self.engine.connect() as conn:
            return [_row_to_chunk(r) for r in conn.execute(q).all()]

    def update_injection_flags(self, flags_by_chunk: dict[str, list[str] | None]) -> int:
        with self.engine.begin() as conn:
            for cid, flags in flags_by_chunk.items():
                conn.execute(update(db.chunks).where(db.chunks.c.id == cid).values(injection_flags=flags or None))
        return len(flags_by_chunk)

    def count_chunks(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(db.chunks)).scalar() or 0)

    # ------------------------------------------------------------------ embeddings
    def chunk_ids_missing_embedding(self, model: str) -> list[str]:
        emb = db.embedding_table()
        sub = select(emb.c.chunk_id).where(emb.c.model == model)
        with self.engine.connect() as conn:
            return [r.id for r in conn.execute(select(db.chunks.c.id).where(db.chunks.c.id.not_in(sub))).all()]

    def save_embeddings(self, model: str, items: Iterable[tuple[str, np.ndarray]]) -> int:
        emb = db.embedding_table()
        rows = [{"chunk_id": cid, "model": model, "embedding": vec} for cid, vec in items]
        if not rows:
            return 0
        with self.engine.begin() as conn:
            self._insert_batched(conn, emb, rows)
        return len(rows)

    def load_embeddings(self, model: str) -> tuple[list[str], np.ndarray]:
        emb = db.embedding_table()
        with self.engine.connect() as conn:
            rows = conn.execute(select(emb.c.chunk_id, emb.c.embedding).where(emb.c.model == model)).all()
        if not rows:
            return [], np.zeros((0, 0), dtype=np.float32)
        ids = [r.chunk_id for r in rows]
        mat = np.vstack([np.asarray(r.embedding, dtype=np.float32) for r in rows])
        return ids, mat

    # ------------------------------------------------------------------ facts
    def replace_company_facts(self, cik: int, rows: list[dict]) -> int:
        with self.engine.begin() as conn:
            conn.execute(delete(db.financial_facts).where(db.financial_facts.c.cik == cik))
            self._insert_batched(conn, db.financial_facts, rows)
        return len(rows)

    def query_facts(
        self,
        *,
        ticker: str,
        concepts: Sequence[str],
        period_kinds: Sequence[str] = ("annual",),
        fiscal_years: Sequence[int] | None = None,
        units: Sequence[str] | None = None,
        filed_on_or_before: dt.date | None = None,
    ) -> list[FactRecord]:
        t = db.financial_facts
        conds = [t.c.ticker == ticker.upper(), t.c.concept.in_(list(concepts)), t.c.period_kind.in_(list(period_kinds))]
        if fiscal_years:
            conds.append(t.c.fiscal_year.in_(list(fiscal_years)))
        if units:
            conds.append(t.c.unit.in_(list(units)))
        if filed_on_or_before:
            conds.append(t.c.filed_date <= filed_on_or_before)
        q = select(t).where(and_(*conds)).order_by(t.c.concept, t.c.period_end, t.c.filed_date)
        with self.engine.connect() as conn:
            return [_row_to_fact(r) for r in conn.execute(q).all()]

    def available_fiscal_years(self, ticker: str, concepts: Sequence[str] | None = None) -> list[int]:
        t = db.financial_facts
        conds = [t.c.ticker == ticker.upper(), t.c.period_kind == "annual"]
        if concepts:
            conds.append(t.c.concept.in_(list(concepts)))
        with self.engine.connect() as conn:
            rows = conn.execute(select(t.c.fiscal_year).where(and_(*conds)).distinct()).all()
        return sorted(r.fiscal_year for r in rows)

    def get_fact(self, fact_id: int) -> FactRecord | None:
        with self.engine.connect() as conn:
            r = conn.execute(select(db.financial_facts).where(db.financial_facts.c.id == fact_id)).first()
        return _row_to_fact(r) if r else None

    def restated_periods(self, ticker: str, concepts: Sequence[str] | None = None) -> list[dict]:
        """Periods for which different filings reported different values."""
        t = db.financial_facts
        conds = [t.c.ticker == ticker.upper()]
        if concepts:
            conds.append(t.c.concept.in_(list(concepts)))
        q = (
            select(t.c.concept, t.c.unit, t.c.period_start, t.c.period_end, func.count(func.distinct(t.c.value)).label("n"))
            .where(and_(*conds))
            .group_by(t.c.concept, t.c.unit, t.c.period_start, t.c.period_end)
            .having(func.count(func.distinct(t.c.value)) > 1)
        )
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(q).mappings().all()]

    # ------------------------------------------------------------------ ingestion runs
    def start_run(self, params: dict) -> int:
        with self.engine.begin() as conn:
            res = conn.execute(insert(db.ingestion_runs).values(status="running", params=params))
            pk = res.inserted_primary_key
            assert pk is not None
            return int(pk[0])

    def finish_run(self, run_id: int, status: str, stats: dict, error: str | None = None) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                update(db.ingestion_runs)
                .where(db.ingestion_runs.c.id == run_id)
                .values(status=status, stats=stats, error=error, finished_at=dt.datetime.now(dt.UTC))
            )

    def stats(self) -> dict:
        with self.engine.connect() as conn:

            def count(tbl) -> int:  # type: ignore[no-untyped-def]
                return int(conn.execute(select(func.count()).select_from(tbl)).scalar() or 0)

            return {
                "companies": count(db.companies),
                "filings": count(db.filings),
                "sections": count(db.sections),
                "chunks": count(db.chunks),
                "embeddings": count(db.embedding_table()),
                "financial_facts": count(db.financial_facts),
            }
