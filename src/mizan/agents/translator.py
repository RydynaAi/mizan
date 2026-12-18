"""Arabic edition of the verified report; numbers and citations are re-verified."""

from __future__ import annotations

import json

from mizan.agents.base import Agent
from mizan.agents.schemas import ReportDraft, VerificationResult

RATING_AR = {
    "Strong Positive": "إيجابي قوي",
    "Positive": "إيجابي",
    "Neutral": "محايد",
    "Negative": "سلبي",
    "Strong Negative": "سلبي قوي",
}

HEADINGS_AR = {
    "Investment view": "الرؤية الاستثمارية",
    "Fundamentals and valuation": "الأساسيات والتقييم",
    "Technical picture": "الصورة الفنية",
    "Forecast": "التوقعات",
    "News and sentiment": "الأخبار والمشاعر",
    "Shariah screen": "الفحص الشرعي",
    "Bull vs. bear": "المتفائل مقابل المتشائم",
    "Risks": "المخاطر",
}


class Translator(Agent):
    name = "translator"
    prompt = "translator"
    max_tokens = 4096  # full reports are long; the provider default truncates them

    def run(
        self,
        report: ReportDraft,
        rating: str,
        issues: VerificationResult | None = None,
        previous: ReportDraft | None = None,
    ) -> ReportDraft:
        glossary = {**HEADINGS_AR, rating: RATING_AR.get(rating, rating)}
        content = (
            f"Glossary:\n{json.dumps(glossary, ensure_ascii=False)}\n\n"
            f"English report:\n{report.model_dump_json()}"
        )
        if issues is not None and previous is not None:
            listing = "\n".join(
                f"- [{i.location}] {i.problem}: {i.sentence}" for i in issues.issues
            )
            content += (
                f"\n\nYour previous Arabic draft:\n{previous.model_dump_json()}\n\n"
                f"These sentences changed numbers or citations. Fix them:\n{listing}"
            )
        return self.ask(content, ReportDraft)
