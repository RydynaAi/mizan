// Small SVG charts. Time always runs left to right, in both languages.
const W = 720;

function niceTicks(min, max, count = 5) {
  const span = max - min || Math.abs(max) || 1;
  const raw = span / (count - 1);
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let v = lo; v <= hi + step / 2; v += step) ticks.push(Number(v.toFixed(10)));
  return { lo, hi, ticks, step };
}

const path = (pts) => pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join("");
const monthName = (d, locale) =>
  new Date(`${d}T00:00:00`).toLocaleDateString(locale === "ar" ? "ar-SA-u-ca-gregory-nu-latn" : "en-GB", { month: "short" });

/** Close price for the last year with the forecast band (p10 to p90) and median. */
export function priceChart(chart, forecast, { forecastLabel = "Forecast", locale = "en" } = {}) {
  const H = 260, L = 52, R = 8, T = 14, B = 28;
  const hist = chart.close.length;
  const fc = forecast ? forecast.dates.length : 0;
  const total = hist + fc;
  const values = [...chart.close];
  if (forecast) values.push(...forecast.p10, ...forecast.p90);
  const { lo, hi, ticks, step } = niceTicks(Math.min(...values), Math.max(...values));
  const x = (i) => L + (i / Math.max(total - 1, 1)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const decimals = step < 1 ? 2 : step < 10 ? 1 : 0;

  const grid = ticks.map((v) =>
    `<line x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="var(--border)"/>` +
    `<text x="${L - 10}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${v.toFixed(decimals)}</text>`).join("");

  const dates = [...chart.dates, ...(forecast ? forecast.dates : [])];
  let lastMonth = "";
  let lastX = -100;
  const months = dates.map((d, i) => {
    const m = d.slice(0, 7);
    if (m === lastMonth) return "";
    lastMonth = m;
    if (i === 0 || x(i) - lastX < 44) return "";
    lastX = x(i);
    return `<text class="lbl" x="${x(i).toFixed(1)}" y="${H - 6}" text-anchor="middle">${monthName(d, locale)}</text>`;
  }).join("");

  const line = chart.close.map((v, i) => [x(i), y(v)]);
  const area = `${path(line)}L${x(hist - 1).toFixed(1)} ${H - B}L${x(0).toFixed(1)} ${H - B}Z`;
  let band = "";
  if (forecast) {
    const last = chart.close[hist - 1];
    const up = [[x(hist - 1), y(last)], ...forecast.p90.map((v, i) => [x(hist + i), y(v)])];
    const down = [...forecast.p10.map((v, i) => [x(hist + i), y(v)])].reverse();
    const mid = [[x(hist - 1), y(last)], ...forecast.p50.map((v, i) => [x(hist + i), y(v)])];
    const xd = x(hist - 1).toFixed(1);
    band = `<path d="${path([...up, ...down])}Z" fill="var(--green-band)"/>` +
      `<path d="${path(mid)}" fill="none" stroke="var(--green)" stroke-width="1.6" stroke-dasharray="5 4"/>` +
      `<line x1="${xd}" x2="${xd}" y1="${T}" y2="${H - B}" stroke="var(--border-strong)" stroke-dasharray="3 3"/>` +
      `<text class="lbl" x="${(x(hist - 1) + 8).toFixed(1)}" y="${T + 10}">${forecastLabel}</text>`;
  }
  const [lx, ly] = line[line.length - 1];
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" dir="ltr" role="img" aria-label="${forecastLabel}">
    ${grid}${months}
    <path d="${area}" fill="var(--chart-area)"/>
    ${band}
    <path d="${path(line)}" fill="none" stroke="var(--chart-line)" stroke-width="1.6" stroke-linejoin="round"/>
    <circle cx="${lx.toFixed(1)}" cy="${ly.toFixed(1)}" r="4" fill="var(--chart-line)" stroke="var(--bg)" stroke-width="2"/>
  </svg>`;
}

/** Growth of 100 riyals for the strategy, the equal-weight basket and TASI. */
export function growthChart(curve, { locale = "en", start = null } = {}) {
  const H = 280, L = 44, R = 8, T = 14, B = 28;
  const pts = [{ date: start || curve[0].date, strategy: 100, basket: 100, benchmark: 100 }, ...curve];
  const all = pts.flatMap((p) => [p.strategy, p.basket, p.benchmark]);
  const { lo, hi, ticks } = niceTicks(Math.min(...all, 100), Math.max(...all, 100));
  const x = (i) => L + (i / Math.max(pts.length - 1, 1)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const grid = ticks.map((v) =>
    `<line x1="${L}" x2="${W - R}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" stroke="var(--border)"/>` +
    `<text x="${L - 10}" y="${(y(v) + 4).toFixed(1)}" text-anchor="end">${Math.round(v)}</text>`).join("");
  const series = (key) => path(pts.map((p, i) => [x(i), y(p[key])]));
  const fmt = (d) => new Date(`${String(d).slice(0, 10)}T00:00:00`).toLocaleDateString(
    locale === "ar" ? "ar-SA-u-ca-gregory-nu-latn" : "en-GB", { month: "short", year: "numeric" });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" dir="ltr" role="img" aria-label="Growth of 100 riyals">
    ${grid}
    <text class="lbl" x="${L}" y="${H - 6}">${fmt(pts[0].date)}</text>
    <text class="lbl" x="${W - R}" y="${H - 6}" text-anchor="end">${fmt(pts[pts.length - 1].date)}</text>
    <path d="${series("benchmark")}" fill="none" stroke="var(--muted)" stroke-width="1.4" stroke-dasharray="5 4"/>
    <path d="${series("basket")}" fill="none" stroke="var(--chart-line)" stroke-width="1.5"/>
    <path d="${series("strategy")}" fill="none" stroke="var(--green)" stroke-width="2.6"/>
  </svg>`;
}
