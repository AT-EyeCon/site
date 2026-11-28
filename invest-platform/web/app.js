"use strict";
/* Invest Research web client. No framework, no build step.
   Accessibility rules followed throughout: every page sets document.title and moves focus to its h1;
   status changes go to the polite live region; every chart has a text summary and a data table;
   up/down is always written in words and arrows, never colour alone. */

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const store = {
  get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode */ } },
};

function setToken(t) {
  store.set("token", t);
  // Same-site cookie so plain links (report downloads) authenticate too.
  document.cookie = `invest_token=${encodeURIComponent(t)}; path=/; SameSite=Strict${location.protocol === "https:" ? "; Secure" : ""}${t ? "" : "; max-age=0"}`;
}
function announce(msg) { const el = $("#announce"); el.textContent = ""; setTimeout(() => { el.textContent = msg; }, 50); }

async function api(path, opts = {}) {
  const headers = { ...(opts.headers || {}) };
  const token = store.get("token", "");
  if (token) headers.Authorization = `Bearer ${token}`;
  if (opts.json !== undefined) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); }
  const res = await fetch(`/api${path}`, { ...opts, headers });
  if (res.status === 401) {
    const t = prompt("This server needs an access token. Enter it:");
    if (t) { setToken(t); return api(path, opts); }
  }
  const ct = res.headers.get("content-type") || "";
  const body = ct.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error(typeof body === "object" ? body.detail || JSON.stringify(body) : body);
  return body;
}

// ------------------------------------------------------------------ formatting
const num = (v, d = 2) => (v === null || v === undefined || Number.isNaN(v) ? "n/a" : Number(v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
const money = (v) => (v === null || v === undefined ? "n/a" : `$${num(v)}`);
const pct = (v, d = 1) => (v === null || v === undefined ? "n/a" : `${num(v, d)}%`);
function signed(v, unit = "%", d = 2) {
  if (v === null || v === undefined) return "n/a";
  const word = v > 0 ? "up" : v < 0 ? "down" : "unchanged";
  const arrow = v > 0 ? "▲" : v < 0 ? "▼" : "■";
  const cls = v > 0 ? "up" : v < 0 ? "down" : "";
  return `<span class="${cls}"><span aria-hidden="true">${arrow}</span> ${word} ${num(Math.abs(v), d)}${unit}</span>`;
}
function srcText(s) {
  if (!s) return "";
  const kind = { verified: "verified data", computed: "computed", demo: "DEMO synthetic data" }[s.kind] || s.kind;
  const parts = [`${esc(s.name)} (${kind})`];
  if (s.as_of) parts.push(`as of ${esc(s.as_of)}`);
  if (s.retrieved_at) parts.push(`retrieved ${esc(s.retrieved_at.replace("T", " ").replace("+00:00", " UTC"))}`);
  let out = parts.join(", ");
  if (s.note) out += `. ${esc(s.note)}`;
  if (s.url) out += ` <a href="${esc(s.url)}" rel="noopener noreferrer" target="_blank">Open source<span class="sr-only"> (opens in a new tab)</span></a>`;
  return out;
}
const tag = (kind) => `<span class="${kind}-tag">${{ verified: "Verified", computed: "Computed", demo: "DEMO", ai: "AI-generated" }[kind] || esc(kind)}</span>`;
const errBox = (e) => `<div class="error" role="alert"><strong>Problem:</strong> ${esc(e.message || e)}</div>`;

function table({ caption, cols, rows, id }) {
  return `<div class="table-wrap" ${id ? `id="${id}"` : ""}><table><caption>${caption}</caption><thead><tr>${cols
    .map((c) => `<th scope="col" class="${c.num ? "num" : ""}">${c.label}</th>`).join("")}</tr></thead><tbody>${rows
    .map((r) => `<tr>${cols.map((c, i) => (i === 0 ? `<th scope="row">${c.get(r)}</th>` : `<td class="${c.num ? "num" : ""}">${c.get(r)}</td>`)).join("")}</tr>`)
    .join("")}</tbody></table></div>`;
}

/* Line chart: SVG for sighted users, a sentence summary for everyone, and a full data table. */
function lineChart({ title, points, keys, labels, summary }) {
  if (!points.length) return "";
  const W = 800, H = 300, P = 44;
  const vals = points.flatMap((p) => keys.map((k) => p[k])).filter((v) => v !== null && v !== undefined);
  const lo = Math.min(...vals), hi = Math.max(...vals), span = hi - lo || 1;
  const x = (i) => P + (i / Math.max(1, points.length - 1)) * (W - 2 * P);
  const y = (v) => H - P - ((v - lo) / span) * (H - 2 * P);
  const paths = keys.map((k, n) => `<path class="s${n + 1}" d="${points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k]).toFixed(1)}`).join("")}"/>`).join("");
  const ticks = [lo, lo + span / 2, hi].map((v) => `<line class="grid" x1="${P}" x2="${W - P}" y1="${y(v)}" y2="${y(v)}"/><text x="2" y="${y(v) + 4}">${num(v, 0)}</text>`).join("");
  const id = `c${Math.random().toString(36).slice(2, 8)}`;
  const legend = keys.length > 1 ? `<p class="hint">Legend: ${labels.map((l, i) => `${esc(l)} = ${i ? "dashed line" : "solid line"}`).join("; ")}.</p>` : "";
  const step = Math.max(1, Math.floor(points.length / 60));
  const sampled = points.filter((_, i) => i % step === 0 || i === points.length - 1);
  return `<figure>
    <svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-labelledby="${id}-t ${id}-d" focusable="false">
      <title id="${id}-t">${esc(title)}</title><desc id="${id}-d">${esc(summary)}</desc>${ticks}${paths}
      <text x="${P}" y="${H - 10}">${esc(points[0].date)}</text><text x="${W - P - 80}" y="${H - 10}">${esc(points[points.length - 1].date)}</text>
    </svg>
    <figcaption><strong>${esc(title)}.</strong> ${esc(summary)}</figcaption>${legend}
    <details><summary>Data table for this chart (${sampled.length} rows${step > 1 ? `, every ${step}th trading day` : ""})</summary>
    ${table({ caption: esc(title), cols: [{ label: "Date", get: (r) => esc(r.date) }, ...keys.map((k, i) => ({ label: esc(labels[i]), num: true, get: (r) => num(r[k]) }))], rows: sampled })}
    </details></figure>`;
}

function chartSummary(points, key, label) {
  const first = points[0][key], last = points[points.length - 1][key];
  const vals = points.map((p) => p[key]);
  const hi = Math.max(...vals), lo = Math.min(...vals);
  const hiDate = points[vals.indexOf(hi)].date, loDate = points[vals.indexOf(lo)].date;
  const ch = (last / first - 1) * 100;
  return `${label} went from ${num(first)} on ${points[0].date} to ${num(last)} on ${points[points.length - 1].date}, ${ch >= 0 ? "up" : "down"} ${num(Math.abs(ch), 1)}%. High ${num(hi)} on ${hiDate}; low ${num(lo)} on ${loDate}.`;
}

// ------------------------------------------------------------------ page shell
const routes = {};
let firstRender = true; // on first load leave focus at the top so the skip link is the first Tab stop
function page(title, html) {
  document.title = `${title} · Invest Research`;
  const main = $("#main");
  main.innerHTML = `<h1 tabindex="-1">${esc(title)}</h1>${html}`;
  if (!firstRender) $("h1", main).focus();
  firstRender = false;
  document.querySelectorAll(".nav a").forEach((a) => a.toggleAttribute("aria-current", false));
  const cur = document.querySelector(`.nav a[href="${location.hash.split("?")[0]}"]`);
  if (cur) cur.setAttribute("aria-current", "page");
}
async function busy(btn, label, fn) {
  const old = btn.textContent;
  btn.disabled = true; btn.textContent = label; btn.setAttribute("aria-busy", "true");
  announce(label);
  try { return await fn(); } finally { btn.disabled = false; btn.textContent = old; btn.removeAttribute("aria-busy"); }
}

// ------------------------------------------------------------------ dashboard / watchlists
routes.dashboard = async () => {
  page("Dashboard", `<p>Your watchlists with the latest daily close. Pick a ticker to research it.</p><div id="wls">Loading watchlists…</div>
    <h2>New watchlist</h2><form id="new-wl" class="row"><div class="field"><label for="wl-name">Name</label><input id="wl-name" required maxlength="60"></div>
    <div class="field"><label for="wl-tickers">Tickers</label><input id="wl-tickers" aria-describedby="wl-hint" autocapitalize="characters"><p id="wl-hint" class="hint">Separate with commas, for example: VTI, AAPL, BND</p></div>
    <button class="primary">Create watchlist</button></form>`);
  $("#new-wl").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/watchlists", { method: "POST", json: { name: $("#wl-name").value, tickers: $("#wl-tickers").value.split(/[\s,]+/).filter(Boolean) } });
      announce("Watchlist created"); routes.dashboard();
    } catch (err) { $("#wls").insertAdjacentHTML("beforebegin", errBox(err)); }
  });
  try {
    const wls = await api("/watchlists");
    const parts = await Promise.all(wls.map(async (w) => {
      let quotes = [];
      try { quotes = await api(`/watchlists/${w.id}/quotes`); } catch (e) { return `<h2>${esc(w.name)}</h2>${errBox(e)}`; }
      const rows = quotes.map((q) => q);
      return `<section aria-labelledby="wl-${w.id}"><h2 id="wl-${w.id}">${esc(w.name)}</h2>
        ${rows.length ? table({
          caption: `${esc(w.name)}: latest close and one-day change`,
          cols: [
            { label: "Ticker", get: (q) => `<a href="#/research?t=${esc(q.ticker)}">${esc(q.ticker)}</a>` },
            { label: "Last close", num: true, get: (q) => (q.error ? "n/a" : money(q.price)) },
            { label: "Change since prior close", get: (q) => (q.error ? esc(q.error) : `${signed(q.change_pct)} (${money(q.change)})`) },
            { label: "Data date and source", get: (q) => (q.error ? "" : `${esc(q.date)}; ${srcText(q.source)}`) },
          ], rows,
        }) : "<p>This watchlist is empty.</p>"}
        <form class="row wl-edit" data-id="${w.id}"><div class="field"><label for="wl-e-${w.id}">Edit tickers in ${esc(w.name)}</label>
        <input id="wl-e-${w.id}" value="${esc(w.tickers.join(", "))}"></div><button>Save tickers</button>
        <button type="button" class="wl-del" data-id="${w.id}" data-name="${esc(w.name)}">Delete ${esc(w.name)}</button></form></section>`;
    }));
    $("#wls").innerHTML = parts.join("");
    document.querySelectorAll(".wl-edit").forEach((f) => f.addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await api(`/watchlists/${f.dataset.id}`, { method: "PUT", json: { tickers: $("input", f).value.split(/[\s,]+/).filter(Boolean) } }); announce("Saved"); routes.dashboard(); }
      catch (err) { f.insertAdjacentHTML("afterend", errBox(err)); }
    }));
    document.querySelectorAll(".wl-del").forEach((b) => b.addEventListener("click", async () => {
      if (!confirm(`Delete the watchlist ${b.dataset.name}?`)) return;
      await api(`/watchlists/${b.dataset.id}`, { method: "DELETE" }); announce("Deleted"); routes.dashboard();
    }));
  } catch (e) { $("#wls").innerHTML = errBox(e); }
};

// ------------------------------------------------------------------ research
routes.research = async (params) => {
  page("Research", `<form id="rs" class="row"><div class="field"><label for="rs-t">Ticker</label><input id="rs-t" required autocapitalize="characters" value="${esc(params.get("t") || "")}"></div>
    <fieldset class="field"><legend>Research mode</legend>
      <label><input type="radio" name="mode" value="evidence" checked> Evidence brief (free, no AI)</label>
      <label><input type="radio" name="mode" value="agents"> AI research committee (uses your AI key and budget)</label></fieldset>
    <button class="primary">Run research</button></form><div id="engine" class="hint"></div><div id="rs-out"></div>
    <h2>Past research</h2><div id="rs-hist"></div>`);
  api("/engine").then((s) => {
    $("#engine").innerHTML = s.agents.available ? `AI committee ready (provider ${esc(s.agents.provider)}). This month: ${money(s.budget.month_spend_usd)} of ${money(s.budget.monthly_cap_usd)}; next run estimated at ${money(s.budget.estimate_usd)}.`
      : `AI committee unavailable: ${esc(s.agents.reason)}`;
  }).catch(() => {});
  const hist = async () => {
    const runs = await api("/research");
    $("#rs-hist").innerHTML = runs.length ? `<ul>${runs.map((r) => `<li><a href="#/research?id=${r.id}">${esc(r.ticker)}, ${esc(r.mode)}, data as of ${esc(r.as_of)}</a> (run ${esc(r.created_at)})</li>`).join("")}</ul>` : "<p>No research yet.</p>";
  };
  hist();
  const show = (r) => { $("#rs-out").innerHTML = renderResearch(r); if (document.activeElement !== document.body) $("#rs-out h2").focus(); bindJournalFromResearch(r); };
  $("#rs").addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = $("#rs button.primary");
    const mode = document.querySelector("input[name=mode]:checked").value;
    try {
      const r = await busy(btn, mode === "agents" ? "Running AI committee, this can take several minutes…" : "Gathering evidence…",
        () => api("/research", { method: "POST", json: { ticker: $("#rs-t").value, mode } }));
      show(r); announce(`Research ready for ${r.ticker}`); hist();
    } catch (err) { $("#rs-out").innerHTML = errBox(err); announce("Research failed"); }
  });
  if (params.get("id")) { try { show(await api(`/research/${params.get("id")}`)); } catch (e) { $("#rs-out").innerHTML = errBox(e); } }
  else if (params.get("t")) $("#rs").requestSubmit();
};

function renderResearch(r) {
  const ev = r.mode === "evidence" ? r : r.evidence;
  const cite = (ids) => ids.filter(Boolean).map((i) => `<a href="#fact-${i}" class="cite" data-fact="${i}" aria-label="source ${i}">[${i}]</a>`).join(" ");
  const pts = (list, empty) => (list.length ? `<ul class="points">${list.map((p) => `<li>${esc(p.point)} ${cite(p.cites)}</li>`).join("")}</ul>` : `<p>${empty}</p>`);
  const t = ev.technicals, k = ev.risk;
  const demo = ev.data_kind === "demo" ? `<div class="demo" role="note">DEMO DATA: prices are synthetic. Nothing here describes the real ${esc(r.ticker)}.</div>` : "";
  let ai = "";
  if (r.mode === "agents") {
    const sec = Object.entries(r.sections).filter(([, v]) => v).map(([kk, v]) => `<h4>${esc(kk.replace(/_/g, " "))}</h4><div class="pre">${esc(v)}</div>`).join("");
    ai = `<section class="ai" aria-labelledby="ai-h"><h3 id="ai-h">AI research committee ${tag("ai")}</h3><p class="notice">${esc(r.label)}</p>
      <p>Final rating: <strong>${esc(r.rating)}</strong>. Models: ${esc(r.models.deep)} and ${esc(r.models.quick)}.</p>
      <details><summary>Bull researcher's argument</summary><div class="pre">${esc(r.bull_case)}</div></details>
      <details><summary>Bear researcher's argument</summary><div class="pre">${esc(r.bear_case)}</div></details>
      <details><summary>All agent reports</summary>${sec}</details></section>`;
  }
  const news = ev.news && ev.news.items && ev.news.items.length ? table({
    caption: "Recent headlines (tone is a keyword count, not a model)",
    cols: [{ label: "Published", get: (n) => esc(n.published.slice(0, 16).replace("T", " ")) },
      { label: "Headline", get: (n) => `<a href="${esc(n.url)}" rel="noopener noreferrer" target="_blank">${esc(n.title)}<span class="sr-only"> (opens in a new tab)</span></a>` },
      { label: "Publisher", get: (n) => esc(n.publisher) }, { label: "Tone", get: (n) => ["negative words", "neutral", "positive words"][n.sentiment + 1] }],
    rows: ev.news.items,
  }) : "<p>No headlines available.</p>";
  const fund = ev.fundamentals && ev.fundamentals.items && ev.fundamentals.items.length ? table({
    caption: `Fundamentals from SEC filings${ev.fundamentals.entity ? `: ${esc(ev.fundamentals.entity)}` : ""}`,
    cols: [{ label: "Item", get: (i) => esc(i.label) }, { label: "Latest fiscal year", num: true, get: (i) => `${num(i.value, 0)} ${esc(i.unit)}` },
      { label: "Period end", get: (i) => esc(i.period_end) }, { label: "Prior year", num: true, get: (i) => (i.prior_value === null ? "n/a" : num(i.prior_value, 0)) },
      { label: "Source", get: (i) => srcText(i.source) }], rows: ev.fundamentals.items,
  }) : "<p>No SEC fundamentals available for this ticker.</p>";
  return `<h2 tabindex="-1">${esc(r.ticker)}: research brief</h2>${demo}
    <p>Data as of <strong>${esc(r.as_of)}</strong>. ${esc(ev.method)}</p>
    <p class="row"><a href="/api/research/${r.id}/export?format=md">Download report as Markdown</a> <a href="/api/research/${r.id}/export?format=html">Download report as HTML</a></p>
    ${ai}
    <div class="columns"><section class="card" aria-labelledby="bull-h"><h3 id="bull-h">Bull case ${tag("computed")}</h3>${pts(ev.bull, "No bullish signals under the rules.")}</section>
    <section class="card" aria-labelledby="bear-h"><h3 id="bear-h">Bear case ${tag("computed")}</h3>${pts(ev.bear, "No bearish signals under the rules.")}</section></div>
    ${ev.gaps.length ? `<div class="notice"><strong>Data gaps:</strong><ul>${ev.gaps.map((g) => `<li>${esc(g)}</li>`).join("")}</ul></div>` : ""}
    <h3>Price, last 12 months</h3>${lineChart({ title: `${r.ticker} daily close`, points: ev.chart, keys: ["close"], labels: ["Close"], summary: chartSummary(ev.chart, "close", `${r.ticker} close`) })}
    <h3>Technical analysis</h3><ul>${t.readings.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
    ${table({ caption: "Technical indicators (computed from price history)", cols: [{ label: "Indicator", get: (x) => x[0] }, { label: "Value", num: true, get: (x) => x[1] }],
      rows: [["Last adjusted close", num(t.last)], ["20-day average", num(t.sma20)], ["50-day average", num(t.sma50)], ["200-day average", num(t.sma200)], ["RSI 14-day", num(t.rsi14, 1)],
        ["MACD", num(t.macd, 3)], ["MACD signal", num(t.macd_signal, 3)], ["Bollinger upper", num(t.bb_upper)], ["Bollinger lower", num(t.bb_lower)], ["ATR 14-day", num(t.atr14)],
        ["52-week high", num(t.high_52w)], ["52-week low", num(t.low_52w)], ["From 52-week high", pct(t.pct_from_52w_high)]] })}
    <h3>Risk, last 12 months</h3>
    ${table({ caption: "Risk measures (computed)", cols: [{ label: "Measure", get: (x) => x[0] }, { label: "Value", num: true, get: (x) => x[1] }, { label: "What it means", get: (x) => x[2] }],
      rows: [["Annual volatility", pct(k.annual_volatility * 100), "Typical yearly swing size"], ["Max drawdown", pct(k.max_drawdown * 100), "Worst fall from a peak"],
        ["Sharpe ratio", num(k.sharpe), "Return per unit of risk (above 1 is good)"], ["Sortino ratio", num(k.sortino), "Like Sharpe, counting only downside swings"],
        ["Beta vs SPY", num(k.beta), "1 = moves with the market; 2 = twice as much"], ["1-day VaR 95%", pct(k.var_95_1d * 100), "A bad day (1 in 20) loses at least this"],
        ["1-day CVaR 95%", pct(k.cvar_95_1d * 100), "Average loss on those bad days"]] })}
    <h3>Fundamentals</h3>${fund}
    <h3>News and sentiment</h3>${news}
    <h3 id="facts-h">Sources</h3><ol class="cites" aria-labelledby="facts-h">${ev.facts.map((f) => `<li id="fact-${f.id}"><strong>${esc(f.label)}:</strong> ${esc(typeof f.value === "number" ? num(f.value, Math.abs(f.value) > 1e5 ? 0 : 2) : f.value)}${f.unit === "%" ? "%" : ""} ${tag(f.source.kind)}. ${srcText(f.source)}</li>`).join("")}</ol>
    <h3>Record a decision</h3><form id="rj" class="card"><p>Log your call in the journal so it can be scored later.</p>
      <div class="row"><div class="field"><label for="rj-r">Rating</label><select id="rj-r">${["Buy", "Overweight", "Hold", "Underweight", "Sell"].map((x) => `<option>${x}</option>`).join("")}</select></div>
      <div class="field"><label for="rj-h">Horizon in days</label><input id="rj-h" type="number" min="1" max="1825" value="90"></div></div>
      <div class="field"><label for="rj-th">Thesis: why?</label><textarea id="rj-th" required></textarea></div><button class="primary">Save to journal</button><div id="rj-msg" role="status"></div></form>
    <p class="hint">${esc(r.disclaimer)}</p>`;
}

function bindJournalFromResearch(r) {
  const f = $("#rj");
  if (!f) return;
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/journal", { method: "POST", json: { ticker: r.ticker, rating: $("#rj-r").value, thesis: $("#rj-th").value, horizon_days: +$("#rj-h").value, origin: r.mode, research_id: r.id } });
      $("#rj-msg").textContent = "Saved to the journal.";
    } catch (err) { $("#rj-msg").innerHTML = errBox(err); }
  });
}

// ------------------------------------------------------------------ portfolio
routes.portfolio = async () => {
  page("Portfolio", `<form id="pf" class="card"><div class="field"><label for="pf-file">Import holdings from a CSV file</label>
    <input id="pf-file" type="file" accept=".csv,text/csv" required aria-describedby="pf-hint">
    <p id="pf-hint" class="hint">Needs a header row with a ticker (or symbol) column and a shares (or quantity) column. A cost basis per share column is optional. Importing replaces your current holdings.</p></div>
    <button class="primary">Import</button><div id="pf-msg" role="status"></div></form><div id="pf-out">Loading…</div>`);
  const load = async () => {
    try { $("#pf-out").innerHTML = renderPortfolio(await api("/portfolio")); } catch (e) { $("#pf-out").innerHTML = errBox(e); }
  };
  $("#pf").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(); fd.append("file", $("#pf-file").files[0]);
    try {
      const r = await api("/portfolio/import", { method: "POST", body: fd });
      $("#pf-msg").innerHTML = `Imported ${r.imported} holdings.${r.problems.length ? `<ul>${r.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : ""}`;
      load();
    } catch (err) { $("#pf-msg").innerHTML = errBox(err); }
  });
  load();
};

function renderPortfolio(a) {
  if (!a.positions.length) return `<p>No holdings yet. Import a CSV above.</p>${a.problems.map((p) => `<p>${esc(p)}</p>`).join("")}`;
  const c = a.concentration, k = a.risk;
  const demo = a.positions.some((p) => p.source.kind === "demo") ? `<div class="demo" role="note">DEMO DATA: prices are synthetic.</div>` : "";
  return `${demo}<p>Total value <strong>${money(a.total_value)}</strong> across ${a.positions.length} positions.</p>
    ${table({ caption: "Holdings by value", cols: [
      { label: "Ticker", get: (p) => `<a href="#/research?t=${esc(p.ticker)}">${esc(p.ticker)}</a>` }, { label: "Shares", num: true, get: (p) => num(p.shares, 4) },
      { label: "Price", num: true, get: (p) => `${money(p.price)} (${esc(p.price_date)})` }, { label: "Value", num: true, get: (p) => money(p.value) },
      { label: "Weight", num: true, get: (p) => pct(p.weight * 100) },
      { label: "Gain or loss vs cost", get: (p) => (p.unrealized_pct === undefined ? "no cost basis" : `${signed(p.unrealized_pct)} (${money(p.unrealized_gain)})`) }], rows: a.positions })}
    <h2>Concentration</h2><ul><li>Largest position: ${esc(c.largest)} at ${pct(c.largest_weight * 100)}.</li><li>Top three positions: ${pct(c.top3_weight * 100)}.</li>
    <li>Effective number of positions: ${num(c.effective_positions, 1)} (equal-weight equivalent; lower means more concentrated).</li>
    ${c.flags.map((f) => `<li><strong>Flag:</strong> ${esc(f)}</li>`).join("")}</ul>
    ${k ? `<h2>Risk (${esc(k.window_start)} to ${esc(k.window_end)})</h2>
    ${table({ caption: "Portfolio risk at today's weights", cols: [{ label: "Measure", get: (x) => x[0] }, { label: "Value", num: true, get: (x) => x[1] }],
      rows: [["Annual volatility", pct(k.annual_volatility * 100)], ["Max drawdown", pct(k.max_drawdown * 100)], ["Sharpe ratio", num(k.sharpe)], [`Beta vs ${esc(a.benchmark)}`, num(k.beta)],
        ["1-day VaR 95%", `${pct(k.var_95_1d * 100)} (about ${money(k.var_95_1d_dollars)})`], ["1-day CVaR 95%", pct(k.cvar_95_1d * 100)]] })}<p class="hint">${esc(k.note)}</p>` : ""}
    ${a.correlations && a.correlations.length ? table({ caption: "Pairwise correlation of daily returns (1 = move together, 0 = unrelated)", cols: [{ label: "Pair", get: (x) => `${esc(x.a)} and ${esc(x.b)}` }, { label: "Correlation", num: true, get: (x) => num(x.correlation) }], rows: a.correlations }) : ""}
    ${a.problems.length ? `<div class="notice"><ul>${a.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul></div>` : ""}
    <p class="hint">Prices: ${srcText(a.positions[0].source)}</p>`;
}

// ------------------------------------------------------------------ backtest
routes.backtest = async () => {
  const strats = await api("/backtest/strategies").catch(() => []);
  page("Backtest", `<p>Tests a simple rule on past prices. Signals use only data available at the time and trade at the next day's open, after costs.</p>
    <form id="bt" class="card"><div class="row">
      <div class="field"><label for="bt-t">Ticker</label><input id="bt-t" required value="SPY"></div>
      <div class="field"><label for="bt-s">Strategy</label><select id="bt-s">${strats.map((s) => `<option value="${esc(s.id)}">${esc(s.label)}</option>`).join("")}</select></div>
      <div class="field"><label for="bt-y">Years of history</label><input id="bt-y" type="number" min="1" max="10" value="10"></div>
      <div class="field"><label for="bt-b">Benchmark</label><input id="bt-b" value="SPY"></div></div>
      <div class="row"><div class="field"><label for="bt-p1">Fast average / RSI buy level</label><input id="bt-p1" type="number" value="50"></div>
      <div class="field"><label for="bt-p2">Slow average / RSI sell level</label><input id="bt-p2" type="number" value="200"></div>
      <div class="field"><label for="bt-c">Commission (basis points)</label><input id="bt-c" type="number" step="0.1" min="0" value="1"></div>
      <div class="field"><label for="bt-sl">Slippage (basis points)</label><input id="bt-sl" type="number" step="0.1" min="0" value="5"></div>
      <div class="field"><label for="bt-sp">Out-of-sample split date</label><input id="bt-sp" type="date" aria-describedby="bt-sp-h"><p id="bt-sp-h" class="hint">Optional. Results before and after are shown separately.</p></div></div>
      <button class="primary">Run backtest</button></form><div id="bt-out"></div>`);
  $("#bt").addEventListener("submit", async (e) => {
    e.preventDefault();
    const s = $("#bt-s").value, p1 = +$("#bt-p1").value, p2 = +$("#bt-p2").value;
    const params = s === "sma_cross" ? { fast: p1, slow: p2 } : s === "rsi_reversion" ? { low: p1, high: p2 } : {};
    try {
      const r = await busy($("#bt button"), "Running backtest…", () => api("/backtest", { method: "POST", json: {
        ticker: $("#bt-t").value, strategy: s, years: +$("#bt-y").value, benchmark: $("#bt-b").value, params,
        commission_bps: +$("#bt-c").value, slippage_bps: +$("#bt-sl").value, split_date: $("#bt-sp").value || null } }));
      $("#bt-out").innerHTML = renderBacktest(r); $("#bt-out h2").focus(); announce("Backtest finished");
    } catch (err) { $("#bt-out").innerHTML = errBox(err); }
  });
};

function metricRows(m, b) {
  return [["Total return", pct(m.total_return * 100), pct(b.total_return * 100)], ["Yearly growth rate (CAGR)", pct(m.cagr * 100), pct(b.cagr * 100)],
    ["Annual volatility", pct(m.annual_volatility * 100), pct(b.annual_volatility * 100)], ["Sharpe ratio", num(m.sharpe), num(b.sharpe)],
    ["Sortino ratio", num(m.sortino), num(b.sortino)], ["Max drawdown", pct(m.max_drawdown * 100), pct(b.max_drawdown * 100)]];
}
function renderBacktest(r) {
  const mcols = [{ label: "Measure", get: (x) => x[0] }, { label: "Strategy", num: true, get: (x) => x[1] }, { label: "Benchmark", num: true, get: (x) => x[2] }];
  const split = r.out_of_sample ? `<h3>In-sample vs out-of-sample</h3>${table({ caption: `Before the split (${esc(r.in_sample.start)} to ${esc(r.in_sample.end)})`, cols: mcols, rows: metricRows(r.in_sample.strategy, r.in_sample.benchmark) })}
    ${table({ caption: `After the split (${esc(r.out_of_sample.start)} to ${esc(r.out_of_sample.end)})`, cols: mcols, rows: metricRows(r.out_of_sample.strategy, r.out_of_sample.benchmark) })}` : "";
  return `<h2 tabindex="-1">Results</h2><div class="notice" role="note"><ul>${r.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div>
    <p>${esc(r.summary)}</p>
    ${lineChart({ title: "Growth of $10,000", points: r.equity_curve, keys: ["strategy", "benchmark"], labels: ["Strategy", "Benchmark"],
      summary: `${chartSummary(r.equity_curve, "strategy", "Strategy")} ${chartSummary(r.equity_curve, "benchmark", "Benchmark")}` })}
    ${table({ caption: "Performance, whole period", cols: mcols, rows: metricRows(r.metrics, r.benchmark_metrics) })}
    <p>Time invested: ${pct(r.exposure * 100)}. Costs: ${num(r.costs.commission_bps, 1)} bps commission and ${num(r.costs.slippage_bps, 1)} bps slippage per trade.</p>
    ${split}
    <details><summary>Trade list (${r.trade_count} trades)</summary>${table({ caption: "Trades", cols: [{ label: "Date", get: (t) => esc(t.date) }, { label: "Side", get: (t) => esc(t.side) }, { label: "Fill price", num: true, get: (t) => num(t.price) }], rows: r.trades })}</details>
    <p class="hint">Sources: ${r.sources.map(srcText).join("; ")}</p>`;
}

// ------------------------------------------------------------------ paper trading
routes.paper = async () => {
  page("Paper trading", `<p class="notice">Simulated money only. Orders fill at the last daily close plus slippage and commission. Nothing is sent to a broker.</p>
    <form id="po" class="card row"><div class="field"><label for="po-t">Ticker</label><input id="po-t" required></div>
    <div class="field"><label for="po-s">Side</label><select id="po-s"><option value="buy">Buy</option><option value="sell">Sell</option></select></div>
    <div class="field"><label for="po-q">Shares</label><input id="po-q" type="number" min="0.0001" step="any" required></div>
    <button class="primary">Place paper order</button></form><div id="po-msg" role="status"></div><div id="po-out">Loading…</div>
    <h2>Reset</h2><button id="po-reset" type="button">Reset paper account to $100,000</button>`);
  const load = async () => {
    try {
      const a = await api("/paper");
      $("#po-out").innerHTML = `<h2>Account</h2><p>Equity ${money(a.equity)}: cash ${money(a.account.cash)} plus positions ${money(a.market_value)}. Since start: ${signed(a.total_return_pct)}.</p>
        ${a.positions.length ? table({ caption: "Open paper positions", cols: [{ label: "Ticker", get: (p) => esc(p.ticker) }, { label: "Shares", num: true, get: (p) => num(p.shares, 4) },
          { label: "Price", num: true, get: (p) => `${money(p.price)} (${esc(p.price_date)})` }, { label: "Value", num: true, get: (p) => money(p.value) },
          { label: "Unrealized", get: (p) => signed(p.unrealized, "", 2).replace(/(up|down) /, "$1 $") }], rows: a.positions }) : "<p>No open positions.</p>"}
        ${a.trades.length ? `<details><summary>Order history (${a.trades.length})</summary>${table({ caption: "Paper orders, newest first", cols: [{ label: "When", get: (t) => esc(t.created_at) },
          { label: "Order", get: (t) => `${esc(t.side)} ${num(t.shares, 4)} ${esc(t.ticker)}` }, { label: "Fill", num: true, get: (t) => money(t.fill_price) },
          { label: "Commission", num: true, get: (t) => money(t.commission) }, { label: "Price source", get: (t) => esc(t.source) }], rows: a.trades })}</details>` : ""}`;
    } catch (e) { $("#po-out").innerHTML = errBox(e); }
  };
  $("#po").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const o = await api("/paper/order", { method: "POST", json: { ticker: $("#po-t").value, side: $("#po-s").value, shares: +$("#po-q").value } });
      $("#po-msg").textContent = `Filled: ${o.side} ${o.shares} ${o.ticker} at ${money(o.fill_price)} (close ${o.price_date} was ${money(o.reference_price)}), commission ${money(o.commission)}.`;
      load();
    } catch (err) { $("#po-msg").innerHTML = errBox(err); }
  });
  $("#po-reset").addEventListener("click", async () => { if (confirm("Reset the paper account? All paper trades are deleted.")) { await api("/paper/reset", { method: "POST", json: {} }); announce("Paper account reset"); load(); } });
  load();
};

// ------------------------------------------------------------------ journal
routes.journal = async () => {
  page("Decision journal", `<form id="jf" class="card"><h2>New entry</h2><div class="row">
    <div class="field"><label for="jf-t">Ticker</label><input id="jf-t" required></div>
    <div class="field"><label for="jf-r">Rating</label><select id="jf-r">${["Buy", "Overweight", "Hold", "Underweight", "Sell"].map((x) => `<option>${x}</option>`).join("")}</select></div>
    <div class="field"><label for="jf-d">Decision date</label><input id="jf-d" type="date"></div>
    <div class="field"><label for="jf-h">Horizon in days</label><input id="jf-h" type="number" min="1" max="1825" value="90"></div>
    <div class="field"><label for="jf-c">Confidence, 1 to 5</label><input id="jf-c" type="number" min="1" max="5" value="3"></div></div>
    <div class="field"><label for="jf-th">Thesis: why, and what would prove you wrong?</label><textarea id="jf-th" required></textarea></div>
    <button class="primary">Save entry</button><div id="jf-msg" role="status"></div></form><div id="jo">Loading…</div>`);
  const load = async () => {
    try {
      const j = await api("/journal");
      const s = j.scorecard;
      $("#jo").innerHTML = `<h2>Scorecard</h2><p>${s.matured_directional} matured directional calls; ${s.correct} correct${s.hit_rate === null ? "" : ` (${pct(s.hit_rate * 100)})`}. ${esc(s.note)}</p>
        ${j.entries.length ? table({ caption: `Journal entries, compared with ${esc(j.benchmark)}`, cols: [
          { label: "Ticker and date", get: (e) => `${esc(e.ticker)}, ${esc(e.decided_on)}` }, { label: "Rating", get: (e) => esc(e.rating) },
          { label: "Return", get: (e) => signed(e.return_pct) }, { label: `${esc(j.benchmark)} same period`, get: (e) => signed(e.benchmark_return_pct) },
          { label: "Result", get: (e) => (e.correct === undefined ? esc(e.status) : `${e.correct ? "✓ correct" : "✗ wrong"} (${esc(e.status)})`) },
          { label: "Thesis", get: (e) => esc(e.thesis) }, { label: "Price basis", get: (e) => esc(e.price_source || "none") },
          { label: "Actions", get: (e) => `<button type="button" class="jdel" data-id="${e.id}">Delete entry for ${esc(e.ticker)}</button>` }], rows: j.entries }) : "<p>No entries yet.</p>"}`;
      document.querySelectorAll(".jdel").forEach((b) => b.addEventListener("click", async () => { if (confirm("Delete this journal entry?")) { await api(`/journal/${b.dataset.id}`, { method: "DELETE" }); load(); } }));
    } catch (e) { $("#jo").innerHTML = errBox(e); }
  };
  $("#jf").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await api("/journal", { method: "POST", json: { ticker: $("#jf-t").value, rating: $("#jf-r").value, thesis: $("#jf-th").value, decided_on: $("#jf-d").value || null, horizon_days: +$("#jf-h").value, confidence: +$("#jf-c").value } });
      $("#jf-msg").textContent = "Saved."; $("#jf").reset(); load();
    } catch (err) { $("#jf-msg").innerHTML = errBox(err); }
  });
  load();
};

// ------------------------------------------------------------------ reports
routes.reports = async () => {
  page("Reports", `<p>Market intelligence reports cover every ticker in a watchlist plus the macro picture. Run one now, or schedule <code>scripts/scheduled_report.py</code> (see README).</p>
    <form id="rp" class="row"><div class="field"><label for="rp-w">Watchlist</label><select id="rp-w"></select></div><button class="primary">Generate report now</button></form>
    <div id="rp-msg" role="status"></div><div id="rp-list">Loading…</div>`);
  const wls = await api("/watchlists").catch(() => []);
  $("#rp-w").innerHTML = wls.map((w) => `<option>${esc(w.name)}</option>`).join("");
  const load = async () => {
    const rs = await api("/reports");
    $("#rp-list").innerHTML = rs.length ? `<ul>${rs.map((r) => `<li>${esc(r.title)}, ${esc(r.created_at)}: <a href="/api/reports/${r.id}?format=html" target="_blank" rel="noopener">read<span class="sr-only"> (opens in a new tab)</span></a>, <a href="/api/reports/${r.id}?format=md" download="report-${r.id}.md">download Markdown</a></li>`).join("")}</ul>` : "<p>No reports yet.</p>";
  };
  $("#rp").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await busy($("#rp button"), "Generating report…", () => api("/reports/scheduled", { method: "POST", json: { watchlist: $("#rp-w").value } })); $("#rp-msg").textContent = "Report ready."; load(); }
    catch (err) { $("#rp-msg").innerHTML = errBox(err); }
  });
  load();
};

// ------------------------------------------------------------------ macro
routes.macro = async () => {
  page("Macro", `<p>Key US economic series from FRED. Values are FRED's latest vintage; past values can be revised.</p><div id="mo">Loading…</div>`);
  try {
    const m = await api("/macro");
    $("#mo").innerHTML = (m.series.length ? table({ caption: "Latest macro readings", cols: [{ label: "Series", get: (s) => esc(s.label) }, { label: "Latest", num: true, get: (s) => num(s.value) },
      { label: "Date", get: (s) => esc(s.date) }, { label: "A year earlier", num: true, get: (s) => num(s.year_ago) }, { label: "Source", get: (s) => srcText(s.source) }], rows: m.series }) : "")
      + (m.errors.length ? `<div class="notice"><ul>${m.errors.map((e) => `<li>${esc(e.series)}: ${esc(e.error)}</li>`).join("")}</ul></div>` : "");
  } catch (e) { $("#mo").innerHTML = errBox(e); }
};

// ------------------------------------------------------------------ settings
routes.settings = async () => {
  page("Settings", `<div id="st">Loading…</div>`);
  try {
    const s = await api("/settings");
    $("#st").innerHTML = `<form id="sf" class="card"><h2>AI spending limits</h2><p>Spent this month: <strong>${money(s.month_spend_usd)}</strong>.</p><div class="row">
      <div class="field"><label for="sf-m">Monthly limit (USD)</label><input id="sf-m" type="number" min="0" step="0.5" value="${s.monthly_cap_usd}"></div>
      <div class="field"><label for="sf-r">Per-run limit (USD)</label><input id="sf-r" type="number" min="0" step="0.1" value="${s.per_run_cap_usd}"></div></div>
      <h2>AI provider</h2><div class="row"><div class="field"><label for="sf-p">Provider</label><select id="sf-p">${["anthropic", "openai", "google", "deepseek", "openrouter"].map((p) => `<option ${s.llm_provider === p ? "selected" : ""}>${p}</option>`).join("")}</select></div>
      <div class="field"><label for="sf-d">Deep-thinking model</label><input id="sf-d" value="${esc(s.deep_model || "")}" placeholder="claude-opus-5-5"></div>
      <div class="field"><label for="sf-q">Quick model</label><input id="sf-q" value="${esc(s.quick_model || "")}" placeholder="claude-sonnet-5-5"></div></div>
      <button class="primary">Save settings</button><div id="sf-msg" role="status"></div></form>
      <h2>API keys</h2><p>Keys are read from the server's environment only and are never sent to this page. Status:</p>
      <ul>${Object.entries(s.keys_present).map(([k, v]) => `<li>${esc(k)}: ${v ? "✓ set" : "✗ not set"}</li>`).join("")}</ul>
      <h2>Access token</h2><button type="button" id="tok-clear">Forget the saved access token on this device</button>`;
    $("#sf").addEventListener("submit", async (e) => {
      e.preventDefault();
      const body = { monthly_cap_usd: +$("#sf-m").value, per_run_cap_usd: +$("#sf-r").value, llm_provider: $("#sf-p").value };
      if ($("#sf-d").value) body.deep_model = $("#sf-d").value;
      if ($("#sf-q").value) body.quick_model = $("#sf-q").value;
      try { await api("/settings", { method: "PUT", json: body }); $("#sf-msg").textContent = "Saved."; } catch (err) { $("#sf-msg").innerHTML = errBox(err); }
    });
    $("#tok-clear").addEventListener("click", () => { setToken(""); announce("Token forgotten"); });
  } catch (e) { $("#st").innerHTML = errBox(e); }
};

// ------------------------------------------------------------------ display preferences & boot
function applyDisplay() {
  const root = document.documentElement;
  const scale = store.get("scale", 1), font = store.get("font", "verdana");
  const theme = store.get("theme", matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
  root.style.setProperty("--scale", scale);
  root.dataset.font = font; root.dataset.theme = theme;
  $("#text-size").textContent = `${Math.round(scale * 100)}%`;
  $("#font-pick").value = font; $("#theme-pick").value = theme;
}
function bindDisplay() {
  const bump = (d) => { store.set("scale", Math.min(2.5, Math.max(0.8, +(store.get("scale", 1) + d).toFixed(2)))); applyDisplay(); };
  $("#text-larger").addEventListener("click", () => bump(0.1));
  $("#text-smaller").addEventListener("click", () => bump(-0.1));
  $("#font-pick").addEventListener("change", (e) => { store.set("font", e.target.value); applyDisplay(); });
  $("#theme-pick").addEventListener("change", (e) => { store.set("theme", e.target.value); applyDisplay(); });
}
async function route() {
  if (location.hash && !location.hash.startsWith("#/")) return; // in-page anchors (e.g. #fact-3) are not routes
  const [path, query] = (location.hash.slice(2) || "dashboard").split("?");
  const fn = routes[path] || routes.dashboard;
  try { await fn(new URLSearchParams(query || "")); } catch (e) { $("#main").innerHTML = `<h1>Error</h1>${errBox(e)}`; }
}
document.addEventListener("DOMContentLoaded", async () => {
  applyDisplay(); bindDisplay();
  $(".skip").addEventListener("click", (e) => { e.preventDefault(); $("#main").focus(); });
  try {
    const h = await api("/health");
    if (h.data_mode === "demo") $("#banner").innerHTML = `<p class="demo">DEMO MODE: all prices are synthetic. Set INVEST_DATA=live on the server for real data.</p>`;
  } catch { /* shown per page */ }
  document.addEventListener("click", (e) => {
    const a = e.target.closest("a.cite");
    if (!a) return;
    e.preventDefault();
    const li = document.getElementById(`fact-${a.dataset.fact}`);
    if (li) { li.tabIndex = -1; li.focus(); li.scrollIntoView({ block: "center" }); }
  });
  window.addEventListener("hashchange", route);
  route();
});
