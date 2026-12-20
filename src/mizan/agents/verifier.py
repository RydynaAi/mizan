"""Deterministic Verifier: every number in the report must match a cited fact."""

from __future__ import annotations

import re
from collections.abc import Iterator

from mizan.agents.base import CITATION, cited_ids
from mizan.agents.schemas import ReportDraft, VerificationIssue, VerificationResult
from mizan.facts import Fact

SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])|(?<=[.!?\u061f])\s+(?=[\u0600-\u06ff])")
NUMBER = re.compile(
    r"(?<![\w.\-])([-+\u2212]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\d,.]*\d)"
    r"(?:\s?(%|x|bn|billion|mn|million|k)\b|\s?(%|\u066a))?"
    r"(?!\s?-?(?:day|week|month|year|quarter|session)s?\b"
    r"|\s?(?:يوم|أيام|أسبوع|أسابيع|شهر|أشهر|شهور|سنة|سنوات|ربع|جلسة|جلسات))",
    re.IGNORECASE,
)
TICKER = re.compile(r"\b\d{4}\.SR\b")
SCALE = {"bn": 1e9, "billion": 1e9, "mn": 1e6, "million": 1e6, "k": 1e3}
ARABIC_SCALE = re.compile(r"(\d)\s?(مليار|مليون)")


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def numbers_in(text: str) -> Iterator[tuple[float, int, str]]:
    """Yield (value, decimals shown, suffix) for each number written in prose."""
    clean = TICKER.sub("", CITATION.sub("", text))
    clean = ARABIC_SCALE.sub(
        lambda m: m.group(1) + (" bn" if m.group(2) == "مليار" else " mn"), clean
    )
    for m in NUMBER.finditer(clean):
        sign, whole, frac, suffix, pct = m.groups()
        suffix = (suffix or pct or "").lower().replace("\u066a", "%")
        value = float(whole.replace(",", "") + (frac or ""))
        if not suffix and not frac and 1990 <= value <= 2100:
            continue
        if sign in {"-", "\u2212"}:
            value = -value
        yield value, len(frac) - 1 if frac else 0, suffix


def _candidates(fact: Fact) -> list[float]:
    v = fact.value
    if not isinstance(v, int | float):
        return []
    return [v, v * 100, v / 1e9, v / 1e6, v / 1e3]


def matches(value: float, decimals: int, suffix: str, facts: list[Fact]) -> bool:
    """True if the written number is a rounding of some cited fact in a common scale."""
    target = abs(value)
    rounding = 0.51 * 10 ** (-decimals)
    for fact in facts:
        candidates = _candidates(fact)
        if suffix in SCALE and fact.unit in {"SAR", "shares", "count"} and candidates:
            candidates = [candidates[0] / SCALE[suffix]]
        for candidate in candidates:
            c = abs(candidate)
            if abs(target - c) <= max(rounding, 0.005 * c):
                return True
    return False


def check_text(
    location: str, text: str, facts: dict[str, Fact], source_ids: set[str]
) -> tuple[list[VerificationIssue], int, int]:
    issues: list[VerificationIssue] = []
    n_sent = n_num = 0
    for sent in sentences(text):
        n_sent += 1
        f_ids, s_ids = cited_ids(sent)
        unknown = sorted((f_ids - facts.keys()) | (s_ids - source_ids))
        if unknown:
            issues.append(
                VerificationIssue(
                    location=location, sentence=sent, problem=f"unknown citation {unknown}"
                )
            )
        cited = [facts[i] for i in f_ids if i in facts]
        for value, decimals, suffix in numbers_in(sent):
            n_num += 1
            if not cited:
                issues.append(
                    VerificationIssue(
                        location=location,
                        sentence=sent,
                        problem=f"number {value:g}{suffix} has no fact citation",
                    )
                )
            elif not matches(value, decimals, suffix, cited):
                issues.append(
                    VerificationIssue(
                        location=location,
                        sentence=sent,
                        problem=f"number {value:g}{suffix} does not match cited facts "
                        f"{sorted(f.id for f in cited)}",
                    )
                )
    return issues, n_sent, n_num


_UPBEAT = re.compile(
    r"\b(undervalued|cheap|attractive(ly)? valued|below (its )?(fair|intrinsic) value|upside|"
    r"strong growth|bullish)\b",
    re.IGNORECASE,
)
_DOWNBEAT = re.compile(
    r"\b(overvalued|expensive|above (its )?(fair|intrinsic) value|downside|bearish|"
    r"weak (financial|balance)|high (net )?debt)\b",
    re.IGNORECASE,
)
_RESOLVED = re.compile(
    r"\b(outweigh\w*|offset\w*|despite|although|even though|nevertheless|matters? more|"
    r"more than|in spite of|overshadow\w*)\b",
    re.IGNORECASE,
)


def check_verdict(summary: str, rating: str) -> list[VerificationIssue]:
    """The executive summary must state the rating and must not read as the opposite view.

    A point against the rating is fine only when the summary says it is outweighed.
    """
    parts = sentences(summary)
    if not parts:
        return []
    issues: list[VerificationIssue] = []
    if rating.rsplit(maxsplit=1)[-1].lower() not in summary.lower():
        issues.append(
            VerificationIssue(
                location="executive_summary",
                sentence=parts[0],
                problem=f"the summary does not state the {rating} rating",
            )
        )
    side = rating.rsplit(maxsplit=1)[-1]
    against = _UPBEAT if side == "Negative" else _DOWNBEAT if side == "Positive" else None
    if against is not None and not _RESOLVED.search(summary):
        issues += [
            VerificationIssue(
                location="executive_summary",
                sentence=text,
                problem=(f"this point argues against the {rating} rating; say what outweighs it"),
            )
            for text in parts
            if against.search(text)
        ]
    return issues


def state_verdict(draft: ReportDraft, rating: str, confidence: int, reason: str) -> ReportDraft:
    """Open the summary with the rating and its deciding reason when the writer left it out."""
    if rating.rsplit(maxsplit=1)[-1].lower() in draft.executive_summary.lower():
        return draft
    lead = f"Rating: {rating}, {confidence}% confidence."
    if reason.strip():
        lead += f" {reason.strip()}"
    summary = f"{lead} {draft.executive_summary}".strip()
    return draft.model_copy(update={"executive_summary": summary})


def verify(
    draft: ReportDraft,
    facts: dict[str, Fact],
    source_ids: set[str],
    rating: str | None = None,
) -> VerificationResult:
    """Check every sentence of the draft against the fact registry, and the summary's verdict."""
    parts = [
        ("title", draft.title),
        ("executive_summary", draft.executive_summary),
        ("bull_case", draft.bull_case),
        ("bear_case", draft.bear_case),
    ]
    for i, section in enumerate(draft.sections):
        for j, para in enumerate(section.paragraphs):
            parts.append((f"sections[{i}].paragraphs[{j}]", para))
    issues: list[VerificationIssue] = []
    total_s = total_n = 0
    for location, text in parts:
        found, n_s, n_n = check_text(location, text, facts, source_ids)
        issues += found
        total_s += n_s
        total_n += n_n
    if rating is not None:
        issues += check_verdict(draft.executive_summary, rating)
    return VerificationResult(
        passed=not issues, checked_sentences=total_s, checked_numbers=total_n, issues=issues
    )


EMPTY_SECTION = {
    "en": "No statement in this section passed verification.",
    "ar": "لم تجتز أي عبارة في هذا القسم التحقق.",
}


def remove_unsupported(
    draft: ReportDraft, result: VerificationResult, language: str = "en"
) -> ReportDraft:
    """Drop every sentence the verifier flagged. Used when correction retries run out.

    A section left empty keeps its heading with a short notice, so the report keeps its shape.
    """
    bad = {i.sentence for i in result.issues}

    def keep(text: str) -> str:
        return " ".join(s for s in sentences(text) if s not in bad)

    sections = []
    for section in draft.sections:
        paras = [p for p in (keep(x) for x in section.paragraphs) if p]
        sections.append(
            section.model_copy(update={"paragraphs": paras or [EMPTY_SECTION[language]]})
        )
    return draft.model_copy(
        update={
            "title": keep(draft.title) or draft.title,
            "executive_summary": keep(draft.executive_summary),
            "bull_case": keep(draft.bull_case),
            "bear_case": keep(draft.bear_case),
            "sections": sections,
        }
    )
