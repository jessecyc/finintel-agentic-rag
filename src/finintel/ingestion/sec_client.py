"""SEC EDGAR HTTP client that follows the SEC fair-access policy.

* Identifies itself with a declared User-Agent (``SEC_USER_AGENT``).
* Rate limits to at most ``sec_max_requests_per_second`` (SEC's hard ceiling is 10/s).
* Retries transient failures (429/5xx/network) with exponential backoff + jitter and
  honours ``Retry-After``.
* Caches every response on disk. Archive documents are immutable (keyed by accession
  number) and are cached forever; index-style JSON (submissions, company facts) has a TTL.
* ``offline`` mode serves only from cache, which makes CI and evaluation reproducible.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from finintel.config import Settings
from finintel.errors import (
    ConfigurationError,
    NotFoundError,
    UpstreamRateLimited,
    UpstreamUnavailable,
)
from finintel.logging_utils import get_logger

log = get_logger(__name__)

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
COMPANY_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{document}"
FILING_INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{accession_nodash}/{accession}-index.htm"

FOREVER = None  # TTL meaning "never expires"


class RateLimiter:
    """Thread-safe minimum-interval limiter (a token bucket with capacity 1)."""

    def __init__(self, max_per_second: float, clock=time.monotonic, sleep=time.sleep):
        self.interval = 1.0 / max_per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_allowed = 0.0

    def acquire(self) -> float:
        """Block until a request is allowed. Returns the time waited in seconds."""
        with self._lock:
            now = self._clock()
            wait = max(0.0, self._next_allowed - now)
            self._next_allowed = max(now, self._next_allowed) + self.interval
        if wait > 0:
            self._sleep(wait)
        return wait


@dataclass
class CachedResponse:
    content: bytes
    from_cache: bool
    url: str


class DiskCache:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _paths(self, url: str) -> tuple[Path, Path]:
        key = hashlib.sha256(url.encode()).hexdigest()
        sub = self.root / key[:2]
        return sub / f"{key}.gz", sub / f"{key}.meta.json"

    def get(self, url: str, ttl_seconds: float | None, *, ignore_ttl: bool = False) -> bytes | None:
        body, meta = self._paths(url)
        if not body.exists() or not meta.exists():
            return None
        if ttl_seconds is not None and not ignore_ttl:
            info = json.loads(meta.read_text())
            if time.time() - info.get("fetched_at", 0) > ttl_seconds:
                return None
        return gzip.decompress(body.read_bytes())

    def put(self, url: str, content: bytes, content_type: str | None) -> None:
        body, meta = self._paths(url)
        body.parent.mkdir(parents=True, exist_ok=True)
        tmp = body.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(content))
        tmp.replace(body)
        meta.write_text(json.dumps({"url": url, "fetched_at": time.time(), "content_type": content_type}))


class SECClient:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep=time.sleep,
        cache_root: Path | None = None,
    ):
        self.settings = settings
        self.offline = settings.sec_offline
        self.cache = DiskCache(cache_root or (settings.cache_dir / "sec"))
        self.limiter = RateLimiter(settings.sec_max_requests_per_second, sleep=sleep)
        self._sleep = sleep
        self._transport = transport
        self._client: httpx.Client | None = None
        self.stats = {"network": 0, "cache_hits": 0, "retries": 0}

    # ------------------------------------------------------------------ plumbing
    def _http(self) -> httpx.Client:
        if self._client is None:
            ua = self.settings.sec_user_agent.strip()
            if not ua:
                raise ConfigurationError(
                    "SEC_USER_AGENT is not set. SEC requires automated clients to declare a "
                    "User-Agent such as 'Your Name your.email@domain.com'."
                )
            if self.settings.sec_user_agent_is_placeholder():
                log.warning("sec_user_agent_placeholder", extra={"hint": "set SEC_USER_AGENT to your own contact"})
            self._client = httpx.Client(
                headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"},
                timeout=self.settings.sec_timeout_seconds,
                transport=self._transport,
                follow_redirects=True,
            )
        return self._client

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> SECClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            try:
                return min(float(retry_after), 60.0)
            except ValueError:
                pass
        return min(2.0**attempt, 30.0) + random.uniform(0, 0.5)

    def fetch(self, url: str, ttl_seconds: float | None = FOREVER) -> CachedResponse:
        cached = self.cache.get(url, ttl_seconds, ignore_ttl=self.offline)
        if cached is not None:
            self.stats["cache_hits"] += 1
            return CachedResponse(cached, True, url)
        if self.offline:
            raise NotFoundError(f"Offline mode and no cached copy of {url}", code="cache_miss")

        client = self._http()
        last_error: Exception | None = None
        for attempt in range(self.settings.sec_max_retries + 1):
            self.limiter.acquire()
            try:
                resp = client.get(url)
                self.stats["network"] += 1
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                last_error = exc
                log.warning("sec_transport_error", extra={"url": url, "attempt": attempt, "error": str(exc)})
                self.stats["retries"] += 1
                self._sleep(self._backoff(attempt, None))
                continue
            if resp.status_code == 200:
                self.cache.put(url, resp.content, resp.headers.get("content-type"))
                return CachedResponse(resp.content, False, url)
            if resp.status_code == 404:
                raise NotFoundError(f"SEC returned 404 for {url}")
            if resp.status_code == 403:
                # SEC uses 403 for undeclared/blocked automated traffic; retrying will not help.
                raise UpstreamUnavailable(
                    "SEC returned 403. Check SEC_USER_AGENT (must include a contact email) and request rate.",
                    code="sec_forbidden",
                )
            if resp.status_code == 429 or resp.status_code >= 500:
                last_error = UpstreamRateLimited(f"SEC status {resp.status_code}")
                self.stats["retries"] += 1
                delay = self._backoff(attempt, resp.headers.get("retry-after"))
                log.warning("sec_retry", extra={"url": url, "status": resp.status_code, "delay_s": round(delay, 2)})
                self._sleep(delay)
                continue
            raise UpstreamUnavailable(f"Unexpected SEC status {resp.status_code} for {url}")
        raise UpstreamUnavailable(f"SEC request failed after retries: {url}: {last_error}")

    def get_json(self, url: str, ttl_seconds: float | None = FOREVER) -> Any:
        return json.loads(self.fetch(url, ttl_seconds).content)

    # ------------------------------------------------------------------ endpoints
    @property
    def _index_ttl(self) -> float:
        return self.settings.sec_submissions_ttl_hours * 3600

    def company_tickers(self) -> dict[str, dict]:
        """Return {TICKER: {cik, ticker, title}} from SEC's ticker map."""
        data = self.get_json(TICKERS_URL, ttl_seconds=7 * 24 * 3600)
        out: dict[str, dict] = {}
        for row in data.values():
            out[row["ticker"].upper()] = {"cik": int(row["cik_str"]), "ticker": row["ticker"].upper(), "title": row["title"]}
        return out

    def submissions(self, cik: int) -> dict:
        return self.get_json(SUBMISSIONS_URL.format(cik=cik), ttl_seconds=self._index_ttl)

    def submissions_page(self, name: str) -> dict:
        return self.get_json(f"https://data.sec.gov/submissions/{name}", ttl_seconds=self._index_ttl)

    def company_facts(self, cik: int) -> dict:
        return self.get_json(COMPANY_FACTS_URL.format(cik=cik), ttl_seconds=self._index_ttl)

    def filing_document(self, cik: int, accession: str, document: str) -> CachedResponse:
        url = archive_url(cik, accession, document)
        return self.fetch(url, ttl_seconds=FOREVER)


def archive_url(cik: int, accession: str, document: str) -> str:
    return ARCHIVE_URL.format(cik=int(cik), accession_nodash=accession.replace("-", ""), document=document)


def filing_index_url(cik: int, accession: str) -> str:
    return FILING_INDEX_URL.format(cik=int(cik), accession_nodash=accession.replace("-", ""), accession=accession)
