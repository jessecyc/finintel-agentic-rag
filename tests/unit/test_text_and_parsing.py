from decimal import Decimal

import pytest

from finintel.demo_data import build_specs, ten_k_html
from finintel.errors import ParsingError
from finintel.processing.chunking import chunk_section, chunk_sections, context_header
from finintel.processing.html_parser import Block, linearize_table, parse_html, parse_pdf
from finintel.processing.sections import Section, split_sections
from finintel.processing.text import (
    estimate_tokens,
    extract_numbers,
    lexical_tokens,
    parse_number,
    value_surface_forms,
)


# ----------------------------------------------------------------------------- text
def test_lexical_tokens_normalize_numbers_and_stopwords():
    toks = lexical_tokens("The revenue was $60,922 million in fiscal 2024")
    assert "60922" in toks and "the" not in toks and "2024" in toks


@pytest.mark.parametrize(
    "raw,expected",
    [("$(1,234.5)", Decimal("-1234.5")), ("12.5%", Decimal("12.5")), ("—", None), ("abc", None), ("(760)", Decimal("-760"))],
)
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected


def test_extract_numbers_units_and_years():
    found = extract_numbers("Revenue was $15.96 billion, up 47% in fiscal 2024; capex (760).")
    vals = [(float(v), u) for v, u, _ in found]
    assert (15.96, "billion") in vals and (47.0, "%") in vals and (-760.0, None) in vals
    assert all(v != 2024 for v, _ in vals)  # year-like integers are skipped


def test_value_surface_forms_in_millions():
    assert "15,960" in value_surface_forms(15_960_000_000)
    assert "760" in value_surface_forms(760_000_000)


def test_estimate_tokens_monotonic():
    assert estimate_tokens("a b c") < estimate_tokens("a b c d e f")


# ----------------------------------------------------------------------------- HTML
def test_parse_html_removes_hidden_xbrl_and_linearizes_tables():
    html = ten_k_html(build_specs()[0], 2024)
    blocks = parse_html(html)
    text = "\n".join(b.text for b in blocks)
    assert "HIDDEN XBRL" not in text
    tables = [b for b in blocks if b.kind == "table"]
    income = next(b for b in tables if "Cost of revenue" in b.text)
    assert income.scale == "millions"
    line = next(line for line in income.text.split("\n") if line.startswith("Revenue |"))
    assert "Jan 28, 2024: $15,960" in line and "Jan 29, 2023: $10,870" in line
    cash = next(b for b in tables if "Purchases of property" in b.text)
    assert "(760)" in cash.text  # "(" and ")" split across cells were merged


def test_linearize_table_associates_headers():
    rows = [["", "2024", "2023"], ["Revenue", "$100", "$90"], ["Net loss", "(5)", "(7)"]]
    out = linearize_table(rows)
    assert "Revenue | 2024: $100 | 2023: $90" in out and "Net loss | 2024: (5) | 2023: (7)" in out


def test_parse_html_empty_document_raises():
    with pytest.raises(ParsingError):
        parse_html("<html><body><div style='display:none'>x</div></body></html>")


def _tiny_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def test_parse_pdf_extracts_text_and_rejects_garbage():
    blocks = parse_pdf(_tiny_pdf("Total revenue increased due to data center demand"))
    assert any("data center" in b.text for b in blocks)
    with pytest.raises(ParsingError):
        parse_pdf(b"not a pdf")


# ----------------------------------------------------------------------------- sections
def test_split_sections_skips_toc_and_finds_items():
    blocks = parse_html(ten_k_html(build_specs()[0], 2024))
    secs = split_sections(blocks, "10-K")
    keys = [s.key for s in secs]
    for k in ("cover", "business", "risk_factors", "mdna", "financial_statements", "cybersecurity"):
        assert k in keys
    risk = next(s for s in secs if s.key == "risk_factors")
    assert "Export controls" in risk.text and risk.item == "1A"
    # TOC table stays in the cover section, not as section headings
    assert keys.count("mdna") == 1


def test_split_sections_10q_parts_and_title_fallback():
    blocks = [
        Block("text", "PART I"),
        Block("text", "Item 2. Management's Discussion and Analysis"),
        Block("text", "Quarterly revenue rose on strong demand. " * 5),
        Block("text", "PART II"),
        Block("text", "Item 1A. Risk Factors"),
        Block("text", "There have been no material changes. " * 5),
    ]
    keys = [s.key for s in split_sections(blocks, "10-Q")]
    assert keys == ["mdna", "risk_factors"]
    fallback = [Block("text", "Risk Factors", is_heading=True), Block("text", "We face intense competition. " * 10)]
    assert split_sections(fallback, "10-K")[0].key == "risk_factors"


# ----------------------------------------------------------------------------- chunking
def test_chunks_respect_sections_size_and_tables():
    blocks = parse_html(ten_k_html(build_specs()[1], 2024))
    secs = split_sections(blocks, "10-K")
    chunks = chunk_sections(secs, chunk_size=120, overlap=20, min_tokens=10)
    assert chunks and all(c.token_count <= 120 * 1.6 for c in chunks)
    # no chunk mixes two sections: every chunk's text appears inside its section
    by_key = {s.key: s.text for s in secs}
    for c in chunks:
        first_line = c.text.split("\n")[0][:40]
        assert c.section_key in by_key
        if not c.has_table:
            assert first_line.split()[0] in by_key[c.section_key]
    assert any(c.has_table for c in chunks)
    assert len({c.content_sha256 for c in chunks}) == len(chunks)


def test_oversized_table_is_split_with_header_repeated():
    lines = "\n".join(f"Row {i} | 2024: {i},000 | 2023: {i},100" for i in range(80))
    sec = Section("financial_statements", "8", "FS", [Block("table", "[Amounts in millions]\n" + lines)], 0)
    chunks = chunk_section(sec, chunk_size=100, overlap=0)
    assert len(chunks) > 1 and all(c.text.startswith("[Amounts in millions]") for c in chunks)


def test_overlap_carries_tail_text():
    para = " ".join(f"word{i}" for i in range(400))
    sec = Section("mdna", "7", "MD&A", [Block("text", para[:1500]), Block("text", para[1500:])], 0)
    chunks = chunk_section(sec, chunk_size=150, overlap=30)
    assert len(chunks) >= 2
    tail = chunks[0].text.split()[-5:]
    assert all(w in chunks[1].text for w in tail)


def test_context_header():
    h = context_header(
        ticker="ACME",
        company="Acme",
        form="10-K",
        fiscal_year=2024,
        fiscal_period="FY",
        section_title="Risk Factors",
        filing_date="2024-02-21",
    )
    assert h == "Acme (ACME) 10-K FY2024, filed 2024-02-21 — Risk Factors"


def test_words_split_across_spans_are_joined():
    # Microsoft-style markup: one word split over two inline spans, words separated by blocks / <br>.
    html = (
        "<html><body><div><span>PR</span><span>OPERTIES</span></div>"
        "<div><span>Our</span> <span>offices</span><br/>are leased.</div>"
        "<table><tr><td><div>Year</div><div>Ended</div></td><td>2024</td></tr>"
        "<tr><td>Revenue</td><td>$</td><td>1,000</td></tr></table></body></html>"
    )
    texts = [b.text for b in parse_html(html)]
    assert "PROPERTIES" in texts and "Our offices are leased." in texts
    assert any("Year Ended" in t for t in texts)


def test_running_page_headers_do_not_split_sections():
    # "PART II" / "Item 7" repeated at the top of every page (Microsoft) must not become headings.
    body = []
    for page in range(4):
        body += [Block("text", "PART II"), Block("text", "Item 7")]
        if page == 0:
            body.append(Block("text", "ITEM 7. MANAGEMENT'S DISCUSSION AND ANALYSIS", is_heading=True))
        body.append(Block("text", f"Results discussion paragraph {page}. " * 20))
    body += [
        Block("text", "ITEM 7A. QUANTITATIVE AND QUALITATIVE DISCLOSURES", is_heading=True),
        Block("text", "Market risk text. " * 20),
    ]
    secs = {s.key: s for s in split_sections(body, "10-K")}
    assert "Results discussion paragraph 3." in secs["mdna"].text
    assert "Item 7" not in secs["mdna"].text.split("\n")


def test_intel_style_short_headings():
    blocks = [
        Block("text", "Management’s Discussion and Analysis", is_heading=True),
        Block("text", "Revenue rose. " * 30),
        Block("text", "Financial Statements and Supplemental Details", is_heading=True),
        Block("text", "Statements. " * 30),
    ]
    assert [s.key for s in split_sections(blocks, "10-K")] == ["mdna", "financial_statements"]


# ----------------------------------------------------------------------------- column headers (layouts from real 10-Ks)
def _table_text(html_rows: str) -> str:
    blocks = parse_html(f"<html><body><p>Intro</p><table>{html_rows}</table></body></html>")
    return next(b.text for b in blocks if b.kind == "table")


def test_year_row_with_a_unit_label_is_a_header_not_data():
    # Microsoft: "(In millions, ...)" sits in the same row as the years.
    text = _table_text(
        "<tr><td>(In millions, except percentages)</td><td></td><td colspan=2>2026</td><td></td><td colspan=2>2025</td>"
        "<td></td><td colspan=2>Percentage Change</td></tr>"
        "<tr><td>Research and development</td><td></td><td>$</td><td>35,562</td><td></td><td>$</td><td>32,488</td>"
        "<td></td><td></td><td>9%</td></tr>"
    )
    assert "Research and development | 2026: $35,562 | 2025: $32,488 | Percentage Change: 9%" in text


def test_spanning_header_applies_to_every_column_below_it():
    # Texas Instruments: one period header spans three year columns.
    text = _table_text(
        "<tr><td colspan=3>Consolidated Statements of Income</td><td colspan=3></td><td colspan=9>For Years Ended December 31,</td></tr>"
        "<tr><td colspan=3>(In millions, except per-share amounts)</td><td colspan=3></td><td colspan=3>2025</td>"
        "<td colspan=3>2024</td><td colspan=3>2023</td></tr>"
        "<tr><td colspan=3>Revenue</td><td colspan=3></td><td>$</td><td>17,682</td><td></td><td>$</td><td>15,641</td><td></td>"
        "<td>$</td><td>17,519</td><td></td></tr>"
    )
    line = next(x for x in text.split("\n") if x.startswith("Revenue |"))
    assert line == (
        "Revenue | For Years Ended December 31, 2025: $17,682 | For Years Ended December 31, 2024: $15,641"
        " | For Years Ended December 31, 2023: $17,519"
    )


def test_amount_and_percentage_columns_for_the_same_date_stay_distinct():
    # Broadcom: the same two dates appear once for amounts and once for "% of net revenue".
    text = _table_text(
        "<tr><td>.</td><td colspan=4>Fiscal Year Ended</td></tr>"
        "<tr><td></td><td>November 2, 2025</td><td>November 3, 2024</td><td>November 2, 2025</td><td>November 3, 2024</td></tr>"
        "<tr><td></td><td colspan=2>(In millions)</td><td colspan=2>(As a percentage of net revenue)</td></tr>"
        "<tr><td>Operating income</td><td>25,484</td><td>13,463</td><td>40%</td><td>26%</td></tr>"
    )
    line = next(x for x in text.split("\n") if x.startswith("Operating income"))
    assert "Fiscal Year Ended November 2, 2025: 25,484" in line
    assert "Fiscal Year Ended November 2, 2025 (As a percentage of net revenue): 40%" in line
    assert "(In millions)" in text


def test_second_period_header_inside_a_table_replaces_the_first():
    text = _table_text(
        "<tr><td></td><td>Dec 27, 2025</td></tr><tr><td>Revenue</td><td>49,147</td></tr>"
        "<tr><td></td><td>Dec 28, 2024</td></tr><tr><td>Revenue</td><td>49,471</td></tr>"
    )
    assert "Revenue | Dec 27, 2025: 49,147" in text and "Revenue | Dec 28, 2024: 49,471" in text


def test_years_in_the_label_column_are_not_headers():
    text = _table_text(
        "<tr><td>Fiscal year</td><td>Amount</td></tr><tr><td>2027</td><td>$ 94</td></tr><tr><td>2028</td><td>$ 74</td></tr>"
    )
    assert "2027 | Amount: $ 94" in text or "2027 | Amount: $94" in text


def test_tables_inside_inline_xbrl_wrappers_keep_their_structure():
    html = (
        "<html><body><p>Intro</p><div><ix:nonNumeric name='us-gaap:Note'><div>Sales by region (in millions):</div>"
        "<div><table><tr><td></td><td>2025</td><td>2024</td></tr>"
        "<tr><td>United States</td><td>11,363</td><td>8,735</td></tr></table></div></ix:nonNumeric></div></body></html>"
    )
    blocks = parse_html(html)
    table = next(b for b in blocks if b.kind == "table")
    assert "United States | 2025: 11,363 | 2024: 8,735" in table.text and table.scale == "millions"
    assert any(b.kind == "text" and b.text == "Sales by region (in millions):" for b in blocks)


def test_document_wide_units_label_tables_that_do_not_state_their_own():
    # Texas Instruments states the units once, in a bullet before the tables.
    html = (
        "<html><body><p>All dollar amounts in the tables are stated in millions of U.S. dollars.</p>"
        "<table><tr><td></td><td>2025</td></tr><tr><td>Revenue</td><td>$17,682</td></tr></table>"
        "<table><tr><td>(In thousands)</td><td>2025</td></tr><tr><td>Grants</td><td>$12</td></tr></table></body></html>"
    )
    first, second = [b for b in parse_html(html) if b.kind == "table"]
    assert first.text.startswith("[Amounts in millions]") and first.scale == "millions"
    assert "millions" not in second.text


@pytest.mark.parametrize("unit", ["(dollars in millions)", "($ in millions)", "(in millions)"])
def test_units_in_the_sentence_before_a_table_are_attached(unit):
    html = (
        f"<html><body><p>The following table shows net sales {unit}:</p>"
        "<table><tr><td></td><td>2025</td></tr><tr><td>Mac</td><td>$33,708</td></tr></table></body></html>"
    )
    table = next(b for b in parse_html(html) if b.kind == "table")
    assert table.scale == "millions" and "[Amounts in millions]" in table.text
