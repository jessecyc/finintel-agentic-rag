from datetime import date
from decimal import Decimal

import pytest

from finintel.demo_data import expected_value
from finintel.errors import NotFoundError, ValidationError
from finintel.nlu import CompanyRegistry, classify, extract_entities, rewrite_for_retrieval
from finintel.retrieval.base import RetrievalFilters, ScoredChunk
from finintel.retrieval.pipeline import dedupe
from finintel.retrieval.retrievers import reciprocal_rank_fusion
from finintel.storage.repository import ChunkRecord


def _chunk(i: str, text: str = "x", ticker: str = "ACME", fy: int = 2024) -> ChunkRecord:
    return ChunkRecord(
        id=i,
        accession="a",
        ticker=ticker,
        company_name="Acme",
        form="10-K",
        fiscal_year=fy,
        fiscal_period="FY",
        filing_date=None,
        section_key="mdna",
        section_title="MD&A",
        chunk_index=0,
        context_header="h",
        text=text,
        token_count=1,
        has_table=False,
        source_url=None,
    )


# ----------------------------------------------------------------------------- retrieval units
def test_rrf_rewards_agreement():
    a, b, c = _chunk("a"), _chunk("b"), _chunk("c")
    fused = reciprocal_rank_fusion(
        {"bm25": [ScoredChunk(a, 9), ScoredChunk(b, 5)], "dense": [ScoredChunk(b, 0.9), ScoredChunk(c, 0.8)]}, k=3, rrf_k=60
    )
    assert next(s.chunk.id for s in fused) == "b"
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert fused[0].stage_ranks == {"bm25": 2, "dense": 1, "rrf": 1}


def test_dedupe_near_duplicates():
    t = "Revenue for fiscal year 2024 was $15.96 billion, up 47% from a year ago, driven by data center demand."
    res, dropped = dedupe(
        [
            ScoredChunk(_chunk("1", t), 2),
            ScoredChunk(_chunk("2", t + " "), 1),
            ScoredChunk(_chunk("3", "Completely different text about cybersecurity governance."), 0.5),
        ],
        0.85,
    )
    assert [r.chunk.id for r in res] == ["1", "3"] and dropped == 1


def test_filters_match():
    f = RetrievalFilters(tickers=["ACME"], fiscal_years=[2024], section_keys=["mdna"])
    assert f.matches(_chunk("1")) and not f.matches(_chunk("2", ticker="GLBX")) and not f.matches(_chunk("3", fy=2023))


@pytest.mark.parametrize("mode", ["dense", "bm25", "hybrid", "hybrid_rerank"])
def test_retrieval_modes_find_the_income_statement(runtime, mode):
    res = runtime.retrieval.search("Acme revenue fiscal year 2024", mode=mode, k=5)
    assert res.results, mode
    assert all(r.chunk.ticker == "ACME" for r in res.results)  # inferred metadata filter
    assert any("15,960" in r.chunk.text for r in res.results)
    stages = [t.stage for t in res.trace]
    assert stages[0] == "query_understanding" and "retrieve" in stages
    if mode == "hybrid_rerank":
        assert "rerank" in stages


def test_retrieval_without_filter_inference_spans_companies(runtime):
    res = runtime.retrieval.search("risk factors competition", mode="bm25", k=10, infer_filters=False)
    assert len({r.chunk.ticker for r in res.results}) > 1


# ----------------------------------------------------------------------------- NLU
@pytest.fixture(scope="module")
def registry(runtime):
    return CompanyRegistry(runtime.repo.list_companies())


def test_entity_extraction(registry):
    e = extract_entities(
        "Compare Initech and Acme's revenue growth and gross margins over the past three fiscal years.", registry
    )
    assert e.tickers == ["INIT", "ACME"]  # order of mention
    assert "revenue_growth" in e.metrics and "gross_margin" in e.metrics
    assert e.relative_years == 3 and not e.fiscal_years
    e2 = extract_entities("What was GLBX revenue from FY2022 to FY2024 as of 2024-01-01?", registry)
    assert e2.fiscal_years == [2022, 2023, 2024] and e2.as_of == date(2024, 1, 1) and e2.value_policy == "as_of"
    e3 = extract_entities("What was Tesla's revenue in fiscal 2023?", registry)
    assert not e3.tickers and "Tesla" in e3.unknown_company_mentions


@pytest.mark.parametrize(
    "q,intent",
    [
        ("What was Acme's revenue in fiscal 2024?", "metric_lookup"),
        ("Calculate Globex's free cash flow for fiscal 2024.", "calculation"),
        ("Compare Acme and Globex operating margins in fiscal 2024.", "comparison"),
        ("How did Initech's revenue grow over the last three years?", "trend"),
        ("Did Acme's revenue growth translate into higher operating profitability?", "profitability_analysis"),
        ("Identify the major changes in Initech's risk disclosures.", "risk_change"),
        ("Identify conflicting information across Globex's financial disclosures.", "conflict_check"),
        ("What does Acme say about export controls?", "narrative"),
        ("What was Tesla's revenue in 2023?", "out_of_scope"),
    ],
)
def test_classification(registry, q, intent):
    assert classify(q, registry).intent == intent


def test_query_rewrite_adds_statement_vocabulary(registry):
    e = extract_entities("Acme free cash flow 2024", registry)
    rw = rewrite_for_retrieval("Acme free cash flow 2024", e)
    assert "operating activities" in rw and "fiscal year 2024" in rw


# ----------------------------------------------------------------------------- facts service
def test_facts_point_in_time_policies(runtime):
    f = runtime.facts
    latest = f.get_metric("GLBX", "revenue", [2023]).values[2023]
    original = f.get_metric("GLBX", "revenue", [2023], policy="original").values[2023]
    assert latest.value == Decimal(expected_value("GLBX", "revenue", 2023, policy="latest"))
    assert original.value == Decimal(expected_value("GLBX", "revenue", 2023, policy="original"))
    assert latest.value != original.value and latest.restated
    # As of a date before the FY2024 10-K, the restated value is not yet known (no look-ahead).
    as_of = f.get_metric("GLBX", "revenue", [2023], policy="as_of", as_of=date(2024, 6, 1)).values[2023]
    assert as_of.value == original.value
    # FY2024 revenue did not exist before its 10-K was filed
    assert 2024 not in f.get_metric("GLBX", "revenue", [2024], policy="as_of", as_of=date(2024, 6, 1)).values


def test_facts_fiscal_year_mapping_and_derived(runtime):
    f = runtime.facts
    mv = f.get_metric("ACME", "revenue", [2024]).values[2024]
    assert mv.period_end == date(2024, 1, 28) and mv.accession.endswith("24-000010")
    gm = f.compute_derived("INIT", "gross_margin", 2024)
    assert float(gm.value) == pytest.approx((36700 - 10100) / 36700)
    g = f.growth("ACME", "revenue", 2023)
    assert float(g.value) == pytest.approx(10870 / 11340 - 1)
    fcf = f.compute_derived("GLBX", "free_cash_flow", 2024)
    assert fcf.value == Decimal(10_200_000_000)
    with pytest.raises(NotFoundError):
        f.get_metric("NOPE", "revenue", [2024])
    with pytest.raises(ValidationError):
        f.get_metric("ACME", "not_a_metric", [2024])
    assert f.latest_years("ACME", 3) == [2022, 2023, 2024]
