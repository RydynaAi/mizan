"""Markdown and HTML rendering with numbered citations and a sources appendix."""

from __future__ import annotations

import re
from html import escape
from pathlib import Path

from jinja2 import Environment, PackageLoader, select_autoescape
from markupsafe import Markup

from mizan.agents.base import CITATION
from mizan.agents.translator import HEADINGS_AR
from mizan.report.charts import price_chart_svg
from mizan.report.contract import Lang, PublishedReport

UI = {
    "en": {
        "rating": "Research rating",
        "confidence": "Confidence",
        "risk": "Risk level",
        "as_of": "Data as of",
        "summary": "Executive summary",
        "sources": "Sources and data",
        "debate": "Debate transcript",
        "news": "News",
        "chart": "Price, averages and forecast",
        "generated": "Generated",
        "model": "Language model",
        "shariah": "Shariah screen",
        "warnings": "Verification notes",
        "disclaimer": "Disclaimer",
        "bull": "Bull",
        "bear": "Bear",
        "round": "Round",
        "price": "Price",
        "value": "Value",
        "period": "Period",
        "source": "Source",
        "close": "Close",
        "sma50": "50-day avg",
        "sma200": "200-day avg",
        "band": "Forecast P10–P90",
        "median": "Forecast median",
        "positive": "positive",
        "negative": "negative",
        "neutral": "neutral",
    },
    "ar": {
        "rating": "التصنيف البحثي",
        "confidence": "مستوى الثقة",
        "risk": "مستوى المخاطر",
        "as_of": "البيانات حتى تاريخ",
        "summary": "الملخص التنفيذي",
        "sources": "المصادر والبيانات",
        "debate": "نص النقاش",
        "news": "الأخبار",
        "chart": "السعر والمتوسطات والتوقعات",
        "generated": "تاريخ الإنشاء",
        "model": "النموذج اللغوي",
        "shariah": "الفحص الشرعي",
        "warnings": "ملاحظات التحقق",
        "disclaimer": "إخلاء المسؤولية",
        "bull": "المتفائل",
        "bear": "المتشائم",
        "round": "الجولة",
        "price": "السعر",
        "value": "القيمة",
        "period": "الفترة",
        "source": "المصدر",
        "close": "الإغلاق",
        "sma50": "متوسط 50 يوماً",
        "sma200": "متوسط 200 يوم",
        "band": "نطاق التوقع P10–P90",
        "median": "وسيط التوقع",
        "positive": "إيجابي",
        "negative": "سلبي",
        "neutral": "محايد",
    },
}
RISK_AR = {"low": "منخفض", "moderate": "متوسط", "elevated": "مرتفع", "high": "عالٍ"}
SHARIAH_AR = {
    "pass": "متوافق (استرشادي)",
    "fail": "غير متوافق (استرشادي)",
    "insufficient data": "بيانات غير كافية",
}

_env = Environment(
    loader=PackageLoader("mizan.report", "templates"),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


class Citer:
    """Numbers citations in order of first use and collects the appendix rows."""

    def __init__(self, report: PublishedReport) -> None:
        self.facts = {f.id: f for f in report.facts}
        self.sources = {s.id: s for s in report.sources}
        self.order: list[tuple[str, str]] = []

    def number(self, kind: str, ident: str) -> int | None:
        if (kind == "F" and ident not in self.facts) or (kind == "S" and ident not in self.sources):
            return None
        key = (kind, ident)
        if key not in self.order:
            self.order.append(key)
        return self.order.index(key) + 1

    def html(self, text: str) -> Markup:
        out, last = [], 0
        for m in CITATION.finditer(text):
            out.append(escape(text[last : m.start()]).rstrip())
            n = self.number(m.group(1), m.group(2))
            if n is not None:
                out.append(f'<sup class="cite"><a href="#ref-{n}">[{n}]</a></sup>')
            last = m.end()
        out.append(escape(text[last:]))
        return Markup("".join(out))

    def markdown(self, text: str) -> str:
        def sub(m: re.Match[str]) -> str:
            n = self.number(m.group(1), m.group(2))
            return f"[^{n}]" if n is not None else ""

        return re.sub(r"\s*" + CITATION.pattern, sub, text)

    def rows(self) -> list[dict[str, str | int | None]]:
        rows = []
        for n, (kind, ident) in enumerate(self.order, start=1):
            if kind == "F":
                f = self.facts[ident]
                rows.append(
                    {
                        "n": n,
                        "label": f.label,
                        "value": _display(f.value, f.unit),
                        "period": f.period or f.as_of.isoformat(),
                        "source": f.source,
                        "url": f.source_url,
                        "id": ident,
                    }
                )
            else:
                s = self.sources[ident]
                published = s.published_at.date().isoformat() if s.published_at else ""
                rows.append(
                    {
                        "n": n,
                        "label": s.title or s.publisher or "News article",
                        "value": "",
                        "period": published,
                        "source": s.publisher or "",
                        "url": s.url,
                        "id": ident,
                    }
                )
        return rows


def _display(value: float | str | None, unit: str) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, str):
        return value
    if unit == "ratio":
        return f"{value * 100:.2f}%"
    if unit == "SAR":
        return f"SAR {value / 1e9:,.2f} bn" if abs(value) >= 1e9 else f"SAR {value:,.0f}"
    if unit == "SAR/share":
        return f"SAR {value:,.2f}"
    if unit == "x":
        return f"{value:.2f}x"
    return f"{value:,.4g}"


def _context(report: PublishedReport, lang: Lang) -> tuple[dict, Citer]:
    if lang not in report.languages:
        raise ValueError(f"Report has no {lang} edition")
    body = report.languages[lang]
    citer = Citer(report)
    ui = UI[lang]
    rating = report.rating_ar if lang == "ar" else report.rating
    risk = (
        RISK_AR.get(report.risk_level, report.risk_level)
        if lang == "ar"
        else report.risk_level.capitalize()
    )
    shariah_status = None
    if report.shariah is not None:
        shariah_status = (
            SHARIAH_AR[report.shariah.status]
            if lang == "ar"
            else report.shariah.status.capitalize()
        )
    chart_svg = None
    if report.chart is not None:
        chart_svg = Markup(
            price_chart_svg(
                report.chart,
                report.forecast,
                labels={k: ui[k] for k in ("close", "sma50", "sma200", "band", "median")},
            )
        )
    disclaimer = report.disclaimer_ar if lang == "ar" else report.disclaimer_en
    return {
        "r": report,
        "lang": lang,
        "dir": "rtl" if lang == "ar" else "ltr",
        "ui": ui,
        "body": body,
        "rating": rating,
        "risk": risk,
        "shariah_status": shariah_status,
        "chart_svg": chart_svg,
        "disclaimer": disclaimer,
        "headings_ar": HEADINGS_AR,
    }, citer


def render_html(report: PublishedReport, lang: Lang = "en") -> str:
    """Self-contained HTML page (inline CSS and SVG, light and dark, RTL for Arabic)."""
    ctx, citer = _context(report, lang)
    ctx["cite"] = citer.html
    template = _env.get_template("report.html.j2")
    html = template.render(**ctx, refs=citer.rows)
    return html


def render_markdown(report: PublishedReport, lang: Lang = "en") -> str:
    """Markdown with footnote citations."""
    ctx, citer = _context(report, lang)
    ctx["cite"] = citer.markdown
    text = _env.get_template("report.md.j2").render(**ctx)
    notes = "\n".join(
        f"[^{row['n']}]: {row['label']}: {row['value']} ({row['period']}, {row['source']})"
        + (f" {row['url']}" if row["url"] else "")
        for row in citer.rows()
    )
    return text.rstrip() + ("\n\n" + notes if notes else "") + "\n"


def write_outputs(report: PublishedReport, out_dir: str | Path) -> list[Path]:
    """Write report.json plus Markdown and HTML for each available language."""
    folder = Path(out_dir) / report.ticker / report.as_of.isoformat()
    folder.mkdir(parents=True, exist_ok=True)
    written = [report.save(folder / "report.json")]
    for lang in report.languages:
        md = folder / f"report.{lang}.md"
        md.write_text(render_markdown(report, lang), encoding="utf-8")
        page = folder / f"report.{lang}.html"
        page.write_text(render_html(report, lang), encoding="utf-8")
        written += [md, page]
    return written
