from datetime import date

from mizan.agents.schemas import ReportDraft, ReportSection
from mizan.agents.verifier import EMPTY_SECTION, check_text, numbers_in, remove_unsupported, verify
from mizan.facts import Fact

D = date(2024, 12, 15)
FACTS = {
    "fund.roe": Fact(id="fund.roe", label="ROE", value=0.13245, unit="ratio", as_of=D, source="t"),
    "val.market_cap": Fact(
        id="val.market_cap", label="Mcap", value=6.93e9, unit="SAR", as_of=D, source="t"
    ),
    "price.close": Fact(
        id="price.close", label="Close", value=31.204, unit="SAR/share", as_of=D, source="t"
    ),
    "ind.return_3m": Fact(
        id="ind.return_3m", label="3m", value=-0.0453, unit="ratio", as_of=D, source="t"
    ),
}


def problems(text):
    issues, _, _ = check_text("x", text, FACTS, {"news.a"})
    return [i.problem for i in issues]


def test_numbers_in_skips_periods_and_years():
    assert list(numbers_in("The 200-day average rose in 2024 [F:x.y].")) == []
    assert [n[0] for n in numbers_in("ROE 13.2% and close 31.20")] == [13.2, 31.2]


def test_matching_scales():
    assert problems("ROE was 13.2% [F:fund.roe].") == []
    assert problems("ROE was 0.13 [F:fund.roe].") == []
    assert problems("Market cap is SAR 6.9 bn [F:val.market_cap].") == []
    assert problems("The stock closed at 31.20 [F:price.close].") == []
    assert problems("It fell 4.5% over three months [F:ind.return_3m].") == []
    assert problems("It fell -4.5% over 3 months [F:ind.return_3m].") == []


def test_mismatch_missing_and_unknown():
    assert "does not match" in problems("ROE was 15.0% [F:fund.roe].")[0]
    assert "no fact citation" in problems("ROE was 13.2%.")[0]
    assert "unknown citation" in problems("Nice [F:made.up].")[0]
    assert problems("Coverage was positive [S:news.a].") == []


def test_verify_and_remove_unsupported():
    draft = ReportDraft(
        title="Co (1111.SR): Positive",
        executive_summary="ROE was 13.2% [F:fund.roe]. ROE was 99% [F:fund.roe].",
        sections=[
            ReportSection(heading="A", paragraphs=["Close 31.20 [F:price.close]."]),
            ReportSection(heading="B", paragraphs=["Invented 42% figure."]),
            ReportSection(heading="C", paragraphs=["Words only."]),
        ],
    )
    result = verify(draft, FACTS, set())
    assert not result.passed
    assert len(result.issues) == 2
    assert result.checked_numbers == 4
    cleaned = remove_unsupported(draft, result)
    assert cleaned.executive_summary == "ROE was 13.2% [F:fund.roe]."
    # an emptied section keeps its heading so the report stays valid (min 3 sections)
    assert [s.heading for s in cleaned.sections] == ["A", "B", "C"]
    assert cleaned.sections[1].paragraphs == [EMPTY_SECTION["en"]]
    assert verify(cleaned, FACTS, set()).passed
    arabic = remove_unsupported(draft, result, language="ar")
    assert arabic.sections[1].paragraphs == [EMPTY_SECTION["ar"]]


SABIC_SUMMARY = (
    "The stock is undervalued based on DCF estimates, but faces high liquidity risk. "
    "The debate centers on whether the stock is overvalued or undervalued."
)


def test_verdict_flags_summary_that_reads_as_the_opposite_view():
    from mizan.agents.verifier import check_verdict

    problems = [i.problem for i in check_verdict(SABIC_SUMMARY, "Negative")]
    assert any("does not state the Negative rating" in p for p in problems)
    assert any("argues against the Negative rating" in p for p in problems)
    fixed = (
        "Negative: although the DCF value is above the price, high net debt and weak "
        "liquidity outweigh it."
    )
    assert check_verdict(fixed, "Negative") == []
    assert check_verdict("Positive view on strong growth.", "Strong Positive") == []


def test_state_verdict_opens_the_summary_with_the_rating():
    from mizan.agents.verifier import state_verdict

    draft = ReportDraft(
        title="SABIC (2010.SR)",
        executive_summary=SABIC_SUMMARY,
        sections=[ReportSection(heading=h, paragraphs=["x"]) for h in "ABC"],
    )
    out = state_verdict(draft, "Negative", 65, "High net debt outweighs the DCF upside.")
    assert out.executive_summary.startswith(
        "Rating: Negative, 65% confidence. High net debt outweighs the DCF upside."
    )
    assert state_verdict(out, "Negative", 65, "again") is out
