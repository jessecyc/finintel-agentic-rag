"""Regression tests for problems found in the first run on real SEC filings.

Each test names the failure it guards against; see docs/evaluation-report.md ("What the first
real-data run exposed").
"""

import json
from decimal import Decimal

import pytest

from finintel.agent.composer import display_pair
from finintel.agent.planner import AgentOptions, PlannedStep, _compact_args, clean_plan_args, covers
from finintel.agent.schemas import AnswerResponse, CalculationItem, Citation, Claim, FactItem
from finintel.agent.verifier import Verifier
from finintel.analysis import ExtractiveReader
from finintel.evaluation.dataset import DatasetBuilder, EvalItem, ExpectedValue
from finintel.evaluation.metrics import (
    answer_correct,
    margin_direction,
    names_changed_risk,
    states_restatement,
    values_stated,
)
from finintel.evaluation.systems import build_system
from finintel.financial.metrics import normalize_metric_key
from finintel.llm.providers import ReplayLLM, ScriptedLLM
from finintel.retrieval.base import ScoredChunk
from finintel.storage.repository import ChunkRecord


# ----------------------------------------------------------------------------- metric names
@pytest.mark.parametrize(
    "label,key",
    [
        ("Total revenue", "revenue"),
        ("YoY revenue growth (%)", "revenue_growth"),
        ("Year-over-year revenue growth", "revenue_growth"),
        ("Research and development expenses", "rd_expense"),
        ("Gross margin", "gross_margin"),
        ("operating_margin", "operating_margin"),
        ("Data Center revenue", None),  # a segment figure must never pass for the company total
        ("Equipment and services revenue", None),
    ],
)
def test_model_written_metric_names_map_to_catalog_keys(label, key):
    assert normalize_metric_key(label) == key


def _reader_payload(metric, value, period="FY"):
    return {
        "abstain": False,
        "answer": "x",
        "values": [
            {
                "ticker": "ACME",
                "metric": metric,
                "fiscal_year": 2024,
                "fiscal_period": period,
                "value": value,
                "unit": "USD",
                "citation_ids": [],
            }
        ],
        "claims": [],
    }


def test_llm_reader_is_scored_on_the_value_not_on_the_metric_spelling(runtime):
    item = EvalItem("q", "q", "metric_lookup", True, [ExpectedValue("ACME", "revenue", 2024, 15.96e9, "USD")])
    question = "What was Acme's revenue in fiscal 2024?"

    def answer(metric, value, period="FY"):
        llm = ScriptedLLM([_reader_payload(metric, value, period)])
        return build_system("rag_hybrid", runtime, llm=llm).answer(question)

    assert answer_correct(item, answer("Total revenue", 15.96e9))
    assert not answer_correct(item, answer("Total revenue", 14.0e9))
    assert not answer_correct(item, answer("Data Center revenue", 15.96e9))
    assert not answer_correct(item, answer("Total revenue", 15.96e9, "Q4"))


# ----------------------------------------------------------------------------- extractive reader
def _chunk(cid, text, form="10-K", fy=2025, fp="FY"):
    rec = ChunkRecord(cid, "acc", "ACME", "Acme", form, fy, fp, None, "mdna", None, 0, "hdr", text, 10, True, None)
    return ScoredChunk(rec, 1.0)


def test_reader_does_not_take_a_quarter_for_the_annual_value():
    quarter = _chunk(
        "q", "(In millions)\nNet revenue | Three Months Ended June 28, 2025: $7,685 | June 29, 2024: $5,835", "10-Q", 2025, "Q2"
    )
    table = "(In millions)\nNet revenue | Three Months Ended Dec 27, 2025: $9,000 | Year Ended Dec 27, 2025: $34,639"
    reader = ExtractiveReader()
    assert reader.read([quarter], "revenue", 2025) is None
    found = reader.read([quarter, _chunk("k", table)], "revenue", 2025)
    assert found is not None and found.value == Decimal("34639000000")
    q2 = reader.read([quarter, _chunk("k", table)], "revenue", 2025, "Q2")
    assert q2 is not None and q2.value == Decimal("7685000000")


def test_reader_prefers_the_income_statement_over_a_segment_table():
    segment = _chunk("seg", "(In millions)\nTotal revenues | 2026: $37,208 | 2025: $38,367 | Change: $(1,159)", fy=2026)
    statement = _chunk(
        "is",
        "(In millions)\nTotal revenues | 2026: $43,120 | 2025: $44,284\nCost of revenue | 2026: $19,000 | 2025: $19,700\n"
        "Operating income | 2026: $11,500 | 2025: $12,355\nNet income | 2026: $9,900 | 2025: $5,541",
        fy=2026,
    )
    found = ExtractiveReader().read([segment, statement], "revenue", 2026)
    assert found is not None and found.value == Decimal("43120000000")


def test_reader_ignores_unscaled_fragments_and_percent_columns():
    frag = _chunk("f", "Net income | 2025: 1 | 2024: 2")
    pct = _chunk("p", "(In millions)\nNet income | 2025 (As a percentage of net revenue): 37% | 2025 % Change: 12")
    assert ExtractiveReader().read([frag, pct], "net_income", 2025) is None


@pytest.mark.parametrize(
    "label,metric",
    [
        ("Total net revenue", "revenue"),
        ("Research and development (R&D)", "rd_expense"),
        ("Total operating income (1)", "operating_income"),
    ],
)
def test_reader_accepts_total_prefix_abbreviations_and_footnote_marks(label, metric):
    chunk = _chunk("t", f"(In millions)\n{label} | Year Ended Dec 27, 2025: $34,639 | Year Ended Dec 28, 2024: $25,785")
    found = ExtractiveReader().read([chunk], metric, 2025)
    assert found is not None and found.value == Decimal("34639000000")


def test_reader_prefers_the_company_total_over_a_segment_sentence():
    prose = _chunk("p", "Data Center net revenue of $16.6 billion in 2025 increased by 32%, compared to $12.6 billion in 2024.")
    total = _chunk("t", "(In millions)\nData Center | 2025: $16,635\nTotal net revenue | 2025: $34,639 | 2024: $25,785")
    reader = ExtractiveReader()
    assert reader.read([prose], "revenue", 2025) is None
    found = reader.read([prose, total], "revenue", 2025)
    assert found is not None and found.value == Decimal("34639000000")
    plain = reader.read([_chunk("q", "Total revenue of $34.6 billion in 2025 increased by 34%.")], "revenue", 2025)
    assert plain is not None and plain.value == Decimal("34600000000")


def test_stated_ratio_is_read_from_the_requested_year_column():
    chunk = _chunk("m", "Gross margin | 2026: 53% | 2025: 55% | Change: (2)%", fy=2026)
    assert ExtractiveReader().read([chunk], "gross_margin", 2025).value == Decimal("0.55")


# ----------------------------------------------------------------------------- planner
def test_planner_prompt_schema_lists_arguments_but_not_the_retrieval_mode(runtime):
    tools = {t["name"]: _compact_args(t["args_schema"]) for t in runtime.tools.describe(AgentOptions().allowed_tools())}
    metric = tools["get_financial_metric"]
    assert metric["ticker"]["required"] and metric["fiscal_period"]["enum"] == ["FY", "Q1", "Q2", "Q3", "Q4"]
    assert "mode" not in tools["search_documents"]


def test_clean_plan_args_tolerates_harmless_variations():
    assert clean_plan_args("get_financial_metric", {"ticker": "ACME", "metric": "Total revenue", "fiscal_year": 2024}) == {
        "ticker": "ACME",
        "metric": "revenue",
        "fiscal_years": [2024],
    }
    assert "mode" not in clean_plan_args("search_documents", {"query": "x", "mode": "dense"})


def test_covers_requires_same_metric_years_and_period():
    def step(**kw):
        return PlannedStep("get_financial_metric", {"ticker": "ACME", "metric": "revenue", **kw}, "p")

    need = step(fiscal_years=[2024], fiscal_period="Q3")
    assert not covers(step(fiscal_years=[2024]), need)
    assert covers(step(fiscal_years=[2023, 2024], fiscal_period="Q3"), need)


def _plan(*steps):
    return {"steps": [{"tool": t, "args_json": json.dumps(a), "purpose": "p"} for t, a in steps]}


def _agent_llm(plan, compose=None):
    """Scripted planner; the composer either follows ``compose`` or fails (deterministic fallback)."""

    def respond(system, prompt, schema):
        if schema.__name__ == "LLMPlan":
            return plan
        return compose(prompt) if compose else {"claims": "invalid"}

    return ScriptedLLM(respond)


def test_incomplete_llm_plan_never_loses_the_required_figures(runtime):
    llm = _agent_llm(_plan(("search_documents", {"query": "revenue"})))
    r = build_system("agent", runtime, llm=llm).answer("What was Acme's gross margin in fiscal 2024?")
    assert any(c.metric == "gross_margin" and c.fiscal_year == 2024 for c in r.calculations)


def test_llm_fetching_the_wrong_period_does_not_overwrite_the_requested_one(runtime):
    question = "What was Acme's revenue in fiscal 2024?"
    plain = build_system("agent", runtime).answer(question)
    plan = _plan(
        ("get_financial_metric", {"ticker": "ACME", "metric": "revenue", "fiscal_years": [2024], "fiscal_period": "FY"}),
        ("get_financial_metric", {"ticker": "ACME", "metric": "revenue", "fiscal_years": [2024], "fiscal_period": "Q3"}),
    )
    r = build_system("agent", runtime, llm=_agent_llm(plan)).answer(question)
    pick = [(f.metric, f.fiscal_year, f.fiscal_period, f.value) for f in r.facts]
    assert pick == [(f.metric, f.fiscal_year, f.fiscal_period, f.value) for f in plain.facts] and pick


def test_llm_composer_sees_comparison_findings(runtime):
    seen = {}

    def compose(prompt):
        seen["prompt"] = prompt
        return {"claims": [], "interpretations": [], "unavailable": []}

    llm = _agent_llm(_plan(("search_documents", {"query": "risk"})), compose)
    build_system("agent", runtime, llm=llm).answer(
        "Identify the major changes in Acme's risk disclosures between fiscal 2023 and 2024."
    )
    assert "Findings from deterministic comparison tools" in seen["prompt"] and "risk factor:" in seen["prompt"]


# ----------------------------------------------------------------------------- restatements
RESTATED = "GLBX"  # the synthetic corpus restates this company's figures


def test_rounding_differences_are_not_reported_as_restatements(runtime):
    out, _ = runtime.facts.material_restatements(RESTATED, ["revenue", "net_income", "operating_income", "cost_of_revenue"])
    assert out, "the synthetic corpus contains a restated period"
    assert all(abs(c["rel_change"]) >= 0.001 for c in out)
    strict, trivial = runtime.facts.material_restatements(
        RESTATED, ["revenue", "net_income", "operating_income"], min_rel_change=10.0
    )
    assert strict == [] and trivial >= 1
    assert [c["period_end"] for c in out] == sorted((c["period_end"] for c in out), reverse=True)


def test_restated_values_are_printed_so_they_can_be_told_apart():
    assert display_pair(2_082_000_000, 2_084_500_000, "USD") == ("$2,082.0M", "$2,084.5M")
    assert display_pair(1.0e9, 2.0e9, "USD") == ("$1.00B", "$2.00B")


# ----------------------------------------------------------------------------- wording-neutral scoring
def test_restatement_scoring_needs_both_values():
    r = {"first": "15960000000", "last": "15800000000"}
    assert states_restatement("Revenue was first reported as $15.96 billion and later revised to $15.80B.", r)
    assert not states_restatement("Revenue was $15.96 billion.", r)
    assert not states_restatement("Revenue was $15.96B in both filings ($15.96B).", r)
    close = {"first": "2082000000", "last": "2084500000"}
    assert not states_restatement("It was reported as $2.08B and as $2.08B.", close)
    assert states_restatement("It was reported as $2,082.0M and as $2,084.5M.", close)


def test_risk_change_scoring_matches_content_not_phrasing():
    changed = ["New export control regulations could restrict sales of advanced accelerators to certain countries"]
    assert names_changed_risk("The filing adds a risk that export control regulations could restrict accelerator sales.", changed)
    assert not names_changed_risk("The company faces intense competition and pricing pressure in its markets.", changed)


def _resp(**kw):
    return AnswerResponse(question="q", system="s", intent="i", answer_markdown="", **kw)


def test_conflict_answers_are_scored_by_figures_for_any_system():
    item = EvalItem("q", "q", "conflict", True, expected_text={"restatements": [{"first": "100000000", "last": "90000000"}]})
    good = _resp(claims=[Claim(text="Net income fell from $100M as first filed to $90M.", citation_ids=[], kind="fact")])
    vague = _resp(claims=[Claim(text="NetIncomeLoss was revised.", citation_ids=[], kind="fact")])
    assert answer_correct(item, good) and not answer_correct(item, vague)


# ----------------------------------------------------------------------------- verifier
def test_verifier_accepts_supported_paraphrase_and_rejects_unsupported_text(runtime):
    source = "We depend on third-party foundries to manufacture our wafers, and any disruption in their capacity could harm us."
    cit = Citation(id="doc:x", number=1, kind="document", label="10-K", quote=source)
    check = lambda text: Verifier(runtime.repo).verify(  # noqa: E731
        [Claim(text=text, citation_ids=["doc:x"], kind="document")], [cit], [], {"doc:x": source}
    )[1]
    assert not check("The company depends on third-party foundries to manufacture wafers.").unsupported
    assert check("The company expects record dividend growth and a large share buyback next year.").unsupported


def test_verifier_does_not_read_a_quoted_formula_as_a_figure(runtime):
    calc = CalculationItem(
        citation_id="calc:x",
        ticker="ACME",
        metric="revenue_growth",
        label="Revenue growth",
        fiscal_year=2024,
        value=0.5,
        unit="ratio",
        display="50.00%",
        expression="current / prior - 1",
        inputs={"current": "150", "prior": "100"},
        input_citations=[],
    )
    cit = Citation(id="calc:x", number=1, kind="calculation", label="calc")

    def unsupported(text):
        claim = Claim(text=text, citation_ids=["calc:x"], kind="calculation")
        return Verifier(runtime.repo).verify([claim], [cit], [calc], {})[1].unsupported

    assert not unsupported("Revenue grew 50.00% (calculated as current / prior - 1).")
    assert unsupported("Revenue grew 60.00% (calculated as current / prior - 1).")


def test_verifier_accepts_counts_computed_by_the_comparison_tool(runtime):
    cit = Citation(id="doc:section:a:risk_factors", number=1, kind="document", label="10-K")
    claim = Claim(text="The filing has 3 new passages and 12 removed passages.", citation_ids=[cit.id], kind="document")
    run = lambda values: Verifier(runtime.repo).verify(  # noqa: E731
        [claim], [cit], [], {cit.id: "Risk text."}, tool_values={cit.id: [Decimal(v) for v in values]}
    )[1]
    assert not run([3, 12, 0]).unsupported and run([4, 12, 0]).unsupported


# ----------------------------------------------------------------------------- dataset variants and replay
def test_holdout_questions_do_not_repeat_dev_questions(runtime):
    dev = DatasetBuilder(runtime.repo, runtime.facts).build(max_per_category=4)
    hold = DatasetBuilder(runtime.repo, runtime.facts, variant="holdout").build(max_per_category=4)
    assert not {i.question for i in dev} & {i.question for i in hold}
    assert {i.category for i in hold} == {i.category for i in dev}


def test_replay_reuses_responses_and_keeps_recorded_cost(tmp_path):
    inner = ScriptedLLM([_reader_payload("revenue", 1.0), _reader_payload("revenue", 2.0)])
    llm = ReplayLLM(inner, tmp_path / "replay")
    from finintel.evaluation.systems import LLMReaderAnswer

    first, u1 = llm.complete_json(system="s", prompt="p", schema=LLMReaderAnswer)
    again, u2 = llm.complete_json(system="s", prompt="p", schema=LLMReaderAnswer)
    other, _ = llm.complete_json(system="s", prompt="p2", schema=LLMReaderAnswer)
    assert first == again and other.values[0].value == 2.0
    assert (llm.hits, llm.misses, len(inner.calls)) == (1, 2, 2)
    assert (u1.input_tokens, u1.output_tokens) == (u2.input_tokens, u2.output_tokens)


def test_verification_ablation_compares_the_same_draft(runtime, tmp_path):
    drafts = iter(range(100))

    def compose(prompt):
        return {
            "claims": [
                {"text": f"Draft {next(drafts)} says revenue was $1.00B.", "citation_ids": ["fact:999999"], "kind": "fact"}
            ],
            "interpretations": [],
            "unavailable": [],
        }

    llm = ReplayLLM(_agent_llm(_plan(("search_documents", {"query": "revenue"})), compose), tmp_path / "r")
    q = "What was Acme's revenue in fiscal 2024?"
    full = build_system("agent", runtime, llm=llm, options=AgentOptions()).answer(q)
    off = build_system("agent", runtime, llm=llm, options=AgentOptions(verify_citations=False)).answer(q)
    assert next(drafts) == 1, "the second configuration must replay the first draft"
    assert any("Draft 0" in c.text for c in off.claims) and not any("Draft 0" in c.text for c in full.claims)


def test_misstated_figure_in_the_prose_is_not_credited():
    expected = [
        ExpectedValue("ACME", "revenue", 2024, 15.96e9, "USD"),
        ExpectedValue("ACME", "revenue_growth", 2024, -0.0208, "ratio"),
    ]

    def agent(text):
        r = _resp(claims=[Claim(text=text, citation_ids=[], kind="fact")])
        r.system, r.answer_markdown = "agent", "Calculations: $15.96B, 2.08%"  # code-generated part is ignored
        return values_stated(r, expected)

    assert agent("Revenue was $15.96B, down 2.08% in fiscal 2024.") == 2
    assert agent("Revenue was $51.96B, down 2.08%.") == 1
    assert agent("Revenue declined.") == 0


def test_failed_llm_calls_are_counted(runtime):
    from finintel.evaluation.runner import _llm_failed

    bad = ScriptedLLM(lambda system, prompt, schema: "not json")
    question = "What was Acme's revenue in fiscal 2024?"
    assert _llm_failed(build_system("agent", runtime, llm=bad).answer(question))
    assert _llm_failed(build_system("rag_hybrid", runtime, llm=bad).answer(question))
    assert not _llm_failed(build_system("agent", runtime).answer(question))


@pytest.mark.parametrize(
    "text,direction",
    [
        ("Operating margin did not improve: it fell to 26%.", "down"),
        ("No. Revenue grew strongly, but operating margin compressed sharply, from 45% to about 26%.", "down"),
        ("Operating margin improved from about 44.6% to about 45.6%.", "up"),
        ("Operating margin moved +2.10 percentage points to 27.90% — operating margin expanded despite lower revenue.", "up"),
        ("Revenue grew but operating margin contracted, so growth did not translate into higher profitability.", "down"),
        ("Revenue growth translated into higher operating profitability (operating leverage).", "up"),
        ("Revenue growth did not translate into higher operating profitability.", "down"),
        ("Operating margin moved -1.20 percentage points to 26% — revenue grew but operating margin contracted.", "down"),
        ("The evidence cannot answer whether operating margin improved.", None),
        ("Acme's operating margin for FY2025 was 45.62%.", None),  # a level is not an answer
        ("Gross margin improved to 60%.", None),
    ],
)
def test_margin_direction_reads_the_conclusion(text, direction):
    assert margin_direction(text) == direction


def test_profitability_answer_without_a_conclusion_is_wrong():
    item = EvalItem(
        "q",
        "q",
        "profitability",
        True,
        [ExpectedValue("ACME", "operating_margin", 2024, 0.3, "ratio")],
        expected_text={"margin_expanded": True},
    )
    fact = FactItem(
        citation_id="c",
        ticker="ACME",
        metric="operating_margin",
        label="m",
        fiscal_year=2024,
        value=0.3,
        unit="ratio",
        display="30.00%",
        source="document",
    )
    level = Claim(text="Operating margin was 30.00%.", citation_ids=["c"], kind="fact")
    assert not answer_correct(item, _resp(facts=[fact], claims=[level]))
    assert answer_correct(item, _resp(facts=[fact], claims=[level], interpretations=["Operating margin expanded."]))
    assert not answer_correct(item, _resp(facts=[fact], claims=[level], interpretations=["Operating margin contracted."]))


# ----------------------------------------------------------------------------- exposed by the held-out questions
def test_margin_direction_question_is_answered_with_the_prior_year(runtime):
    question = "Acme's sales changed in fiscal 2024. Did operating margin improve along with revenue growth?"
    r = build_system("agent", runtime).answer(question)
    assert r.intent == "profitability_analysis"
    assert {(c.metric, c.fiscal_year) for c in r.calculations} >= {("operating_margin", 2024), ("operating_margin", 2023)}
    assert margin_direction("\n".join(r.interpretations)) in ("up", "down")
    assert r.verification["passed"]


def test_gross_margin_direction_question_compares_two_years(runtime):
    r = build_system("agent", runtime).answer("Did Acme's gross margin improve in fiscal 2024?")
    assert {c.fiscal_year for c in r.calculations if c.metric == "gross_margin"} == {2023, 2024}


def test_change_in_a_company_with_a_long_name_is_growth():
    from finintel.nlu import _match_metrics

    assert _match_metrics("What was the year-over-year change in Texas Instruments Incorporated's revenue in FY2024?") == [
        "revenue_growth"
    ]
    assert _match_metrics("What was Texas Instruments's revenue in FY2024?") == ["revenue"]
    assert _match_metrics("What was the increase in headcount and what was Qualcomm's revenue in FY2025?") == ["revenue"]


@pytest.mark.parametrize("year", ["fiscal 1998", "FY98", "1998", "fiscal 2055"])
def test_a_year_outside_the_data_is_never_replaced_by_another_year(runtime, year):
    r = build_system("agent", runtime).answer(f"How much revenue did Acme bring in during {year}?")
    assert r.abstained and not r.facts


def test_verifier_accepts_table_figures_whose_units_are_stated_elsewhere(runtime):
    cit = Citation(id="doc:x", number=1, kind="document", label="10-K")

    def unsupported(text, source):
        claim = Claim(text=text, citation_ids=["doc:x"], kind="fact")
        return Verifier(runtime.repo).verify([claim], [cit], [], {"doc:x": source})[1].unsupported

    row = "Research and development | 2025: $9,042 | 2024: $8,893"
    assert not unsupported("R&D expense was $9,042 million in fiscal 2025.", row)
    assert unsupported("R&D expense was $9,442 million in fiscal 2025.", row)
    change = row + " | Change: $149\nSelling, general and administrative | 2025: 3,110 | Change: 351"
    assert not unsupported("R&D rose $149 million and SG&A rose $351 million.", change)
    assert unsupported("R&D rose $194 million and SG&A rose $351 million.", change)
    assert unsupported("The charge was $149 million.", "We paid $5 to 149 employees.")  # prose, not a table cell
    assert unsupported("R&D expense was $9,042 million in fiscal 2025.", "(In thousands)\n" + row)  # contradicts the source
    assert not unsupported(
        "Recent 10-Qs state that prior year amounts were reclassified.", "Prior year amounts were reclassified."
    )
