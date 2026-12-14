"""Incremental ingestion pipeline: SEC -> parse -> section -> chunk -> store (+ facts)."""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field

from finintel.config import Settings
from finintel.errors import FinIntelError, NotFoundError, classify_exception
from finintel.financial.metrics import all_concepts
from finintel.ingestion.filings import STATIC_CIKS, FilingMeta, parse_submissions, select_filings
from finintel.ingestion.sec_client import SECClient, archive_url
from finintel.ingestion.xbrl import FiscalCalendar, normalize_company_facts
from finintel.logging_utils import get_logger
from finintel.processing.chunking import chunk_sections, context_header
from finintel.processing.html_parser import parse_html, parse_pdf
from finintel.processing.sections import split_sections
from finintel.processing.text import sha256_text
from finintel.security import injection_flags
from finintel.storage.repository import Repository

log = get_logger(__name__)

# Facts outside the metric catalog are dropped by default to keep the demo DB small.
DEFAULT_FACT_CONCEPTS = all_concepts() | {
    "EntityCommonStockSharesOutstanding",
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "IncomeTaxExpenseBenefit",
    "DepreciationDepletionAndAmortization",
    "ShareBasedCompensation",
    "InventoryNet",
}


@dataclass
class IngestionStats:
    companies: int = 0
    filings_seen: int = 0
    filings_parsed: int = 0
    filings_skipped_unchanged: int = 0
    filings_duplicate: int = 0
    filings_failed: int = 0
    sections: int = 0
    chunks: int = 0
    chunks_flagged_injection: int = 0
    facts: int = 0
    restated_periods: int = 0
    errors: list[dict] = field(default_factory=list)
    seconds: float = 0.0

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class IngestionPipeline:
    def __init__(self, settings: Settings, repo: Repository, sec: SECClient):
        self.settings = settings
        self.repo = repo
        self.sec = sec

    # ------------------------------------------------------------------ companies
    def resolve_cik(self, ticker: str) -> int:
        ticker = ticker.upper()
        if ticker in STATIC_CIKS:
            return STATIC_CIKS[ticker]
        mapping = self.sec.company_tickers()
        if ticker not in mapping:
            raise NotFoundError(f"Ticker {ticker} not found in SEC ticker map")
        return int(mapping[ticker]["cik"])

    # ------------------------------------------------------------------ main entry
    def run(
        self, tickers: list[str] | None = None, *, force: bool = False, fact_concepts: set[str] | None = None
    ) -> IngestionStats:
        tickers = [t.upper() for t in (tickers or self.settings.tickers)]
        params = {
            "tickers": tickers,
            "forms": self.settings.form_types,
            "fiscal_years_back": self.settings.fiscal_years_back,
            "fiscal_year_min": self.settings.fiscal_year_min,
            "fiscal_year_max": self.settings.fiscal_year_max,
            "chunk_size": self.settings.chunk_size_tokens,
            "overlap": self.settings.chunk_overlap_tokens,
            "force": force,
        }
        run_id = self.repo.start_run(params)
        stats = IngestionStats()
        started = time.perf_counter()
        status = "succeeded"
        try:
            for ticker in tickers:
                try:
                    self._ingest_company(ticker, stats, force=force, fact_concepts=fact_concepts or DEFAULT_FACT_CONCEPTS)
                    stats.companies += 1
                except FinIntelError as exc:
                    info = classify_exception(exc)
                    stats.errors.append({"ticker": ticker, **info.to_dict()})
                    log.error("company_ingest_failed", extra={"ticker": ticker, "error": info.message})
            if stats.errors:
                status = "partial"
        except Exception as exc:  # unexpected -> record and re-raise
            status = "failed"
            stats.seconds = time.perf_counter() - started
            self.repo.finish_run(run_id, status, stats.to_dict(), error=str(exc))
            raise
        stats.seconds = round(time.perf_counter() - started, 2)
        self.repo.finish_run(run_id, status, stats.to_dict())
        log.info("ingestion_finished", extra={"status": status, **{k: v for k, v in stats.to_dict().items() if k != "errors"}})
        return stats

    def _ingest_company(self, ticker: str, stats: IngestionStats, *, force: bool, fact_concepts: set[str]) -> None:
        cik = self.resolve_cik(ticker)
        sub = self.sec.submissions(cik)
        info, filings = parse_submissions(sub)
        self.repo.upsert_company(
            cik=cik,
            ticker=ticker,
            name=info["name"],
            sic=info["sic"],
            sic_description=info["sic_description"],
            fiscal_year_end=info["fiscal_year_end"],
            exchange=info["exchange"],
        )
        calendar_ = FiscalCalendar.from_mmdd(info["fiscal_year_end"])

        # Structured facts first: they do not depend on document parsing.
        payload = self.sec.company_facts(cik)
        facts, report = normalize_company_facts(payload, ticker=ticker, calendar_=calendar_, concepts=fact_concepts)
        rows = [
            {
                "cik": f.cik or cik,
                "ticker": ticker,
                "taxonomy": f.taxonomy,
                "concept": f.concept,
                "label": f.label,
                "unit": f.unit,
                "value": f.value,
                "period_start": f.period_start,
                "period_end": f.period_end,
                "period_kind": f.period_kind,
                "duration_days": f.duration_days,
                "fiscal_year": f.fiscal_year,
                "fiscal_period": f.fiscal_period,
                "accession": f.accession,
                "form": f.form,
                "filed_date": f.filed_date,
                "filing_fy": f.filing_fy,
                "filing_fp": f.filing_fp,
                "frame": f.frame,
                "is_amendment": f.is_amendment,
            }
            for f in facts
        ]
        stats.facts += self.repo.replace_company_facts(cik, rows)
        stats.restated_periods += report.restated_periods
        log.info(
            "facts_normalized",
            extra={"ticker": ticker, **{k: v for k, v in report.to_dict().items() if k != "restatement_examples"}},
        )

        selected = select_filings(
            filings,
            form_types=self.settings.form_types,
            fiscal_years_back=self.settings.fiscal_years_back,
            fiscal_year_min=self.settings.fiscal_year_min,
            fiscal_year_max=self.settings.fiscal_year_max,
            quarters_back=self.settings.tenq_quarters_back,
        )
        for meta in selected:
            stats.filings_seen += 1
            self._ingest_filing(cik, ticker, info["name"], meta, stats, force=force)

    def _ingest_filing(
        self, cik: int, ticker: str, company: str, meta: FilingMeta, stats: IngestionStats, *, force: bool
    ) -> None:
        existing = self.repo.get_filing(meta.accession)
        if existing and existing["status"] == "parsed" and not force:
            stats.filings_skipped_unchanged += 1
            return
        base = dict(
            accession=meta.accession,
            cik=cik,
            ticker=ticker,
            form=meta.form,
            filing_date=meta.filing_date,
            report_date=meta.report_date,
            fiscal_year=meta.fiscal_year,
            fiscal_period=meta.fiscal_period,
            primary_document=meta.primary_document,
            source_url=archive_url(cik, meta.accession, meta.primary_document),
            is_amendment=meta.is_amendment,
        )
        try:
            resp = self.sec.filing_document(cik, meta.accession, meta.primary_document)
            sha = sha256_text(resp.content.decode("utf-8", errors="replace"))
            dup = self.repo.find_filing_by_hash(sha)
            if dup and dup["accession"] != meta.accession:
                stats.filings_duplicate += 1
                self.repo.upsert_filing(
                    **base, content_sha256=sha, status="duplicate", error=f"same content as {dup['accession']}"
                )
                return
            if meta.primary_document.lower().endswith(".pdf"):
                blocks = parse_pdf(resp.content)
            else:
                blocks = parse_html(resp.content)
            sections = split_sections(blocks, meta.form)
            drafts = chunk_sections(
                sections, self.settings.chunk_size_tokens, self.settings.chunk_overlap_tokens, self.settings.min_chunk_tokens
            )
            section_rows = [
                {
                    "id": f"{meta.accession}:s{s.ordinal}",
                    "accession": meta.accession,
                    "section_key": s.key,
                    "item": s.item,
                    "title": s.title,
                    "ordinal": s.ordinal,
                    "text": s.text,
                    "token_count": s.token_count,
                }
                for s in sections
            ]
            chunk_rows = []
            for d in drafts:
                flags = injection_flags(d.text)
                if flags:
                    stats.chunks_flagged_injection += 1
                chunk_rows.append(
                    {
                        "id": f"{meta.accession}:c{d.chunk_index}",
                        "accession": meta.accession,
                        "cik": cik,
                        "ticker": ticker,
                        "company_name": company,
                        "form": meta.form,
                        "fiscal_year": meta.fiscal_year,
                        "fiscal_period": meta.fiscal_period,
                        "filing_date": meta.filing_date,
                        "section_key": d.section_key,
                        "section_title": d.section_title,
                        "chunk_index": d.chunk_index,
                        "context_header": context_header(
                            ticker=ticker,
                            company=company,
                            form=meta.form,
                            fiscal_year=meta.fiscal_year,
                            fiscal_period=meta.fiscal_period,
                            section_title=d.section_title,
                            filing_date=meta.filing_date.isoformat(),
                        ),
                        "text": d.text,
                        "token_count": d.token_count,
                        "has_table": d.has_table,
                        "content_sha256": d.content_sha256,
                        "injection_flags": flags or None,
                        "source_url": base["source_url"],
                    }
                )
            # Filing row must exist before children (FK), then replace content atomically.
            self.repo.upsert_filing(**base, content_sha256=sha, status="pending", error=None)
            self.repo.replace_filing_content(meta.accession, section_rows, chunk_rows)
            self.repo.upsert_filing(
                **base,
                content_sha256=sha,
                status="parsed",
                error=None,
                n_sections=len(section_rows),
                n_chunks=len(chunk_rows),
                parsed_at=dt.datetime.now(dt.UTC),
            )
            stats.filings_parsed += 1
            stats.sections += len(section_rows)
            stats.chunks += len(chunk_rows)
            log.info(
                "filing_parsed",
                extra={
                    "ticker": ticker,
                    "accession": meta.accession,
                    "form": meta.form,
                    "fy": meta.fiscal_year,
                    "sections": len(section_rows),
                    "chunks": len(chunk_rows),
                },
            )
        except FinIntelError as exc:
            info = classify_exception(exc)
            stats.filings_failed += 1
            stats.errors.append({"ticker": ticker, "accession": meta.accession, **info.to_dict()})
            self.repo.upsert_filing(**base, status="failed", error=info.message[:500])
            log.warning("filing_failed", extra={"ticker": ticker, "accession": meta.accession, "error": info.message})
