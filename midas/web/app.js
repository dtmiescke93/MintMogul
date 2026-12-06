/* MIDAS dashboard */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
let DEMO = false, PAGE = "overview", PROD_FILTER = "all", STATE = {};
// Sign-in is a 30-day cookie (login page). An old ?key= link still works once, then the address is cleaned up.
const KEY = new URLSearchParams(location.search).get("key") || "";
try { localStorage.removeItem("midas_key"); } catch (e) {}
if (KEY && history.replaceState) history.replaceState(null, "", location.pathname);
const BASE = location.pathname.replace(/[^/]*$/, "");   // "/midas/" on the main site, "/" on the engine port

async function api(path, body) {
  if (DEMO) return window.MIDAS_DEMO.handle(path, body);
  try {
    const url = BASE + path.replace(/^\//, "");
    const hk = KEY ? { "X-Midas-Key": KEY } : {};
    const r = await fetch(url, body ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", ...hk }, body: JSON.stringify(body) }
                                    : { credentials: "same-origin", headers: hk });
    if (r.status === 401 && !KEY) { location.href = BASE + "login"; return new Promise(() => {}); }
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    if (window.MIDAS_DEMO) { DEMO = true; return window.MIDAS_DEMO.handle(path, body); }
    throw e;
  }
}

const fmt$ = (n, d = 0) => (n < 0 ? "−$" : "$") + Math.abs(+n || 0).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtN = n => (+n || 0).toLocaleString();
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ago = ts => { const s = Date.now() / 1000 - ts; return s < 60 ? Math.max(1, s | 0) + "s" : s < 3600 ? (s / 60 | 0) + "m" : s < 86400 ? (s / 3600 | 0) + "h" : (s / 86400 | 0) + "d"; };
const STATUS = { dormant: "", scaling: "good", winner: "good", testing: "info", paused: "warn", killed: "bad", active: "good", failed: "bad",
  rolled_back: "warn", awaiting_approval: "warn", pending: "info", validating: "info", queued: "", rejected: "bad", launched: "good" };
const pill = (s, label) => `<span class="pill ${STATUS[s] || ""}"><span class="dot"></span>${esc(label || s.replace("_", " "))}</span>`;
function toast(m) { const t = $("#toast"); t.textContent = m; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 2600); }

/* ---------- navigation ---------- */
const TITLES = { overview: "Overview", products: "Products", pipeline: "Pipeline", marketing: "Marketing", organic: "Organic", studio: "Studio", creatives: "Creatives", intel: "Intelligence", lab: "Lab", agent: "Agent", system: "System", settings: "Settings" };
function go(p) {
  PAGE = p;
  $$("#nav button").forEach(b => b.classList.toggle("active", b.dataset.page === p));
  document.addEventListener("click", e => { const sd = $("#side");   // tap outside the open phone menu closes it
  if (sd.classList.contains("open") && !sd.contains(e.target) && !e.target.closest(".menu-btn,#tabbar")) sd.classList.remove("open"); });
$$("#tabbar button").forEach(b => b.classList.toggle("active", b.dataset.tab === p || (b.dataset.tab === "more" && !["overview", "products", "studio", "agent"].includes(p))));
  $$(".page").forEach(s => s.classList.toggle("active", s.id === "p-" + p));
  $("#page-title").textContent = TITLES[p];
  $("#side").classList.remove("open");
  refresh();
}
$$("#nav button").forEach(b => b.onclick = () => go(b.dataset.page));
$$("#tabbar button").forEach(b => b.onclick = () => b.dataset.tab === "more" ? $("#side").classList.add("open") : go(b.dataset.tab));
$$("#prod-tabs button").forEach(b => b.onclick = () => { PROD_FILTER = b.dataset.f; $$("#prod-tabs button").forEach(x => x.classList.toggle("active", x === b)); loadProducts(); });

async function act(action) {
  const r = await api("/api/engine", { action });
  toast(action === "hunt" ? `Hunt complete · ${r.queued ?? 0} new opportunities` : action === "tick" ? "Cycle complete" : action === "evolve" ? "Evolution cycle complete" : "Done");
  refresh();
}
async function togglePause() { await api("/api/engine", { action: STATE.paused ? "resume" : "pause" }); refresh(); }

/* ---------- overview ---------- */
async function loadCompany() {
  let h; try { h = await api("/api/hq"); } catch (e) { return; }
  if (!h || !h.company) return;
  $("#hq-card").style.display = "";
  $("#hq-brand").textContent = h.brand || "Goldloop";
  $("#hq-rev").textContent = fmt$(h.company.real_revenue, 2); $("#hq-net").textContent = fmt$(h.company.real_net_profit, 2);
  $("#hq-fund").textContent = fmt$(h.company.growth_fund_to_midas, 2);
  $("#hq-fund-f").textContent = Math.round(h.company.growth_fund_pct * 100) + "% of MintMogul real profit";
  $("#hq-biz").innerHTML = Object.values(h.businesses).map(b => {
    const ok = b.health && !b.health.error; const p = b.pnl || {};
    return `<div>${ok ? "🟢" : "🔴"} <b>${esc(b.label)}</b> ${fmt$(p.revenue || 0, 2)} · ${p.orders || 0} sales</div>`; }).join("");
  $("#hq-ts").textContent = "updated " + ago(h.ts) + " ago";
}

async function loadOverview() {
  loadCompany();
  const o = await api("/api/overview"); STATE = o;
  const m = o.money, roas = m.spend ? (m.revenue - m.cogs) / m.spend : 0;
  $("#k-profit").innerHTML = `<span class="${m.profit >= 0 ? "pos" : "neg"}">${fmt$(m.profit)}</span>`;
  $("#k-profit-f").textContent = `after ad spend, fees and product costs`;
  $("#k-rev").textContent = fmt$(m.revenue);
  const practice = o.mode !== "live" || !m.has_real;   // simulated "wins" are practice numbers, never shown as real results
  $("#k-rev-f").textContent = `${fmtN((o.counts.winner || 0) + (o.counts.scaling || 0))} ${practice ? "practice winners (not real sales)" : "winners"} · ${fmtN(o.counts.testing || 0)} in test`;
  $("#k-spend").textContent = fmt$(m.spend);
  $("#k-spend-f").textContent = o.funding_mode === "bootstrap"
    ? (o.wallet.earned > 0 ? `paid from sales · ${fmt$(o.wallet.available)} left in wallet` : `$0 so far: selling through free channels`)
    : `${fmt$(o.budget_in_use)}/day of ${fmt$(o.effective_cap ?? o.budget_cap)} cap`;
  $("#k-roas").textContent = roas ? roas.toFixed(2) + "×" : "—";
  $("#k-roas-f").textContent = `${fmtN(o.organic.listings)} live listings · ${m.revenue ? Math.round(o.organic.organic_revenue / m.revenue * 100) : 0}% of sales free`;
  const sim = o.mode !== "live" || !m.has_real;
  $("#mode-pill").innerHTML = sim ? `<span class="pill sim"><span class="dot"></span>Simulation${DEMO ? " · demo data" : ""}</span>` : `<span class="pill good"><span class="dot"></span>Live</span>`;
  $("#sim-banner").innerHTML = sim ? `<div class="banner"><b>Simulation mode.</b> Figures are modelled, not real money. The engine is learning which products win. Connect a store and an ad account in Settings and switch mode to Live to trade for real.</div>` : "";
  $("#pause-btn").textContent = o.paused ? "Resume" : "Pause";
  $("#def-pill").innerHTML = o.defensive ? `<span class="pill bad"><span class="dot"></span>Defensive mode · cap ${fmt$(o.effective_cap)}/day</span>` : "";
  renderBell(o.alerts || []);
  $("#sf-engine").innerHTML = o.paused ? `<span style="color:var(--warn)">Paused</span>` : `<span style="color:var(--good)">Running</span>`;
  $("#sf-cycle").textContent = fmtN(o.cycle);
  $("#sf-llm").textContent = o.llm;
  $("#sf-health").innerHTML = `<span style="color:${o.health === "healthy" ? "var(--good)" : o.health === "degraded" ? "var(--warn)" : "var(--bad)"}">${o.health}</span>`;
  lineChart($("#perf-chart"), o.series);
  $("#next-up").innerHTML = o.next_up.length ? o.next_up.map(n => `
    <div style="padding:10px 0;border-bottom:1px solid #1b1f2a">
      <div style="display:flex;justify-content:space-between;gap:8px"><b style="font-weight:580;font-size:13px">${esc(n.title)}</b><span class="muted" style="color:var(--text-3);font-size:12px">${(n.score * 100 | 0)}</span></div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;gap:10px"><span style="color:var(--text-3);font-size:12px">${esc(label(n.avenue))}</span><div class="score" style="flex:1;max-width:120px"><b style="width:${n.score * 100}%"></b></div></div>
    </div>`).join("") : `<div class="empty">Hunting…</div>`;
  $("#top-tbl").innerHTML = `<tr><th>Product</th><th>Status</th><th class="num">Revenue</th><th class="num">ROAS</th><th class="num">Budget/day</th></tr>` +
    (o.top.map(p => `<tr><td class="name">${esc(p.name)}<div class="muted">${esc(label(p.avenue))}</div></td><td>${pill(p.status)}</td><td class="num">${fmt$(p.revenue)}</td><td class="num">${(+p.roas).toFixed(2)}×</td><td class="num">${fmt$(p.daily_budget, 2)}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">No products yet</td></tr>`);
  const maxA = Math.max(1, ...o.by_avenue.map(a => Math.abs(a.profit)));
  $("#avenue-bars").innerHTML = o.by_avenue.map(a => `<div class="bar-row"><span>${esc(label(a.avenue))}</span><div class="track"><div class="fill ${a.profit < 0 ? "neg" : ""}" style="width:${Math.abs(a.profit) / maxA * 100}%"></div></div><span class="num" style="text-align:right" class="${a.profit < 0 ? "neg" : ""}">${fmt$(a.profit)}</span></div>`).join("") || `<div class="empty">No data yet</div>`;
  $("#feed").innerHTML = feed(o.events);
}
const AV = { digital_products: "Digital Products", print_on_demand: "Print on Demand", affiliate: "Affiliate", dropshipping: "Dropshipping", content_monetization: "Content", ai_services: "AI Services", saas_micro_tools: "Micro-SaaS", lead_gen: "Lead Gen" };
const label = a => AV[a] || a;
const feed = evs => evs.map(e => `<div class="ev"><span class="t">${ago(e.ts)} ago</span><span class="lvl ${e.level}">${e.level}</span><span>${esc(e.message)}</span></div>`).join("") || `<div class="empty">Nothing yet</div>`;

/* ---------- chart ---------- */
function lineChart(el, data) {
  if (!data.length) { el.innerHTML = `<div class="empty">The first cycles are running…</div>`; return; }
  const W = el.clientWidth || 700, H = 250, P = { l: 52, r: 12, t: 10, b: 26 };
  const keys = [["revenue", "--series-1", "Revenue"], ["spend", "--series-2", "Ad spend"], ["profit", "--series-3", "Profit"]];
  const vals = data.flatMap(d => keys.map(k => d[k[0]]));
  let lo = Math.min(0, ...vals), hi = Math.max(1, ...vals); const pad = (hi - lo) * .08; hi += pad; if (lo < 0) lo -= pad;
  const x = i => P.l + (data.length === 1 ? (W - P.l - P.r) / 2 : i * (W - P.l - P.r) / (data.length - 1));
  const y = v => P.t + (hi - v) / (hi - lo) * (H - P.t - P.b);
  const ticks = 4, grid = [];
  for (let i = 0; i <= ticks; i++) { const v = lo + (hi - lo) * i / ticks; grid.push(`<line x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}" stroke="#1d2230"/><text x="${P.l - 8}" y="${y(v) + 4}" text-anchor="end" fill="#6b7284" font-size="11">${fmt$(v)}</text>`); }
  const step = Math.ceil(data.length / 8), xl = data.map((d, i) => i % step ? "" : `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" fill="#6b7284" font-size="11">${d.cycle}</text>`).join("");
  const paths = keys.map(([k, c]) => `<path d="${data.map((d, i) => (i ? "L" : "M") + x(i).toFixed(1) + "," + y(d[k]).toFixed(1)).join("")}" fill="none" stroke="var(${c})" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}">${grid.join("")}${lo < 0 ? `<line x1="${P.l}" x2="${W - P.r}" y1="${y(0)}" y2="${y(0)}" stroke="#3a4152"/>` : ""}${xl}${paths}
    <line id="xh" y1="${P.t}" y2="${H - P.b}" stroke="#3a4152" style="display:none"/><g id="dots"></g>
    <rect x="${P.l}" y="${P.t}" width="${W - P.l - P.r}" height="${H - P.t - P.b}" fill="transparent" id="hit"/></svg><div class="tip"></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = svg.querySelector("#xh"), dots = svg.querySelector("#dots");
  svg.querySelector("#hit").onmousemove = ev => {
    const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(data.length - 1, Math.round((mx - P.l) / ((W - P.l - P.r) / Math.max(1, data.length - 1)))));
    const d = data[i]; xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.style.display = "";
    dots.innerHTML = keys.map(([k, c]) => `<circle cx="${x(i)}" cy="${y(d[k])}" r="4.5" fill="var(${c})" stroke="#12151c" stroke-width="2"/>`).join("");
    tip.style.display = "block";
    tip.innerHTML = `<div style="color:var(--text-3);margin-bottom:4px">Cycle ${d.cycle}</div>` + keys.map(([k, c, l]) => `<div class="r"><span><i style="display:inline-block;width:8px;height:8px;border-radius:2px;background:var(${c});margin-right:6px"></i>${l}</span><b>${fmt$(d[k], 2)}</b></div>`).join("");
    const left = x(i) / W * r.width; tip.style.left = Math.min(left + 14, r.width - 170) + "px"; tip.style.top = "10px";
  };
  svg.querySelector("#hit").onmouseleave = () => { tip.style.display = "none"; xh.style.display = "none"; dots.innerHTML = ""; };
}

/* ---------- products ---------- */
async function loadProducts() {
  const rows = await api("/api/products?status=" + PROD_FILTER);
  $("#prod-tbl").innerHTML = `<tr><th>Product</th><th>Status</th><th>Channel</th><th class="num">Price</th><th class="num">Orders</th><th class="num">Revenue</th><th class="num">Spend</th><th class="num">Profit</th><th class="num">ROAS</th><th class="num" title="Model's confidence the product is profitable">P(profit)</th><th></th></tr>` +
    (rows.map(p => `<tr><td class="name">${esc(p.name)}<div class="muted">${esc(p.avenue_label)}${p.niche ? " · " + esc(p.niche) : ""}${p.listings && p.listings.length ? ` · on ${esc(p.listings.slice(0, 4).join(", "))}${p.listings.length > 4 ? " +" + (p.listings.length - 4) : ""}` : ""}${p.flags.price_test ? ` · A/B price test vs ${fmt$(typeof p.flags.price_test === "object" ? p.flags.price_test.b : p.flags.price_test, 2)}` : ""}</div></td>
      <td>${pill(p.status)}</td><td class="muted">${esc(p.channel || "—")}</td><td class="num">${fmt$(p.price, 2)}</td><td class="num">${fmtN(p.orders)}</td>
      <td class="num">${fmt$(p.revenue)}</td><td class="num">${fmt$(p.spend)}</td><td class="num ${p.profit >= 0 ? "pos" : "neg"}">${fmt$(p.profit)}</td><td class="num">${(+p.roas).toFixed(2)}×${p.roas_band ? `<div class="muted" style="white-space:nowrap">${p.roas_band[0].toFixed(1)}–${p.roas_band[1].toFixed(1)}×</div>` : ""}</td>
      <td class="num">${conf(p.p_profit)}</td>
      <td class="num" style="white-space:nowrap">${p.status === "paused" ? `<button class="btn sm" onclick="setStatus(${p.id},'testing')">Resume</button>` : p.status !== "killed" ? `<button class="btn sm" onclick="setStatus(${p.id},'paused')">Pause</button>` : ""}
      ${p.status !== "killed" ? `<button class="btn sm danger" onclick="setStatus(${p.id},'killed')">Kill</button>` : ""}</td></tr>`).join("") || `<tr><td colspan="11" class="empty">Nothing here</td></tr>`);
}
function conf(v) {
  if (v === null || v === undefined) return `<span class="muted">—</span>`;
  const c = v > .7 ? "var(--good)" : v > .35 ? "var(--warn)" : "var(--bad)";
  return `<span class="conf"><span>${Math.round(v * 100)}%</span><span class="track"><b style="width:${v * 100}%;background:${c}"></b></span></span>`;
}
async function setStatus(id, status) { await api("/api/product/status", { product_id: id, status }); toast("Updated"); refresh(); }

/* ---------- pipeline ---------- */
async function loadPipeline() {
  const p = await api("/api/pipeline");
  $("#pipe-stats").textContent = `${fmtN(p.stats.total)} scanned · ${fmtN(p.stats.launched)} launched · ${fmtN(p.stats.rejected)} rejected`;
  $("#cook").innerHTML = p.cooking.map(o => `<div class="item"><span class="pill info" style="align-self:flex-start">${esc(label(o.avenue))}</span>
      <div class="t">${esc(o.title)}</div><div class="score"><b style="width:${o.score * 100}%"></b></div>
      <div style="display:flex;justify-content:space-between;font-size:12px;color:var(--text-3)"><span>Score ${(o.score * 100 | 0)}</span><span>${o.est_price ? fmt$(o.est_price) : ""}${o.est_margin ? " · " + (o.est_margin * 100 | 0) + "% margin" : ""}</span></div>
      <div style="font-size:12px;color:var(--text-2)">${esc(o.reason || "")}</div>
      <div style="display:flex;gap:6px;margin-top:auto"><button class="btn sm primary" onclick="opp(${o.id},'launch')">Launch now</button><button class="btn sm ghost" onclick="opp(${o.id},'reject')">Skip</button></div></div>`).join("") || `<div class="empty">Hunting for the next winners…</div>`;
  $("#queue-tbl").innerHTML = `<tr><th>Opportunity</th><th class="num">Score</th><th></th></tr>` + p.queued.slice(0, 25).map(o => `<tr><td class="name">${esc(o.title)}<div class="muted">${esc(label(o.avenue))} · ${esc(o.source || "")}</div></td><td class="num">${(o.score * 100 | 0)}</td><td class="num" style="white-space:nowrap"><button class="btn sm" onclick="opp(${o.id},'boost')">Boost</button> <button class="btn sm" onclick="opp(${o.id},'launch')">Launch</button></td></tr>`).join("");
  $("#rej-tbl").innerHTML = `<tr><th>Idea</th><th>Reason</th></tr>` + p.rejected.slice(0, 20).map(o => `<tr><td class="name">${esc(o.title)}</td><td class="muted">${esc(o.reason)}</td></tr>`).join("");
}
async function opp(id, action) { await api("/api/opportunity", { id, action }); toast(action === "launch" ? "Launched" : action === "boost" ? "Priority raised" : "Skipped"); refresh(); }

/* ---------- marketing ---------- */
async function loadAdteam() {
  let a; try { a = await api("/api/adteam"); } catch (e) { return; }
  if (!a || a.error) return;
  $("#at-budget").textContent = a.budget ? fmt$(a.budget, 2) + "/day" : "—";
  $("#at-where").textContent = a.placed_on === "meta" ? "live on Meta" : a.placed_on === "kit" ? "kit ready for you to place" : "waiting for a listed book + wallet";
  $("#at-ads").textContent = a.active_ads.length; $("#at-paused").textContent = a.paused ? a.paused + " paused by the Analyst" : "";
  $("#at-spend").textContent = fmt$(a.spend, 2); $("#at-cps").textContent = a.cost_per_sale ? fmt$(a.cost_per_sale, 2) : "—";
  $("#at-sales").textContent = a.sales + " sales from ads";
  const b = a.briefs[a.briefs.length - 1];
  $("#at-brief").innerHTML = b ? `<b>Latest team brief (${ago(b.ts)} ago)</b><ul style="margin:6px 0 0 18px">${b.steps.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  const k = a.kit;
  $("#at-kit").innerHTML = k && a.placed_on !== "meta" ? `<b>Place it yourself (5 minutes in Meta Ads Manager)</b><ol style="margin:6px 0 10px 18px">${k.how.map(x => `<li>${esc(x)}</li>`).join("")}</ol>` +
    k.ads.map(x => `<div class="card" style="display:flex;gap:12px;align-items:flex-start;margin-bottom:8px"><img src="${esc((x.image || "").replace(/^\//, ""))}" style="width:96px;border-radius:8px">
      <div style="font-size:13px"><b>${esc(x.headline)}</b> <span class="pill">${esc(x.angle)}</span><div>${esc(x.body)}</div><div class="muted">${esc(x.link)}</div>
      ${x.video ? `<a href="${esc((x.video || "").replace(/^\//, ""))}">video</a> · ` : ""}<a href="${esc((x.image || "").replace(/^\//, ""))}" download>image</a></div></div>`).join("") : "";
}
async function adteamRun() { toast("Ad team working..."); await api("/api/adteam", { action: "run" }); loadAdteam(); }

async function loadMarketing() {
  loadAdteam();
  const [o, rows, s] = await Promise.all([api("/api/overview"), api("/api/products"), api("/api/settings")]);
  $("#m-use").textContent = fmt$(o.budget_in_use, 2) + "/day";
  if (document.activeElement.id !== "m-cap") $("#m-cap").value = s.settings.total_daily_ad_cap;
  if (document.activeElement.id !== "m-test") $("#m-test").value = s.settings.default_test_budget;
  const live = rows.filter(p => p.status !== "killed");
  if ($("#budget-tbl").contains(document.activeElement)) return;
  $("#budget-tbl").innerHTML = `<tr><th>Product</th><th>Status</th><th class="num">ROAS</th><th>Mode</th><th class="num">Daily budget</th><th class="num">Max / day</th><th></th></tr>` +
    (live.map(p => `<tr><td class="name">${esc(p.name)}<div class="muted">${esc(p.avenue_label)}</div></td><td>${pill(p.status)}</td><td class="num">${(+p.roas).toFixed(2)}×</td>
      <td><select class="in" id="bm-${p.id}" style="width:105px"><option value="auto" ${p.budget_mode === "auto" ? "selected" : ""}>Auto</option><option value="manual" ${p.budget_mode === "manual" ? "selected" : ""}>Manual</option></select></td>
      <td class="num"><input class="in" id="bu-${p.id}" type="number" step="0.5" min="0" value="${p.daily_budget}" style="width:100px;text-align:right"></td>
      <td class="num"><input class="in" id="bx-${p.id}" type="number" step="1" min="0" value="${p.max_budget ?? ""}" placeholder="none" style="width:90px;text-align:right"></td>
      <td class="num"><button class="btn sm primary" onclick="saveBudget(${p.id})">Save</button></td></tr>`).join("") || `<tr><td colspan="7" class="empty">No active products</td></tr>`);
}
async function saveBudget(id) {
  const r = await api("/api/budget", { product_id: id, mode: $("#bm-" + id).value, usd: $("#bu-" + id).value, max_budget: $("#bx-" + id).value });
  toast(`Budget set to ${fmt$(r.daily_budget ?? $("#bu-" + id).value, 2)}/day`); document.activeElement.blur(); loadMarketing();
}
async function saveCaps() { await api("/api/settings", { total_daily_ad_cap: +$("#m-cap").value, default_test_budget: +$("#m-test").value }); toast("Budgets saved"); document.activeElement.blur(); loadMarketing(); }

/* ---------- creatives ---------- */
async function loadCreatives() {
  const sel = $("#cr-filter");
  if (!sel.options.length || sel._stale) {
    const prods = await api("/api/products"); const cur = sel.value;
    sel.innerHTML = `<option value="">All active products</option>` + prods.filter(p => p.status !== "killed").map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
    sel.value = cur; sel.onchange = loadCreatives;
  }
  const ads = await api("/api/creatives" + (sel.value ? "?product_id=" + sel.value : ""));
  const rel = u => (u || "").replace(/^\//, "");     // relative: works on /dashboard/ and on the engine port
  $("#ads").innerHTML = ads.map(c => `<div class="ad">${c.video ? `<video controls playsinline preload="none" style="width:100%;aspect-ratio:9/16;background:#000" src="${rel(c.video)}"></video><div style="display:none">` : ""}<div class="img" style="background-image:url('${esc(c.image_url && c.image_url.startsWith("/files/") ? rel(c.image_url) : c.image_url)}');${c.video ? "display:none" : ""}"><span class="pl">${pill(c.status === "winner" ? "active" : c.status === "retired" ? "rejected" : "info", c.status === "winner" ? (STATE && STATE.mode === "live" ? "Top performer" : "Practice top (simulated)") : c.status)}</span></div>
    <div class="body"><div class="muted" style="font-size:11.5px;color:var(--text-3);text-transform:uppercase;letter-spacing:.05em">${esc(c.platform)} · ${esc(c.angle)}</div>
    <div class="h">${esc(c.headline)}</div><div class="b">${esc(c.body)}</div>
    <div class="f"><span>${esc(c.product)}</span><span>CTR ${((c.ctr || 0) * 100).toFixed(2)}%</span></div></div>${c.video ? "</div>" : ""}</div>`).join("") || `<div class="empty">No creatives yet</div>`;
}

/* ---------- agent ---------- */
const CHIPS = ["Build a toddler coloring book and make video ads for it", "Which free channels are selling best?", "What have you learned so far?", "Stress-test our strategy in the lab", "How are we doing today?", "Which product should I put more money into?", "Find 5 new winning product ideas and add them", "Why did we kill the last products?", "What's broken right now?", "Build a skill that finds trending TikTok products"];
$("#chips").innerHTML = CHIPS.map(c => `<button>${esc(c)}</button>`).join("");
$$("#chips button").forEach(b => b.onclick = () => { $("#chat-in").value = b.textContent; send(); });
function md(t) {
  let s = esc(t);
  s = s.replace(/```(\w+)?\n?([\s\S]*?)```/g, (_, l, c) => `<pre>${c}</pre>`);
  s = s.replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
  return s;
}
function renderMsgs(list) {
  $("#msgs").innerHTML = (list.length ? list : [{ role: "assistant", content: "I'm MIDAS — I run this business and can see everything in it. Ask me about profit, products, or the pipeline, or tell me what to do: launch, kill, change budgets, research, or build myself a new skill.\n\nShortcuts: `/status` `/products` `/pipeline` `/scan` `/health` `/logs`" }])
    .map(m => `<div class="msg ${m.role}"><div class="av">${m.role === "user" ? "You" : "A"}</div><div><div class="bubble">${md(m.content)}</div>${m.steps ? `<div class="steps">${m.steps.map(s => `<span class="pill">⚙ ${esc(s.tool)}</span>`).join("")}${m.provider ? `<span class="pill">${esc(m.provider)}</span>` : ""}</div>` : ""}</div></div>`).join("");
  $("#msgs").scrollTop = 1e9;
}
let CHAT = [];
async function loadChat() { CHAT = await api("/api/chat?session=default"); renderMsgs(CHAT); }
async function send() {
  const t = $("#chat-in").value.trim(); if (!t) return;
  $("#chat-in").value = ""; CHAT.push({ role: "user", content: t }); CHAT.push({ role: "assistant", content: "Thinking…" }); renderMsgs(CHAT);
  try { const r = await api("/api/chat", { message: t, session: "default" }); CHAT[CHAT.length - 1] = { role: "assistant", content: r.reply, steps: r.steps, provider: r.provider }; }
  catch (e) { CHAT[CHAT.length - 1] = { role: "assistant", content: "Error: " + e.message }; }
  renderMsgs(CHAT);
}
async function clearChat() { await api("/api/chat/clear", { session: "default" }); CHAT = []; renderMsgs(CHAT); }
$("#chat-in").addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });

/* ---------- system ---------- */
async function loadSystem() {
  const s = await api("/api/system"), h = s.health;
  const col = v => v === "healthy" || v === "ok" || v === "running" ? "var(--good)" : "var(--warn)";
  $("#health-cards").innerHTML = [["Overall", h.overall], ["Database", h.database], ["Engine loop", h.loop], ["AI model", h.llm.active]]
    .map(([l, v]) => `<div class="card kpi"><div class="label">${l}</div><div class="value" style="font-size:20px;color:${l === "AI model" ? "var(--text)" : col(v)}">${esc(v)}</div><div class="foot">${l === "AI model" ? Object.entries(h.llm.providers).map(([k, v]) => `${k}: ${v}`).join(" · ") : l === "Database" ? h.disk_free_gb + " GB disk free" : ""}</div></div>`).join("");
  $("#skills").innerHTML = s.skills.map(k => `<div style="padding:11px 0;border-bottom:1px solid #1b1f2a">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px"><b style="font-weight:600">${esc(k.name)} <span style="color:var(--text-3);font-weight:400">v${k.version}</span></b>${pill(k.status)}</div>
    <div style="color:var(--text-2);font-size:12.5px;margin-top:3px">${esc(k.purpose)}</div>
    <div style="display:flex;gap:6px;align-items:center;margin-top:6px;font-size:11.5px;color:var(--text-3)">${esc(k.origin)} · ${ago(k.updated)} ago
      ${k.status === "awaiting_approval" ? `<button class="btn sm primary" onclick="skill('approve','${k.name}')">Approve</button>` : ""}
      ${k.status === "active" && k.origin !== "core_patch" ? `<button class="btn sm ghost" onclick="skill('rollback','${k.name}')">Roll back</button>` : ""}</div>
    <details class="code"><summary style="cursor:pointer;font-size:12px;color:var(--text-3)">View code</summary><pre>${esc(k.code)}</pre></details></div>`).join("") || `<div class="empty">No skills yet. It writes its first ones after a few cycles.</div>`;
  $("#stage-tbl").innerHTML = `<tr><th>Stage</th><th>State</th><th class="num">OK runs</th><th>Last error</th></tr>` + Object.entries(h.stages).map(([k, v]) => `<tr><td class="name">${esc(k)}</td><td>${v.fails ? pill(v.cooling ? "failed" : "paused", v.cooling ? `retrying (${v.fails})` : `recovering`) : pill("active", "healthy")}</td><td class="num">${fmtN(v.ok_runs)}</td><td class="muted">${esc(v.last_error || "—")}</td></tr>`).join("");
  const lv = $("#log-filter").value; $("#log-filter").onchange = loadSystem;
  $("#sys-feed").innerHTML = feed(s.events.filter(e => !lv || e.level === lv));
}
async function skill(action, name) { const r = await api("/api/skill", { action, name }); toast(r.ok === false ? "Failed: " + (r.error || "") : "Done"); loadSystem(); }
async function invent() { const idea = $("#skill-idea").value.trim(); if (!idea) return; toast("Writing and sandbox-testing the skill…"); const r = await api("/api/skill", { action: "invent", idea }); toast(r.ok ? "Skill installed: " + r.status : "Couldn't build it: " + (r.error || "").slice(0, 80)); $("#skill-idea").value = ""; loadSystem(); }

/* ---------- settings ---------- */
const ENGINE_FIELDS = [
  ["mode", "Mode", "simulation = learn with modelled money · live = real stores and ads", "select:simulation,live"],
  ["funding_mode", "Ad funding", "bootstrap = $0 until sales, then paid from earnings · fixed = your daily cap", "select:bootstrap,fixed"],
  ["organic_actions_per_cycle", "Free-marketing actions / cycle", "Listings, posts, articles, videos, emails it produces", "number"],
  ["dormant_after", "Dormant after (cycles)", "Stop working a product with no traction (its listings stay up)", "number"],
  ["aggression", "Aggression", "0–1. Higher = more ideas, more tests, faster scaling", "number"],
  ["cycle_seconds", "Cycle length (s)", "How often the engine runs a full loop", "number"],
  ["max_active_tests", "Max products in test", "Parallel tests at once", "number"],
  ["launch_per_cycle", "Launches per cycle", "", "number"],

  ["auto_raise_cap", "Reinvest profit into ad cap", "Let profit raise the total cap, up to the ceiling", "bool"],
  ["cap_ceiling", "Cap ceiling $/day", "Upper limit for auto-raising", "number"],
  ["ads_auto_activate", "Live ads launch active", "Off = ads are created paused for your OK", "bool"],
  ["allocator", "Budget brain", "bandit = Bayesian portfolio (recommended) · rules = simple thresholds", "select:bandit,rules"],
  ["evolve_enabled", "Self-evolution", "Write and install new skills on its own", "bool"],
  ["evolve_auto_apply_skills", "Auto-apply new skills", "Skills go live after passing sandbox tests", "bool"],
  ["agent_shell_enabled", "Agent shell access", "Let the Agent tab run shell commands", "bool"],
];
const RISK_FIELDS = [
  ["kill_after_spend", "Evidence before judging ($)", "Spend needed before a paid test can be killed", "number"],
  ["winner_roas", "Winner profit-ROAS", "Gross profit ÷ ad spend to call a winner (1.0 = break-even)", "number"],
  ["kill_confidence", "Kill confidence", "Kill when it's this sure a test won't be profitable", "number"],
  ["win_confidence", "Winner confidence", "Promote when it's this sure the product is a winner", "number"],
  ["explore_share", "Exploration share", "Share of the cap reserved for testing new products", "number"],
  ["max_product_share", "Max share per product", "No product gets more than this share of the cap", "number"],
  ["stop_loss_7d", "7-day stop-loss ($)", "Lose more than this in 7 days → defensive mode", "number"],
  ["defensive_cap_pct", "Defensive spend level", "Share of the cap used in defensive mode", "number"],
  ["price_testing", "A/B price testing", "Test higher/lower prices on winners", "bool"],
  ["creative_evolution", "Ad evolution", "Breed new ads from the best performers", "bool"],
];
function fieldRows(fields, v) {
  return fields.map(([k, l, d, t]) => `<div class="form-row"><div class="l"><b>${l}</b><span>${d}</span></div><div style="text-align:right">${
    t === "bool" ? `<label class="switch"><input type="checkbox" data-k="${k}" ${v[k] ? "checked" : ""}><span></span></label>` :
    t.startsWith("select") ? `<select class="in" data-k="${k}">${t.split(":")[1].split(",").map(o => `<option ${v[k] === o ? "selected" : ""}>${o}</option>`).join("")}</select>` :
    `<input class="in" data-k="${k}" type="number" step="any" value="${v[k]}" style="text-align:right">`}</div></div>`).join("");
}
async function resetSim() {
  if (!$("#reset-confirm")) { const b = event.target; b.textContent = "Click again to confirm"; b.id = "reset-confirm"; setTimeout(() => { b.id = ""; b.textContent = "Reset"; }, 4000); return; }
  await api("/api/engine", { action: "reset_sim" }); toast("Simulation reset"); refresh();
}
async function loadSettings() {
  const s = await api("/api/settings"), v = s.settings;
  if ($("#p-settings").contains(document.activeElement)) return;
  $("#set-engine").innerHTML = fieldRows(ENGINE_FIELDS, v);
  $("#set-risk").innerHTML = fieldRows(RISK_FIELDS, v);
  $$("#set-engine [data-k], #set-risk [data-k]").forEach(i => i.onchange = () => api("/api/settings", { [i.dataset.k]: i.type === "checkbox" ? i.checked : i.type === "number" ? +i.value : i.value }).then(r => { toast("Saved"); const sv = r.saved && r.saved[i.dataset.k]; if (sv !== undefined && i.type === "number" && +i.value !== sv) i.value = sv; }));
  $("#set-avenues").innerHTML = Object.entries(s.avenues).map(([k, a]) => `<div class="form-row"><div class="l"><b>${a.label}</b><span>${a.desc}</span></div><div style="text-align:right"><label class="switch"><input type="checkbox" data-av="${k}" ${v.avenues[k] ? "checked" : ""}><span></span></label></div></div>`).join("");
  $$("#set-avenues [data-av]").forEach(i => i.onchange = () => { const av = { ...v.avenues, [i.dataset.av]: i.checked }; v.avenues = av; api("/api/settings", { avenues: av }).then(() => toast("Saved")); });
  $("#set-keys").innerHTML = Object.entries(s.secrets).map(([g, ks]) => `<div style="margin:10px 0 4px;font-size:11.5px;color:var(--text-3);text-transform:uppercase;letter-spacing:.06em">${g}</div>` +
    ks.map(k => `<div class="key-row"><code>${k.key}</code><input class="in" data-sec="${k.key}" type="password" placeholder="${k.set ? k.hint || "set" : "not set"}"></div>`).join("")).join("");
  $("#conn-tbl").innerHTML = `<tr><th>Connector</th><th>Type</th><th>Status</th></tr>` + s.connectors.map(c => `<tr><td class="name">${esc(c.name)}</td><td class="muted">${esc(c.kind)}</td><td>${c.configured ? pill("active", "connected") : pill("queued", "simulated")}</td></tr>`).join("");
}
async function saveKeys() { const b = {}; $$("[data-sec]").forEach(i => { if (i.value) b[i.dataset.sec] = i.value; }); await api("/api/secrets", b); toast("Keys saved"); $$("[data-sec]").forEach(i => i.value = ""); document.activeElement.blur(); loadSettings(); }

/* ---------- organic ---------- */
const CH_ICON = { marketplace: "🛒", free_listings: "🏷", seo: "📝", pinterest: "📌", short_video: "🎬", community: "💬", email: "✉", partners: "🤝" };
async function loadOrganic() {
  const O = await api("/api/organic"), w = O.wallet;
  $("#org-kpis").innerHTML = [
    ["Ad wallet", fmt$(w.available, 2), O.funding_mode === "bootstrap" ? `${Math.round(w.reinvest_pct * 100)}% of ${fmt$(w.gross_profit)} gross profit, ${fmt$(w.spent)} spent` : "fixed budget mode: wallet not used"],
    ["Sales from free channels", fmt$(O.organic_revenue), `${fmtN(O.actions)} free-marketing actions so far`],
    ["Live listings", fmtN(O.listings), `${O.marketplaces.length} marketplaces`],
    ["Audience", fmtN(O.audience), "opted-in subscribers for email"],
  ].map(([l, v, f]) => `<div class="card kpi"><div class="label">${l}</div><div class="value">${v}</div><div class="foot">${esc(f)}</div></div>`).join("");
  $("#org-ch").innerHTML = `<tr><th>Channel</th><th class="num">Assets</th><th class="num">Clicks</th><th class="num">Sales</th><th class="num">Revenue</th><th class="num">$ / action</th><th>Posting</th></tr>` +
    O.channels.map(c => `<tr><td class="name">${CH_ICON[c.key] || ""} ${esc(c.label)}</td><td class="num">${fmtN(c.assets)}</td><td class="num">${fmtN(c.clicks)}</td><td class="num">${fmtN(c.orders)}</td><td class="num">${fmt$(c.revenue)}</td><td class="num">${fmt$(c.rev_per_action, 2)}</td><td>${c.key === "community" ? pill("paused", "you post") : c.auto ? pill("active", "auto when connected") : pill("queued", "queue")}</td></tr>`).join("");
  const boot = O.funding_mode === "bootstrap";
  $("#org-fund").innerHTML = `<label class="fund-opt ${boot ? "on" : ""}" onclick="setFunding('bootstrap')"><b>Bootstrap: $0 until it sells</b><span>No ad money until sales come in. Then ${Math.round(w.reinvest_pct * 100)}% of gross profit funds ads, and spend can never exceed what it earned.</span></label>
    <label class="fund-opt ${!boot ? "on" : ""}" onclick="setFunding('fixed')"><b>Fixed daily budget</b><span>You fund ads up to the daily cap from day one.</span></label>
    <div class="form-row" style="margin-top:6px"><div class="l"><b>Reinvest share</b><span>Of gross profit into the ad wallet</span></div><div><input class="in" type="number" step="0.05" min="0" max="1" value="${w.reinvest_pct}" onchange="api('/api/settings',{reinvest_pct:+this.value}).then(()=>{toast('Saved');loadOrganic()})" style="text-align:right"></div></div>`;
  const mx = Math.max(1, ...O.marketplaces.map(m => m.listings));
  $("#org-mk").innerHTML = O.marketplaces.slice(0, 10).map(m => `<div class="bar-row"><span>${esc(m.name)}</span><div class="track"><div class="fill" style="width:${m.listings / mx * 100}%"></div></div><span class="num" style="text-align:right">${m.listings}</span></div>`).join("") + (O.marketplaces.length > 10 ? `<div class="muted" style="font-size:12px;color:var(--text-3);padding-top:6px">+ ${O.marketplaces.length - 10} more marketplaces</div>` : "") || `<div class="empty">No listings yet</div>`;
  const live = (STATE.mode === "live");
  const all = live ? O.queue : O.recent;
  const items = all.slice(0, window._qMore ? 80 : 12);
  $("#q-title").textContent = live ? `Ready to post (${O.queue.length})` : "Latest content (simulated)";
  $("#q-sub").textContent = live ? "Written by the engine for channels without a connected API. Copy, post, mark done." : "In simulation nothing is published. This is what it would post.";
  $("#org-queue").innerHTML = items.map(c => `<div class="q-item"><div><div class="t">${CH_ICON[c.channel] || ""} ${esc(c.title)}</div><div class="b">${esc(c.body)}</div>
      <div class="m">${pill("info", (c.marketplace || c.channel).replace("_", " "))}<span>${esc(c.product || "")}</span><span>· ${ago(c.ts)} ago</span>${c.status === "failed" ? pill("failed", "failed: " + (c.note || "").slice(0, 60)) : ""}</div></div>
      <div class="q-actions"><button class="btn sm" onclick="copyContent(${c.id})">Copy</button>${live ? `<button class="btn sm primary" onclick="contentAct(${c.id},'posted')">Mark posted</button><button class="btn sm ghost" onclick="contentAct(${c.id},'skip')">Skip</button>` : ""}</div></div>`).join("") || `<div class="empty">Nothing waiting.</div>`;
  if (all.length > items.length) $("#org-queue").innerHTML += `<div style="text-align:center;padding-top:10px"><button class="btn sm" onclick="window._qMore=1;loadOrganic()">Show ${all.length - items.length} more</button></div>`;
  window._content = Object.fromEntries(items.map(c => [c.id, c]));
}
async function setFunding(m) { await api("/api/settings", { funding_mode: m }); toast(m === "bootstrap" ? "Bootstrap: ads paid from sales only" : "Fixed daily budget"); loadOrganic(); }
async function contentAct(id, action) { await api("/api/content", { id, action }); loadOrganic(); }
async function copyContent(id) {
  const c = (window._content || {})[id]; if (!c) return;
  try { await navigator.clipboard.writeText(c.title + "\n\n" + c.body); toast("Copied"); } catch (e) { toast("Copy blocked here: select the text instead"); }
}

/* ---------- studio ---------- */
const fileUrl = (id, f) => `files/${encodeURIComponent(id)}/${encodeURIComponent(f)}`;   // the sign-in cookie covers files
const FILE_LABEL = { "interior.pdf": "Interior PDF", "cover_kdp.pdf": "KDP cover", "cover_lulu.pdf": "Lulu cover", "listing.json": "Listings", "cover_front.png": "Cover image" };
async function loadStudio() {
  const S = await api("/api/studio");
  const ks = $("#st-kind");
  if (!ks.options.length) {
    ks.innerHTML = Object.entries(S.kinds).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join("");
    $("#st-themes").innerHTML = S.themes.map(t => `<option value="${esc(t)}">`).join("");
    ks.value = "toddler_coloring";
  }
  $("#st-note").textContent = S.higgsfield ? "Themes it can't draw itself use Open Higgsfield line art (paid from the ad wallet)." : "Themes it can't draw (e.g. dinosaurs) need Open Higgsfield; otherwise it builds an honest 'First Words' book.";
  const row = (l, ok, note) => `<div class="form-row"><div class="l"><b>${l}</b><span>${note}</span></div><div style="text-align:right">${ok ? pill("active", "ready") : pill("queued", "not set")}</div></div>`;
  $("#st-status").innerHTML = row("Video rendering (ffmpeg)", S.ffmpeg, "MP4 ads in 9:16 and 1:1") +
    row("Open Higgsfield (Muapi)", S.higgsfield, "AI line art + animated clips") +
    row("Lulu print fulfillment", S.lulu, S.lulu ? (S.lulu_sandbox ? "sandbox: test orders, nothing printed" : "LIVE: real orders print") : "prints and ships books sold off-Amazon");
  $("#st-builds").innerHTML = S.builds.map(b => `<div class="build">
      <div class="cov" style="background-image:url('${fileUrl(b.build_id, "cover_front.png")}')"></div>
      <div class="bd"><div class="t">${esc(b.title)}</div>
        <div class="muted" style="font-size:12px;color:var(--text-3)">${b.pages} pages · ${esc(S.kinds[b.kind] || b.kind)}${b.price ? " · $" + b.price : ""} · art: ${esc(b.ai)}</div>
        <div class="files">${b.files.filter(f => FILE_LABEL[f]).map(f => `<a class="btn sm" href="${fileUrl(b.build_id, f)}" target="_blank" rel="noopener">${FILE_LABEL[f]}</a>`).join("")}</div>
        ${b.videos.filter(v => v.status === "ready").slice(0, 2).map(v => `<video controls playsinline preload="none" poster="${fileUrl(b.build_id, "cover_front.png")}" src="${fileUrl(b.build_id, v.file)}"></video><div class="muted" style="font-size:12px;color:var(--text-3)">${esc(v.ratio)} · ${v.seconds}s · "${esc(v.hook)}" · <a href="${fileUrl(b.build_id, v.file)}" target="_blank">download</a></div>`).join("")}
        ${b.videos.some(v => v.status !== "ready") && !b.videos.some(v => v.status === "ready") ? `<div style="font-size:12px;color:var(--warn)">Videos need ffmpeg on this machine</div>` : ""}
        <div class="files" style="font-size:12px;color:var(--text-2)">Listings ready for: ${b.platforms.map(x => x.replace(/_/g, " ")).join(", ")}</div>
        <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm primary" onclick="studioVideo('${b.build_id}', this)">${b.videos.length ? "More video ads" : "Make video ads"}</button>
          <button class="btn sm" onclick="this.parentElement.querySelector('.links-form').style.display='grid'">${b.links && (b.links.shop || b.links.amazon) ? "Edit store links" : "Add store links"}</button>
          <form class="links-form" style="display:none" onsubmit="event.preventDefault();studioLinks('${b.build_id}',this)">
            <input class="in" name="shop_url" type="url" placeholder="Gumroad / shop link (https://...)" value="${esc((b.links || {}).shop || "")}">
            <input class="in" name="amazon_url" type="url" placeholder="Amazon link (https://www.amazon.com/dp/...)" value="${esc((b.links || {}).amazon || "")}">
            <button class="btn sm primary">Save: puts Buy buttons on the store page</button></form>
          <button class="btn sm" onclick="this.nextElementSibling.style.display='grid'">Send a print order</button>
          <form class="ful-form" style="display:none" onsubmit="event.preventDefault();studioFulfill('${b.build_id}',this)">
            <input class="in" name="order_ref" placeholder="Order #" required><input class="in" name="email" placeholder="Customer email" required>
            <input class="in" name="name" placeholder="Full name" required><input class="in" name="street1" placeholder="Street" required>
            <input class="in" name="city" placeholder="City" required><input class="in" name="state_code" placeholder="State (e.g. TX)">
            <input class="in" name="postcode" placeholder="ZIP" required><input class="in" name="country_code" value="US" required>
            <input class="in" name="phone_number" placeholder="Phone" required><button class="btn sm primary">Print & ship via Lulu</button></form></div>
      </div></div>`).join("") || `<div class="card empty">No books yet. Build one above, or let the engine build them for coloring/activity products it launches.</div>`;
  $("#st-ful").innerHTML = `<tr><th>Order</th><th>Book</th><th>Lulu job</th><th>Status</th><th>When</th></tr>` + (S.fulfillments.map(f => `<tr><td class="name">${esc(f.order_ref)}</td><td class="muted">${esc(f.build_id)}</td><td>${esc(f.job_id)}</td><td>${pill("active", f.status)}</td><td class="muted">${ago(f.ts)} ago</td></tr>`).join("") || `<tr><td colspan="5" class="empty">No print orders yet</td></tr>`);
}
async function studioBuild() {
  toast("Building the book..."); const r = await api("/api/studio", { action: "build", kind: $("#st-kind").value, theme: $("#st-theme").value, pages: +$("#st-pages").value, title: $("#st-title").value });
  toast(r.ok ? "Book ready" : (r.error || "Failed")); loadStudio();
}
async function studioLinks(id, f) {
  const r = await api("/api/studio", { action: "links", build_id: id, shop_url: f.shop_url.value, amazon_url: f.amazon_url.value });
  toast(r.ok ? "Saved. The book's store page now has Buy buttons." : (r.error || "Failed")); if (r.ok) loadStudio();
}
async function studioVideo(id, btn) {
  btn.disabled = true; btn.textContent = "Rendering (about 1 min)..."; const r = await api("/api/studio", { action: "video", build_id: id, ratios: ["9:16", "1:1"] });
  toast(r.ok ? "Video ads ready" : "Video failed: " + ((r.videos || [])[0] || {}).status); loadStudio();
}
async function studioFulfill(id, form) {
  const f = Object.fromEntries(new FormData(form)); const { order_ref, email, ...address } = f;
  const r = await api("/api/studio", { action: "fulfill", build_id: id, order_ref, email, address });
  toast(r.ok ? "Sent to Lulu for printing" : r.error); loadStudio();
}

/* ---------- alerts ---------- */
function renderBell(list) {
  const n = list.length, b = $("#bell-n");
  b.style.display = n ? "inline" : "none"; b.textContent = n;
  $("#bell-menu").innerHTML = (n ? list.map(a => `<div class="al sev-${a.severity}"><b>${esc(a.title)}</b><span style="color:var(--text-2)">${esc(a.detail || "")}</span><div style="display:flex;justify-content:space-between;margin-top:6px;color:var(--text-3);font-size:11.5px"><span>${ago(a.ts)} ago</span><button class="btn sm ghost" onclick="ack(${a.id})">Dismiss</button></div></div>`).join("") +
    `<div style="padding:8px;text-align:right"><button class="btn sm" onclick="ack()">Dismiss all</button></div>` : `<div class="empty">No alerts. All quiet.</div>`);
}
function toggleBell() { $("#bell-menu").classList.toggle("open"); }
async function ack(id) { await api("/api/alerts/ack", id ? { id } : {}); loadOverview(); }
document.addEventListener("click", e => { if (!e.target.closest(".bell-wrap")) $("#bell-menu").classList.remove("open"); });

/* ---------- intelligence ---------- */
async function loadIntel() {
  const L = await api("/api/learnings");
  const best = (L.ptype || []).filter(r => r.n >= 2)[0];
  $("#intel-kpis").innerHTML = [
    ["Products judged", fmtN(L.tests), "every one teaches the model"],
    ["Winners found", fmtN(L.wins), `${L.tests ? Math.round(L.wins / L.tests * 100) : 0}% hit rate`],
    ["Best avenue", (L.avenue || [])[0] ? label(L.avenue[0].key) : "—", (L.avenue || [])[0] ? `lift ×${L.avenue[0].lift}` : "needs more tests"],
    ["Best product type", best ? best.key.replace(/\b\w/g, c => c.toUpperCase()) : "—", best ? `${Math.round(best.win_rate * 100)}% win rate` : "needs more tests"],
  ].map(([l, v, f]) => `<div class="card kpi"><div class="label">${l}</div><div class="value" style="font-size:${String(v).length > 12 ? 17 : 26}px">${esc(v)}</div><div class="foot">${esc(f)}</div></div>`).join("");
  const lift = x => `<span class="${x > 1.05 ? "lift-up" : x < 0.95 ? "lift-down" : ""}">×${x.toFixed(2)}</span>`;
  const tbl = (id, rows, nameFn = k => k) => {
    $(id).innerHTML = `<tr><th>Name</th><th class="num">Tested</th><th class="num">Win rate</th><th class="num">Profit</th><th class="num">Lift</th></tr>` +
      (rows.slice(0, 10).map(r => `<tr><td class="name">${esc(nameFn(r.key))}</td><td class="num">${r.n}</td><td class="num">${Math.round(r.win_rate * 100)}%</td><td class="num ${r.profit >= 0 ? "pos" : "neg"}">${fmt$(r.profit)}</td><td class="num">${lift(r.lift)}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">Learning… nothing judged yet</td></tr>`);
  };
  tbl("#ln-avenue", L.avenue || [], label); tbl("#ln-ptype", L.ptype || [], k => k.replace(/\b\w/g, c => c.toUpperCase()));
  tbl("#ln-niche", L.niche || []); tbl("#ln-price_band", L.price_band || []);
  const ad = (id, rows) => $(id).innerHTML = `<tr><th>Name</th><th class="num">CTR</th><th class="num">Cost / order</th></tr>` +
    (rows.map(r => `<tr><td class="name">${esc(r.key)}</td><td class="num">${(r.ctr * 100).toFixed(2)}%</td><td class="num">${r.cpa ? fmt$(r.cpa, 2) : "—"}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">No ad data yet</td></tr>`);
  ad("#ln-platform", L.platform || []); ad("#ln-angle", L.angle || []);
  const G = await api("/api/growth");
  $("#gr-keywords").innerHTML = `<tr><th>Search phrase</th><th>Sells as</th><th class="num">Score</th></tr>` +
    ((G.keywords || []).slice(0, 25).map(k => `<tr><td class="name">${esc(k.phrase)}</td><td>${esc(label(k.avenue))}</td><td class="num">${Math.round(k.score * 100)}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">Mining starts on the next live cycle</td></tr>`);
  $("#gr-trends").innerHTML = `<tr><th>Theme</th><th>Signals</th><th class="num">Score</th></tr>` +
    ((G.trends || []).map(t => `<tr><td class="name">${esc(t.theme)}${t.rising ? " ↑" : ""}</td><td>${esc((t.sources || []).join(", "))}</td><td class="num">${t.score}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">No trend scan yet</td></tr>`);
  const B = G.board || {};
  const O = B.owner || {};
  $("#bd-sub").textContent = (B.sprint ? "First-dollar sprint ON: fastest-to-cash products launch first. " : "") +
    "Independent rule-based review of every launch and price change";
  $("#bd-decisions").innerHTML = `<tr><th>Decision</th></tr>` + ((B.decisions || []).map(d => `<tr><td class="name">${esc(d.message)}</td></tr>`).join("") ||
    `<tr><td class="empty">No decisions yet</td></tr>`);
  $("#bd-owner").textContent = `${O.open_tasks || 0} open · about ${O.minutes_waiting || 0} min of your time` +
    (O.revenue_per_human_minute != null ? ` · $${O.revenue_per_human_minute} earned per minute you've spent` : "");
  $("#bd-tasks").innerHTML = `<tr><th>#</th><th>Task</th><th class="num">Min</th></tr>` + ((O.next || []).map((t, i) =>
    `<tr><td>${i}</td><td class="name">${esc(t.title)}</td><td class="num">${t.minutes}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">Nothing for you to do</td></tr>`);
  $("#gr-sources").innerHTML = `<tr><th>Finder</th><th class="num">Ideas</th><th class="num">Launched</th></tr>` +
    ((G.sources || []).map(r => `<tr><td class="name">${esc(r.source || "—")}</td><td class="num">${r.n}</td><td class="num">${r.launched || 0}</td></tr>`).join("") || `<tr><td colspan="3" class="empty">No ideas yet</td></tr>`);
}

/* ---------- lab ---------- */
async function labRun(action) {
  const r = await api("/api/lab", { action, apply: $("#lab-apply").checked, seeds: 8, cycles: 60, trials: 10 });
  toast(r.busy ? "A lab job is already running" : action === "tune" ? "Auto-tuning started" : "Stress test started"); loadLab();
}
let labTimer = null;
async function loadLab() {
  const L = await api("/api/lab");
  $("#lab-progress").innerHTML = L.running ? `<div style="display:flex;justify-content:space-between;font-size:12.5px;color:var(--text-2);margin-bottom:6px"><span>${esc(L.stage || "running")}</span><span>${Math.round(L.progress * 100)}%</span></div><div class="progress"><b style="width:${L.progress * 100}%"></b></div>` : "";
  clearTimeout(labTimer); if (L.running && PAGE === "lab") labTimer = setTimeout(loadLab, 1500);
  const res = L.result || L.last;
  if (!res) { $("#lab-result").innerHTML = `<div class="card empty">Run a stress test to see how the strategy performs across many simulated markets.</div>`; return; }
  if (res.kind === "error") { $("#lab-result").innerHTML = `<div class="card" style="color:var(--bad)">${esc(res.error)}</div>`; return; }
  const row = (sm) => `<div class="stat-list">
    <span>Median profit</span><b class="${sm.median_profit >= 0 ? "pos" : "neg"}">${fmt$(sm.median_profit)}</b>
    <span>Bad case (10th percentile)</span><b class="${sm.p10_profit >= 0 ? "pos" : "neg"}">${fmt$(sm.p10_profit)}</b>
    <span>Best / worst run</span><b>${fmt$(sm.best)} / ${fmt$(sm.worst)}</b>
    <span>Losing runs</span><b>${sm.losing_runs} of ${sm.runs}</b>
    <span>Median max drawdown</span><b>${fmt$(sm.median_drawdown)}</b>
    <span>Profit run-rate (last 10 cycles)</span><b>${fmt$(sm.median_run_rate)}/cycle</b>
    <span>Avg ad spend</span><b>${fmt$(sm.mean_spend)}</b>
    <span>Winner hit rate</span><b>${Math.round(sm.win_rate * 100)}%</b>
    <span>Errors / cap breaches</span><b>${sm.errors} / ${sm.over_cap_cycles}</b></div>`;
  if (res.kind === "compare") {
    const names = Object.keys(res.data);
    $("#lab-result").innerHTML = `<div class="card"><div class="card-head"><div><h3>Median profit curve</h3><div class="sub">Each line is the median across all simulated markets · ${ago(res.ts)} ago</div></div>
      <div class="legend">${names.map((n, i) => `<span><i style="background:var(--series-${i + 1})"></i>${esc(n)}</span>`).join("")}</div></div><div class="chart" id="lab-chart"></div></div>
      <div class="vs mt">${names.map(n => `<div class="card"><h3>${esc(n)}</h3><div class="sub">${res.data[n].runs} simulated markets</div>${row(res.data[n])}</div>`).join("")}</div>`;
    multiLine($("#lab-chart"), names.map((n, i) => ({ name: n, color: `--series-${i + 1}`, values: res.data[n].curve || [] })));
  } else {
    const d = res.data, b = d.best, base = d.baseline;
    $("#lab-result").innerHTML = `<div class="card"><div class="card-head"><div><h3>${d.improved ? "Found better parameters" : "Current settings are already the best found"}</h3>
      <div class="sub">Score = median profit + half the bad case − drawdown − losing runs · ${ago(res.ts)} ago${d.applied ? " · <b style='color:var(--good)'>applied automatically</b>" : ""}</div></div>
      ${d.improved && !d.applied ? `<button class="btn primary sm" onclick="applyTune()">Apply best</button>` : ""}</div>
      <div class="vs"><div><h3 style="font-size:13px">Current</h3>${row(base.summary)}</div><div><h3 style="font-size:13px">Best found</h3>${row(b.summary)}</div></div></div>
      <div class="card mt"><h3>Trials</h3><div class="sub">Top candidates tested</div><div class="table-wrap"><table class="tbl">
      <tr><th>Trial</th><th class="num">Score</th><th class="num">Median</th><th class="num">Losing</th>${Object.keys(b.params).filter(k => k !== "allocator").map(k => `<th class="num">${k.replace(/_/g, " ")}</th>`).join("")}</tr>
      ${d.trials.map(t => `<tr><td class="name">${esc(t.label)}</td><td class="num">${Math.round(t.score)}</td><td class="num">${fmt$(t.summary.median_profit)}</td><td class="num">${t.summary.losing_runs}</td>${Object.keys(b.params).filter(k => k !== "allocator").map(k => `<td class="num">${t.params[k]}</td>`).join("")}</tr>`).join("")}
      </table></div></div>`;
  }
}
async function applyTune() { const r = await api("/api/lab/apply", {}); toast(r.ok ? "Tuned parameters applied" : r.error); }
function multiLine(el, series) {
  const n = Math.max(...series.map(s => s.values.length)); if (!n) { el.innerHTML = ""; return; }
  const W = el.clientWidth || 700, H = 240, P = { l: 58, r: 12, t: 10, b: 24 };
  const all = series.flatMap(s => s.values); let lo = Math.min(0, ...all), hi = Math.max(1, ...all); const pad = (hi - lo) * .08; hi += pad; lo -= lo < 0 ? pad : 0;
  const x = i => P.l + i * (W - P.l - P.r) / Math.max(1, n - 1), y = v => P.t + (hi - v) / (hi - lo) * (H - P.t - P.b);
  let g = ""; for (let i = 0; i <= 4; i++) { const v = lo + (hi - lo) * i / 4; g += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}" stroke="#1d2230"/><text x="${P.l - 8}" y="${y(v) + 4}" text-anchor="end" fill="#6b7284" font-size="11">${fmt$(v)}</text>`; }
  if (lo < 0) g += `<line x1="${P.l}" x2="${W - P.r}" y1="${y(0)}" y2="${y(0)}" stroke="#3a4152"/>`;
  for (let i = 0; i < n; i += Math.ceil(n / 8)) g += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle" fill="#6b7284" font-size="11">${i + 1}</text>`;
  const paths = series.map(s => `<path d="${s.values.map((v, i) => (i ? "L" : "M") + x(i).toFixed(1) + "," + y(v).toFixed(1)).join("")}" fill="none" stroke="var(${s.color})" stroke-width="2" stroke-linejoin="round"/>`).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" height="${H}">${g}${paths}<line class="xh" y1="${P.t}" y2="${H - P.b}" stroke="#3a4152" style="display:none"/><g class="dots"></g><rect x="${P.l}" y="${P.t}" width="${W - P.l - P.r}" height="${H - P.t - P.b}" fill="transparent" class="hit"/></svg><div class="tip"></div>`;
  const svg = el.querySelector("svg"), tip = el.querySelector(".tip"), xh = svg.querySelector(".xh"), dots = svg.querySelector(".dots");
  svg.querySelector(".hit").onmousemove = ev => {
    const r = svg.getBoundingClientRect(), mx = (ev.clientX - r.left) * W / r.width;
    const i = Math.max(0, Math.min(n - 1, Math.round((mx - P.l) / ((W - P.l - P.r) / Math.max(1, n - 1)))));
    xh.setAttribute("x1", x(i)); xh.setAttribute("x2", x(i)); xh.style.display = "";
    dots.innerHTML = series.map(s => s.values[i] !== undefined ? `<circle cx="${x(i)}" cy="${y(s.values[i])}" r="4.5" fill="var(${s.color})" stroke="#12151c" stroke-width="2"/>` : "").join("");
    tip.style.display = "block"; tip.innerHTML = `<div style="color:var(--text-3);margin-bottom:4px">Cycle ${i + 1}</div>` + series.map(s => `<div class="r"><span>${esc(s.name)}</span><b>${fmt$(s.values[i] ?? 0)}</b></div>`).join("");
    tip.style.left = Math.min(x(i) / W * r.width + 14, r.width - 230) + "px"; tip.style.top = "10px";
  };
  svg.querySelector(".hit").onmouseleave = () => { tip.style.display = "none"; xh.style.display = "none"; dots.innerHTML = ""; };
}

/* ---------- loop ---------- */
const LOADERS = { overview: loadOverview, products: loadProducts, pipeline: loadPipeline, marketing: loadMarketing, organic: loadOrganic, studio: loadStudio, creatives: loadCreatives, intel: loadIntel, lab: loadLab, agent: loadChat, system: loadSystem, settings: loadSettings };
let busy = false;
async function refresh() {
  if (busy) return; busy = true;
  try { if (PAGE !== "overview") await loadOverview().catch(() => {}); await LOADERS[PAGE](); } catch (e) { console.error(e); } finally { busy = false; }
}
refresh();
setInterval(() => { if (!["agent", "settings", "lab", "studio"].includes(PAGE)) refresh(); else loadOverview().catch(() => {}); }, 5000);
window.addEventListener("resize", () => PAGE === "overview" && lineChart($("#perf-chart"), STATE.series || []));


/* ---------- real sales + picture import ---------- */
const fileB64 = f => new Promise((ok, bad) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = bad; r.readAsDataURL(f); });
async function recordSale() {
  const amount = parseFloat($("#sale-amt").value);
  if (!(amount > 0)) return toast("Enter the amount you earned");
  const r = await api("/api/sale", { title: $("#sale-title").value, amount, qty: +$("#sale-qty").value || 1, channel: $("#sale-ch").value || "manual" });
  $("#sale-note").textContent = r.ok ? (r.product_id ? "Booked to the matching product" : "Booked (no matching product)") : (r.error || "failed");
  if (r.ok) { $("#sale-amt").value = ""; toast("Sale recorded"); }
}
async function uploadReport(inp) {
  const f = inp.files[0]; if (!f) return;
  $("#sale-note").textContent = "Reading report...";
  const r = await api("/api/sale", { report: await fileB64(f), filename: f.name });
  $("#sale-note").textContent = r.error ? r.error : `Booked ${r.booked} sales, ${r.duplicates} already counted` + (r.skipped_currency ? `, ${r.skipped_currency} non-USD rows skipped` : "");
  inp.value = "";
}
async function importPictures(inp) {
  const files = [...inp.files].slice(0, 60); if (!files.length) return;
  $("#imp-note").textContent = `Uploading ${files.length} pictures...`;
  const images = []; for (const f of files) images.push(await fileB64(f));
  const r = await api("/api/forge", { action: "import", images, title: $("#imp-title").value, theme: $("#imp-theme").value, age: +$("#imp-age").value || 6 });
  if (!r.job) { $("#imp-note").textContent = r.error || "failed"; return; }
  inp.value = "";
  const poll = async () => {
    const j = (await api("/api/jobs?id=" + r.job))[r.job] || {};
    if (j.status === "running") { $("#imp-note").textContent = "Checking and fixing every page... (a few minutes)"; return setTimeout(poll, 5000); }
    const res = j.result || {};
    $("#imp-note").textContent = j.status === "failed" ? "Failed: " + j.error
      : res.ok ? `Book built: ${res.used} of ${res.report.length} pictures passed. See it below.` : (res.error || "No picture passed the checks");
    if (res.ok) loadStudio();
  };
  poll();
}
