"""Dependency-free inline SVG charts for reports."""

from __future__ import annotations

from collections.abc import Sequence
from html import escape

from mizan.report.contract import ForecastBand, PriceChart


def _scale(lo: float, hi: float, a: float, b: float):  # noqa: ANN202
    span = (hi - lo) or 1.0
    return lambda v: a + (v - lo) / span * (b - a)


def _path(xs: Sequence[float], ys: Sequence[float | None]) -> str:
    out, pen = [], "M"
    for x, y in zip(xs, ys, strict=True):
        if y is None:
            pen = "M"
            continue
        out.append(f"{pen}{x:.1f},{y:.1f}")
        pen = "L"
    return " ".join(out)


def price_chart_svg(
    chart: PriceChart,
    band: ForecastBand | None = None,
    *,
    width: int = 760,
    height: int = 300,
    labels: dict[str, str] | None = None,
) -> str:
    """Close with 50/200-day averages and, when present, the forecast P10–P90 band."""
    labels = labels or {
        "close": "Close",
        "sma50": "50-day avg",
        "sma200": "200-day avg",
        "band": "Forecast P10–P90",
        "median": "Forecast median",
    }
    pad_l, pad_r, pad_t, pad_b = 48, 12, 16, 28
    n_hist = len(chart.close)
    n_fc = len(band.dates) if band else 0
    total = max(n_hist + n_fc - 1, 1)
    values = [v for v in chart.close + chart.sma50 + chart.sma200 if v is not None]
    if band:
        values += band.p10 + band.p90
    lo, hi = min(values), max(values)
    margin = (hi - lo) * 0.05 or 1.0
    y = _scale(lo - margin, hi + margin, height - pad_b, pad_t)
    x = _scale(0, total, pad_l, width - pad_r)
    xs = [x(i) for i in range(n_hist)]
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'role="img" class="chart" direction="ltr">',
    ]
    for k in range(5):
        level = lo - margin + (hi - lo + 2 * margin) * k / 4
        yy = y(level)
        parts.append(
            f'<line x1="{pad_l}" x2="{width - pad_r}" y1="{yy:.1f}" y2="{yy:.1f}" '
            f'class="grid"/><text x="{pad_l - 6}" y="{yy + 4:.1f}" class="axis" '
            f'text-anchor="end">{level:.2f}</text>'
        )
    if band:
        fx = [x(n_hist - 1 + i) for i in range(n_fc + 1)]
        last = chart.close[-1]
        upper = [last, *band.p90]
        lower = [last, *band.p10]
        poly = " ".join(f"{a:.1f},{y(b):.1f}" for a, b in zip(fx, upper, strict=True))
        poly += " " + " ".join(
            f"{a:.1f},{y(b):.1f}" for a, b in zip(reversed(fx), reversed(lower), strict=True)
        )
        parts.append(
            f'<polygon points="{poly}" class="band"><title>{escape(labels["band"])}'
            f"</title></polygon>"
        )
        parts.append(f'<path d="{_path(fx, [y(v) for v in [last, *band.p50]])}" class="median"/>')
    parts.append(
        f'<path d="{_path(xs, [y(v) if v is not None else None for v in chart.sma200])}"'
        f' class="sma200"/>'
    )
    parts.append(
        f'<path d="{_path(xs, [y(v) if v is not None else None for v in chart.sma50])}"'
        f' class="sma50"/>'
    )
    parts.append(f'<path d="{_path(xs, [y(v) for v in chart.close])}" class="close"/>')
    for i in (0, n_hist - 1):
        parts.append(
            f'<text x="{xs[i]:.1f}" y="{height - 8}" class="axis" '
            f'text-anchor="{"start" if i == 0 else "middle"}">{chart.dates[i]}</text>'
        )
    legend = [("close", labels["close"]), ("sma50", labels["sma50"]), ("sma200", labels["sma200"])]
    if band:
        legend.append(("median", labels["median"]))
    lx = pad_l + 4
    for cls, text in legend:
        parts.append(
            f'<line x1="{lx}" x2="{lx + 16}" y1="{pad_t + 2}" y2="{pad_t + 2}" '
            f'class="{cls}"/><text x="{lx + 20}" y="{pad_t + 6}" class="legend">'
            f"{escape(text)}</text>"
        )
        lx += 28 + 7 * len(text)
    parts.append("</svg>")
    return "".join(parts)
