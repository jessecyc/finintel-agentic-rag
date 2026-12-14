from datetime import date

import httpx
import pytest

from finintel.config import Settings
from finintel.errors import ConfigurationError, NotFoundError, UpstreamUnavailable
from finintel.ingestion.filings import parse_submissions, select_filings
from finintel.ingestion.sec_client import RateLimiter, SECClient
from finintel.ingestion.xbrl import FiscalCalendar, classify_period, normalize_company_facts, select_point_in_time


# ----------------------------------------------------------------------------- fiscal calendar
@pytest.mark.parametrize(
    "mmdd,end,fy,q",
    [
        ("0128", date(2024, 1, 28), 2024, 4),  # NVIDIA-style: FY2024 ends late Jan 2024
        ("0128", date(2023, 1, 29), 2023, 4),  # 52/53-week drift
        ("0128", date(2024, 4, 28), 2025, 1),  # Q1 of the next fiscal year
        ("0928", date(2023, 9, 30), 2023, 4),  # Apple-style late September
        ("0928", date(2023, 12, 30), 2024, 1),
        ("0630", date(2024, 6, 30), 2024, 4),  # Microsoft-style June
        ("0630", date(2024, 3, 31), 2024, 3),
        ("1231", date(2022, 1, 1), 2021, 4),  # 52/53-week year ending Jan 1 belongs to prior FY
        ("0102", date(2022, 1, 2), 2021, 4),  # FYE in first week of January labelled by prior year
    ],
)
def test_fiscal_calendar(mmdd, end, fy, q):
    cal = FiscalCalendar.from_mmdd(mmdd)
    assert cal.fiscal_year(end) == fy
    assert cal.fiscal_quarter(end) == q


def test_classify_period():
    assert classify_period(None, date(2024, 1, 28)) == ("instant", None)
    assert classify_period(date(2023, 1, 30), date(2024, 1, 28))[0] == "annual"
    assert classify_period(date(2023, 10, 30), date(2024, 1, 28))[0] == "quarterly"
    assert classify_period(date(2023, 1, 30), date(2023, 10, 29))[0] == "ytd_9m"


def _payload(observations):
    return {"cik": 1, "facts": {"us-gaap": {"Revenues": {"label": "Revenues", "units": {"USD": observations}}}}}


def test_normalize_uses_period_not_filing_fiscal_year_and_detects_restatements():
    obs = [
        # FY2023 value as first reported in the FY2023 10-K
        {
            "start": "2022-10-01",
            "end": "2023-09-30",
            "val": 100,
            "accn": "A1",
            "fy": 2023,
            "fp": "FY",
            "form": "10-K",
            "filed": "2023-11-01",
        },
        # same period re-reported (restated) in the FY2024 10-K: tagged fy=2024 by SEC
        {
            "start": "2022-10-01",
            "end": "2023-09-30",
            "val": 98,
            "accn": "A2",
            "fy": 2024,
            "fp": "FY",
            "form": "10-K",
            "filed": "2024-11-01",
        },
        {
            "start": "2023-10-01",
            "end": "2024-09-28",
            "val": 120,
            "accn": "A2",
            "fy": 2024,
            "fp": "FY",
            "form": "10-K",
            "filed": "2024-11-01",
        },
        # exact duplicate row
        {
            "start": "2023-10-01",
            "end": "2024-09-28",
            "val": 120,
            "accn": "A2",
            "fy": 2024,
            "fp": "FY",
            "form": "10-K",
            "filed": "2024-11-01",
        },
        # amendment, bad value, unsupported form
        {
            "start": "2023-10-01",
            "end": "2024-09-28",
            "val": 120,
            "accn": "A3",
            "fy": 2024,
            "fp": "FY",
            "form": "10-K/A",
            "filed": "2024-12-01",
        },
        {
            "start": "2023-10-01",
            "end": "2024-09-28",
            "val": "n/a",
            "accn": "A4",
            "fy": 2024,
            "fp": "FY",
            "form": "10-K",
            "filed": "2024-11-01",
        },
        {
            "start": "2023-10-01",
            "end": "2024-09-28",
            "val": 1,
            "accn": "A5",
            "fy": 2024,
            "fp": "FY",
            "form": "S-1",
            "filed": "2024-11-01",
        },
    ]
    facts, report = normalize_company_facts(_payload(obs), ticker="X", calendar_=FiscalCalendar.from_mmdd("0928"))
    assert report.exact_duplicates == 1 and report.skipped_bad_value == 1 and report.skipped_form == 1
    fy2023 = [f for f in facts if f.period_end == date(2023, 9, 30)]
    assert {f.fiscal_year for f in fy2023} == {2023}  # despite fy=2024 on the restated row
    assert report.restated_periods == 1
    assert any(f.is_amendment for f in facts)

    latest = {f.period_end: f.value for f in select_point_in_time(facts, "latest")}
    original = {f.period_end: f.value for f in select_point_in_time(facts, "original")}
    as_of = {f.period_end: f.value for f in select_point_in_time(facts, "as_of", date(2024, 1, 1))}
    assert latest[date(2023, 9, 30)] == 98 and original[date(2023, 9, 30)] == 100
    assert as_of == {date(2023, 9, 30): 100}  # no look-ahead: FY2024 data not yet filed


def test_select_point_in_time_requires_date():
    with pytest.raises(ValueError):
        select_point_in_time([], "as_of")


def test_submissions_selection_picks_latest_years(fixture_root):
    import json

    sub = json.loads((fixture_root / "submissions" / "CIK0009000001.json").read_text())
    info, filings = parse_submissions(sub)
    assert info["fiscal_year_end"] == "0128"
    selected = select_filings(filings, form_types=["10-K"], fiscal_years_back=2)
    assert [f.fiscal_year for f in selected] == [2023, 2024]
    assert all(f.form == "10-K" for f in selected)
    bounded = select_filings(filings, form_types=["10-K"], fiscal_years_back=3, fiscal_year_min=2022, fiscal_year_max=2022)
    assert [f.fiscal_year for f in bounded] == [2022]


# ----------------------------------------------------------------------------- SEC client
def test_rate_limiter_spaces_requests():
    now = [0.0]
    slept = []

    def sleep(s):
        slept.append(s)
        now[0] += s

    rl = RateLimiter(5, clock=lambda: now[0], sleep=sleep)
    for _ in range(4):
        rl.acquire()
    assert pytest.approx(sum(slept), rel=1e-6) == 0.6  # 3 waits of 0.2 s at 5 req/s


def _client(tmp_path, handler, **kw):
    s = Settings(_env_file=None, data_dir=tmp_path, sec_user_agent="Tests tests@localhost", sec_max_retries=3, **kw)
    return SECClient(s, transport=httpx.MockTransport(handler), sleep=lambda _s: None)


def test_sec_client_retries_429_then_caches(tmp_path):
    calls = []

    def handler(req):
        calls.append(req.headers["user-agent"])
        if len(calls) < 3:
            return httpx.Response(429, headers={"retry-after": "1"})
        return httpx.Response(200, json={"ok": True})

    c = _client(tmp_path, handler)
    assert c.get_json("https://data.sec.gov/x.json") == {"ok": True}
    assert c.stats["retries"] == 2 and calls[0] == "Tests tests@localhost"
    assert c.get_json("https://data.sec.gov/x.json") == {"ok": True}
    assert c.stats["cache_hits"] == 1 and len(calls) == 3


def test_sec_client_403_is_not_retried(tmp_path):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(403)

    with pytest.raises(UpstreamUnavailable):
        _client(tmp_path, handler).fetch("https://www.sec.gov/a")
    assert len(calls) == 1


def test_sec_client_404_and_offline_and_missing_ua(tmp_path):
    with pytest.raises(NotFoundError):
        _client(tmp_path, lambda r: httpx.Response(404)).fetch("https://www.sec.gov/missing")
    offline = _client(tmp_path / "o", lambda r: httpx.Response(200), sec_offline=True)
    with pytest.raises(NotFoundError):
        offline.fetch("https://www.sec.gov/never-cached")
    s = Settings(_env_file=None, data_dir=tmp_path, sec_user_agent="")
    with pytest.raises(ConfigurationError):
        SECClient(s, transport=httpx.MockTransport(lambda r: httpx.Response(200))).fetch("https://www.sec.gov/z")


def test_settings_parsing_and_validation():
    s = Settings(_env_file=None, tickers="aapl, msft", form_types="10-K,10-Q", sec_user_agent="Me me@example.com")
    assert s.tickers == ["AAPL", "MSFT"] and s.form_types == ["10-K", "10-Q"]
    assert s.sec_user_agent_is_placeholder()
    assert not Settings(_env_file=None, sec_user_agent="Jane Doe jane@university.edu").sec_user_agent_is_placeholder()
    with pytest.raises(ValueError):
        Settings(_env_file=None, chunk_size_tokens=100, chunk_overlap_tokens=100)
