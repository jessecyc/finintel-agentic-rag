"""Company registry and filing selection from the SEC submissions API."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from finintel.ingestion.xbrl import FiscalCalendar

# Public, stable CIKs for the default demo universe. Used when the SEC ticker map is not
# reachable (offline mode, or fair-access restrictions on www.sec.gov).
STATIC_CIKS = {
    "AAPL": 320193,
    "MSFT": 789019,
    "NVDA": 1045810,
    "AMD": 2488,
    "INTC": 50863,
    "QCOM": 804328,
    "AVGO": 1730168,
    "TXN": 97476,
}

# Names analysts actually use (SEC legal names are e.g. "QUALCOMM INC/DE", "NVIDIA CORP").
COMMON_NAMES = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "NVDA": "NVIDIA",
    "AMD": "AMD",
    "INTC": "Intel",
    "QCOM": "Qualcomm",
    "AVGO": "Broadcom",
    "TXN": "Texas Instruments",
}
_LEGAL_SUFFIX = re.compile(r"[\s,]+(inc|corp|corporation|incorporated|co|company|ltd|plc|holdings|group)\.?(/[a-z]{2})?$", re.I)


def display_name(ticker: str, sec_name: str | None) -> str:
    """Readable company name: common name for known tickers, else the SEC name without legal suffixes."""
    if ticker in COMMON_NAMES:
        return COMMON_NAMES[ticker]
    name = (sec_name or "").strip()
    previous = None
    while previous != name:
        previous = name
        name = _LEGAL_SUFFIX.sub("", name).strip(" ,")
    if name.isupper():
        name = name.title()
    return name or ticker


COMPANY_ALIASES = {
    "AAPL": ["apple"],
    "MSFT": ["microsoft"],
    "NVDA": ["nvidia"],
    "AMD": ["amd", "advanced micro devices"],
    "INTC": ["intel"],
    "QCOM": ["qualcomm"],
    "AVGO": ["broadcom"],
    "TXN": ["texas instruments"],
}


@dataclass
class FilingMeta:
    accession: str
    form: str
    filing_date: date
    report_date: date | None
    primary_document: str
    fiscal_year: int | None
    fiscal_period: str | None
    is_inline_xbrl: bool

    @property
    def is_amendment(self) -> bool:
        return self.form.endswith("/A")


def _rows(recent: dict) -> list[dict]:
    keys = list(recent.keys())
    n = len(recent.get("accessionNumber", []))
    return [{k: recent[k][i] if i < len(recent[k]) else None for k in keys} for i in range(n)]


def parse_submissions(sub: dict) -> tuple[dict, list[FilingMeta]]:
    """Return (company_info, filings) from a submissions payload (recent page only)."""
    cal = FiscalCalendar.from_mmdd(sub.get("fiscalYearEnd"))
    info = {
        "cik": int(sub["cik"]),
        "name": sub.get("name", ""),
        "sic": sub.get("sic"),
        "sic_description": sub.get("sicDescription"),
        "fiscal_year_end": sub.get("fiscalYearEnd"),
        "exchange": (sub.get("exchanges") or [None])[0],
        "tickers": sub.get("tickers") or [],
    }
    out: list[FilingMeta] = []
    for row in _rows((sub.get("filings") or {}).get("recent") or {}):
        try:
            filed = date.fromisoformat(row["filingDate"])
        except (TypeError, ValueError):
            continue
        report = None
        if row.get("reportDate"):
            try:
                report = date.fromisoformat(row["reportDate"])
            except ValueError:
                report = None
        form = row.get("form") or ""
        fy = fp = None
        if report:
            fy = cal.fiscal_year(report)
            if form.startswith("10-K"):
                fp = "FY"
            elif form.startswith("10-Q"):
                fp = f"Q{cal.fiscal_quarter(report)}"
        out.append(
            FilingMeta(
                accession=row["accessionNumber"],
                form=form,
                filing_date=filed,
                report_date=report,
                primary_document=row.get("primaryDocument") or "",
                fiscal_year=fy,
                fiscal_period=fp,
                is_inline_xbrl=bool(row.get("isInlineXBRL")),
            )
        )
    return info, out


def select_filings(
    filings: list[FilingMeta],
    *,
    form_types: list[str],
    fiscal_years_back: int,
    fiscal_year_min: int | None = None,
    fiscal_year_max: int | None = None,
    include_amendments: bool = False,
    quarters_back: int | None = None,
) -> list[FilingMeta]:
    """Pick the filings to parse for the configured forms and fiscal-year window.

    The window is anchored on the latest 10-K fiscal year unless explicit bounds are given.
    For each (form, fiscal_year, fiscal_period) only the latest original filing is kept.
    """
    wanted = {f.upper() for f in form_types}
    candidates = [
        f
        for f in filings
        if f.fiscal_year is not None
        and f.primary_document
        and (f.form in wanted or (include_amendments and f.form.removesuffix("/A") in wanted and f.is_amendment))
    ]
    annual_years = sorted({f.fiscal_year for f in candidates if f.form == "10-K" and f.fiscal_year})
    if fiscal_year_min is None and fiscal_year_max is None:
        anchor_years = annual_years or sorted({f.fiscal_year for f in candidates if f.fiscal_year})
        if not anchor_years:
            return []
        hi = anchor_years[-1]
        lo = hi - fiscal_years_back + 1
    else:
        lo = fiscal_year_min if fiscal_year_min is not None else -(10**9)
        hi = fiscal_year_max if fiscal_year_max is not None else 10**9
    best: dict[tuple, FilingMeta] = {}
    explicit = fiscal_year_min is not None or fiscal_year_max is not None
    for f in candidates:
        quarterly = f.form.removesuffix("/A") == "10-Q"
        # 10-Qs filed after the latest 10-K belong to the next fiscal year: keep them unless the
        # caller set explicit fiscal-year bounds.
        upper = hi if (explicit or not quarterly) else 10**9
        if not (lo <= (f.fiscal_year or 0) <= upper):
            continue
        key = (f.form.removesuffix("/A"), f.fiscal_year, f.fiscal_period)
        prev = best.get(key)
        if (
            prev is None
            or (prev.is_amendment and not f.is_amendment)
            or (prev.is_amendment == f.is_amendment and f.filing_date > prev.filing_date)
        ):
            best[key] = f
    chosen = list(best.values())
    if quarters_back is not None:
        tenqs = sorted(
            (f for f in chosen if f.form.removesuffix("/A") == "10-Q"), key=lambda f: f.report_date or f.filing_date, reverse=True
        )
        drop = {id(f) for f in tenqs[quarters_back:]}
        chosen = [f for f in chosen if id(f) not in drop]
    return sorted(chosen, key=lambda f: (f.fiscal_year or 0, f.filing_date))
