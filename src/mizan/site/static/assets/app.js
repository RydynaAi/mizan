// Mizan public site: a dependency-free single-page app over static JSON.
import { STRINGS, RATINGS, SCORE } from "./i18n.js";
import { priceChart, growthChart } from "./charts.js";

const CFG = Object.assign(
  { data: ["data/"], live_space: null, rating_style: "outlook" },
  window.MIZAN_CONFIG || {},
);
const root = document.documentElement;
const app = document.getElementById("app");
const cache = new Map();
let liveReport = null;
let liveRun = null;

// ---------- helpers ----------
const lang = () => (root.lang === "ar" ? "ar" : "en");
const T = (key, ...args) => {
  const v = STRINGS[lang()][key] ?? STRINGS.en[key] ?? key;
  return typeof v === "function" ? v(...args) : v;
};
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const safeUrl = (u) => (/^https?:\/\//i.test(String(u || "")) ? esc(u) : "#");
const code = (ticker) => String(ticker || "").replace(/\.SR$/i, "").replace(/^\^/, "");
const numFmt = (v, d = 1) =>
  Number(v).toLocaleString(lang() === "ar" ? "ar-SA-u-nu-latn" : "en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v, d = 1) => (v == null || Number.isNaN(v) ? "–" : `${numFmt(v * 100, d)}%`);
const signedPct = (v, d = 0) => (v == null ? "–" : `${v >= 0 ? "+" : "−"}${numFmt(Math.abs(v) * 100, d)}%`);
const fmtDate = (d) => {
  if (!d) return "";
  const dt = new Date(`${String(d).slice(0, 10)}T00:00:00`);
  return dt.toLocaleDateString(lang() === "ar" ? "ar-SA-u-ca-gregory-nu-latn" : "en-GB", { day: "numeric", month: "short", year: "numeric" });
};
const ICON = {
  search: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="m16 16 4.5 4.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  chev: '<svg class="chev" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="m6 9 6 6 6-6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  check: '<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  cross: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  ring: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><circle cx="12" cy="12" r="6" fill="none" stroke="currentColor" stroke-width="2"/></svg>',
  spin: '<svg class="spin" viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M12 3a9 9 0 1 1-9 9" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>',
  back: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  arrow: '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" style="vertical-align:-3px"><path d="M5 12h14m-6-6 6 6-6 6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  read: '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><rect x="3.5" y="5" width="15" height="14" rx="1.5" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M7 9h8M7 12.5h8M7 16h5M18.5 9H21v8.5a1.5 1.5 0 0 1-3 0" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  scale: '<svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true"><path d="M12 4v16M7 20h10M5 7h14M5 7l-3 7a3 3 0 0 0 6 0zM19 7l-3 7a3 3 0 0 0 6 0z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/></svg>',
};

function ratingHtml(rating) {
  const words = RATINGS[CFG.rating_style] || RATINGS.outlook;
  const s = SCORE[rating] ?? 0;
  const cls = s > 0 ? "up" : s < 0 ? "down" : "flat";
  const arrows = s === 2 ? "▲▲" : s === 1 ? "▲" : s === -1 ? "▼" : s === -2 ? "▼▼" : "●";
  return `<span class="rating ${cls}"><span class="arrows" aria-hidden="true">${arrows}</span>${esc(words[lang()][rating] || rating)}</span>`;
}
const ratingBucket = (rating) => Math.sign(SCORE[rating] ?? 0);

async function getJSON(url) {
  if (cache.has(url)) return cache.get(url);
  const p = fetch(url, { cache: "no-cache" }).then((r) => {
    if (!r.ok) throw new Error(`${r.status} ${url}`);
    return r.json();
  });
  cache.set(url, p);
  p.catch(() => cache.delete(url));
  return p;
}

async function loadIndex() {
  const lists = await Promise.all(
    CFG.data.map((base) =>
      getJSON(`${base}index.json`)
        .then((idx) => ({ updated: idx.updated_at, entries: (idx.entries || []).map((e) => ({ ...e, base })) }))
        .catch(() => ({ updated: null, entries: [] })),
    ),
  );
  const seen = new Map();
  for (const list of lists) for (const e of list.entries) {
    const k = `${e.ticker}|${e.as_of}`;
    if (!seen.has(k)) seen.set(k, e);
  }
  const entries = [...seen.values()].sort((a, b) => (a.as_of < b.as_of ? 1 : a.as_of > b.as_of ? -1 : a.ticker.localeCompare(b.ticker)));
  const updated = lists.map((l) => l.updated).filter(Boolean).sort().pop() || null;
  return { entries, updated };
}
const loadTickers = () => getJSON(`${CFG.data[0]}tickers.json`).catch(() => []);
const loadPeers = () => getJSON(`${CFG.data[0]}peers.json`).catch(() => ({}));

function latestPerTicker(entries) {
  const out = new Map();
  for (const e of entries) if (!out.has(e.ticker)) out.set(e.ticker, e);
  return [...out.values()];
}

function companyName(ticker, fallback, tickers) {
  const t = tickers.find((x) => x.ticker === ticker);
  if (t) return lang() === "ar" && t.name_ar ? t.name_ar : t.name;
  return fallback || code(ticker);
}

function rowHtml(e, tickers) {
  const name = companyName(e.ticker, e.company, tickers);
  return `<a class="row" href="#/report/${encodeURIComponent(e.ticker)}/${e.as_of}">
    <span class="name">${esc(name)}<span class="code">${esc(code(e.ticker))}</span></span>
    ${ratingHtml(e.rating)}
    <span class="conf">${esc(e.confidence)}%</span>
    <span class="date">${esc(fmtDate(e.as_of))}</span></a>`;
}

// ---------- search ----------
function normalize(s) {
  return String(s || "").toLowerCase().normalize("NFKD").replace(/[\u064B-\u065F\u0670]/g, "")
    .replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").replace(/[^\p{L}\p{N}\s]/gu, "").trim();
}

function searchWidget(tickers, entries) {
  const wrap = document.createElement("div");
  wrap.className = "search";
  wrap.innerHTML = `<label class="search-box">${ICON.search}<input type="search" autocomplete="off" spellcheck="false" aria-label="${esc(T("search_ph"))}" placeholder="${esc(T("search_ph"))}"></label><div class="suggest" role="listbox"></div>`;
  const input = wrap.querySelector("input");
  const box = wrap.querySelector(".suggest");
  const latest = new Map(latestPerTicker(entries).map((e) => [e.ticker, e]));
  const pool = new Map();
  for (const t of tickers) pool.set(t.ticker, { ticker: t.ticker, name: t.name, name_ar: t.name_ar, aliases: t.aliases || [] });
  for (const e of latest.values()) if (!pool.has(e.ticker)) pool.set(e.ticker, { ticker: e.ticker, name: e.company || code(e.ticker), aliases: [] });
  let items = [];
  let hl = 0;

  const go = (item) => {
    const e = latest.get(item.ticker);
    location.hash = e ? `#/report/${encodeURIComponent(e.ticker)}/${e.as_of}` : `#/live/${encodeURIComponent(item.ticker)}`;
  };
  const render = () => {
    const q = normalize(input.value);
    if (!q) { box.classList.remove("open"); items = []; return; }
    items = [...pool.values()].filter((p) =>
      [p.ticker, code(p.ticker), p.name, p.name_ar, ...p.aliases].some((v) => v && normalize(v).includes(q)),
    ).slice(0, 6);
    if (!items.length && /^\d{4}$/.test(q)) items = [{ ticker: `${q}.SR`, name: `${q}.SR`, aliases: [] }];
    hl = 0;
    box.innerHTML = items.length
      ? items.map((p, i) => `<button type="button" role="option" data-i="${i}" class="${i === 0 ? "hl" : ""}"><span>${esc(lang() === "ar" && p.name_ar ? p.name_ar : p.name)} <span class="code mono muted">${esc(code(p.ticker))}</span></span><span class="hint">${latest.has(p.ticker) ? esc(T("search_report")) : esc(T("search_live"))}</span></button>`).join("")
      : `<div class="hint" style="padding:12px 18px">${esc(T("search_none"))}</div>`;
    box.classList.add("open");
  };
  input.addEventListener("input", render);
  input.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      if (!items.length) return;
      hl = (hl + (ev.key === "ArrowDown" ? 1 : items.length - 1)) % items.length;
      box.querySelectorAll("button").forEach((b, i) => b.classList.toggle("hl", i === hl));
    } else if (ev.key === "Enter" && items[hl]) {
      go(items[hl]);
    } else if (ev.key === "Escape") {
      box.classList.remove("open");
    }
  });
  box.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-i]");
    if (b) go(items[Number(b.dataset.i)]);
  });
  document.addEventListener("click", (ev) => { if (!wrap.contains(ev.target)) box.classList.remove("open"); });
  return wrap;
}

// ---------- pages ----------
async function pageHome() {
  const [{ entries }, tickers] = await Promise.all([loadIndex(), loadTickers()]);
  const latest = latestPerTicker(entries).slice(0, 5);
  app.innerHTML = `
    <section class="hero">
      <svg class="hero-art" viewBox="0 0 1200 360" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="hg" x1="0" x2="1"><stop offset="0" stop-color="var(--green)" stop-opacity="0"/><stop offset="1" stop-color="var(--green)" stop-opacity="0.16"/></linearGradient></defs>
        <path d="M640 260 L1200 40 L1200 200 Z" fill="url(#hg)"/>
        <path d="M0 330 L320 220 L600 275 L1110 70" fill="none" stroke="var(--green)" stroke-opacity="0.35" stroke-width="2"/>
        <circle cx="1110" cy="70" r="8" fill="var(--green)" fill-opacity="0.4"/>
      </svg>
      <h1>${esc(T("hero_title"))}</h1>
      <p class="lead">${esc(T("hero_lead"))}</p>
      <div id="search-slot"></div>
    </section>
    <section class="section">
      <div class="section-head"><h2>${esc(T("latest"))}</h2><a href="#/archive">${esc(T("all_reports"))}</a></div>
      <div class="rows">${latest.length ? latest.map((e) => rowHtml(e, tickers)).join("") : `<div class="empty">${esc(T("no_reports"))}</div>`}</div>
    </section>
    <section class="section">
      <h2>${esc(T("how"))}</h2>
      <div class="how">
        <div>${ICON.read}<h3>${esc(T("how_read"))}</h3><p>${esc(T("how_read_t"))}</p></div>
        <div>${ICON.scale}<h3>${esc(T("how_debate"))}</h3><p>${esc(T("how_debate_t"))}</p></div>
        <div>${ICON.check.replace(/20/g, "24")}<h3>${esc(T("how_decide"))}</h3><p>${esc(T("how_decide_t"))}</p></div>
      </div>
    </section>`;
  app.querySelector("#search-slot").replaceWith(searchWidget(tickers, entries));
}

async function pageArchive() {
  const [{ entries, updated }, tickers] = await Promise.all([loadIndex(), loadTickers()]);
  const chips = (RATINGS[CFG.rating_style] || RATINGS.outlook).chips[lang()];
  const state = { q: "", bucket: null, sort: "newest" };
  app.innerHTML = `
    <div class="archive">
      <h1>${esc(T("archive"))}</h1>
      <p class="meta">${esc(T("n_reports", entries.length))}${updated ? ` · ${esc(T("updated"))} ${esc(fmtDate(updated))}` : ""}</p>
      <label class="search search-box" style="margin-top:32px">${ICON.search}<input type="search" id="flt" autocomplete="off" placeholder="${esc(T("search_ph"))}" aria-label="${esc(T("search_ph"))}"></label>
      <div class="toolbar">
        <div class="chips" role="group">
          <button type="button" data-b="" aria-pressed="true">${esc(T("all"))}</button>
          <button type="button" data-b="1" aria-pressed="false">${esc(chips[0])}</button>
          <button type="button" data-b="0" aria-pressed="false">${esc(chips[1])}</button>
          <button type="button" data-b="-1" aria-pressed="false">${esc(chips[2])}</button>
        </div>
        <label class="sort">${esc(T("sort"))}
          <select id="sort">
            <option value="newest">${esc(T("newest"))}</option>
            <option value="oldest">${esc(T("oldest"))}</option>
            <option value="confidence">${esc(T("most_confident"))}</option>
            <option value="az">${esc(T("az"))}</option>
          </select>
        </label>
      </div>
      <div class="rows" id="list"></div>
    </div>`;
  const list = app.querySelector("#list");
  const draw = () => {
    const q = normalize(state.q);
    let rows = entries.filter((e) => {
      if (state.bucket !== null && ratingBucket(e.rating) !== state.bucket) return false;
      if (!q) return true;
      const t = tickers.find((x) => x.ticker === e.ticker) || {};
      return [e.ticker, code(e.ticker), e.company, t.name, t.name_ar, ...(t.aliases || [])].some((v) => v && normalize(v).includes(q));
    });
    if (state.sort === "oldest") rows = [...rows].reverse();
    if (state.sort === "confidence") rows = [...rows].sort((a, b) => b.confidence - a.confidence);
    if (state.sort === "az") rows = [...rows].sort((a, b) => companyName(a.ticker, a.company, tickers).localeCompare(companyName(b.ticker, b.company, tickers), lang()));
    list.innerHTML = rows.length ? rows.map((e) => rowHtml(e, tickers)).join("") : `<div class="empty">${esc(entries.length ? T("no_match") : T("no_reports"))}</div>`;
  };
  app.querySelector("#flt").addEventListener("input", (ev) => { state.q = ev.target.value; draw(); });
  app.querySelector("#sort").addEventListener("change", (ev) => { state.sort = ev.target.value; draw(); });
  app.querySelectorAll(".chips button").forEach((b) =>
    b.addEventListener("click", () => {
      state.bucket = b.dataset.b === "" ? null : Number(b.dataset.b);
      app.querySelectorAll(".chips button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      draw();
    }),
  );
  draw();
}

// Citation numbering shared by one report page.
function makeCiter(report) {
  const facts = new Map(report.facts.map((f) => [f.id, f]));
  const sources = new Map(report.sources.map((s) => [s.id, s]));
  const order = [];
  const num = new Map();
  const ref = (kind, id) => {
    const key = `${kind}:${id}`;
    if (!num.has(key)) {
      if (kind === "F" && !facts.has(id)) return "";
      if (kind === "S" && !sources.has(id)) return "";
      order.push(key);
      num.set(key, order.length);
    }
    const n = num.get(key);
    return `<sup class="cite"><a href="#src-${n}" data-src="${n}">[${n}]</a></sup>`;
  };
  const text = (raw) => esc(raw).replace(/\s*\[(F|S):([^\]\s]+)\]/g, (_, k, id) => ref(k, id));
  return { text, order, facts, sources };
}

function factValue(f) {
  const v = f.value;
  if (v == null) return "–";
  if (typeof v === "string") return v;
  switch (f.unit) {
    case "ratio": return pct(v, 1);
    case "x": return `${numFmt(v, 1)}x`;
    case "SAR": return Math.abs(v) >= 1e9 ? `${numFmt(v / 1e9, 2)} ${lang() === "ar" ? "مليار ريال" : "bn SAR"}` : Math.abs(v) >= 1e6 ? `${numFmt(v / 1e6, 1)} ${lang() === "ar" ? "مليون ريال" : "mn SAR"}` : `${numFmt(v, 0)} SAR`;
    case "SAR/share": return `${numFmt(v, 2)} SAR`;
    case "count": case "shares": return numFmt(v, 0);
    case "pct_points": return `${numFmt(v, 2)} pp`;
    default: return numFmt(v, 2);
  }
}

const SECTION_KEYS = ["Investment view", "Fundamentals and valuation", "Technical picture", "Forecast", "News and sentiment", "Shariah screen", "Bull vs. bear", "Risks"];

function sectionsOf(report) {
  const l = report.languages[lang()] ? lang() : "en";
  const loc = report.languages[l];
  const en = report.languages.en || loc;
  const byKey = {};
  en.sections.forEach((s, i) => {
    const key = SECTION_KEYS.find((k) => k.toLowerCase() === s.heading.toLowerCase()) || s.heading;
    byKey[key] = loc.sections[i] || s;
  });
  return { loc, byKey, l };
}

function sliceChart(chart, n) {
  const k = Math.max(0, chart.close.length - n);
  return Object.fromEntries(Object.entries(chart).map(([key, v]) => [key, Array.isArray(v) ? v.slice(k) : v]));
}

function sectionHtml(section, citer, withHeading = false) {
  if (!section) return "";
  const head = withHeading ? `<h3>${esc(section.heading)}</h3>` : "";
  return head + section.paragraphs.map((p) => `<p>${citer.text(p)}</p>`).join("");
}

function accordion(title, value, body, cls = "") {
  return `<details><summary><span>${esc(title)}</span><span class="val ${cls}">${value}${ICON.chev}</span></summary><div class="body">${body}</div></details>`;
}

function renderReport(report, entry, tickers, peers) {
  const citer = makeCiter(report);
  const { loc, byKey, l } = sectionsOf(report);
  const name = companyName(report.ticker, report.company, tickers);
  const sectorWord = (STRINGS[lang()].sectors || {})[report.sector] || report.sector || "";
  const fact = (id) => citer.facts.get(id);

  // Key numbers
  const kpi = (id, label, peerKey) => {
    const f = fact(id);
    if (!f || f.value == null) return "";
    const peer = peers[peerKey];
    const pf = peer == null ? "" : `<div class="s">${esc(T("basket_median"))} ${esc(factValue({ ...f, value: peer }))}</div>`;
    return `<div class="kpi"><div class="k">${esc(label)}</div><div class="v">${esc(factValue(f))}</div>${pf}</div>`;
  };
  const kpis = [kpi("val.pe_ttm", T("pe"), "val.pe_ttm"), kpi("fund.roe", T("roe"), "fund.roe"), kpi("val.dividend_yield_ttm", T("div_yield"), "val.dividend_yield_ttm")].filter(Boolean);

  // Both sides: verified one-liners, else the last debate theses (English only)
  const lastTurn = (side) => [...report.debate].reverse().find((t) => t.side === side);
  const bull = loc.bull_case || (l === "en" ? lastTurn("bull")?.thesis : "") || "";
  const bear = loc.bear_case || (l === "en" ? lastTurn("bear")?.thesis : "") || "";

  // Shariah
  const sh = report.shariah;
  const shStatus = sh ? { pass: ["shariah_pass", "ok"], fail: ["shariah_fail", "bad"] }[sh.status] || ["shariah_na", ""] : ["shariah_na", ""];
  const shBody = sectionHtml(byKey["Shariah screen"], citer) +
    (sh && sh.proxies && sh.proxies.length ? `<p class="small">${esc(T("proxies"))}: ${esc(sh.proxies.join(", "))}</p>` : "") +
    (sh ? `<p class="small">${esc(lang() === "ar" ? "" : sh.disclaimer)}</p>` : "");

  // Chart signals
  const trendRaw = fact("ind.trend")?.value || "";
  const trend = (STRINGS[lang()].trend || {})[trendRaw] || (trendRaw ? T("shariah_na") : "–");
  const techBody = sectionHtml(byKey["Technical picture"], citer);

  // News
  const nCount = report.news.length || Number(fact("news.count")?.value || 0);
  const sMean = fact("news.sentiment_mean")?.value;
  const mood = sMean == null ? null : sMean > 0.15 ? "positive" : sMean < -0.15 ? "negative" : "neutral";
  const newsVal = nCount ? `${esc(T("n_articles", nCount))}${mood ? `, ${esc(STRINGS[lang()].mostly[mood])}` : ""}` : esc(T("no_news"));
  const newsItems = report.news.map((n) => {
    const s = citer.sources.get(n.source_id) || {};
    const gist = lang() === "en" && n.gist ? `<div>${esc(n.gist)}</div>` : "";
    return `<div class="news-item">${gist}<div class="src">${esc(s.publisher || "")}${s.published_at ? ` · ${esc(fmtDate(s.published_at))}` : ""} · <a href="${safeUrl(s.url || n.url)}" rel="noopener nofollow" target="_blank">${esc(lang() === "ar" ? "الرابط" : "Link")}</a></div></div>`;
  }).join("");
  const newsBody = sectionHtml(byKey["News and sentiment"], citer) + newsItems + (report.news.length ? `<p class="small">${esc(T("gist_note"))}</p>` : "");

  // Full analysis
  const fullKeys = ["Investment view", "Fundamentals and valuation", "Forecast", "Bull vs. bear", "Risks"];
  const known = new Set(SECTION_KEYS);
  const extra = Object.keys(byKey).filter((k) => !known.has(k));
  let full = [...fullKeys, ...extra].map((k) => sectionHtml(byKey[k], citer, true)).join("");
  if (lang() === "en" && report.debate.length) {
    full += `<h3>${esc(T("debate_rounds"))}</h3>` + report.debate.map((t) =>
      `<p><b>${t.side === "bull" ? "▲ " + esc(T("for_side")) : "▼ " + esc(T("against_side"))}, ${esc(T("round"))} ${t.round}.</b> ${citer.text(t.thesis)}</p>`).join("");
  }

  // Price chart (needs the chart's real layout width)
  const recent = report.chart ? sliceChart(report.chart, 125) : null;
  const chartSvg = recent ? priceChart(recent, report.forecast, { forecastLabel: T("forecast"), rtl: lang() === "ar", locale: lang() }) : "";

  // Sources (after all text is cited)
  const srcItems = citer.order.map((key, i) => {
    const [k, id] = [key.slice(0, 1), key.slice(2)];
    if (k === "F") {
      const f = citer.facts.get(id);
      const link = f.source_url ? ` · <a href="${safeUrl(f.source_url)}" rel="noopener nofollow" target="_blank">${esc(f.source)}</a>` : ` · ${esc(f.source)}`;
      return `<li id="src-${i + 1}"><span class="n">${i + 1}</span><span>${esc(f.label)}: <b class="mono">${esc(factValue(f))}</b>${f.period ? ` (${esc(f.period)})` : ""} · ${esc(fmtDate(f.as_of))}${link}</span></li>`;
    }
    const s = citer.sources.get(id);
    return `<li id="src-${i + 1}"><span class="n">${i + 1}</span><span>${esc(s.publisher || s.kind)}${s.published_at ? ` · ${esc(fmtDate(s.published_at))}` : ""} · <a href="${safeUrl(s.url)}" rel="noopener nofollow" target="_blank">${esc(lang() === "ar" ? "الرابط" : "Link")}</a></span></li>`;
  }).join("");

  const mdLink = entry ? `${entry.base}${entry.path}/report.${l}.md` : null;
  const summaryHtml = citer.text(loc.executive_summary);
  const warnings = (report.warnings || []).length && lang() === "en" ? `<p class="warn">${report.warnings.map(esc).join("<br>")}</p>` : "";

  app.innerHTML = `
    <p class="note">${esc(T("research_note"))}</p>
    <a class="back" href="#/archive">${ICON.back}${esc(T("archive"))}</a>
    <h1>${esc(name)}</h1>
    <p class="meta"><span class="mono">${esc(code(report.ticker))}</span>${sectorWord ? ` · ${esc(sectorWord)}` : ""} · ${esc(T("updated_on"))} ${esc(fmtDate(report.as_of))}</p>
    <div class="card">
      <div class="verdict">${ratingHtml(report.rating)}<span class="conf"><b>${esc(report.confidence)}%</b> ${esc(T("confident"))}</span></div>
      <p class="summary">${summaryHtml}</p>
    </div>
    ${chartSvg ? `<section class="block"><h2>${esc(T("price_forecast"))}</h2>${chartSvg}${report.forecast ? `<p class="caption">${esc(T("chart_caption"))}</p>` : ""}</section>` : ""}
    ${kpis.length ? `<section class="block"><h2>${esc(T("key_numbers"))}</h2><div class="kpis">${kpis.join("")}</div></section>` : ""}
    ${bull || bear ? `<section class="block"><h2>${esc(T("both_sides"))}</h2><div class="sides">
      ${bull ? `<div class="side"><div class="who">▲ ${esc(T("for_side"))}</div><p>${citer.text(bull)}</p></div>` : ""}
      ${bear ? `<div class="side against"><div class="who">▼ ${esc(T("against_side"))}</div><p>${citer.text(bear)}</p></div>` : ""}
    </div></section>` : ""}
    <div class="acc">
      ${accordion(T("shariah"), `${shStatus[1] === "ok" ? ICON.check : ""}${esc(T(shStatus[0]))}`, shBody, shStatus[1])}
      ${accordion(T("chart_signals"), esc(trend), techBody)}
      ${accordion(T("news"), newsVal, newsBody)}
      ${accordion(T("full_analysis"), esc(T("full_analysis_v")), full)}
      ${accordion(T("sources"), esc(T("n_sources", citer.order.length)), `<ol class="sources">${srcItems}</ol><p class="small">${esc(T("model"))}: ${esc(report.llm)}${report.forecast_model ? ` · ${esc(report.forecast_model)}` : ""} · ${esc(T("generated"))} ${esc(fmtDate(report.generated_at))}</p>`)}
    </div>
    ${warnings}
    <div class="actions">
      <button type="button" id="pdf">${esc(T("download_pdf"))}</button>
      ${mdLink ? `<a href="${esc(mdLink)}" download>${esc(T("markdown"))}</a>` : ""}
      <button type="button" id="copy">${esc(T("copy_link"))}</button>
    </div>`;

  app.querySelector("#pdf").addEventListener("click", () => {
    app.querySelectorAll(".acc details").forEach((d) => (d.open = true));
    window.print();
  });
  app.querySelector("#copy").addEventListener("click", async (ev) => {
    try { await navigator.clipboard.writeText(location.href); ev.target.textContent = T("copied"); } catch { /* ignore */ }
  });
  app.addEventListener("click", (ev) => {
    const a = ev.target.closest("a[data-src]");
    if (!a) return;
    ev.preventDefault();
    const det = app.querySelectorAll(".acc details");
    det[det.length - 1].open = true;
    const li = document.getElementById(`src-${a.dataset.src}`);
    if (li) { li.scrollIntoView({ behavior: "smooth", block: "center" }); li.animate([{ background: "var(--green-soft)" }, { background: "transparent" }], { duration: 1600 }); }
  });
}

async function pageReport(ticker, asOf) {
  const [{ entries }, tickers, peers] = await Promise.all([loadIndex(), loadTickers(), loadPeers()]);
  if (ticker === "live" && liveReport) return renderReport(liveReport, null, tickers, peers);
  const entry = entries.find((e) => e.ticker === ticker && e.as_of === asOf);
  if (!entry) { app.innerHTML = `<h1>${esc(T("not_found"))}</h1><a class="back" href="#/archive">${ICON.back}${esc(T("archive"))}</a>`; return; }
  const report = await getJSON(`${entry.base}${entry.path}/report.json`);
  renderReport(report, entry, tickers, peers);
}

// ---------- live analysis ----------
function typeInto(el, text) {
  clearInterval(el._timer);
  el.textContent = "";
  let i = 0;
  el._timer = setInterval(() => {
    i += 2;
    el.textContent = text.slice(0, i);
    if (i >= text.length) clearInterval(el._timer);
  }, 18);
}

const STAGES = [
  { key: "collect", nodes: ["collect"] },
  { key: "analysts", nodes: ["fundamental_analyst", "technical_analyst", "forecast_analyst"] },
  { key: "news", nodes: ["news_analyst"] },
  { key: "shariah", nodes: ["shariah_screener"] },
  { key: "debate", nodes: ["bull", "bear"] },
  { key: "final", nodes: ["risk_manager", "research_director", "report_writer", "verifier", "finalize", "translate"] },
];
// Nodes after which their stage is certainly finished (debate and final end when the next stage starts).
const TERMINAL = new Set(["collect", "forecast_analyst", "news_analyst", "shariah_screener"]);
const stageOf = (node) => STAGES.findIndex((s) => s.nodes.includes(node));

async function pageLive(ticker) {
  const [{ entries }, tickers] = await Promise.all([loadIndex(), loadTickers()]);
  const symbol = /^\d{4}$/.test(ticker) ? `${ticker}.SR` : ticker.toUpperCase();
  const saved = latestPerTicker(entries).find((e) => e.ticker === symbol);
  const name = companyName(symbol, saved?.company, tickers);
  const banner = saved ? `<div class="banner"><span>${esc(T("saved_ready", fmtDate(saved.as_of)))}</span><a href="#/report/${encodeURIComponent(saved.ticker)}/${saved.as_of}">${esc(T("open_now"))} ${ICON.arrow}</a></div>` : "";
  if (!CFG.live_space) {
    app.innerHTML = `${banner}<h1>${esc(name)}</h1><p class="lead">${esc(T("live_off"))}</p><p class="muted">${esc(T("live_off_hint"))}</p><p><a class="btn" href="#/archive">${esc(T("all_reports"))}</a></p>`;
    return;
  }
  app.innerHTML = `${banner}
    <h1>${esc(T("live_title", name))}</h1>
    <p class="lead" id="sub">${esc(T("live_sub"))}</p>
    ${CFG.live_space.startsWith("/") ? "" : `<p class="muted">${esc(T("live_limit"))} <a href="https://github.com/RydynaAi/mizan#run-it-on-your-computer" target="_blank" rel="noopener">${esc(T("run_local"))}</a></p>`}
    <div class="bar"><i id="bar" style="width:2%"></i></div>
    <div class="steps" id="steps"></div>
    <div class="card writing" id="writing" hidden><div class="who" id="who"></div><p class="caret" id="wtext"></p></div>`;
  const run = { stages: STAGES.map(() => ({ state: "pending", start: null, end: null, error: null })), current: 0, done: false };
  liveRun = run;
  const draw = () => {
    if (liveRun !== run) return;
    const el = app.querySelector("#steps");
    if (!el) return;
    el.innerHTML = run.stages.map((s, i) => {
      const label = esc(T(`stage_${STAGES[i].key}`));
      const secs = s.end && s.start ? Math.round((s.end - s.start) / 1000) : null;
      const time = secs != null ? `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}` : "";
      if (s.state === "done") return `<div class="step done"><span class="ico">${ICON.check}</span><span class="txt">${label}</span><span class="right">${time}</span></div>`;
      if (s.state === "error") return `<div class="step error"><span class="ico">${ICON.cross}</span><span class="txt">${label}<div class="err">${esc(s.error)}</div></span><button class="btn" type="button" data-retry>${esc(T("try_again"))}</button></div>`;
      if (s.state === "running") return `<div class="step running"><span class="ico" style="color:var(--green)">${ICON.spin}</span><span class="txt">${label}</span><span class="right">${esc(s.note || T("in_progress"))}</span></div>`;
      return `<div class="step pending"><span class="ico">${ICON.ring}</span><span class="txt">${label}</span><span class="right"></span></div>`;
    }).join("");
    const doneCount = run.stages.filter((s) => s.state === "done").length;
    app.querySelector("#bar").style.width = `${Math.max(2, (doneCount / STAGES.length) * 100)}%`;
    el.querySelectorAll("[data-retry]").forEach((b) => b.addEventListener("click", () => pageLive(ticker)));
  };
  const startStage = (i, note) => {
    for (let j = 0; j < i; j++) if (run.stages[j].state !== "done") { run.stages[j].state = "done"; run.stages[j].end = run.stages[j].end || Date.now(); if (!run.stages[j].start) run.stages[j].start = run.stages[j].end; }
    const s = run.stages[i];
    if (s && s.state === "pending") { s.state = "running"; s.start = Date.now(); }
    if (s && note !== undefined) s.note = note;
    run.current = i;
  };
  const fail = (message) => {
    const s = run.stages[run.current] || run.stages[0];
    s.state = "error"; s.error = message; draw();
  };
  startStage(0); draw();

  try {
    const { Client } = await import("./vendor/gradio-client.js");
    // A path ("/live/") means the same local server (`mizan serve`); otherwise a Space id or URL.
    const target = CFG.live_space.startsWith("/") ? new URL(CFG.live_space, location.href).href : CFG.live_space;
    const client = await Client.connect(target, { events: ["data", "status"] });
    // Only the language on screen: an English-only run skips translation and needs far less GPU.
    const job = client.submit("/analyze", { ticker: symbol, language: lang() === "ar" ? "ar" : "en" });
    for await (const msg of job) {
      if (liveRun !== run) { job.cancel?.(); return; }
      if (msg.type === "status") {
        if (msg.stage === "pending" && msg.queue) { startStage(run.current, T("queue", msg.position)); draw(); }
        if (msg.stage === "error") {
          const m = String(msg.message || "");
          fail(liveError(m));
          return;
        }
        continue;
      }
      if (msg.type !== "data") continue;
      const event = JSON.parse(msg.data[0]);
      if (event.type === "error") { fail(liveError(event.message)); return; }
      if (event.type === "progress") {
        const i = stageOf(event.node);
        if (i < 0) continue;
        startStage(i);
        run.stages[i].note = undefined;
        if (TERMINAL.has(event.node) && run.stages[i + 1]) startStage(i + 1);
        if ((event.node === "bull" || event.node === "bear") && event.text) {
          const w = app.querySelector("#writing");
          w.hidden = false;
          w.classList.toggle("for", event.node === "bull");
          app.querySelector("#who").textContent = `${event.node === "bull" ? "▲ " + T("for_side") : "▼ " + T("against_side")} · ${T("writing_now")}`;
          typeInto(app.querySelector("#wtext"), lang() === "ar" ? "" : event.text.replace(/\s*\[(F|S):[^\]]+\]/g, ""));
        }
        draw();
      }
      if (event.type === "report") {
        run.stages.forEach((s) => { if (s.state !== "done") { s.state = "done"; s.end = Date.now(); s.start = s.start || s.end; } });
        draw();
        liveReport = event.report;
        cache.clear();
        location.hash = "#/report/live/now";
        return;
      }
    }
  } catch (err) {
    const m = String((err && err.message) || "");
    fail(liveError(m));
  }
}

// Plain, bilingual wording for errors from the live Space; Hugging Face's own text is English
// and full of links, so it is never shown as is.
function liveError(raw) {
  const m = String(raw || "");
  if (/quota|GPU limit/i.test(m)) {
    const wait = m.match(/Try again in (\d+):(\d+)/i);
    return wait ? `${T("quota")} ${T("retry_in", +wait[1], +wait[2])}` : T("quota");
  }
  if (/aborted|exceeding its requested duration/i.test(m)) return T("gpu_short");
  if (/could not be accessed|could not resolve|401|403|404|not found|sleeping|building|proxy token/i.test(m)) return T("live_unreachable");
  return m ? `${T("live_failed")} ${m.replace(/https?:\S+/g, "").trim()}` : T("live_failed");
}

// ---------- backtest ----------
async function pageBacktest() {
  let bt;
  try { bt = await getJSON(`${CFG.data[0]}backtest.json`); } catch { bt = null; }
  if (!bt || !bt.metrics || !bt.metrics.length) {
    app.innerHTML = `<h1>${esc(T("bt_title"))}</h1><p class="lead">${esc(T("bt_none"))}</p>`;
    return;
  }
  const m = bt.metrics.find((x) => x.horizon === 21 && x.curve && x.curve.length) || bt.metrics.find((x) => x.curve && x.curve.length) || bt.metrics[0];
  const s = bt.settings;
  const kpi = (cls, label, ret, dd) => `<div class="kpi"><div class="legend"><i style="border-color:${cls}"></i>${esc(label)}</div><div class="v">${esc(signedPct(ret))}</div><div class="s">${esc(T("worst_drop"))} ${esc(signedPct(dd))}</div></div>`;
  const chart = m.curve && m.curve.length ? growthChart(m.curve, { locale: lang(), start: s.start }) : "";
  app.innerHTML = `
    <h1>${esc(T("bt_title"))}</h1>
    <p class="lead">${esc(T("bt_lead", fmtDate(s.start), fmtDate(s.end)))}</p>
    <p class="note" style="margin-top:8px"><span class="tag">${esc((STRINGS[lang()].bt_mode || {})[s.mode] || s.mode)}</span><span>${esc(m.observations)} ${esc(T("obs"))} · ${m.horizon}d</span></p>
    <section class="block" style="margin-top:40px"><div class="kpis">
      ${kpi("var(--green)", T("bt_strategy"), m.strategy_return, m.max_drawdown_strategy)}
      ${kpi("var(--chart-line)", T("bt_basket"), m.basket_return, m.max_drawdown_basket)}
      ${kpi("var(--muted); border-top-style:dashed", T("bt_tasi"), m.benchmark_return, m.max_drawdown_benchmark)}
    </div></section>
    ${chart ? `<section class="block">${chart}</section>` : ""}
    <div class="acc">
      ${accordion(T("bt_hit"), esc(T("bt_hit_v", pct(m.hit_rate_positive, 0), pct(m.hit_rate_negative, 0))), `<p>${esc(T("bt_hit_body", m.horizon))}</p>`)}
      ${accordion(T("bt_how"), esc(T("bt_how_v")), T("bt_how_body").map((p) => `<p>${esc(p)}</p>`).join(""))}
      ${accordion(T("bt_limits"), esc(T("bt_limits_v")), `<ul>${T("bt_limits_body").map((p) => `<li>${esc(p)}</li>`).join("")}</ul>`)}
    </div>`;
}

function pageAbout() {
  const ar = lang() === "ar";
  app.innerHTML = `<div class="prose">
    <h1>${esc(T("about_title"))}</h1>
    <p class="lead">${esc(T("hero_lead"))}</p>
    ${ar ? `
      <h2>إخلاء المسؤولية</h2>
      <p>ميزان أداة بحثية وتعليمية مفتوحة المصدر. ما يعرضه ليس نصيحة استثمارية ولا توصية بشراء أو بيع أي ورقة مالية، وهو غير مرخص من هيئة السوق المالية. الفحص الشرعي حساب آلي وفق معايير منشورة وليس فتوى. قد تحتوي البيانات والتحليلات على أخطاء أو تأخير. استشر مستشارًا مرخصًا قبل أي قرار استثماري.</p>
      <h2>من أين تأتي الأرقام</h2>
      <p>كل رقم يحسبه الكود من بيانات مجانية، ولا يخترعه النموذج اللغوي. ويتحقق مدقق آلي من أن كل رقم في التقرير مأخوذ من سجل الحقائق ومنسوب لمصدره.</p>
      <h2>الأخبار</h2>
      <p>يعرض ميزان ملخصًا قصيرًا بصياغته الخاصة مع رابط للناشر، ولا ينقل العناوين أو النصوص حرفيًا.</p>` : `
      <h2>Disclaimer</h2>
      <p>Mizan is an open-source research and educational tool. Nothing here is investment advice or a recommendation to buy or sell any security, and Mizan is not licensed by the Capital Market Authority. The Shariah screen is an automated calculation against published standards, not a fatwa. Data and analysis may contain errors or delays. Consult a licensed adviser before making any investment decision.</p>
      <h2>Where the numbers come from</h2>
      <p>Every number is computed by code from free data, never invented by the language model. An automated verifier checks that each number in a report comes from the fact registry and cites its source.</p>
      <h2>News</h2>
      <p>Mizan shows a short gist in its own words with a link to the publisher. It never copies headlines or articles.</p>`}
    <p><a href="https://github.com/RydynaAi/mizan" rel="noopener" class="btn">GitHub</a></p></div>`;
}

// ---------- router ----------
async function route() {
  const parts = location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
  const [page, a, b] = parts;
  if (page !== "live") liveRun = null;
  document.querySelectorAll("[data-route]").forEach((el) => el.classList.toggle("active", el.dataset.route === page || (page === "report" && el.dataset.route === "archive")));
  app.classList.toggle("wide", false);
  try {
    if (!page) await pageHome();
    else if (page === "archive") await pageArchive();
    else if (page === "report") await pageReport(a, b);
    else if (page === "live") await pageLive(a || "");
    else if (page === "backtest") await pageBacktest();
    else if (page === "about") pageAbout();
    else await pageHome();
  } catch (err) {
    console.error(err);
    app.innerHTML = `<h1>${esc(T("load_error"))}</h1>`;
  }
  if (page !== "report" || !b) window.scrollTo(0, 0);
}

function applyChrome() {
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = T(el.dataset.i18n); });
  document.title = lang() === "ar" ? "ميزان · أبحاث الأسهم السعودية بالذكاء الاصطناعي" : "Mizan · AI research for Saudi stocks";
}

document.getElementById("lang-toggle").addEventListener("click", () => {
  const next = lang() === "ar" ? "en" : "ar";
  localStorage.setItem("mizan.lang", next);
  root.lang = next;
  root.dir = next === "ar" ? "rtl" : "ltr";
  applyChrome();
  if (!location.hash.startsWith("#/live")) route();
});
document.getElementById("theme-toggle").addEventListener("click", () => {
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  localStorage.setItem("mizan.theme", next);
});
window.addEventListener("beforeprint", () => app.querySelectorAll("details").forEach((d) => (d.open = true)));
window.addEventListener("hashchange", route);
applyChrome();
route();
