"""Quarterly (10-Q) metrics, Q4 derivation, persistent spending cap, 10-Q selection."""

from datetime import date

import pytest

from finintel.errors import BudgetExceeded
from finintel.ingestion.filings import FilingMeta, select_filings
from finintel.llm.providers import SpendLedger
from finintel.nlu import CompanyRegistry, extract_entities

# Fixture ACME FY2024 quarterly revenue (millions): Q1 3,192  Q2 3,671  Q3 4,150; FY 15,960; 9M YTD 11,013.


def test_quarterly_facts_and_q4_derivation(runtime):
    f = runtime.facts
    q2 = f.get_metric("ACME", "revenue", [2024], fiscal_period="Q2").values[2024]
    assert q2.value == 3_671_000_000 and q2.fiscal_period == "Q2" and q2.fact_id is not None
    q4 = f.get_metric("ACME", "revenue", [2024], fiscal_period="Q4").values[2024]
    assert q4.value == 15_960_000_000 - 11_013_000_000 and q4.concept == "derived" and "ytd_9m" in q4.derived_from
    assert f.latest_quarter("ACME") == (2024, "Q4")
    assert 2023 not in f.get_metric("ACME", "revenue", [2023], fiscal_period="Q2").values  # not in the fixtures


def test_quarter_parsing(runtime):
    reg = CompanyRegistry(runtime.repo.list_companies())
    e = extract_entities("What was Acme's revenue in Q2 fiscal 2024?", reg)
    assert e.fiscal_quarter == "Q2" and e.fiscal_years == [2024]
    assert extract_entities("Acme revenue in the third quarter of fiscal 2024", reg).fiscal_quarter == "Q3"
    latest = extract_entities("What was Acme's revenue in the most recent quarter?", reg)
    assert latest.latest_quarter and latest.fiscal_quarter is None


def test_agent_answers_quarterly_questions(runtime):
    r = runtime.agent.answer("What was Acme's revenue in Q2 fiscal 2024?")
    fact = next(x for x in r.facts if x.metric == "revenue")
    assert fact.value == 3_671_000_000 and fact.fiscal_period == "Q2"
    assert any("Q2 FY2024" in c.text for c in r.claims) and r.verification["passed"]
    latest = runtime.agent.answer("What was Acme's revenue in the most recent quarter?")
    v = next(x for x in latest.facts if x.metric == "revenue")
    assert v.value == 4_947_000_000 and v.fiscal_period == "Q4"


def test_spending_cap_persists_across_processes(tmp_path):
    path = tmp_path / "llm_spend.json"
    first = SpendLedger(1.0, path=path)
    first.record(0.6, "claude-opus-5-5", 1000, 200)
    second = SpendLedger(1.0, path=path)  # a new process reads the same ledger
    assert second.spent_usd == pytest.approx(0.6)
    with pytest.raises(BudgetExceeded):
        second.check(0.5)
    second.check(0.3)


def _filing(acc, form, fy, fp, report, filed):
    return FilingMeta(acc, form, date.fromisoformat(filed), date.fromisoformat(report), f"{acc}.htm", fy, fp, True)


def test_select_latest_tenqs_including_next_fiscal_year():
    filings = [
        _filing("k24", "10-K", 2024, "FY", "2024-12-31", "2025-02-01"),
        _filing("k23", "10-K", 2023, "FY", "2023-12-31", "2024-02-01"),
        _filing("q24-3", "10-Q", 2024, "Q3", "2024-09-30", "2024-11-01"),
        _filing("q25-1", "10-Q", 2025, "Q1", "2025-03-31", "2025-05-01"),
        _filing("q25-2", "10-Q", 2025, "Q2", "2025-06-30", "2025-08-01"),
    ]
    out = select_filings(filings, form_types=["10-K", "10-Q"], fiscal_years_back=2, quarters_back=2)
    assert {f.accession for f in out} == {"k23", "k24", "q25-1", "q25-2"}
