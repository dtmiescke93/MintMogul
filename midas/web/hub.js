/* MIDAS owner dashboard. Every number comes from /api/hub/*: real money and practice money are never mixed. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const BASE = location.pathname.replace(/[^/]*$/, "");
const S = { page: "overview", view: "real", days: 7, sel: null, filter: "all", q: "" };
try { S.view = localStorage.getItem("hub_view") || "real"; S.days = +(localStorage.getItem("hub_days") ?? 7); } catch (e) {}

const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (n, d) => { n = +n || 0; const dd = d ?? (Math.abs(n) < 100 && n % 1 ? 2 : 0);
  return (n < 0 ? "−$" : "$") + Math.abs(n).toLocaleString(undefined, { minimumFractionDigits: dd, maximumFractionDigits: dd }); };
const num = n => n == null ? "—" : (+n || 0).toLocaleString();
const pct = (a, b) => b ? (a / b * 100).toFixed(1) + "%" : "—";
const ago = ts => { const s = Date.now() / 1000 - ts; return s < 3600 ? Math.max(1, s / 60 | 0) + "m ago" : s < 86400 ? (s / 3600 | 0) + "h ago" : (s / 86400 | 0) + "d ago"; };
const period = () => ({ 1: "today", 7: "last 7 days", 30: "last 30 days", 90: "last 90 days", 0: "all time" }[S.days]);
function toast(m) { const t = $("#toast"); t.textContent = m; t.style.display = "block"; clearTimeout(t._h); t._h = setTimeout(() => t.style.display = "none", 2800); }

const CACHE = new Map();
async function api(path, body) {
  if (!body) { const c = CACHE.get(path); if (c && Date.now() - c.t < 300000) { if (Date.now() - c.t > 20000) S._stale = true; return c.p; } }
  else CACHE.clear();
  const pre = !body && window.__pre && window.__pre[path]; if (pre) delete window.__pre[path];
  const p = (async () => {
    const r = pre ? await pre : await fetch(BASE + path.replace(/^\//, ""), body
      ? { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : { credentials: "same-origin" });
    if (r.status === 401) { location.href = BASE + "login"; return new Promise(() => {}); }
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  })();
  if (!body) { CACHE.set(path, { t: Date.now(), p }); p.catch(() => CACHE.delete(path)); }
  return p;
}
const fresh = () => { for (const [k, c] of CACHE) if (Date.now() - c.t > 20000) CACHE.delete(k); };
const qs = extra => `?view=${S.view}&days=${S.days}${extra || ""}`;

/* ---------- navigation ---------- */
const PAGES = {
  overview: ["Home", "Everything across your stores"], products: ["Products", "Every product, every store it's on, and how each listing is doing"],
  stores: ["Stores", "Each store's listings, clicks and money, side by side"], traffic: ["Traffic", "Where visitors come from, and where they go to buy"],
  sales: ["Sales", "Every order and which store it came from"],
  orders: ["Orders", "From the buyer's click to the tracking number, by itself"],
  stock: ["Stock", "What your distributors have, and what each store is allowed to sell"],
  toplists: ["Top lists", "Top 10 lists of other brands' products on eBay, Amazon and Walmart; you earn the commission"],
  programs: ["Programs", "Every seller, affiliate and fulfillment program you can join, and which are worth it now"],
  hunters: ["Hunters", "Products competitors keep advertising, and people on Reddit asking to buy what you carry"],
  research: ["Research", "What sells on Walmart, Amazon, eBay and Etsy, who the top sellers are, and our edge"],
  brain: ["Brain", "Everything MIDAS knows, as one map: stores, what sells, next winners, products, distributors"],
  distributors: ["Distributors", "US suppliers the scout teams found and checked for dropshipping to your buyers"], needs: ["Needs you", "Only what MIDAS can't or shouldn't do alone"],
  settings: ["Settings", "Engine, sign-in and the advanced screens"] };
function go(p) {
  if (p === "more") { $("#side").classList.add("open"); return; }
  const changed = S.page !== p;
  if (changed) { (S.scroll = S.scroll || {})[S.page] = scrollY; S.sel = null; }
  S.page = p;
  $$("#nav button, #tabbar button").forEach(b => b.classList.toggle("on", b.dataset.p === p || (b.dataset.p === "more" && !["overview", "products", "stores"].includes(p))));
  if (changed) { const sh = $("#sheet.on"); if (sh) { sh.classList.remove("on"); document.body.classList.remove("sheet-on"); } }
  $("#side").classList.remove("open"); movePill(); if (p !== "products" && S.picked) { S.picked.clear(); } if (window.pickBar) pickBar();
  try { history.replaceState(null, "", "#" + p); } catch (e) {}
  render({ nav: changed });
}
/* warm the next page while the finger or mouse is on its button, so it opens instantly */
function warm(p) { if (RENDER[p] && p !== S.page && p !== "brain") { const keep = { sel: S.sel, filter: S.filter }; RENDER[p]().catch(() => {}); Object.assign(S, keep); } }
$$("#nav button, #tabbar button").forEach(b => { b.addEventListener("pointerenter", () => warm(b.dataset.p)); b.addEventListener("touchstart", () => warm(b.dataset.p), { passive: true }); });
$$("#nav button, #tabbar button").forEach(b => b.onclick = () => go(b.dataset.p));
document.addEventListener("click", e => { const sd = $("#side"); if (sd.classList.contains("open") && !sd.contains(e.target) && !e.target.closest("#tabbar")) sd.classList.remove("open"); });
$$("#view button").forEach(b => b.onclick = () => { S.view = b.dataset.v; try { localStorage.setItem("hub_view", S.view); } catch (e) {} syncControls(); render(); });
$("#days").onchange = e => { S.days = +e.target.value; try { localStorage.setItem("hub_days", S.days); } catch (e) {} render(); };
function syncControls() { $$("#view button").forEach(b => { const on = b.dataset.v === S.view; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }); $("#days").value = S.days; }

/* ---------- pieces ---------- */
/* scroll state for the compact header, and the sliding nav pill */
addEventListener("resize", () => movePill(), { passive: true });
addEventListener("pointerdown", () => { S._pressing = true; }, { passive: true });
addEventListener("pointerup", () => setTimeout(() => { S._pressing = false; }, 300), { passive: true });
addEventListener("pointercancel", () => { S._pressing = false; }, { passive: true });
{ let sc = false; addEventListener("scroll", () => { const n = scrollY > 40; if (n !== sc) { sc = n; document.body.classList.toggle("scrolled", n); } }, { passive: true }); }
function movePill() {
  const tb = $("#tabbar"), ton = tb && $("#tabbar button.on");
  if (tb) { let tp = $(".tpill", tb); if (!tp) { tp = document.createElement("span"); tp.className = "tpill"; tb.prepend(tp); tb.classList.add("has-pill"); }
    if (ton) { tp.style.opacity = 1; tp.style.width = ton.offsetWidth + "px"; tp.style.transform = `translateX(${ton.offsetLeft}px)`; } else tp.style.opacity = 0; }
  const nav = $("#nav"), on = nav && $("#nav button.on"); if (!nav) return;
  let pill = $(".pill", nav); if (!pill) { pill = document.createElement("span"); pill.className = "pill"; nav.prepend(pill); nav.classList.add("has-pill"); }
  if (!on) { pill.style.opacity = 0; return; }
  pill.style.opacity = 1; pill.style.height = on.offsetHeight + "px"; pill.style.transform = `translateY(${on.offsetTop}px)`;
}
const STATUS_CLASS = s => /live|connected/i.test(s) ? "good" : /waiting|ready|draft/i.test(s) ? "warn" : "off";
const practiceBanner = () => S.view === "practice" ? `<div class="banner"><b>Practice numbers.</b>&nbsp;These are simulated so MIDAS can learn what sells. They are not real money and never mix with your real numbers.</div>` : "";
function kpi(label, value, foot, cls) { return `<div class="card kpi"><div class="l">${label}</div><div class="v ${cls || ""}">${value}</div><div class="f">${foot}</div></div>`; }
function change(c) { return c == null ? `<span class="muted">no earlier data</span>` : `<span class="${c >= 0 ? "up" : "down"}">${c >= 0 ? "+" : ""}${c}%</span> vs the period before`; }
function bars(rows, key, val, cls, foot) {
  if (!rows.length) return `<div class="empty">${foot}</div>`;
  const max = Math.max(...rows.map(r => r[val])) || 1;
  return `<div class="bars">${rows.slice(0, 8).map(r => `<div class="bar ${cls}"><span>${esc(r[key])}</span><div class="t"><i style="width:${Math.max(3, r[val] / max * 100)}%"></i></div><span class="num">${num(r[val])}</span></div>`).join("")}</div>`;
}
const COLORS = ["#0f7b5f", "#2f6fd6", "#c48a12", "#8b5cc4", "#d1543c", "#178a8a", "#7d8c86"];
function chart(series) {
  const lines = series.lines || [];
  if (!lines.length || !lines.some(l => l.values.some(v => v))) return `<div class="empty">No ${S.view === "real" ? "real " : ""}sales in this period yet. The chart fills in as sales come in.</div>`;
  const W = window.innerWidth < 860 ? 420 : 1000, H = window.innerWidth < 860 ? 240 : 220, L = 46, B = 26, n = series.days.length;
  const max = Math.max(...lines.flatMap(l => l.values)) * 1.15 || 1;
  const x = i => L + (n === 1 ? 0 : i * (W - L - 10) / (n - 1)), y = v => (H - B) - v / max * (H - B - 12);
  const grid = [0, .25, .5, .75, 1].map(t => `<line class="gl" x1="${L}" x2="${W - 10}" y1="${y(max * t)}" y2="${y(max * t)}"/><text x="0" y="${y(max * t) + 4}">${money(max * t, 0)}</text>`).join("");
  const step = Math.ceil(n / (W < 600 ? 4 : 7));
  const xl = series.days.map((d, i) => i % step === 0 || i === n - 1 ? `<text x="${x(i) - 14}" y="${H - 6}">${new Date(d + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}</text>` : "").join("");
  const uid = Math.random().toString(36).slice(2, 7);
  const defs = lines.map((l, k) => `<linearGradient id="cg${uid}${k}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${COLORS[k]}" stop-opacity=".28"/><stop offset="1" stop-color="${COLORS[k]}" stop-opacity="0"/></linearGradient>`).join("");
  const area = lines.map((l, k) => `<polygon fill="url(#cg${uid}${k})" points="${x(0)},${H - B} ${l.values.map((v, i) => x(i) + "," + y(v)).join(" ")} ${x(n - 1)},${H - B}"/>`).join("");
  const pl = lines.map((l, k) => `<polyline class="line" pathLength="1000" style="--len:1000" fill="none" stroke="${COLORS[k]}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="${l.values.map((v, i) => x(i) + "," + y(v)).join(" ")}"/>`).join("");
  const data = esc(JSON.stringify({ days: series.days, lines: lines.map((l, k) => ({ store: l.store, values: l.values, color: COLORS[k] })), L, W, n }));
  return (lines.length < 2 ? "" : `<div class="legend" style="margin-bottom:8px">${lines.map((l, k) => `<span><i style="background:${COLORS[k]}"></i>${esc(l.store)}</span>`).join("")}</div>`) + `
    <div class="chart-wrap" data-chart="${data}"><svg class="chart" viewBox="0 0 ${W} ${H}" role="img" aria-label="Revenue by store, ${period()}"><defs>${defs}</defs><g font-size="12" font-family="Manrope,system-ui,sans-serif">${grid}${xl}</g>${area}${pl}</svg><div class="xhair"></div><div class="tip"></div></div>`;
}
function storesTable(rows, full) {
  const phone = `<div class="m-only list">${rows.map(r => `<div class="mrow"><div><b>${esc(r.store)}</b><div class="muted" style="font-size:12.5px">${r.store === "Northvale store" ? num(r.visits) + " visits" : num(r.listings) + (r.listings === 1 ? " listing · " : " listings · ") + (r.clicks_in == null ? "—" : num(r.clicks_in)) + " clicks"}${r.orders ? " · " + num(r.orders) + " orders" : ""}</div></div>
    <div style="text-align:right"><b>${r.revenue ? money(r.revenue) : "—"}</b><div><span class="st ${STATUS_CLASS(r.status)}">${esc(r.status)}</span></div></div>${full && r.note ? `<div class="muted" style="grid-column:1/-1;font-size:12.5px">${esc(r.note)}</div>` : ""}</div>`).join("")}</div>`;
  return phone + `<div class="tw d-only"><table><thead><tr><th>Store</th><th>Status</th><th class="num">Listings</th><th class="num">Clicks from your pages</th><th class="num">Orders</th><th class="num">Revenue</th>${full ? "<th>About</th>" : ""}</tr></thead><tbody>
    ${rows.map(r => `<tr><td><b>${esc(r.store)}</b></td><td><span class="st ${STATUS_CLASS(r.status)}">${esc(r.status)}</span></td>
      <td class="num">${num(r.listings)}</td><td class="num">${r.store === "Northvale store" ? num(r.visits) + ' <span class="muted">visits</span>' : num(r.clicks_in)}</td>
      <td class="num">${r.orders ? num(r.orders) : "—"}</td><td class="num">${r.revenue ? money(r.revenue) : "—"}</td>${full ? `<td class="muted" style="white-space:normal;min-width:220px">${esc(r.note)}</td>` : ""}</tr>`).join("")}
  </tbody></table></div>`;
}
function salesList(sales, limit) {
  if (!sales.length) return `<div class="empty">${S.view === "real" ? "No real sales in this period yet. Each sale shows here with the store it came from." : "No practice sales in this period."}</div>`;
  return `<div class="list">${sales.slice(0, limit).map(s => `<div class="li"><span>${esc(/no product match/i.test(s.item) ? "Sale on " + s.store : s.item)}</span><span class="muted">${esc(s.store)} · ${ago(s.ts)}</span><b class="num ${s.amount < 0 ? "down" : ""}">${s.amount < 0 ? "" : "+"}${money(s.amount, 2)}</b></div>`).join("")}</div>`;
}
document.addEventListener("click", e => {          // "Copy listing" on a publish task: title, price, description, tags
  const b = e.target.closest && e.target.closest("[data-copy]"); if (!b) return;
  navigator.clipboard.writeText(b.dataset.copy).then(() => toast("Listing copied: paste it into Gumroad or Payhip"), () => toast("Couldn't copy"));
});
function needsList(needs, limit, buttons) {
  if (!needs.length) return `<div class="empty">Nothing needs you right now.</div>`;
  return `<div class="stack" style="gap:10px">${needs.slice(0, limit).map(t => `<div class="task"><span>${esc(t.title)}<br><span class="muted" style="font-size:12.5px">about ${t.minutes} min</span></span>
    <span class="task-acts">${t.file ? `<a class="btn sm primary" href="${esc(t.file)}" download>File</a><button class="btn sm" data-copy="${esc(t.copy || "")}">Copy listing</button>` : ""}
    ${buttons ? `<button class="btn sm" data-done="${esc(t.title)}">Done</button>` : ""}</span></div>`).join("")}</div>`;
}

/* ---------- pages ---------- */
/* an (i) next to a number: how it is worked out and where it comes from, in plain words */
const info = (title, body) => `<button class="info" type="button" aria-label="How ${esc(title)} is worked out" data-info="${esc(title)}" data-body="${esc(body)}">i</button>`;
function popInfo(btn) {
  $$(".infopop").forEach(x => x.remove());
  const p = document.createElement("div"); p.className = "infopop"; p.setAttribute("role", "dialog");
  p.innerHTML = `<b>${esc(btn.dataset.info)}</b><p>${esc(btn.dataset.body)}</p><small>Updated ${ago(S._loadedAt / 1000 || Date.now() / 1000)}</small>`;
  p.dataset.y = scrollY; document.body.append(p);
  const r = btn.getBoundingClientRect(), w = Math.min(300, innerWidth - 24);
  p.style.width = w + "px"; p.style.left = Math.max(12, Math.min(innerWidth - w - 12, r.left + r.width / 2 - w / 2)) + "px";
  p.style.top = (r.bottom + 8 + scrollY) + "px";
  setTimeout(() => addEventListener("pointerdown", function off(e) { if (!p.contains(e.target)) { p.remove(); removeEventListener("pointerdown", off); } }), 0);
}
document.addEventListener("click", e => { const b = e.target.closest(".info"); if (b) { e.stopPropagation(); popInfo(b); } });
addEventListener("keydown", e => { if (e.key === "Escape") $$(".infopop").forEach(x => x.remove()); });
addEventListener("scroll", () => { const p = $(".infopop"); if (p && Math.abs(scrollY - (+p.dataset.y || 0)) > 60) p.remove(); }, { passive: true });

/* "Get MIDAS selling": every store and key that still needs the owner, in order, with what to do next */
function setupCard(d) {
  const steps = d.stores.map(s => ({ name: s.store, done: STATUS_CLASS(s.status) === "good", waiting: /waiting/i.test(s.status), status: s.status, note: s.note || "" }));
  const done = steps.filter(x => x.done).length;
  if (done === steps.length) return "";
  let closed = true; try { closed = localStorage.getItem("hub_setup_closed") !== "0"; } catch (e) {}
  const next = steps.find(x => !x.done && !x.waiting) || steps.find(x => !x.done);
  return `<details class="card setup" ${closed ? "" : "open"} id="setup">
    <summary><span class="setup-h"><b>Get MIDAS selling</b><span>${done} of ${steps.length} stores live${next ? `. Next: ${esc(next.name)}${next.note ? " — " + esc(next.note) : ""}` : ""}</span></span>
      <span class="setup-bar" aria-hidden="true"><i style="width:${(done / steps.length * 100).toFixed(0)}%"></i></span>
      <svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></summary>
    <ol class="steps-list">${steps.map(x => `<li class="${x.done ? "done" : x.waiting ? "wait" : ""}"><span class="tick" aria-hidden="true">${x.done ? "✓" : ""}</span>
      <span><b>${esc(x.name)}</b> <span class="st ${STATUS_CLASS(x.status)}">${esc(x.status)}</span>${x.note && !x.done ? `<span class="why">${esc(x.note)}</span>` : ""}</span>
      <button class="btn sm ghost" onclick="S.openStore=${esc(JSON.stringify(x.name))};go('stores')">Open</button></li>`).join("")}</ol></details>`;
}

/* the whole log of what MIDAS did, filterable, in a sheet over the page */
async function openActivity(opt) {
  opt = Object.assign({ who: "", q: "", problems: false, all: false }, opt || {});
  let sh = $("#sheet");
  if (!sh) { sh = document.createElement("div"); sh.id = "sheet"; sh.className = "sheet-bg";
    sh.innerHTML = `<section class="sheet" role="dialog" aria-modal="true" aria-label="Everything MIDAS did"><header><div><h2>Everything MIDAS did</h2><div class="sub" id="sh-sub"></div></div>
      <button class="icon-btn" id="sh-x" aria-label="Close"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6L6 18"/></svg></button></header>
      <div class="sheet-tools"><label class="sr" for="sh-q">Search the log</label><input class="in" id="sh-q" placeholder="Search what it did"><label class="tgl"><input type="checkbox" id="sh-p"> Problems only</label><label class="tgl"><input type="checkbox" id="sh-a"> Include routine</label></div>
      <div class="chips" id="sh-jobs" role="group" aria-label="Which job"></div><div id="sh-list" class="sheet-list"></div></section>`;
    document.body.append(sh);
    const close = () => { sh.classList.remove("on"); document.body.classList.remove("sheet-on"); };
    sh.addEventListener("click", e => { if (e.target === sh) close(); }); $("#sh-x").onclick = close;
    addEventListener("keydown", e => { if (e.key === "Escape" && sh.classList.contains("on")) close(); });
    $("#sh-q").oninput = () => { clearTimeout(sh._t); sh._t = setTimeout(() => openActivity(Object.assign(sh._o, { q: $("#sh-q").value })), 250); };
    $("#sh-p").onchange = e => openActivity(Object.assign(sh._o, { problems: e.target.checked }));
    $("#sh-a").onchange = e => openActivity(Object.assign(sh._o, { all: e.target.checked }));
  }
  sh._o = opt; sh.classList.add("on"); document.body.classList.add("sheet-on");
  const qs2 = `?n=400&who=${encodeURIComponent(opt.who)}&q=${encodeURIComponent(opt.q)}${opt.problems ? "&problems=1" : ""}${opt.all ? "&all=1" : ""}`;
  const d = await api("api/hub/activity" + qs2);
  $("#sh-sub").textContent = `${d.items.length} entr${d.items.length === 1 ? "y" : "ies"}, newest first. Nothing here is estimated: it is MIDAS's own log.`;
  $("#sh-jobs").innerHTML = [`<button data-j="" class="${opt.who ? "" : "on"}">All</button>`].concat(d.jobs.slice(0, 14).map(j => `<button data-j="${esc(j.job)}" class="${opt.who === j.job ? "on" : ""}">${esc(j.who)} <span>${j.n}</span></button>`)).join("");
  $$("#sh-jobs button").forEach(b => b.onclick = () => openActivity(Object.assign(sh._o, { who: b.dataset.j })));
  let day = "";
  $("#sh-list").innerHTML = d.items.length ? d.items.map(a => { const dd = new Date(a.ts * 1000).toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
    const head = dd !== day ? `<div class="day">${esc(dd)}</div>` : ""; day = dd;
    return head + `<div class="ev ${a.level !== "info" ? "warn" : ""}"><i></i><span><b>${esc(a.who)}</b> <span class="muted">${esc(a.what)}</span></span><small>${new Date(a.ts * 1000).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}</small></div>`; }).join("")
    : `<div class="empty">Nothing matches. Try another job or clear the search.</div>`;
}

async function overview() {
  const [d, f, m] = await Promise.all([api("api/hub/overview" + qs()), api("api/hub/flow" + qs()), api(`api/hub/overview?days=30&view=${S.view}`)]), t = d.totals;
  setNeeds(d.needs.length);
  const liveN = d.stores.filter(s => STATUS_CLASS(s.status) === "good").length;
  const st = Object.fromEntries((f.stages || []).map(x => [x.key, x]));
  const ready = st.listed && /ready/.test(st.listed.note || "") ? st.listed.note : "";
  const h = new Date().getHours(), hi = h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  const days = d.series.days || [], tot = days.map((_, i) => (d.series.lines || []).reduce((a, l) => a + (+l.values[i] || 0), 0));
  const best = d.stores.slice().sort((a, b) => (b.revenue || 0) - (a.revenue || 0))[0];
  const line = t.orders ? `${num(t.orders)} order${t.orders === 1 ? "" : "s"} ${period()}${best && best.revenue ? `, most of it on ${best.store}` : ""}.`
    : ready ? `No orders ${period()} yet. ${ready}.` : `No orders ${period()} yet. MIDAS keeps researching and sourcing.`;
  const fact = (cls, txt) => `<span class="fact ${cls}"><i></i>${txt}</span>`;
  const ch = t.change || {};
  const delta = v => v == null ? `<span class="dl flat">No earlier period yet</span>` : `<span class="dl ${v >= 0 ? "up" : "down"}">${v >= 0 ? "▲" : "▼"} ${Math.abs(v).toFixed(0)}% vs the period before</span>`;
  const aov = t.orders ? t.revenue / t.orders : 0;
  const tile = (l, v, sub, extra) => `<div class="card kpi"><div class="l">${l}</div><div class="v">${v}</div>${sub}${extra || ""}</div>`;
  const acts = dedupeActivity(f.activity || []);
  return practiceBanner() + `
  <section class="card hero" aria-label="Today">
    <div class="hero-l">
      <div class="sub">${hi}, Dylan</div>
      <div class="hero-big ${t.net < 0 ? "down" : ""}"><span class="cur">$</span>${esc(money(Math.abs(t.net)).replace("$", ""))}</div>
      <div class="hero-cap">kept after costs, ${period()} ${info("Kept after costs", `Revenue ${money(t.revenue)} minus recorded costs ${money(t.costs || 0)} (supplier cost, store fees and ad spend), ${period()}. Only sales MIDAS has booked from your stores count; nothing is estimated. ${S.view === "practice" ? "This is the practice view: simulated sales, not real money." : "Real money only."}`)}</div>
      <p class="hero-line">${esc(line)}</p>
      <div class="facts">${fact(f.mode === "live" ? "" : "warn", f.mode === "live" ? "Live mode" : "Practice mode")}${fact(liveN ? "" : "off", `${liveN} of ${d.stores.length} stores live`)}${d.needs.length ? fact("warn", `${d.needs.length} need${d.needs.length === 1 ? "s" : ""} you`) : fact("", "Nothing needs you")}</div>
      ${ready ? `<div><button class="btn primary" onclick="S.filter='ready';go('products')">Publish ${esc(ready.replace(/ ready.*/, ""))} products</button></div>` : ""}
    </div>
    <div class="hero-r">
      <div class="hero-tools">${goalRing(m.totals.net)}
        <div class="seg" role="group" aria-label="Chart">${["total", "stores"].map(k => `<button data-hs="${k}" class="${(S.heroSplit || "total") === k ? "on" : ""}" aria-pressed="${(S.heroSplit || "total") === k}">${k === "total" ? "Total" : "By store"}</button>`).join("")}</div></div>
      ${tot.some(x => x) ? chart(S.heroSplit === "stores" ? d.series : { days, lines: [{ store: "All stores", values: tot }] }) : `<div class="hero-empty">The chart starts with your first sale.</div>`}</div>
  </section>
  ${insights(d, tot, days, ready)}
  ${setupCard(d)}
  <div class="kpis">
    ${tile("Revenue " + info("Revenue", "Every sale booked from your stores in this period, before costs. Gumroad, Etsy and Polar sync on their own every 10 minutes; Payhip and affiliate reports come in when you add them on Sales."), money(t.revenue), delta(ch.revenue))}
    ${tile("Orders " + info("Orders", "How many separate sales were booked in this period. A refund shows as its own line on Sales and is not counted as an order."), num(t.orders), delta(ch.orders))}
    ${tile("Average order " + info("Average order", "Revenue divided by orders for this period."), t.orders ? money(aov, 2) : "—", `<span class="dl flat">per order, ${period()}</span>`)}
    ${tile("Visitors " + info("Visitors", "People who opened your own pages, counted without cookies and with bots left out. Marketplace visits (eBay, Etsy...) are counted by those stores, not here."), num(t.visits), `<span class="dl flat">${t.clicks ? num(t.clicks) + " clicks out to stores" : "to your own pages"}</span>`)}
  </div>
  <section class="sect"><div class="sect-h"><div><h2>Stores</h2><div class="sub">Where each one stands, and what it brought in ${period()}</div></div><button class="btn sm ghost" onclick="go('stores')">All stores</button></div>
    <div class="stores-grid">${d.stores.map((s, i) => storeCard(s, i, t.revenue, ((d.series.lines || []).find(l => l.store === s.store) || {}).values)).join("")}</div></section>
  <div class="lanes">
    <section class="card panel"><div class="panel-h"><div><h2>Latest sales</h2><div class="sub">Which store, and what you made</div></div><button class="btn sm ghost" onclick="go('sales')">All sales</button></div>${salesList(d.sales, 6)}</section>
    <section class="card panel"><div class="panel-h"><div><h2>Needs you</h2><div class="sub">Only what MIDAS can't or shouldn't do alone</div></div><button class="btn sm ghost" onclick="go('needs')">All</button></div>${needsList(d.needs, 4)}</section>
  </div>
  <div class="lanes">
    <section class="card panel"><div class="panel-h"><div><h2>What MIDAS did</h2><div class="sub">Its latest work, newest first</div></div><button class="btn sm ghost" onclick="openActivity()">See everything</button></div>
      ${acts.length ? `<div class="feed">${acts.map(a => `<div class="ev"><i></i><span><b>${esc(a.who)}</b> <span class="muted">${esc(a.what)}</span></span><small>${ago(a.ts)}</small></div>`).join("")}</div>` : `<div class="empty">No work logged yet. The first research run fills this in.</div>`}</section>
    <section class="card panel"><div class="panel-h"><div><h2>Next up</h2><div class="sub">When each job runs, Central time</div></div></div>
      <div class="runs">${(f.next || []).map(r => `<div class="run"><span class="at">${esc(r.label)}</span><span><b>${esc(r.job)}</b><span>${esc(r.what)}</span><span class="last">${r.last ? "Last ran " + ago(r.last) : "Hasn't run yet"}</span></span></div>`).join("")}</div></section>
  </div>`;
}
/* the same job logging many lines in a row ("#15 ready", "#14 ready"...) reads as one line */
function dedupeActivity(list) {
  const out = [];
  for (const a of list) {
    const key = a.who + "|" + String(a.what).replace(/#\d+|\d+/g, "#").slice(0, 18), last = out[out.length - 1];
    if (last && last._k === key) { last._n++; last.what = last._base + ` (and ${last._n - 1} more)`; continue; }
    out.push(Object.assign({}, a, { _k: key, _n: 1, _base: String(a.what).replace(/:.*/, "") }));
    if (out.length === 6) break;
  }
  return out;
}
const STORE_TINT = ["#0f7b5f", "#2f6fd6", "#c48a12", "#8b5cc4", "#d1543c", "#178a8a", "#5b6f67"];
/* a monthly goal the owner sets once; the ring shows the last 30 days against it */
function goalRing(kept30) {
  let goal = 25000; try { goal = +localStorage.getItem("hub_goal") || goal; } catch (e) {}
  const p = Math.max(0, Math.min(1, kept30 / goal)), R = 26, C = 2 * Math.PI * R;
  return `<button class="goal" id="goal" title="Change your monthly goal" aria-label="${Math.round(p * 100)}% of your ${money(goal)} monthly goal. Tap to change it.">
    <svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="${R}" class="g0"/><circle cx="32" cy="32" r="${R}" class="g1" style="--c:${C};--o:${C * (1 - p)}" transform="rotate(-90 32 32)"/></svg>
    <span><b>${Math.round(p * 100)}%</b><span>of ${money(goal)} goal, last 30 days</span></span></button>`;
}
/* three things worth knowing, worked out from the numbers on screen */
function insights(d, tot, days, ready) {
  const out = [], fmtDay = x => new Date(x + "T12:00").toLocaleDateString(undefined, { weekday: "long", month: "short", day: "numeric" });
  if (tot.some(x => x)) { const i = tot.indexOf(Math.max(...tot)); out.push(["peak", "Best day", `${fmtDay(days[i])} brought in ${money(tot[i])}.`]); }
  const full = days.length && days[days.length - 1] === new Date().toISOString().slice(0, 10) ? tot.slice(0, -1) : tot;
  if (full.length >= 4) { const h = Math.floor(full.length / 2), a = full.slice(0, h).reduce((x, y) => x + y, 0), b = full.slice(-h).reduce((x, y) => x + y, 0);
    if (a > 0) { const c = (b - a) / a * 100; out.push([c >= 0 ? "up" : "down", c >= 0 ? "Picking up" : "Slowing down", `The second half of the period is ${Math.abs(c).toFixed(0)}% ${c >= 0 ? "above" : "below"} the first.`]); } }
  const top = d.stores.filter(x => x.revenue).sort((a, b) => b.revenue - a.revenue)[0], all = d.totals.revenue;
  if (top && all) out.push(["store", "Leading store", `${top.store} made ${Math.round(top.revenue / all * 100)}% of revenue.`]);
  // pace: the last full days' average, carried over 30 days
  if (full.length >= 3) { const avg = full.slice(-7).reduce((x, y) => x + y, 0) / Math.min(7, full.length);
    if (avg > 0) out.unshift(["peak", "On pace", `At this rate about ${money(avg * 30)} in revenue over 30 days (${money(avg)} a day).`]); }
  // a store that suddenly went quiet
  for (const l of d.series.lines || []) { const v = (l.values || []).slice(0, full.length); if (v.length < 6) continue;
    const h = Math.floor(v.length / 2), a = v.slice(0, h).reduce((x, y) => x + y, 0) / h, b = v.slice(h).reduce((x, y) => x + y, 0) / (v.length - h);
    if (a >= 10 && b < a * 0.5) { out.unshift(["down", `${l.store} slowed`, `Down ${Math.round((1 - b / a) * 100)}% from ${money(a)} to ${money(b)} a day. Worth a look at its listings.`]); break; } }
  const waiting = d.stores.filter(x => /waiting on your|not set up/i.test(x.status)).length;
  if (out.length < 3 && waiting) out.push(["you", "Waiting on you", `${waiting} store${waiting === 1 ? " is" : "s are"} waiting on your accounts. Each one adds reach.`]);
  if (out.length < 3 && ready) out.push(["you", "Ready to go", ready + "."]);
  if (!out.length) return "";
  const ico = { peak: "M3 17l6-6 4 4 8-8M15 7h6v6", up: "M3 17l6-6 4 4 8-8", down: "M3 7l6 6 4-4 8 8", store: "M4 9h16l-1-5H5zM5 9v11h14V9", you: "M12 8v5M12 16.5v.5M12 3l9 16H3z" };
  return `<div class="insights">${out.slice(0, 3).map(([k, h, b]) => `<div class="card ins ins-${k}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="${ico[k]}"/></svg><span><b>${esc(h)}</b><span>${esc(b)}</span></span></div>`).join("")}</div>`;
}
function miniSpark(v, tint) {
  if (!v || !v.some(x => x)) return "";
  const W = 100, H = 28, max = Math.max(...v) || 1, x = i => v.length === 1 ? W : i * W / (v.length - 1), y = n => H - 2 - n / max * (H - 6);
  const pts = v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" L");
  return `<svg class="mspark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path d="M0,${H} L${pts} L${W},${H}Z" style="fill:${tint};opacity:.12"/><path d="M${pts}" style="stroke:${tint}" vector-effect="non-scaling-stroke"/></svg>`;
}
function storeCard(s, i, total, line) {
  const c = STATUS_CLASS(s.status), share = total ? (s.revenue || 0) / total : 0, tint = STORE_TINT[i % STORE_TINT.length];
  const steps = [c !== "off", (s.listings || 0) > 0 || /ready/i.test(s.status), c === "good" && (s.orders || 0) > 0];
  const at = steps.lastIndexOf(true) + 1;
  return `<button class="card scard" onclick="S.openStore=${esc(JSON.stringify(s.store))};go('stores')" style="--tint:${tint}" aria-label="${esc(s.store)}: ${esc(s.status)}">
    <span class="scard-top"><span class="mono" aria-hidden="true">${esc(s.store.slice(0, 1))}</span><span class="scard-name"><b>${esc(s.store)}</b><span class="st ${c}">${esc(s.status)}</span></span></span>
    <span class="scard-num"><b>${s.revenue ? money(s.revenue) : "—"}</b><span>${s.orders ? num(s.orders) + (s.orders === 1 ? " order" : " orders") : "no orders yet"}</span></span>
    ${miniSpark(line, tint)}
    <span class="share" aria-hidden="true"><i style="width:${Math.max(share * 100, s.revenue ? 3 : 0).toFixed(1)}%"></i></span>
    <span class="ladder" aria-label="Step ${at} of 3">${["Set up", "Listed", "Selling"].map((n, k) => `<span class="${steps[k] ? "done" : ""}">${n}</span>`).join("")}</span>
  </button>`;
}
function spark(v) {
  if (!v.length || !v.some(x => x)) return `<div class="sub">The line fills in with the first real sale.</div>`;
  const W = 300, H = 56, max = Math.max(...v) || 1, x = i => v.length === 1 ? W / 2 : i * W / (v.length - 1), y = n => H - 3 - n / max * (H - 8);
  const pts = v.map((n, i) => `${x(i).toFixed(1)},${y(n).toFixed(1)}`).join(" L");
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path class="a" d="M0,${H} L${pts} L${W},${H}Z"/><path class="l" d="M${pts}" vector-effect="non-scaling-stroke"/></svg>`;
}
function thumb(i) {
  if (i.image) return `<img class="thumb" src="${esc(i.image)}" alt="" loading="lazy" onerror="this.outerHTML='<span class=thumb>${esc((i.name || "?").slice(0, 1))}</span>'">`;
  const h = [...(i.name || "x")].reduce((a, c) => a + c.charCodeAt(0), 0) % STORE_TINT.length;
  return `<span class="thumb" style="--tint:${STORE_TINT[h]}" aria-hidden="true">${esc((i.name || "?").replace(/^x402 /i, "").slice(0, 2))}</span>`;
}
const isPick = i => /software|digital|prompt|template|course|printable|stock|ai tool|planner|ebook/i.test(i.type || "") && !/commission|dropship/i.test(i.type || "");
const picked = i => !!(S.picked && S.picked.has(i.key));
function pickBar() {
  let bar = $("#pickbar");
  const n = S.picked ? S.picked.size : 0;
  if (!n || S.page !== "products") { if (bar) bar.remove(); return; }
  if (!bar) { bar = document.createElement("div"); bar.id = "pickbar"; bar.className = "pickbar"; bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "Selected products"); document.body.append(bar); }
  const names = [...S.picked].map(k => ((S._products || []).find(x => x.key === k) || {}).name).filter(Boolean);
  bar.innerHTML = `<span class="pb-n"><b>${n} selected</b><small>${esc(names.slice(0, 2).join(", "))}${names.length > 2 ? ` +${names.length - 2}` : ""}</small></span>
    <span class="pb-acts" id="pb-acts"><button class="btn primary" data-pa="sell">Sell ${n === 1 ? "it" : "them"}</button><button class="btn danger" data-pa="delete">Delete</button>
    ${n === 1 ? `<button class="btn ghost" data-pa="details">Details</button>` : ""}<button class="icon-btn" data-pa="clear" aria-label="Clear selection"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M6 6l12 12M18 6L6 18"/></svg></button></span>`;
  $$("[data-pa]", bar).forEach(b => b.onclick = () => pickAct(b.dataset.pa));
}
async function pickAct(a) {
  const keys = [...(S.picked || [])];
  if (a === "clear") { S.picked.clear(); $$(".row-btn.picked").forEach(r => { r.classList.remove("picked"); r.setAttribute("aria-pressed", "false"); }); return pickBar(); }
  if (a === "details") { const k = keys[0]; S.picked.clear(); pickBar(); $$(".row-btn.picked").forEach(r => r.classList.remove("picked")); return detail(k); }
  const acts = $("#pb-acts");
  if (a === "delete" && !acts.dataset.sure) {
    acts.dataset.sure = "1";
    acts.innerHTML = `<span class="pb-q">Delete ${keys.length === 1 ? "it" : keys.length + " products"} from the shop? Sales history stays.</span><button class="btn danger" data-pa="delete">Yes, delete</button><button class="btn ghost" data-pa="no">Keep</button>`;
    $$("[data-pa]", acts).forEach(b => b.onclick = () => b.dataset.pa === "no" ? pickBar() : pickAct("delete"));
    return;
  }
  acts.innerHTML = `<span class="pb-q"><span class="dots"><i></i><i></i><i></i></span>${a === "sell" ? "Publishing and posting" : "Deleting"}…</span>`;
  try {
    const r = await api("api/hub/products/action", { action: a, keys });
    if (r.error) throw new Error(r.error);
    const ok = r.done.filter(x => x.ok);
    if (a === "delete") toast(`Deleted ${ok.length} product${ok.length === 1 ? "" : "s"}`);
    else { const live = ok.filter(x => x.url).length; toast(live ? `${live} live and selling${ok.some(x => x.posted && Object.keys(x.posted).length) ? ", posted" : ""}` : (ok[0] && ok[0].note ? ok[0].note.replace(/^./, c => c.toUpperCase()) : "Queued to sell")); }
    S.picked.clear(); pickBar(); CACHE.clear(); render({ quiet: true });
  } catch (e) { toast("That didn't go through: " + e.message); pickBar(); }
}

async function products() {
  const d = await api("api/hub/products" + qs()), c = d.counts;
  S._products = d.items;
  const f = { all: () => true, selling: i => i.status === "Selling", unlisted: i => i.status === "Not listed yet", ready: i => i.status === "Ready to publish", commission: i => i.type === "Commission link" }[S.filter];
  const q = S.q.toLowerCase(), rows = d.items.filter(f).filter(i => !q || i.name.toLowerCase().includes(q));
  const chip = (k, l, n) => `<button data-f="${k}" class="${S.filter === k ? "on" : ""}" aria-pressed="${S.filter === k}">${l} ${n}</button>`;
  const listed = i => i.listed.length ? i.listed.map(l => `<span class="chip ${l.store === "Amazon Associates" ? "comm" : l.state === "live" ? "live" : "draft"}">${esc(l.store)}${l.state === "draft" ? " · draft" : ""}</span>`).join("")
    : `<span class="chip none">${i.waiting ? esc(i.waiting) : "Not listed yet"}</span>`;
  return practiceBanner() + addLinkPanel() + `
  <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:6px">
    <div class="chips" role="group" aria-label="Filter" style="margin:0;flex:1">${chip("all", "All", c.all)}${chip("selling", "Selling", c.selling)}${chip("ready", "Ready to publish", c.ready || 0)}${chip("unlisted", "Not listed yet", c.unlisted)}${chip("commission", "Commission links", c.commission)}</div>
    <label class="sr" for="psearch">Search products</label><input class="in" id="psearch" placeholder="Search products" value="${esc(S.q)}">
  </div>
  ${rows.some(isPick) ? `<div class="pick-hint"><span>Tap a digital product to select it, then sell it or delete it.</span><button class="btn sm ghost" id="pickall">Select all shown</button></div>` : ""}
  <div class="split" style="margin-top:10px">
    <section class="card"><div class="m-only list" style="padding:4px 16px">${rows.map(i => `<div class="mrow row-btn ${S.sel === i.key ? "sel" : ""} ${isPick(i) ? "pickable" : ""} ${picked(i) ? "picked" : ""}" data-k="${esc(i.key)}" ${isPick(i) ? 'data-pick="1" aria-pressed="' + picked(i) + '"' : ""} tabindex="0" role="button" style="grid-template-columns:1fr auto">
        <div class="prow">${thumb(i)}<div><b>${esc(i.name)}</b><div class="muted" style="font-size:12.5px">${esc(i.type)}${i.price ? " · " + money(i.price, 2) : ""}</div><div style="margin-top:6px">${listed(i)}</div></div></div>
        <div style="text-align:right"><b>${i.revenue ? money(i.revenue) : "—"}</b><div class="muted" style="font-size:12.5px">${i.orders ? num(i.orders) + (i.orders === 1 ? " order" : " orders") : "no orders"}</div></div></div>`).join("") || `<div class="empty">Nothing here yet.</div>`}</div>
      <div class="tw d-only" style="margin:0"><table><thead><tr><th>Product</th><th>Listed on</th><th class="num">Price</th><th class="num">Views</th><th class="num">Clicks out</th><th class="num">Orders</th><th class="num">Revenue</th></tr></thead><tbody>
      ${rows.map(i => `<tr class="row-btn ${S.sel === i.key ? "sel" : ""} ${isPick(i) ? "pickable" : ""} ${picked(i) ? "picked" : ""}" data-k="${esc(i.key)}" ${isPick(i) ? 'data-pick="1" role="button" aria-pressed="' + picked(i) + '"' : ""} tabindex="0"><td><span class="prow">${thumb(i)}<span><b>${esc(i.name.length > 46 ? i.name.slice(0, 45) + "…" : i.name)}</b><span class="muted">${esc(i.type)}</span></span></span></td>
        <td>${listed(i)}</td><td class="num">${i.price ? money(i.price, 2) : "—"}</td><td class="num">${num(i.views)}</td><td class="num">${num(i.clicks)}</td>
        <td class="num">${i.orders ? num(i.orders) : "—"}</td><td class="num">${i.revenue ? money(i.revenue) : "—"}</td></tr>`).join("") || `<tr><td colspan="7"><div class="empty">Nothing here yet.</div></td></tr>`}
    </tbody></table></div></section>

  </div>`;
}

async function detail(key) {
  const phone = window.innerWidth < 860;
  const row = $$(`.row-btn[data-k="${CSS.escape(key)}"]`).find(r => r.offsetParent !== null);
  const was = $(".pdrop"); if (was) { const same = was.dataset.k === key; was.remove(); $$(".row-btn").forEach(r => r.classList.remove("sel")); if (same && S.sel === key && !S._reopen) { S.sel = null; return; } }
  S._reopen = false; S.sel = key; if (!row) return;
  row.classList.add("sel");
  const wrap = phone ? document.createElement("div") : document.createElement("tr");
  wrap.className = "pdrop"; wrap.dataset.k = key;
  wrap.innerHTML = phone ? `<div class="pdrop-in"><div class="card detail" id="detail"><div class="empty">Loading…</div></div></div>` : `<td colspan="7"><div class="pdrop-in"><div class="detail" id="detail"><div class="empty">Loading…</div></div></div></td>`;
  row.after(wrap);
  const box = $("#detail");
  const i = await api("api/hub/product" + qs("&key=" + encodeURIComponent(key)));
  if (i.error) { box.innerHTML = `<div class="empty">Not found.</div>`; return; }
  const it = (S._products || []).find(x => x.key === key) || {};
  const pic = it.image ? `<img src="${esc(it.image)}" alt="${esc(i.name)}" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'pic-ph',textContent:${esc(JSON.stringify((i.name || "?").slice(0, 1)))}}))">` : `<div class="pic-ph">${esc((i.name || "?").slice(0, 1))}</div>`;
  box.innerHTML = `<div class="pd-top"><div class="pd-pic">${pic}</div><div><h2 style="font-size:17px">${esc(i.name)}</h2><div class="sub">${esc(i.type)}${i.price ? " · " + money(i.price, 2) : ""} · ${esc(i.status)}</div>${it.about ? `<p class="pd-about">${esc(it.about)}</p>` : ""}${it.supplier ? `<div class="sub">Supplier: ${esc(it.supplier)}</div>` : ""}</div></div>
    <div class="minis" style="margin-top:14px"><div><b>${num(i.orders)}</b><span>orders</span></div><div><b>${money(i.revenue)}</b><span>revenue</span></div><div><b>${i.views ? pct(i.orders, i.views) : "—"}</b><span>buy rate</span></div></div>
    <h3>Where it's listed</h3>
    ${i.listed.map(l => `<div class="listing"><div class="h"><b>${esc(l.store)}</b><span class="st ${l.state === "live" ? "good" : "warn"}">${l.state === "live" ? "Live" : "Draft"}</span></div>
      <div class="muted" style="font-size:12.5px">${l.store === "Northvale store" ? num(i.views) + " visits · " + num(i.clicks) + " clicks out" : l.clicks != null ? num(l.clicks) + " clicks from your pages" : "This store doesn't share visit numbers"}</div>
      ${l.url ? `<a href="${esc(l.url.startsWith("/") ? l.url : l.url)}" target="_blank" rel="noopener">Open ↗</a>` : ""}</div>`).join("") || `<div class="muted" style="font-size:13.5px;margin-bottom:8px">Not listed on any store yet.</div>`}
    ${i.fees && i.price ? `<h3>Price lab</h3>${priceLab(i)}` : ""}
    <h3>Where its visitors come from</h3>${(i.sources || []).length ? bars(i.sources, "source", "visits", "", "") : `<div class="muted" style="font-size:13.5px">${i.page ? "No visits counted yet." : "Only counted for products with a page on your store."}</div>`}`;
  wireLab(box, i, key);
  if (window.innerWidth < 860) box.scrollIntoView({ behavior: "smooth", block: "start" });
}
/* try a price: what each store would leave you after its fee and the item's cost, then set it in one tap */
function labRows(i, p) {
  const stores = i.listed.map(l => l.store).filter(x => i.fees[x]); const list = stores.length ? stores : Object.keys(i.fees).slice(0, 4);
  return list.map(st => { const [pc, fx] = i.fees[st], keep = p - p * pc - fx - (i.cost || 0);
    return `<div class="lab-r"><span>${esc(st)}</span><span class="muted">fee ${money(p * pc + fx, 2)}</span><b class="${keep < 0 ? "down" : ""}">${money(keep, 2)}</b></div>`; }).join("");
}
function priceLab(i) {
  const lo = Math.max(1, Math.floor(i.price * 0.5)), hi = Math.ceil(i.price * 1.6);
  return `<div class="lab"><div class="lab-top"><label for="lab-p">Try a price</label><span class="lab-v" id="lab-v">${money(i.price, 2)}</span></div>
    <input type="range" id="lab-p" min="${lo}" max="${hi}" step="0.5" value="${i.price}" aria-describedby="lab-note">
    <div class="lab-h"><span>Store</span><span>Its cut</span><span>You keep</span></div><div id="lab-rows">${labRows(i, i.price)}</div>
    <div class="lab-foot"><small id="lab-note">${i.cost ? `Item cost ${money(i.cost, 2)} included. ` : "No item cost (a download). "}Store fees are estimates; they change.</small>
    <button class="btn sm primary" id="lab-set" disabled>Set this price</button></div></div>`;
}
function wireLab(box, i, key) {
  const r = $("#lab-p", box); if (!r) return;
  r.oninput = () => { const p = +r.value; $("#lab-v", box).textContent = money(p, 2); $("#lab-rows", box).innerHTML = labRows(i, p); $("#lab-set", box).disabled = p === i.price; };
  $("#lab-set", box).onclick = async () => { const p = +r.value, b = $("#lab-set", box); b.disabled = true; b.textContent = "Saving…";
    const res = await api("api/hub/products/action", { action: "price", keys: [key], price: p }).catch(e => ({ error: e.message }));
    if (res.error) { toast(res.error); b.disabled = false; b.textContent = "Set this price"; return; }
    toast(`Price set to ${money(p, 2)}`); i.price = p; b.textContent = "Set this price"; CACHE.clear(); render({ quiet: true }); };
}

/* store approvals: brands and items a store must approve before MIDAS may list them */
const AP_STATUS = { waiting: ["Needs you", "warn"], applied: ["Waiting on the store", "wait"], approved: ["Approved", "good"], skipped: ["Not selling there", ""], refused: ["Store doesn't allow it", ""] };
function approvalsCard(ap) {
  const openr = ap.items.filter(r => r.status === "waiting" || r.status === "applied"), rest = ap.items.filter(r => !openr.includes(r));
  const nice = s => String(s).replace(/(^|[\s-])[a-z]/g, c => c.toUpperCase());
  const btn = (r, a, t, main) => `<button class="btn sm ${main ? "primary" : "ghost"}" data-apid="${r.id}" data-apact="${a}">${t}</button>`;
  const card = r => `<div class="card scard2"><div class="sk-h"><span class="sk-t"><b>${esc(nice(r.name))} on ${esc(r.store_name)}</b>
      <span class="muted">${num(r.n)} item${r.n === 1 ? "" : "s"} waiting${r.profit > 0 ? ` · about ${money(r.profit, 2)} profit if each sells once` : ""}</span></span><span class="st ${AP_STATUS[r.status][1]}">${AP_STATUS[r.status][0]}</span></div>
      <div class="o-note soft">${esc(r.reason)}</div><div class="sub">${esc(r.steps)}</div>
      ${r.items.length ? `<div class="muted" style="font-size:13px">${r.items.slice(0, 3).map(i => esc(i.title)).join(" · ")}${r.n > 3 ? ` · and ${r.n - 3} more` : ""}</div>` : ""}
      <div style="display:flex;gap:6px;flex-wrap:wrap"><a class="btn sm" href="${esc(safeUrl(r.link))}" target="_blank" rel="noopener">Open ${esc(r.store_name)}</a>
      ${r.status === "waiting" ? btn(r, "applied", "I applied") : ""}${btn(r, "approved", "Approved", true)}${btn(r, "skip", "Don't sell there")}</div></div>`;
  return `<section class="card panel" id="approvals"><div class="panel-h"><div><h2>Store approvals</h2><div class="sub">Brands like Nike need the store's OK first. MIDAS lists the items by itself once you mark them approved; your other stores aren't held up.</div></div></div>
    ${openr.length ? "" : `<div class="empty">Nothing is waiting for a store's approval.</div>`}</section>
    ${openr.length ? `<div class="orders">${openr.map(card).join("")}</div>` : ""}
    ${rest.length ? `<details class="card panel"><summary>Decided (${rest.length})</summary><div class="list">${rest.slice(0, 40).map(r => `<div class="li"><span><b>${esc(nice(r.name))}</b> <span class="muted">${esc(r.store_name)}</span></span><span class="st ${AP_STATUS[r.status][1]}">${AP_STATUS[r.status][0]}</span>${btn(r, "reopen", "Reopen")}</div>`).join("")}</div></details>` : ""}`;
}
function wireApprovals() {
  $$("[data-apact]").forEach(b => b.onclick = async () => { b.disabled = true;
    const x = await api("api/hub/approvals", { id: +b.dataset.apid, action: b.dataset.apact }).catch(e => ({ error: e.message }));
    toast(x.error || { applied: "Noted. You'll get a reminder in a week", approved: "Approved: the items list at the next run", skipped: "Kept off that store", waiting: "Reopened" }[x.status]);
    CACHE.clear(); render({ quiet: true }); });
}

async function stores() {
  const [d, p, ap] = await Promise.all([api("api/hub/overview" + qs()), api("api/hub/products" + qs()).catch(() => ({ items: [] })), api("api/hub/approvals").catch(() => ({ items: [], waiting: 0 }))]);
  const lines = (d.series && d.series.lines) || [];
  const open = S.openStore;
  const body = r => {
    const line = lines.find(l => l.store === r.store), k = lines.indexOf(line);
    const prods = (p.items || []).filter(i => i.listed.some(l => l.store === r.store || (r.store === "Amazon" && String(l.store).startsWith("Amazon")))).sort((a, b) => (b.revenue || 0) - (a.revenue || 0)).slice(0, 6);
    const spark = line && line.values.some(v => v) ? chart({ days: d.series.days, lines: [{ ...line }] }).replace(/#0f7b5f/g, COLORS[k] || "#0f7b5f") : `<div class="empty" style="padding:16px">No ${S.view === "real" ? "real " : ""}sales on ${esc(r.store)} in this period yet.</div>`;
    return `<div class="minis store-minis">
        <div><b>${num(r.listings)}</b><span>listings</span></div><div><b>${r.clicks_in == null ? "—" : num(r.clicks_in)}</b><span>clicks from your pages</span></div>
        <div><b>${r.orders ? num(r.orders) : "0"}</b><span>orders</span></div><div><b>${r.revenue ? money(r.revenue) : "$0"}</b><span>revenue</span></div>
        <div><b>${r.clicks_in ? pct(r.orders || 0, r.clicks_in) : "—"}</b><span>click to order</span></div><div><b>${r.orders ? money((r.revenue || 0) / r.orders, 2) : "—"}</b><span>per order</span></div></div>
      ${r.note ? `<p class="sub" style="margin:12px 0 0">${esc(r.note)}</p>` : ""}
      <h3>Revenue, ${period()}</h3>${spark}
      <h3>Products on ${esc(r.store)}</h3>${prods.length ? `<div class="list">${prods.map(i => `<div class="li"><span><b>${esc(i.name)}</b> <span class="muted">${esc(i.type)}</span></span><span class="num">${i.orders ? num(i.orders) + " orders" : "no orders"}</span><span class="num"><b>${i.revenue ? money(i.revenue) : "—"}</b></span></div>`).join("")}</div>` : `<div class="muted" style="font-size:13.5px">Nothing listed on ${esc(r.store)} yet.</div>`}`;
  };
  return practiceBanner() + approvalsCard(ap) + `<section class="card panel"><div class="panel-h"><div><h2>All stores</h2><div class="sub">${period()}. Tap a store to open its numbers, its revenue over time and what's listed there.</div></div></div>
    <div class="drops">${d.stores.map(r => `<details class="drop-card" data-store="${esc(r.store)}" ${open === r.store ? "open" : ""}><summary>
        <span class="ds-name"><b>${esc(r.store)}</b><span class="st ${STATUS_CLASS(r.status)}">${esc(r.status)}</span></span>
        <span class="ds-num"><span class="muted">${num(r.listings)} listed</span><b>${r.revenue ? money(r.revenue) : "—"}</b></span>
        <svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></summary>
      <div class="drop-body">${body(r)}</div></details>`).join("")}</div>
    <p class="muted" style="font-size:12.5px;margin-top:14px">Orders and revenue come straight from each store (Gumroad and Etsy sync every 10 minutes). "Ready to publish" means MIDAS has the file and listing ready for you in Needs you. Most stores don't share visitor numbers, so those show as —.</p></section>`;
}

async function trafficPage() {
  const d = await api("api/hub/overview" + qs()), tr = d.traffic;
  const daily = tr.daily.length ? `<div class="tw"><table><thead><tr><th>Day</th><th class="num">Visitors</th><th class="num">Clicks out</th><th class="num">Click rate</th></tr></thead><tbody>${tr.daily.slice().reverse().map(r => `<tr><td>${new Date(r.day + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" })}</td><td class="num">${num(r.visits)}</td><td class="num">${num(r.clicks)}</td><td class="num">${pct(r.clicks, r.visits)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">Counting started with this update. Days appear here as visitors arrive.</div>`;
  return `<div class="kpis">${kpi("Visitors", num(d.totals.visits), period())}${kpi("Clicks out to stores", num(d.totals.clicks), d.totals.visits ? pct(d.totals.clicks, d.totals.visits) + " of visitors" : "—")}${kpi("Orders", num(d.totals.orders), S.view === "real" ? "real orders" : "practice orders")}</div>
    <div class="two" style="margin-bottom:18px"><section class="card panel"><h2>Traffic in</h2><div class="sub" style="margin-bottom:14px">Where visitors came from</div>${bars(tr.in, "source", "visits", "", "No visits counted yet.")}</section>
    <section class="card panel"><h2>Traffic out</h2><div class="sub" style="margin-bottom:14px">Where they went to buy</div>${bars(tr.out, "store", "clicks", "out", "No Buy-button clicks yet.")}</section></div>
    <section class="card panel"><h2>Day by day</h2><div class="sub" style="margin-bottom:10px">Counted on your own pages: no cookies, no personal data, bots left out</div>${daily}</section>`;
}

async function sales() {
  const d = await api("api/hub/overview" + qs());
  const by = d.stores.filter(s => s.orders || s.revenue);
  return practiceBanner() + `<div class="kpis">${kpi("Revenue", money(d.totals.revenue), change(d.totals.change.revenue))}${kpi("Orders", num(d.totals.orders), period())}${kpi("Average order", d.totals.orders ? money(d.totals.revenue / d.totals.orders, 2) : "—", "revenue ÷ orders")}${kpi("Net profit", money(d.totals.net), "after recorded costs")}</div>
    <section class="card panel"><h2>By store</h2><div class="sub" style="margin-bottom:10px">${period()}</div>${by.length ? `<div class="tw"><table><thead><tr><th>Store</th><th class="num">Orders</th><th class="num">Revenue</th><th class="num">Share</th></tr></thead><tbody>${by.map(s => `<tr><td><b>${esc(s.store)}</b></td><td class="num">${num(s.orders)}</td><td class="num">${money(s.revenue)}</td><td class="num">${pct(s.revenue, d.totals.revenue)}</td></tr>`).join("")}</tbody></table></div>` : `<div class="empty">No sales in this period yet.</div>`}</section>
    <section class="card panel"><h2>Every sale</h2><div class="sub" style="margin-bottom:6px">Newest first</div>${salesList(d.sales, 50)}</section>
    ${S.view === "real" ? recordPanel() : ""}`;
}

/* Add a product by link: MIDAS works out the store or program and files it (a product's store link, a new product,
   or the commission lane). Pasting a published tool's Gumroad/Payhip link closes its "Publish" task. */
function addLinkPanel() {
  return `<section class="card addlink" aria-label="Add a product by link">
    <div class="addlink-row"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M10 14a5 5 0 007.1 0l3-3a5 5 0 00-7.1-7.1l-1.4 1.4M14 10a5 5 0 00-7.1 0l-3 3a5 5 0 007.1 7.1l1.4-1.4"/></svg>
      <label class="sr" for="lk">Product link</label><input id="lk" type="url" inputmode="url" placeholder="Paste a product link to add it: your listing, or someone else's for a commission" autocomplete="off">
      <button class="btn primary sm" id="lkb">Add</button></div>
    <details class="addlink-more"><summary>More options</summary>
      <div class="form"><div style="display:flex;gap:8px;flex-wrap:wrap"><select class="in" id="lkk" aria-label="Whose product" style="flex:1"><option value="">Let MIDAS decide whose it is</option><option value="mine">It's my listing</option><option value="affiliate">Someone else's (commission)</option></select>
      <input class="in" id="lkt" placeholder="Title (optional)" maxlength="160" style="flex:2"></div>
      <label class="sub" for="lks">Screenshot of the product page (optional, helps check commission products)</label><input class="in" id="lks" type="file" accept="image/*"></div></details>
    <div id="lkr" class="sub" role="status" aria-live="polite"></div></section>`;
}
function wireLink() {
  const b = $("#lkb"); if (!b) return;
  $("#lk").onkeydown = e => { if (e.key === "Enter") b.click(); };
  b.onclick = async () => {
    const url = $("#lk").value.trim(); if (!/^https:\/\//.test(url)) return toast("Paste a full https:// link");
    b.disabled = true; b.textContent = "Working…"; const out = $("#lkr"); out.textContent = "";
    try {
      const f = $("#lks").files[0];
      const shot = f ? await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(f); }) : null;
      const r = await api("api/hub/link", { url, kind: $("#lkk").value, title: $("#lkt").value.trim(), screenshot: shot });
      out.innerHTML = r.ok ? `<b style="color:var(--good)">${esc(r.store || "")}${r.program && r.program !== r.store ? " → " + esc(r.program) : ""}</b> · ${esc(r.message || "Done")}` : `<b style="color:var(--bad, #b42318)">Not added.</b> ${esc(r.error || "")}`;
      if (r.ok) { $("#lk").value = ""; $("#lkt").value = ""; $("#lks").value = ""; setTimeout(() => render(), 2500); }
    } catch (e) { out.textContent = "Failed: " + e.message; } finally { b.disabled = false; b.textContent = "Add"; }
  };
}

/* Stores without a sales feed yet come in as uploaded reports or by hand. Gumroad and Etsy sync by themselves. */
const REPORT_STORES = [["amazon_associates", "Amazon Associates (earnings report)"],
  ["ebay_partner_network", "eBay Partner Network (earnings report)"], ["report", "Other store report"]];
const HAND_STORES = [["payhip", "Payhip"], ["walmart", "Walmart"], ["amazon", "Amazon"], ["ebay", "eBay"], ["etsy", "Etsy"],
  ["gumroad", "Gumroad"], ["amazon_associates", "Amazon Associates"], ["manual", "Other"]];
function recordPanel() {
  const opt = l => l.map(([v, t]) => `<option value="${v}">${esc(t)}</option>`).join("");
  return `<section class="card panel"><h2>Add sales</h2><div class="sub">Gumroad and Etsy sync on their own every 10 minutes. Add Payhip sales and affiliate reports here. Uploading the same report twice never counts a sale twice.</div>
    <div class="form"><label class="sub" for="rs">Upload a report (.xlsx or .csv)</label>
      <select class="in" id="rs">${opt(REPORT_STORES)}</select>
      <input class="in" type="file" id="rf" accept=".xlsx,.xlsm,.csv,.tsv,.txt">
      <button class="btn" id="rb">Upload report</button></div>
    <div class="form" style="margin-top:16px"><label class="sub">Or add one sale</label>
      <select class="in" id="hs">${opt(HAND_STORES)}</select>
      <input class="in" id="ht" placeholder="Product title" maxlength="120">
      <input class="in" id="ha" type="number" step="0.01" min="0.01" inputmode="decimal" placeholder="What you made, in $">
      <input class="in" id="hq" type="number" min="1" value="1" inputmode="numeric" aria-label="Quantity">
      <button class="btn" id="hb">Add sale</button></div></section>`;
}
function wireRecord() {
  const rb = $("#rb"); if (!rb) return;
  rb.onclick = async () => {
    const f = $("#rf").files[0]; if (!f) return toast("Choose the report file first");
    rb.disabled = true;
    try {
      const data = await new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = no; r.readAsDataURL(f); });
      const r = await api("api/sale", { report: data, filename: f.name, store: $("#rs").value });
      if (r.error) toast(r.error); else { toast(`Added ${r.booked || 0} sale${r.booked === 1 ? "" : "s"}${r.duplicates ? `, ${r.duplicates} already counted` : ""}${r.skipped_currency ? `, ${r.skipped_currency} non-USD skipped` : ""}`); render(); }
    } catch (e) { toast("Upload failed: " + e.message); } finally { rb.disabled = false; }
  };
  $("#hb").onclick = async () => {
    const title = $("#ht").value.trim(), amount = +$("#ha").value, qty = +$("#hq").value || 1;
    if (!title || !(amount > 0)) return toast("Add the product title and the amount");
    const r = await api("api/sale", { title, amount, qty, store: $("#hs").value });
    if (r.ok) { toast(r.product_id ? "Sale added to its product" : "Sale added (no matching product, counted for the business)"); render(); } else toast(r.error || "Could not add it");
  };
}

async function needs() {
  const d = await api("api/hub/overview" + qs());
  setNeeds(d.needs.length);
  return `<section class="card panel">${needsList(d.needs, 50, true)}</section>`;
}

const EDIT = { seconds: [60, "min"], share: [0.01, "%"] };
async function settings() {
  const [o, r] = await Promise.all([api("api/overview"), api("api/hub/rules").catch(() => null)]);
  return (r ? rulesPanel(r) : "") + `<div class="two"><section class="card panel"><h2>Engine</h2><div class="sub" style="margin-bottom:12px">MIDAS runs on its own. You can pause it any time.</div>
      <div class="list"><div class="li"><span>Status</span><span></span><b>${o.paused ? "Paused" : "Running"}</b></div><div class="li"><span>Mode</span><span></span><b>${o.mode === "live" ? "Live" : "Practice (simulation)"}</b></div><div class="li"><span>Cycles run</span><span></span><b>${num(o.cycle)}</b></div></div>
      <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap"><button class="btn ${o.paused ? "primary" : ""}" id="pause">${o.paused ? "Resume" : "Pause"}</button><button class="btn" id="tick">Run a cycle now</button></div></section>
    <section class="card panel"><h2>More</h2><div class="sub" style="margin-bottom:12px">Detailed engine screens (research, ads, agent, lab) and your account</div>
      <div style="display:grid;gap:10px"><a class="btn" href="classic.html">Open advanced engine screens</a><a class="btn" href="logout">Sign out</a></div></section></div>`;
}

function rulesPanel(r) {
  const stops = r.checks.filter(c => c.level === "stop"), warns = r.checks.filter(c => c.level !== "stop");
  const chk = c => `<div class="li rule-chk ${c.level}"><span><b>${esc(c.problem)}</b><br><span class="muted" style="font-size:13px">${esc(c.area)}: ${esc(c.fix)}</span></span><span class="st ${c.level === "stop" ? "bad" : "warn"}">${c.level === "stop" ? "Blocks selling" : "Check"}</span></div>`;
  const row = x => { const e = EDIT[x.unit], ev = e ? +(x.value / e[0]).toFixed(4) : x.value;
    return `<div class="li rule"><span><b>${esc(x.meaning)}</b>${x.changed ? ` <span class="chip draft">changed, default ${esc(x.default)}</span>` : ""}</span>
      <span class="rule-v">${x.editable ? `<input class="in sm" inputmode="decimal" data-rule="${x.key}" data-unit="${x.unit}" value="${ev}" aria-label="${esc(x.meaning)}"><small>${esc(e ? e[1] : x.unit)}</small>` : `<b>${esc(x.shown)}</b>`}</span></div>`; };
  const D = r.doctor || { day: {}, checks: [] }, NAMES = { orphan_stock: "Stock left on a store for an item not sold there", paused_stock: "Stock on a paused item",
    duplicate_items: "Same item listed twice", item_fields: "Live item missing its SKU, cost or minimum", price_floor: "Price under its minimum",
    order_states: "Order records that don't add up", cogs_books: "Item costs in the books", revenue_books: "Sales missing from the books",
    stuck_orders: "Ordered 5+ days, no tracking", store_standards: "Store account health (cancels, late shipments)", store_errors: "A store refusing updates", repeated_tasks: "Repeated tasks", failing_jobs: "Jobs failing repeatedly" };
  const drow = n => { const x = D.day[n]; const k = x ? x.fixed + x.asked : 0;
    return `<div class="li rule"><span><b>${esc(NAMES[n] || n)}</b>${x && x.detail.length ? `<br><span class="muted" style="font-size:12.5px">${esc(x.detail[0])}</span>` : ""}</span><span class="rule-v">${k ? `<span class="st ${x.asked ? "warn" : "good"}">${x.fixed ? num(x.fixed) + " fixed" : ""}${x.fixed && x.asked ? ", " : ""}${x.asked ? num(x.asked) + " for you" : ""}</span>` : `<span class="st good">OK</span>`}</span></div>`; };
  const selfcheck = `<section class="card panel"><div class="panel-h"><div><h2>Self-check</h2><div class="sub">Every ${D.every_min || 15} minutes MIDAS checks each rule selling depends on and fixes what's safe to fix by itself; anything that needs a person goes to Needs you once. Last 24 hours${D.last ? `, last run ${ago(D.last.ts)}` : ""}:</div></div><button class="btn sm" id="dcrun">Run now</button></div>
    <div class="list">${D.checks.map(drow).join("")}</div></section>`;
  return selfcheck + `<section class="card panel"><div class="panel-h"><div><h2>Setup check</h2><div class="sub">Everything that would stop listing, stock or orders from working. MIDAS's assistant sees this same list.</div></div></div>
      ${r.checks.length ? `<div class="list">${stops.concat(warns).map(chk).join("")}</div>` : `<div class="empty">Nothing missing. Listing, stock and orders are fully set up.</div>`}</section>
    <section class="card panel"><div class="panel-h"><div><h2>Rules MIDAS runs on</h2><div class="sub">Every number the stock, pricing and order agents use. Change one and it applies everywhere within a few minutes; numbers that contradict each other are refused.</div></div>
      <button class="btn sm primary" id="rsave" hidden>Save changes</button></div>
      ${Object.entries(r.groups).map(([g, rows]) => `<h3 class="rule-g">${esc(g)}</h3><div class="list">${rows.map(row).join("")}</div>`).join("")}
      <h3 class="rule-g">Schedule (Central time)</h3><div class="list">${r.schedule.map(([a, b]) => `<div class="li rule"><span>${esc(a)}</span><span class="rule-v"><b>${esc(b)}</b></span></div>`).join("")}</div>
      <h3 class="rule-g">Store fees used for profit</h3><div class="list">${Object.entries(r.fees).map(([a, b]) => `<div class="li rule"><span>${esc(a)}</span><span class="rule-v"><b>${esc(b)}</b></span></div>`).join("")}</div>
      <div id="rout" class="sub" role="status" aria-live="polite"></div></section>`;
}
function wireRules() {
  const d = $("#dcrun"); if (d) d.onclick = async () => { d.disabled = true; d.textContent = "Checking…";
    const r = await api("api/hub/selfcheck", {}).catch(e => ({ error: e.message }));
    if (r.error) toast(r.error); else if (r.out && r.out.busy) toast("A self-check is already running; its results show here in a moment"); else { const v = Object.values(r.out); const f = v.reduce((a, x) => a + x.fixed, 0), q = v.reduce((a, x) => a + x.asked, 0);
      toast(f || q ? `Self-check: ${f} fixed${q ? ", " + q + " for you" : ""}` : "Self-check: everything holds"); }
    CACHE.clear(); render({ quiet: true }); };
  const b = $("#rsave"); if (!b) return;
  const inputs = $$("[data-rule]"); inputs.forEach(i => { i.dataset.was = i.value; i.oninput = () => { b.hidden = !inputs.some(x => x.value !== x.dataset.was); }; });
  b.onclick = async () => { const ch = {};
    inputs.filter(x => x.value !== x.dataset.was).forEach(x => { const e = EDIT[x.dataset.unit]; ch[x.dataset.rule] = x.value.trim() === "" ? "default" : e ? +x.value * e[0] : +x.value; });
    b.disabled = true; const r = await api("api/hub/rules", { changes: ch }).catch(e => ({ error: e.message })); b.disabled = false;
    const o = $("#rout"); if (r.error) { o.textContent = r.error; o.className = "sub down"; return; }
    toast("Rules saved. They apply everywhere within a few minutes."); CACHE.clear(); render({ quiet: true }); };
}
async function toplistsPage() {
  const d = await api("api/hub/toplists");
  const src = Object.entries(d.sources).map(([k, v]) => `<span class="chip ${v ? "live" : "none"}">${esc(k)} ${v ? "connected" : "not yet"}</span>`).join(" ");
  const plat = Object.entries(d.platforms).map(([k, v]) => {
    const s = d.strategy[k];
    return `<div class="li" style="grid-template-columns:1fr auto"><span><b>${esc(s.name)}</b> <span class="chip ${v.live ? "live" : "draft"}">${v.live ? "Posting" : "Drafts only"}</span><br>
      <span class="muted" style="font-size:13px">${esc(s.format)}. ${esc(s.cadence)}, best ${esc(s.best_time)}. ${esc(s.why)}. Disclosure: ${esc(s.disclosure)}.</span><br>
      <span class="muted" style="font-size:12.5px">${num(v.drafts)} draft${v.drafts === 1 ? "" : "s"} waiting</span></span>
      <button class="btn sm${v.live ? " ghost" : ""}" data-live="${k}" data-on="${v.live ? 0 : 1}">${v.live ? "Pause" : "Start posting"}</button></div>`;
  }).join("");
  const plan = d.plan.length ? `<div class="list">${d.plan.map(t => `<div class="li" style="grid-template-columns:1fr auto"><span>${esc(t.title)}</span><span class="muted" style="font-size:12.5px">${esc(t.board)}</span></div>`).join("")}</div>` : `<div class="empty">The plan is made the first time a list is built.</div>`;
  const lists = d.lists.length ? d.lists.map(l => `<section class="card panel"><div class="panel-h"><div><h2>${esc(l.title)}</h2><div class="sub">${esc(l.intro)} · ${ago(l.ts)}</div></div></div>
    <div class="list">${l.items.map((i, n) => `<div class="li" style="grid-template-columns:auto 1fr auto;gap:12px"><img src="${esc(i.image)}" alt="" loading="lazy" style="width:44px;height:44px;object-fit:cover;border-radius:8px"><span><b>${n + 1}. ${esc(i.name)}</b><br><span class="muted" style="font-size:12.5px">${esc(i.source)}</span></span><a class="num" href="${esc(i.url)}" target="_blank" rel="noopener sponsored">$${(+i.price).toFixed(2)}</a></div>`).join("")}</div></section>`).join("")
    : `<section class="card panel"><div class="empty">No lists yet. ${Object.values(d.sources).some(Boolean) ? "Tap Build a list now." : "They start once eBay, Amazon or Walmart product keys are on the server."}</div></section>`;
  return `<section class="card panel"><div class="panel-h"><div><h2>Strategy by platform</h2><div class="sub">Product sources: ${src}</div></div><button class="btn sm" id="tlbuild">Build a list now</button></div><div class="list">${plat}</div></section>
    <section class="card panel"><div class="panel-h"><div><h2>This week's plan</h2><div class="sub">Topics picked from the season and what people are searching${d.week ? " · week of " + esc(d.week) : ""}</div></div><button class="btn sm ghost" id="tlplan">Re-plan</button></div>${plan}</section>${lists}`;
}
function wireToplists() {
  const b = $("#tlbuild"); if (b) b.onclick = async () => { b.disabled = true; b.textContent = "Building…"; await api("api/hub/toplists", { action: "build" }); toast("Building a list. It shows here in a minute or two."); setTimeout(render, 60000); };
  const p = $("#tlplan"); if (p) p.onclick = async () => { p.disabled = true; await api("api/hub/toplists", { action: "plan" }); toast("New plan made"); render(); };
  $$("[data-live]").forEach(x => x.onclick = async () => { const on = x.dataset.on === "1"; if (on && !confirm(`Start posting to ${x.dataset.live} for real? Posts go out on its daily schedule.`)) return; await api("api/hub/toplists", { action: "live", platform: x.dataset.live, on }); toast(on ? "Posting is on" : "Paused: new posts are saved as drafts"); render(); });
}
async function programsPage() {
  const d = await api("api/hub/programs");
  return d.sites.map(g => `<section class="card panel"><div class="panel-h"><div><h2>${esc(g.site)}</h2><div class="sub">${g.on_hold ? "On hold: kept for later" : `${g.programs.filter(p => p.ready).length} of ${g.programs.length} worth joining now`}</div></div>${g.programs[0].link ? `<a class="btn sm" href="${esc(g.programs[0].link)}" target="_blank" rel="noopener">Open ${esc(g.site)}</a>` : ""}</div>
    <div class="list">${g.programs.map(p => `<div class="li" style="grid-template-columns:1fr auto"><span><b>${esc(p.program)}</b><br><span class="muted" style="font-size:13px">${esc(p.what)} · ${esc(p.cost)}</span></span><span class="chip ${p.ready ? "live" : "none"}">${p.ready ? "Ready to join" : "Later"}</span></div>`).join("")}</div></section>`).join("");
}
/* ---------- your suppliers: where products and orders come from */
const SUP_FIELDS = [["name", "Name", "Their company name", "text"], ["feed_url", "Product feed address", "https://... (CSV or JSON: UPC, title, cost, stock)", "url"],
  ["format", "Feed format", "csv or json", "text"], ["auth_secret", "Feed key name", "the GitHub secret holding their API key (optional)", "text"],
  ["order_email", "Order email", "orders@supplier.com: MIDAS emails each order here", "email"], ["order_url", "Order API (optional)", "https://... MIDAS posts each order here", "url"],
  ["status_url", "Tracking API (optional)", "https://.../orders/{order_id}", "url"], ["ship", "Shipping per item ($)", "e.g. 5.99", "number"],
  ["min_stock", "Minimum stock (optional)", "only if they require more than MIDAS's minimum", "number"],
  ["handling_days", "Handling days", "business days from order to carrier, e.g. 1", "number"],
  ["ship_from_city", "Ships from: city", "their warehouse city", "text"],
  ["ship_from_state", "Ships from: state", "e.g. CA", "text"],
  ["ship_from_zip", "Ships from: ZIP", "e.g. 91761", "text"]];
function suppliersPanel(list) {
  const row = x => `<div class="sup ${x.paused ? "paused" : ""}"><div class="sup-h"><b>${esc(x.name)}</b>
      <span class="st ${x.paused ? "off" : x.problem ? "warn" : "good"}">${x.paused ? "Paused" : x.problem ? "Can't take orders yet" : "Taking orders by " + esc(x.ordering)}</span></div>
      <div class="sub">Sells on ${(x.stores || ["walmart"]).map(m => ({ walmart: "Walmart", ebay: "eBay", amazon: "Amazon" })[m] || m).join(", ")}${x.returns ? ", takes returns" : ""}. ${num(x.items)} items in its feed, ${num(x.in_stock)} in stock${x.synced ? `, stock read ${ago(x.synced)}` : ", stock not read yet"}${x.problem ? `. ${esc(x.problem)}.` : ""}</div>
      <div class="task-acts"><button class="btn sm" data-sup="test" data-n="${esc(x.name)}">Test feed</button><button class="btn sm" data-sup="edit" data-n="${esc(x.name)}">Edit</button>
      <button class="btn sm ghost" data-sup="pause" data-n="${esc(x.name)}">${x.paused ? "Resume" : "Pause"}</button><button class="btn sm ghost" data-sup="delete" data-n="${esc(x.name)}">Remove</button></div></div>`;
  S._sups = list;
  return `<section class="card panel" id="suppliers"><div class="panel-h"><div><h2>Your suppliers</h2><div class="sub">MIDAS lists their products, keeps stock in sync, and sends them each order to ship blind to your buyer.</div></div>
      <button class="btn sm primary" data-sup="new">Add supplier</button></div>
    ${list.length ? `<div class="sups">${list.map(row).join("")}</div>` : `<div class="empty">No supplier yet. When a distributor approves your account, add it here: its product feed and where orders go. That's what turns sales into shipped orders.</div>`}
    <form class="sup-form" id="sup-form" hidden></form><div id="sup-out" class="sub" role="status" aria-live="polite"></div></section>`;
}
function wireSuppliers() {
  const form = $("#sup-form"); if (!form) return;
  const open = x => { x = x || {}; form.hidden = false;
    const mk = (x.marketplaces && x.marketplaces.length ? x.marketplaces : ["walmart"]).map(m => m.toLowerCase());
    form.innerHTML = SUP_FIELDS.map(([k, l, ph, t]) => `<label><span>${l}</span><input class="in" name="${k}" type="${t === "number" ? "text" : t}" ${t === "number" ? 'inputmode="decimal"' : ""} placeholder="${esc(ph)}" value="${esc(x[k] == null ? "" : x[k])}" ${k === "name" && x.name ? "readonly" : ""}></label>`).join("")
      + `<fieldset class="sup-checks"><legend>Stores their agreement allows</legend>${["walmart", "ebay", "amazon"].map(m => `<label class="ck"><input type="checkbox" name="mk" value="${m}" ${mk.includes(m) ? "checked" : ""}> ${{ walmart: "Walmart", ebay: "eBay", amazon: "Amazon" }[m]}</label>`).join("")}</fieldset>
      <label class="ck"><input type="checkbox" name="returns" ${x.returns ? "checked" : ""}> Takes returns (Walmart requires a returns path)</label>`
      + `<div class="task-acts"><button class="btn primary" type="submit">Save supplier</button><button class="btn" type="button" id="sup-test">Save and test feed</button><button class="btn ghost" type="button" id="sup-x">Cancel</button></div>`;
    form.querySelector("input").focus(); $("#sup-x").onclick = () => { form.hidden = true; };
    $("#sup-test").onclick = () => send(true); };
  const data = () => { const fd = new FormData(form), o = Object.fromEntries([...fd].filter(([k, v]) => v !== "" && k !== "mk" && k !== "returns"));
    o.marketplaces = fd.getAll("mk"); o.returns = fd.has("returns"); return o; };
  const say = (t, bad) => { const o = $("#sup-out"); o.textContent = t; o.className = "sub " + (bad ? "down" : ""); };
  const call = (body) => api("api/hub/suppliers", body).catch(e => ({ error: "That didn't save (" + e.message + "). Try again." }));
  const send = async test => { const sup = data(); let r = await call({ action: "save", supplier: sup });
    if (r.error) return say(r.error, true);
    if (test) { say("Reading their feed…"); r = await call({ action: "test", supplier: { name: sup.name } });
      if (r.error) return say(r.error, true);
      say(`Feed works: ${num(r.items)} items, ${num(r.with_upc)} with a UPC, ${num(r.in_stock)} in stock.`); }
    else toast("Supplier saved");
    form.hidden = !test; CACHE.clear(); if (!test) render({ quiet: true }); };
  form.onsubmit = e => { e.preventDefault(); send(false); };
  $$("[data-sup]").forEach(b => b.onclick = async () => { const a = b.dataset.sup, n = b.dataset.n, x = (S._sups || []).find(s => s.name === n);
    if (a === "new") return open();
    if (a === "edit") return open(x);
    if (a === "delete" && !b.dataset.sure) { b.dataset.sure = 1; b.textContent = "Tap again to remove"; return; }
    if (a === "test") say("Reading their feed…");
    const r = await call({ action: a, supplier: { name: n } });
    if (r.error) return say(r.error, true);
    if (a === "test") return say(`${n}: ${num(r.items)} items, ${num(r.with_upc)} with a UPC, ${num(r.in_stock)} in stock.`);
    CACHE.clear(); render({ quiet: true }); });
}

/* ---------- Orders: from the buyer's click to the tracking number */
const STAGE = [["new", "Received"], ["ordered", "Ordered"], ["shipped", "Shipped"], ["confirmed", "Tracking sent"]];
async function ordersPage() {
  const [d, sp] = await Promise.all([api("api/hub/orders"), api("api/hub/suppliers")]);
  const c = d.counts, f = S.ofilter || "all";
  const oc = $("#ocount"), nAttn = (c.problem || 0) + d.orders.filter(o => o.late).length; if (oc) { oc.hidden = !nAttn; oc.textContent = nAttn; }
  const canOrder = (sp.suppliers || []).some(x => x.ordering && !x.paused);
  const chip = (k, l, n) => `<button data-of="${k}" class="${f === k ? "on" : ""}">${l} <span>${num(n)}</span></button>`;
  const rows = d.orders.filter(o => f === "all" || o.status === f || (f === "late" && o.late));
  const left = o => { const h = ((o.ship_by || 0) - Date.now() / 1000) / 3600; return h < 0 ? "late" : h < 24 ? `ships within ${Math.max(1, Math.round(h))} h` : `ship by ${new Date(o.ship_by * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`; };
  const card = o => { const i = STAGE.findIndex(x => x[0] === o.status), bad = o.status === "problem" || o.status === "cancelled";
    return `<div class="card ocard ${bad ? "bad" : ""} ${o.late ? "late" : ""}">
      <div class="o-h"><span class="mono" style="--tint:${({ walmart: "#2f6fd6", ebay: "#c48a12", amazon: "#d1543c" })[o.channel] || "#0f7b5f"}">${esc(o.channel.slice(0, 1).toUpperCase())}</span>
        <span class="o-t"><b>${esc(o.title || o.sku || "Order")}</b><span class="muted">${esc(o.channel)} #${esc(o.order_id)} · ${num(o.qty)} × ${money(o.price, 2)} · ${esc(o.ship_to || "")}</span></span>
        <span class="o-when ${o.late ? "down" : ""}">${o.status === "confirmed" ? "done" : o.status === "cancelled" ? "cancelled" : left(o)}</span></div>
      ${bad ? `<div class="o-note">${esc(o.note || "Needs a look")}</div>` : `<ol class="o-steps">${STAGE.map(([k, l], n) => `<li class="${n <= i ? "done" : ""}"><i></i><span>${l}${k === "ordered" && o.supplier && n <= i ? ` from ${esc(o.supplier)}` : ""}${k === "shipped" && o.tracking ? `: <a href="${esc(o.track_url || "#")}" target="_blank" rel="noopener">${esc(o.carrier)} ${esc(o.tracking)}</a>` : ""}</span></li>`).join("")}</ol>
      ${o.note && o.status !== "confirmed" ? `<div class="o-note soft">${esc(o.note)}</div>` : ""}`}
      ${["ordered", "problem", "new"].includes(o.status) ? `<form class="o-track" data-o="${o.id}"><label class="sr" for="tr${o.id}">Tracking number</label><input class="in" id="tr${o.id}" placeholder="Paste a tracking number" autocomplete="off"><button class="btn sm primary">Add tracking</button>
        ${o.status === "problem" ? `<button class="btn sm" type="button" data-oa="retry" data-o="${o.id}">Try again</button>` : ""}<button class="btn sm ghost" type="button" data-oa="handled" data-o="${o.id}">I handled it</button></form>` : ""}
    </div>`; };
  return `${canOrder ? "" : `<div class="banner"><b>Orders can't be placed yet.</b>&nbsp;Add a supplier with an order email or order API on <a href="#distributors" onclick="go('distributors');return false">Distributors</a>, then every sale ships by itself.</div>`}
  <div class="chips" role="group" aria-label="Which orders">${chip("all", "All", d.orders.length)}${chip("new", "Received", c.new)}${chip("ordered", "Ordered", c.ordered)}${chip("shipped", "Shipped", c.shipped)}${chip("confirmed", "Done", c.confirmed)}${chip("problem", "Problems", (c.problem || 0) + (c.cancelled || 0))}${chip("late", "Late", d.orders.filter(o => o.late).length)}</div>
  ${rows.length ? `<div class="orders">${rows.map(card).join("")}</div>` : `<section class="card panel"><div class="empty">${d.orders.length ? "Nothing in this view." : "No orders yet. When someone buys on Walmart, eBay or Amazon, the order shows here within 5 minutes and MIDAS orders it from your supplier, gets the tracking number and sends it to the store."}</div></section>`}`;
}
function wireOrders() {
  $$("[data-of]").forEach(b => b.onclick = () => { S.ofilter = b.dataset.of; render({ quiet: true }); });
  $$(".o-track").forEach(f => f.onsubmit = async e => { e.preventDefault(); const v = $("input", f).value.trim();
    const r = await api("api/hub/orders/action", { action: "tracking", id: +f.dataset.o, tracking: v }).catch(er => ({ error: er.message }));
    if (r.error) return toast(r.error); toast("Tracking added. MIDAS sends it to the store within 5 minutes."); CACHE.clear(); render({ quiet: true }); });
  $$("[data-oa]").forEach(b => b.onclick = async () => { const r = await api("api/hub/orders/action", { action: b.dataset.oa, id: +b.dataset.o }).catch(er => ({ error: er.message }));
    if (r.error) return toast(r.error); toast(b.dataset.oa === "retry" ? "Trying again now" : "Marked handled"); CACHE.clear(); render({ quiet: true }); });
}

/* ---------- stock: distributor -> MIDAS -> every store, nothing oversold */
async function stockPage() {
  const d = await api("api/hub/stock"), c = d.counts, f = S.sfilter || "all", r = d.rules;
  const sc = $("#scount"); if (sc) { sc.hidden = !c.problem; sc.textContent = c.problem; }
  const chip = (k, l, n) => `<button data-sf="${k}" class="${f === k ? "on" : ""}">${l} <span>${num(n)}</span></button>`;
  const rows = d.items.filter(i => f === "all" || i.state === f);
  const SN = { walmart: "Walmart", ebay: "eBay", amazon: "Amazon" };
  const stateL = { selling: "Selling", low: "Low", out: "Off", problem: "Check" };
  const cell = (ch, x) => `<span class="sq ${x.err ? "bad" : x.set == null || x.set !== x.want ? "wait" : ""}" title="${esc(x.err || (x.seen != null ? `Store showed ${x.seen} at the last check` : "Not checked yet"))}"><small>${SN[ch]}</small><b>${x.set == null ? "…" : num(x.set)}</b></span>`;
  const item = i => `<div class="card scard2 ${i.state}">
      <div class="sk-h"><span class="sk-t"><b>${esc(i.title || i.sku)}</b><span class="muted">UPC ${esc(i.upc)}</span></span><span class="st ${i.state === "selling" ? "good" : i.state === "problem" ? "bad" : i.state === "low" ? "warn" : "off"}">${stateL[i.state]}</span></div>
      <div class="sk-flow">
        <span class="sk-n"><small>Distributor</small><b>${num(i.suppliers.length ? i.suppliers[0].usable : 0)}</b><em>${esc(i.suppliers[0] ? i.suppliers[0].name + (i.suppliers[0].fresh ? ", " + ago(i.suppliers[0].ts) : ", not updating") : "none")}</em></span>
        <span class="sk-op">−</span><span class="sk-n"><small>Sold, not shipped</small><b>${num(i.reserved)}</b></span>
        <span class="sk-op">=</span><span class="sk-n"><small>Can sell</small><b>${num(i.sellable)}</b></span>
        <span class="sk-op">→</span><span class="sk-stores">${Object.entries(i.stores).map(([ch, x]) => cell(ch, x)).join("")}</span></div>
      ${i.why ? `<div class="o-note ${i.state === "problem" ? "" : "soft"}">${esc(i.why)}</div>` : ""}
      ${i.suppliers.length > 1 ? `<div class="muted" style="font-size:12.5px">Also: ${i.suppliers.slice(1).map(x => `${esc(x.name)} ${num(x.usable)}${x.fresh ? "" : " (" + esc(x.why) + ")"}`).join(" · ")}</div>` : ""}
    </div>`;
  const feeds = d.feeds.length ? `<div class="feeds">${d.feeds.map(x => `<span class="chip ${x.stale ? "draft" : "live"}" title="${esc(x.err)}">${esc(x.name)}: ${x.stale ? "not updating" : num(x.items) + " items, " + ago(x.ok_ts)}</span>`).join(" ")}</div>` : `<div class="sub">No distributor feed yet. Add one under Distributors &gt; Your suppliers.</div>`;
  const ev = d.events.length ? `<section class="card panel"><h2>Recent stock changes</h2><div class="list">${d.events.slice(0, 12).map(e => `<div class="li"><span>${esc(e.detail)} <span class="muted">UPC ${esc(e.upc)}</span></span><span class="muted">${ago(e.ts)}</span></div>`).join("")}</div></section>` : "";
  return `<section class="card panel"><div class="panel-h"><div><h2>Never sells what can't ship</h2><div class="sub">Feeds re-read every ${r.refresh_min} min, every ${r.watch_min} min while an item is sold out or low, so a refill goes back on every store within minutes. An item needs ${r.min_stock}+ units at the distributor; ${r.buffer} are kept back, and the rest is split so all your stores together can't sell more than that (each store shows at most ${r.max_per_store}, up to ${r.hot_cap} for a fast seller). Every hour each store's real count is read back and fixed if it's higher.</div></div>
    <div style="display:flex;gap:6px"><button class="btn sm" id="stsync">Update now</button><button class="btn sm ghost" id="stcheck">Check stores</button></div></div>${feeds}</section>
  <div class="chips" role="group" aria-label="Which items">${chip("all", "All", c.items)}${chip("problem", "Check", c.problem)}${chip("selling", "Selling", c.selling)}${chip("low", "Low", c.low)}${chip("out", "Off", c.out)}</div>
  ${rows.length ? `<div class="orders">${rows.map(item).join("")}</div>` : `<section class="card panel"><div class="empty">${c.items ? "Nothing in this view." : "No items listed yet. Once a distributor's items are listed on a store, each one shows here with its stock on every store."}</div></section>`}${ev}`;
}
function wireStock() {
  $$("[data-sf]").forEach(b => b.onclick = () => { S.sfilter = b.dataset.sf; render({ quiet: true }); });
  const a = $("#stsync"); if (a) a.onclick = async () => { a.disabled = true; a.textContent = "Updating…"; const r = await api("api/hub/stock/action", { action: "sync" }).catch(e => ({ error: e.message }));
    if (r.error) toast(r.error); else toast(`Stores updated: ${r.push.lowered} lowered, ${r.push.raised} raised${r.push.failed ? ", " + r.push.failed + " will retry" : ""}`); CACHE.clear(); render({ quiet: true }); };
  const k = $("#stcheck"); if (k) k.onclick = async () => { k.disabled = true; const r = await api("api/hub/stock/action", { action: "check" }).catch(e => ({ error: e.message }));
    toast(r.error || `Checked ${r.checked} store counts${r.fixed ? ", fixed " + r.fixed : ", all match"}`); CACHE.clear(); render({ quiet: true }); };
}

/* ---------- hunters: ad spy + Reddit buyers -> demand proof for the picker */
const safeUrl = u => /^https:\/\//i.test(String(u || "")) ? u : "#";   /* scraped links: https only */
async function huntersPage() {
  const d = await api("api/hub/hunters"), a = d.ads, r = d.reddit;
  const hc = $("#hcount"); if (hc) { hc.hidden = !r.buyers.length; hc.textContent = r.buyers.length; }
  const top = `<section class="card panel"><div class="panel-h"><div><h2>What competitors pay to push, and what buyers ask for</h2><div class="sub">Ads checked daily at 8 am, Reddit at 10 am and 8 pm. A match with a product your distributors carry counts as demand proof, so the picker lists it sooner. Spent $${a.spent.toFixed(2)} of $${a.budget.toFixed(2)} this month.</div></div>
    <button class="btn sm" id="huntnow" ${a.connected ? "" : "disabled"}>Run now</button></div>
    ${a.connected ? "" : `<div class="banner"><span><b>Not connected yet.</b> Make a free account at apify.com, copy the API token (Settings &gt; Integrations) and add it as the GitHub secret APIFY_TOKEN. Everything here then runs by itself.</span></div>`}</section>`;
  const win = w => `<div class="li"><span><b>${esc(w.title)}</b> <span class="chip live">Score ${w.score}</span><br>
      <span class="muted" style="font-size:13px">Ads running up to ${num(w.days)} days · ${num(w.versions)} versions · ${num(w.advertisers)} advertiser${w.advertisers === 1 ? "" : "s"}</span>
      ${w.links.length ? `<br>${w.links.slice(0, 3).map((l, i) => `<a href="${esc(safeUrl(l))}" target="_blank" rel="noopener" style="font-size:13px;margin-right:10px">See ad ${i + 1}</a>`).join("")}` : ""}</span></div>`;
  const ads = `<section class="card panel"><h2>Ad winners you can sell</h2><div class="sub">Long-running ads in many versions mean someone is making money; crowded products score lower.</div>
    ${a.winners.length ? `<div class="list">${a.winners.slice(0, 20).map(win).join("")}</div>` : `<div class="empty">${a.connected ? "No winners matched to your distributors' products yet." : "Shows here once connected."}</div>`}
    ${a.launches.length ? `<h3 style="margin-top:14px">New launches from advertisers with winners</h3><div class="list">${a.launches.slice(0, 8).map(x => `<div class="li"><span><b>${esc(x.title)}</b> <span class="muted">by an advertiser you're watching, ${ago(x.seen)}</span>${x.link ? ` <a href="${esc(safeUrl(x.link))}" target="_blank" rel="noopener">See ad</a>` : ""}</span></div>`).join("")}</div>` : ""}</section>`;
  const buyer = b => `<div class="card scard2"><div class="sk-h"><span class="sk-t"><b><a href="${esc(safeUrl(b.url))}" target="_blank" rel="noopener">${esc(b.title)}</a></b><span class="muted">${esc(b.sub)} · ${ago(b.ts)}${b.budget ? " · budget $" + num(b.budget) : ""}</span></span><span class="st good">Intent ${b.score}</span></div>
      ${b.product ? `<div class="sub">You carry: ${esc(b.product)}</div>` : ""}
      <div class="o-note soft">${esc(b.draft)}</div>
      <div style="display:flex;gap:6px;flex-wrap:wrap"><button class="btn sm" data-hcopy="${esc(b.id)}">Copy reply</button><a class="btn sm ghost" href="${esc(safeUrl(b.url))}" target="_blank" rel="noopener">Open post</a><button class="btn sm ghost" data-hmark="${esc(b.id)}" data-hstatus="done">Done</button><button class="btn sm ghost" data-hmark="${esc(b.id)}" data-hstatus="skip">Skip</button></div></div>`;
  S.hdrafts = Object.fromEntries(r.buyers.map(b => [b.id, b.draft]));
  const buyers = `<section class="card panel"><h2>People on Reddit asking to buy what you carry</h2><div class="sub">MIDAS never posts or messages on Reddit. Reply yourself if it helps them; the draft says you sell it and has no link.</div></section>
    ${r.buyers.length ? `<div class="orders">${r.buyers.map(buyer).join("")}</div>` : `<section class="card panel"><div class="empty">No open buyer posts right now.</div></section>`}`;
  const side = `<div class="two" style="margin-top:22px"><section class="card panel"><h2>Most asked for</h2>${r.demand.length ? `<div class="list">${r.demand.map(x => `<div class="li"><span>${esc(x.title)}</span><span class="muted">${num(x.asks)} asks in 30 days</span></div>`).join("")}</div>` : `<div class="empty">Nothing yet.</div>`}
      ${r.subs.length ? `<div class="sub" style="margin-top:8px">Where buyers ask: ${r.subs.map(x => `${esc(x.sub)} (${num(x.buyers)})`).join(", ")}</div>` : ""}</section>
    <section class="card panel"><h2>What people hate about what they have</h2><div class="sub">Exact quotes with links, fed to the Replica scout: complaints that keep coming up become product ideas that fix them.</div>${Object.keys(r.pains).length ? `<div class="list">${Object.entries(r.pains).slice(0, 8).map(([t, ps]) => `<div class="li"><span><b>${esc(t)}</b><br>${ps.map(p => `<span class="muted" style="font-size:13px">“${esc(p.text)}”</span>`).join("<br>")}</span></div>`).join("")}</div>` : `<div class="empty">Nothing yet.</div>`}</section></div>`;
  return top + ads + buyers + side;
}
function wireHunters() {
  const n = $("#huntnow"); if (n) n.onclick = async () => { n.disabled = true; n.textContent = "Running…"; const x = await api("api/hub/hunters", { run: true }).catch(e => ({ error: e.message }));
    toast(x.error || "Running both hunters; results show here in a few minutes"); };
  $$("[data-hcopy]").forEach(b => b.onclick = async () => { try { await navigator.clipboard.writeText(S.hdrafts[b.dataset.hcopy] || ""); toast("Reply copied"); } catch (e) { toast("Couldn't copy; select the text instead"); } });
  $$("[data-hmark]").forEach(b => b.onclick = async () => { b.disabled = true; const x = await api("api/hub/hunters", { id: b.dataset.hmark, status: b.dataset.hstatus }).catch(e => ({ error: e.message }));
    if (x.error) toast(x.error); CACHE.clear(); render({ quiet: true }); });
}

async function distributorsPage() {
  const [d, sp] = await Promise.all([api("api/hub/distributors"), api("api/hub/suppliers")]);
  const head = `<section class="card panel"><div class="panel-h"><div><h2>Dropship rules every supplier must meet</h2><div class="sub">US warehouse · ships blind (your name on the slip, never theirs) · written reseller agreement · product feed for live stock and prices · genuine products only</div></div><button class="btn sm" id="scoutnow">Run scouts now</button></div>
    <div class="sub">${d.scouts_run ? `${d.scouts_run} scouts have run${d.last_run ? ", last " + ago(d.last_run) : ""}.` : "The scouts haven't run yet. They now run daily, or tap Run scouts now."}</div></section>`;
  const f = d.fit || { items: [], paperwork: {}, counts: {} };
  const PN = { llc: "LLC", ein: "EIN (LLC's)", seller_permit: "WI seller's permit", resale_cert: "Resale certificate", bank: "Business bank" };
  const QN = { us_based: "US", single_unit_dropship: "Ships single units", blind_ship: "Blind ship", marketplaces: "Walmart/Amazon/eBay OK", feed: "Stock feed", orders_tracking: "Orders + tracking" };
  const mark = v => v === "yes" ? "✓" : v === "no" ? "✗" : "?";
  const fit = `<section class="card panel"><div class="panel-h"><div><h2>Does it do exactly our model?</h2><div class="sub">Fit check from their own pages: ${f.counts.fits || 0} fit · ${f.counts.partly || 0} need questions · ${f.counts.no || 0} don't fit</div></div><button class="btn sm" id="fitnow">Check now</button></div>
    <div class="sub"><b>Your paperwork</b> (tap what you have): ${Object.keys(PN).map(k => `<label style="margin-right:10px"><input type="checkbox" data-paper="${k}" ${f.paperwork[k] ? "checked" : ""}> ${PN[k]}</label>`).join("")}</div>
    ${f.items.length ? `<div class="list">${f.items.map(x => `<div class="li"><span><b>${esc(x.name)}</b> <span class="chip ${x.verdict === "fits" ? "live" : "draft"}">${x.verdict === "fits" ? "Fits" : x.verdict === "partly" ? "Ask them" : "Doesn't fit"}</span>${x.verdict !== "no" ? ` <span class="chip ${x.ready ? "live" : "draft"}">${x.ready ? "Ready to apply" : "Needs: " + esc(x.needs.filter(n => !f.paperwork[n]).map(n => PN[n]).join(", "))}</span>` : ""}<br>
      <span class="muted" style="font-size:13px">${Object.keys(QN).map(k => `${mark((x.answers[k] || {}).value)} ${QN[k]}`).join(" · ")}</span>
      ${(x.answers.fees || {}).answer ? `<div class="sub">Fees: ${esc(x.answers.fees.answer)}</div>` : ""}${(x.answers.brand_restrictions || {}).answer ? `<div class="sub">Limits: ${esc(x.answers.brand_restrictions.answer)}</div>` : ""}
      ${x.apply_url ? `<a href="${esc(x.apply_url)}" target="_blank" rel="noopener" style="font-size:13px">Apply page</a>` : ""}</span></div>`).join("")}</div>` : `<div class="empty">The fit check runs daily with the scouts (top 10 first), or tap Check now.</div>`}</section>`;
  const supPanel = suppliersPanel(sp.suppliers || []);
  if (!d.items.length) return supPanel + head + fit + `<section class="card panel"><div class="empty">No distributors found yet. Results show here as the scouts check each one.</div></section>`;
  return supPanel + head + fit + `<section class="card panel"><div class="list">${d.items.map(x => `<div class="li" style="grid-template-columns:1fr auto"><span><b>${esc(x.name || x.url)}</b> <span class="chip ${x.us ? "live" : "draft"}">${x.us ? "US confirmed" : "US not confirmed"}</span><br>
      <span class="muted" style="font-size:13px">${esc((x.areas || []).slice(0, 4).join(", "))} · score ${num(x.score)}${x.flags.length ? " · ⚠ " + esc(x.flags.join(", ")) : ""}</span><br>
      <a href="${esc(x.url)}" target="_blank" rel="noopener" style="font-size:13px">${esc(x.url)}</a></span>
      <span style="display:flex;gap:6px;align-items:center">${x.status === "approved" ? `<span class="chip live">Approved</span>` : `<button class="btn sm" data-dist="${x.id}" data-st="approved">Approve</button><button class="btn sm ghost" data-dist="${x.id}" data-st="rejected">Reject</button>`}</span></div>`).join("")}</div></section>`;
}
function wireDistributors() {
  const fn = $("#fitnow"); if (fn) fn.onclick = async () => { fn.disabled = true; await api("api/hub/distributor", { action: "fitcheck" }); toast("Checking distributors. Results show here in a few minutes."); };
  $$("[data-paper]").forEach(c => c.onchange = async () => { const p = {}; $$("[data-paper]").forEach(x => p[x.dataset.paper] = x.checked); await api("api/hub/distributor", { action: "paperwork", paperwork: p }); toast("Saved"); render(); });
  const s = $("#scoutnow"); if (s) s.onclick = async () => { s.disabled = true; s.textContent = "Scouting…"; await api("api/hub/distributor", { action: "scout" }); toast("Scouts are searching. Check back in a few minutes."); };
  $$("[data-dist]").forEach(b => b.onclick = async () => { const r = await api("api/hub/distributor", { id: +b.dataset.dist, status: b.dataset.st }); toast(r.ok ? (b.dataset.st === "approved" ? "Approved" : "Rejected") : r.error); render(); });
}
async function researchPage() {
  const d = await api("api/hub/research"), L = a => (a || []).map(x => `<li>${esc(typeof x === "object" ? (x.move ? `${x.move}${x.how ? " — " + x.how : ""}` : `${x.name}: ${x.strategy || ""}`) : x)}</li>`).join("");
  const names = { walmart: "Walmart", amazon: "Amazon", ebay: "eBay", etsy: "Etsy" };
  const chip = c => `<span class="chip ${c === "high" ? "live" : "draft"}">${c}</span>`;
  const head = `<section class="card panel"><h2>Research focus</h2><div class="sub">${esc(d.focus.join(" · "))}</div>
    <div class="sub muted">All four stores are researched at midnight, 6 am, noon and 6 pm. Web spend today $${(d.spend_today || 0).toFixed(2)} of $${(d.budget || 0).toFixed(2)}.</div>
    ${(() => { const m = (d.scan_map || {}).sources || {}; const ok = Object.entries(m).filter(([, v]) => v.ok).map(([k]) => k);
      const no = Object.entries(m).filter(([, v]) => !v.ok);
      return Object.keys(m).length ? `<div class="sub">Pre-scan check (${esc(d.scan_map.at || "")}): ${ok.length} of ${Object.keys(m).length} sources allow bots and are scanned: ${ok.map(esc).join(", ")}</div>
        ${no.length ? `<div class="sub muted">Skipped (they say no bots): ${no.map(([k, v]) => `${esc(k)} (${esc(v.why)})`).join(" · ")}</div>` : ""}` : ""; })()}
    ${Object.keys(d.engines || {}).length ? `<div class="sub">Search engines used every query (results so far): ${Object.entries(d.engines).map(([k, v]) => `${esc(k)} ${v}`).join(" · ")}</div>` : ""}
    ${(d.notable || []).length ? `<div class="sub">Most notable sources (read every run, count double): ${d.notable.map(esc).join(" · ")}</div>` : ""}
    ${(d.useful_sources || []).length ? `<div class="sub">Useful sites it found on its own (read again every run): ${d.useful_sources.map(u => `${esc(u.host)} (${u.hits})`).join(" · ")}</div>` : ""}
    ${(d.blocked || []).length ? `<div class="sub muted">Never scanned again (showed a block page): ${d.blocked.map(esc).join(" · ")}</div>` : ""}</section>`;
  const cats = `<section class="card panel"><div class="panel-h"><div><h2>Categories</h2><div class="sub">Every department is an option. Tap to switch one on or off; 8 are read per run, all of them every day.</div></div><button class="btn sm ghost" id="catall">All</button></div>
    <div style="display:flex;flex-wrap:wrap;gap:6px">${(d.categories || []).map(c => `<button class="chip ${c.on ? "live" : "draft"}" data-cat="${c.slug}" style="cursor:pointer">${esc(c.name)}</button>`).join("")}</div></section>`;
  const cross = (d.cross || []).length ? `<section class="card panel"><h2>Cross-store winners</h2><div class="sub">Selling on 2+ stores: the strongest signal</div><ul>${d.cross.map(c => `<li><b>${esc(c.product)}</b> <span class="muted">${esc(c.sites.join(", "))}</span></li>`).join("")}</ul></section>` : "";
  const nw = d.next_winners || {};
  const next = (nw.products || []).length ? `<section class="card panel"><div class="panel-h"><h2>Next winners</h2><span class="muted">${esc(nw.at || "")} · ${nw.candidates || 0} candidates checked</span></div>
    <div class="sub">The next-winners bots: rising products and fast-growing companies to sell next</div>
    <ul>${nw.products.map(p => `<li><b>${esc(p.product)}</b> <span class="muted">${esc((p.stores || []).join(", "))}</span><div class="sub">${esc(p.why_now || "")}${p.first_step ? ` · Next: ${esc(p.first_step)}` : ""}</div></li>`).join("")}</ul>
    ${(nw.companies || []).length ? `<b>Companies / brands growing fast</b><ul>${nw.companies.map(c => `<li><b>${esc(c.name)}</b> <span class="muted">${esc(c.why || "")}</span></li>`).join("")}</ul>` : ""}</section>` : "";
  const sites = Object.keys(names).filter(k => d.sites[k]);
  if (!sites.length) return head + cats + `<section class="card panel"><div class="empty">No research yet. It runs at the next slot.</div></section>`;
  return head + cats + next + cross + sites.map(k => { const s = d.sites[k], top = (d.sellers || {})[k] || [];
    const proven = (s.proven || []).map(x => `<li>${esc(x.product)} ${chip(x.confidence)}</li>`).join("") || L(s.winning_products);
    const tr = (s.trends || []).filter(t => t.state !== "steady").slice(0, 6).map(t => `<li>${esc(t.product)} <span class="chip ${t.state === "fading" ? "draft" : "live"}">${t.state}</span></li>`).join("");
    return `<section class="card panel"><div class="panel-h"><h2>${names[k]}</h2><span class="muted">${ago(s.ts)} · ${(s.sources || []).length} pages</span></div>
    <b>Selling now</b><ul>${proven}</ul>${tr ? `<b>Trends</b><ul>${tr}</ul>` : ""}
    <b>Top sellers</b><ul>${top.length ? top.map(t => `<li>${esc(t.name)} <span class="muted">${t.runs} runs</span></li>`).join("") : L(s.top_sellers)}</ul>
    ${(s.restock_leads || []).length ? `<b>Out of stock on Walmart, high demand</b><ul>${s.restock_leads.slice(0, 8).map(x => `<li>${esc(x.title)} <span class="muted">${num(x.reviews)} reviews · ${x.rating}★</span></li>`).join("")}</ul>` : ""}
    ${Object.keys(s.lists || {}).length ? `<b>Store lists read</b><div class="sub muted">${Object.entries(s.lists).map(([k, v]) => `${esc(k)}: ${v.length}`).join(" · ")}</div>` : ""}
    <b>Their weak spots</b><ul>${L(s.weaknesses)}</ul><b>Our edge${s.council_moves ? " (council-checked)" : ""}</b><ul>${L(s.council_moves || s.edge)}</ul></section>`; }).join("");
}
function wireResearch() {
  const save = async list => { await api("api/hub/research", { action: "categories", categories: list }); toast("Categories saved"); render(); };
  const all = $("#catall"); if (all) all.onclick = () => save("all");
  $$("[data-cat]").forEach(b => b.onclick = () => {
    const on = $$("[data-cat]").filter(x => x.classList.contains("live")).map(x => x.dataset.cat);
    const c = b.dataset.cat, next = on.includes(c) ? on.filter(x => x !== c) : [...on, c];
    save(next.length ? next : "all");
  });
}
const BRAIN_TYPES = { core: "MIDAS", store: "Stores", winner: "Selling now", next: "Next winners", company: "Companies", seller: "Top sellers", product: "Our products", distributor: "Distributors", category: "Categories" };
async function brainPage() {
  const d = await api("api/hub/brain");
  S._brain = d;
  const chips = Object.entries(BRAIN_TYPES).filter(([k]) => d.counts[k]).map(([k, v]) => `<button type="button" class="on bchip" data-bt="${k}" aria-pressed="true"><i style="background:var(--bt-${k})"></i>${v} <span>${d.counts[k]}</span></button>`).join("");
  return `<section class="card brain-card"><div class="brain-bar">
      <label class="sr" for="bsearch">Find in the brain</label><input class="in" id="bsearch" placeholder="Find a store, product, distributor…" autocomplete="off">
      <div class="seg" role="group" aria-label="View">${[["tree", "Tree"], ["2d", "Map"], ["3d", "3D"]].map(([k, l]) => `<button type="button" data-bv="${k}" class="${(S.bview || "tree") === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <button class="btn sm" id="breset" type="button">Fit</button></div>
    <div class="chips brain-chips" role="group" aria-label="Show or hide" ${(S.bview || "tree") === "tree" ? "hidden" : ""}>${chips}</div>
    <div class="brain-wrap"><div class="brain-stage" id="brain-stage"><div class="empty">Loading the map…</div></div>
      <aside class="brain-panel" id="brain-panel" hidden></aside>
      <div class="brain-hint">Tap a store to open or fold it. Tap anything for details. Pinch or scroll to zoom, drag to move.</div></div></section>`;
}
function wireBrain() {
  const stage = $("#brain-stage"); if (!stage || stage._on) return; stage._on = true;
  const d = S._brain, panel = $("#brain-panel");
  const show = n => { panel.hidden = !n; if (!n) return;
    panel.innerHTML = `<button type="button" class="bp-x" aria-label="Close">×</button><div class="bp-type"><i style="background:var(--bt-${n.type})"></i>${esc(BRAIN_TYPES[n.type] || n.type)}</div><h2>${esc(n.name)}</h2>${n.info ? `<p class="sub" style="font-size:13.5px">${esc(n.info)}</p>` : ""}
      <h3>Connected to ${n.neighbors.length}</h3><div class="bp-list">${n.neighbors.slice(0, 40).map(x => `<button type="button" data-bid="${esc(x.id)}"><i style="background:var(--bt-${x.type})"></i><span>${esc(x.name)}</span><small>${esc(BRAIN_TYPES[x.type] || x.type)}</small></button>`).join("")}</div>`;
    panel.querySelectorAll("[data-bid]").forEach(b => b.onclick = () => S._bapi && S._bapi.select(b.dataset.bid));
    panel.querySelector(".bp-x").onclick = () => { panel.hidden = true; S._bapi && S._bapi.reset(); }; };
  const list = () => { stage.innerHTML = `<div class="bp-list" style="padding:14px">${d.nodes.map(x => `<button type="button" data-bid="${esc(x.id)}"><i style="background:var(--bt-${x.type})"></i><span>${esc(x.name)}</span><small>${esc(BRAIN_TYPES[x.type] || x.type)}</small></button>`).join("")}</div>`; };
  const types = new Set(Object.keys(BRAIN_TYPES));
  const mountView = () => { S._bapi && S._bapi.dispose && S._bapi.dispose(); stage.innerHTML = ""; stage.classList.toggle("ink", S.bview === "3d" || S.bview === "2d");
    import(new URL({ "3d": "brain3d.js", "2d": "brain2d.js" }[S.bview] || "braintree.js", document.baseURI).href)
      .then(m => { S._bapi = m.mount(stage, d, { onSelect: show }); if (types.size < Object.keys(BRAIN_TYPES).length) S._bapi.filter(types); }).catch(list); };
  mountView();
  $$("[data-bv]").forEach(b => b.onclick = () => { S.bview = b.dataset.bv; $$("[data-bv]").forEach(x => x.classList.toggle("on", x === b));
    $(".brain-chips").hidden = S.bview === "tree"; show(null); mountView(); });
  $$(".bchip").forEach(b => b.onclick = () => { const k = b.dataset.bt, on = !types.has(k); on ? types.add(k) : types.delete(k); types.add("core");
    b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); S._bapi && S._bapi.filter(types); });
  const bs = $("#bsearch"); bs.oninput = () => { clearTimeout(bs._t); bs._t = setTimeout(() => S._bapi && S._bapi.find(bs.value), 250); };
  bs.onkeydown = e => { if (e.key === "Enter") { e.preventDefault(); S._bapi && S._bapi.find(bs.value); } };
  $("#breset").onclick = () => { bs.value = ""; S._bapi && S._bapi.reset(); };
}
const RENDER = { hunters: huntersPage, orders: ordersPage, stock: stockPage, brain: brainPage, overview, products, stores, traffic: trafficPage, sales, toplists: toplistsPage, programs: programsPage, distributors: distributorsPage, research: researchPage, needs, settings };
async function render(opts) {
  opts = opts || {};
  const el = $("#page");
  if (opts.quiet) fresh();
  S._stale = false; const rid = S._rid = (S._rid || 0) + 1;
  if (!el.childElementCount) el.innerHTML = window.nova ? nova.skeleton() : "";
  let html;
  try { html = await RENDER[S.page](); if (rid !== S._rid) return; }
  catch (e) { el.innerHTML = `<div class="card panel"><div class="empty">Couldn't load this page (${esc(e.message)}). <button class="btn sm" onclick="render()">Try again</button></div></div>`; return; }
  // a background refresh never disturbs you: nothing is redrawn when nothing changed, and it waits while you are typing,
  // pressing, or have something open on the page
  if (opts.bg) {
    if (html === S._html && S._htmlPage === S.page) return;
    const busy = (document.activeElement && /input|textarea|select/i.test(document.activeElement.tagName) && el.contains(document.activeElement))
      || S._pressing || $(".pdrop, .goal-edit, details.drop-card[open]", el);
    if (busy) { clearTimeout(S._later); S._later = setTimeout(() => render({ quiet: true, bg: true }), 4000); return; }
  }
  S._html = html; S._htmlPage = S.page;
  const before = opts.quiet ? $$(".hero-big, .kpi .v, .scard-num b", el).map(x => x.textContent) : null;
  const paint = () => {
    $$(".infopop").forEach(x => x.remove());
    $("#title").textContent = PAGES[S.page][0]; $("#lead").textContent = PAGES[S.page][1];
    if (window.nova) nova.swap(el, html, opts.nav ? {} : { quiet: true }); else el.innerHTML = html;
    if (opts.nav) scrollTo(0, (S.scroll || {})[S.page] || 0);
    if (before) $$(".hero-big, .kpi .v, .scard-num b", el).forEach((x, i) => { if (before[i] != null && before[i] !== x.textContent) { x.classList.remove("bump"); void x.offsetWidth; x.classList.add("bump"); } });
  };
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (opts.nav && !S._first0) { S._first0 = true; paint(); }                       // the very first page just appears
  else if (opts.nav && !calm) {
    const ORDER = ["overview", "products", "stores", "traffic", "sales", "needs", "research", "brain", "distributors", "toplists", "programs", "settings"];
    const dir = ORDER.indexOf(S.page) >= ORDER.indexOf(S._prevPage || "overview") ? "fwd" : "back";
    document.documentElement.dataset.dir = dir;
    if (document.startViewTransition) { const vt = document.startViewTransition(paint); vt.ready.catch(() => {}); vt.finished.catch(() => {}); await vt.updateCallbackDone.catch(paint); }
    else { paint(); el.classList.remove("in-fwd", "in-back"); void el.offsetWidth; el.classList.add("in-" + dir); }
  } else paint();
  S._prevPage = S.page;
  if (S._stale && !opts.quiet) setTimeout(() => render({ quiet: true, bg: true }), 0);
  S._loadedAt = Date.now();
  const su = $("#setup"); if (su) su.ontoggle = () => { try { localStorage.setItem("hub_setup_closed", su.open ? "0" : "1"); } catch (e) {} };
  wireOrders(); wireSuppliers(); wireStock(); wireRules(); wireHunters(); wireApprovals();
  $$("[data-hs]").forEach(b => b.onclick = () => { S.heroSplit = b.dataset.hs; render({ quiet: true }); });
  const g = $("#goal"); if (g) g.onclick = () => {
    const box = document.createElement("div"); box.className = "goal-edit";
    box.innerHTML = `<label for="goal-in">Monthly goal, kept after costs</label><div><input class="in" id="goal-in" inputmode="numeric" value="${(+localStorage.getItem("hub_goal") || 25000)}"><button class="btn sm primary">Save</button></div>`;
    g.after(box); const inp = $("#goal-in", box); inp.focus(); inp.select();
    const save = () => { const v = Math.round(+inp.value.replace(/[^0-9.]/g, "")); if (v > 0) { try { localStorage.setItem("hub_goal", v); } catch (e) {} toast("Goal saved"); } render({ quiet: true }); };
    $("button", box).onclick = save; inp.onkeydown = e => { if (e.key === "Enter") save(); if (e.key === "Escape") box.remove(); };
  };
  $$(".chips button[data-f]").forEach(b => b.onclick = () => { S.filter = b.dataset.f; render(); });
  const ps = $("#psearch"); if (ps) ps.oninput = () => { S.q = ps.value; clearTimeout(ps._t); ps._t = setTimeout(async () => { const pos = ps.selectionStart; await render(); const n = $("#psearch"); n.focus(); n.setSelectionRange(pos, pos); }, 250); };
  const togglePick = r => { S.picked = S.picked || new Set(); const k = r.dataset.k, on = !S.picked.has(k); on ? S.picked.add(k) : S.picked.delete(k);
    r.classList.toggle("picked", on); r.setAttribute("aria-pressed", on); try { navigator.vibrate && navigator.vibrate(6); } catch (e) {} pickBar(); };
  $$(".row-btn").forEach(r => { const go2 = () => r.dataset.pick ? togglePick(r) : detail(r.dataset.k);
    r.onclick = go2; r.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go2(); } }; });
  const pa = $("#pickall"); if (pa) pa.onclick = () => { S.picked = S.picked || new Set(); $$(".row-btn[data-pick]").filter(r => r.offsetParent).forEach(r => { S.picked.add(r.dataset.k); r.classList.add("picked"); r.setAttribute("aria-pressed", "true"); }); pickBar(); };
  pickBar();
  if (S.page === "products" && S.sel) { S._reopen = true; detail(S.sel); }
  $$("details.drop-card").forEach(dc => dc.addEventListener("toggle", () => { if (dc.open) { S.openStore = dc.dataset.store; $$("details.drop-card").forEach(o => { if (o !== dc) o.open = false; }); if (window.nova) nova.charts(dc); } else if (S.openStore === dc.dataset.store) S.openStore = null; }));
  wireRecord();
  wireLink();
  wireDistributors();
  wireResearch();
  if (S.page === "brain") wireBrain();
  wireToplists();
  $$("[data-done]").forEach(b => b.onclick = async () => { await api("api/hub/task", { title: b.dataset.done }); toast("Marked done"); render(); });
  const p = $("#pause"); if (p) p.onclick = async () => { await api("api/engine", { action: p.textContent === "Pause" ? "pause" : "resume" }); render(); side(); };
  const t = $("#tick"); if (t) t.onclick = async () => { t.disabled = true; t.textContent = "Running…"; await api("api/engine", { action: "tick" }); toast("Cycle finished"); render(); };
  if (window.nova) nova.after(el);
}
function setNeeds(n) { const b = $("#needs-n"); b.hidden = !n; b.textContent = n; }
async function side() { try { const o = await api("api/overview"); $("#sf-engine").textContent = o.paused ? "Paused" : "Running"; $("#sf-engine").style.color = o.paused ? "var(--warn)" : "var(--good)"; $("#sf-mode").textContent = o.mode === "live" ? "Live" : "Practice"; if (window.nova) nova.engine(!o.paused); } catch (e) {} }

/* phone: swipe sideways to move between the main pages */
(() => { const order = ["overview", "products", "stores", "sales", "needs"]; let x0, y0, ok;
  document.addEventListener("touchstart", e => { const t = e.touches[0]; x0 = t.clientX; y0 = t.clientY;
    ok = innerWidth <= 860 && !e.target.closest(".tw, .echart, .chart-wrap, .brain-stage, .stages, input, textarea, select, .ai, .side, .pal-bg"); }, { passive: true });
  document.addEventListener("touchend", e => { if (!ok) return; const t = e.changedTouches[0], dx = t.clientX - x0, dy = t.clientY - y0;
    if (Math.abs(dx) < 80 || Math.abs(dy) > Math.abs(dx) * 0.5) return; const i = order.indexOf(S.page); if (i < 0) return;
    const n = order[i + (dx < 0 ? 1 : -1)]; if (n) go(n); }, { passive: true });
})();
/* phone: pull down at the top to refresh */
(() => { let y0 = null, pulled = 0; const tip = document.createElement("div"); tip.className = "ptr"; tip.setAttribute("aria-hidden", "true"); tip.innerHTML = "<i></i>"; document.body.append(tip);
  document.addEventListener("touchstart", e => { y0 = scrollY <= 0 && !e.target.closest(".ai, .pal-bg, .brain-stage, .side") ? e.touches[0].clientY : null; pulled = 0; }, { passive: true });
  document.addEventListener("touchmove", e => { if (y0 == null) return; pulled = Math.max(0, e.touches[0].clientY - y0); tip.style.setProperty("--p", Math.min(pulled / 90, 1)); tip.classList.toggle("on", pulled > 12); tip.classList.toggle("go", pulled > 90); }, { passive: true });
  document.addEventListener("touchend", async () => { if (y0 == null) return; y0 = null; if (pulled > 90) { tip.classList.add("spin"); CACHE.clear(); await render({ quiet: true }); toast("Up to date"); } tip.className = "ptr"; }, { passive: true });
})();
/* keyboard: g then h/p/s/l/n/r/b jumps to a page; ? lists the keys */
(() => { const map = { h: "overview", p: "products", s: "stores", l: "sales", n: "needs", r: "research", b: "brain", d: "distributors" }; let gAt = 0;
  addEventListener("keydown", e => {
    if (e.metaKey || e.ctrlKey || e.altKey || /input|select|textarea/i.test(document.activeElement.tagName)) return;
    if (e.key === "g") { gAt = Date.now(); return; }
    if (Date.now() - gAt < 1200 && map[e.key]) { gAt = 0; go(map[e.key]); return; }
    if (e.key === "?") { const o = $("#keys"); if (o) { o.remove(); return; }
      const k = document.createElement("div"); k.id = "keys"; k.className = "keys card"; k.setAttribute("role", "dialog"); k.setAttribute("aria-label", "Keyboard shortcuts");
      k.innerHTML = `<b>Keyboard</b>${[["Ctrl K or /", "Search and commands"], ["g h", "Home"], ["g p", "Products"], ["g s", "Stores"], ["g l", "Sales"], ["g n", "Needs you"], ["g r", "Research"], ["g b", "Brain"], ["?", "Show or hide this"]].map(([a, b]) => `<div><span class="kbd">${a}</span><span>${b}</span></div>`).join("")}`;
      document.body.append(k); k.onclick = () => k.remove(); }
    if (e.key === "Escape") { const o = $("#keys"); if (o) o.remove(); }
  });
})();
{ const lv = $("#live"); if (lv) { lv.setAttribute("role", "button"); lv.tabIndex = 0; lv.title = "Refresh now";
  const now = async () => { CACHE.clear(); await render({ quiet: true }); toast("Up to date"); };
  lv.onclick = now; lv.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); now(); } }; } }
/* live: sales and work arrive the moment they're booked (server-sent events) */
(() => { if (!window.EventSource) return; let es, retry = 2000, last = 0;
  let alerts = false; try { alerts = localStorage.getItem("hub_alerts") === "1"; } catch (e) {}
  const chime = () => { try { const a = new (window.AudioContext || window.webkitAudioContext)(), t = a.currentTime;
    [880, 1320].forEach((f, i) => { const o = a.createOscillator(), g = a.createGain(); o.frequency.value = f; o.type = "sine";
      g.gain.setValueAtTime(0.0001, t + i * .12); g.gain.exponentialRampToValueAtTime(0.12, t + i * .12 + .02); g.gain.exponentialRampToValueAtTime(0.0001, t + i * .12 + .35);
      o.connect(g).connect(a.destination); o.start(t + i * .12); o.stop(t + i * .12 + .4); }); } catch (e) {} };
  const refresh = () => { if (Date.now() - last < 8000) return; last = Date.now(); CACHE.clear(); render({ quiet: true, bg: true }); };
  const open = () => { es = new EventSource(BASE + "api/hub/stream");
    es.onopen = () => { retry = 2000; const t = $("#live-t"); if (t) t.textContent = "Live"; $("#live") && $("#live").classList.remove("off"); };
    es.addEventListener("sale", e => { const x = JSON.parse(e.data); if (x.practice && S.view === "real") return;
      const msg = `${x.practice ? "Practice sale" : "New sale"}: ${money(x.amount, 2)} · ${x.item} on ${x.store}`;
      toast(msg); if (alerts) { chime(); if (document.hidden && window.Notification && Notification.permission === "granted") try { new Notification("MIDAS", { body: msg }); } catch (er) {} }
      last = 0; refresh(); });
    es.addEventListener("work", e => { const x = JSON.parse(e.data);
      const sh = $("#sheet.on #sh-list"); if (sh && !(sh.parentNode._o || {}).who) sh.insertAdjacentHTML("afterbegin", `<div class="ev fresh ${x.level !== "info" ? "warn" : ""}"><i></i><span><b>${esc(x.who)}</b> <span class="muted">${esc(x.what)}</span></span><small>now</small></div>`);
      if (S.page === "overview") refresh(); });
    es.onerror = () => { es.close(); const t = $("#live-t"); if (t) t.textContent = "Reconnecting"; $("#live") && $("#live").classList.add("off");
      setTimeout(open, retry); retry = Math.min(retry * 2, 60000); };
  };
  open();
  // a console in the background doesn't hold a connection open; it reconnects (and catches up) when you come back
  document.addEventListener("visibilitychange", () => { if (document.hidden) { clearTimeout(S._esT); S._esT = setTimeout(() => { if (document.hidden && es) { es.close(); es = null; } }, 60000); }
    else if (!es || es.readyState === 2) { clearTimeout(S._esT); retry = 2000; open(); last = 0; refresh(); } });
  const b = $("#alerts"); if (b) { const paint = () => { b.classList.toggle("on", alerts); b.setAttribute("aria-pressed", alerts); b.title = alerts ? "Sale alerts on" : "Sale alerts off"; };
    paint(); b.onclick = () => { alerts = !alerts;
      try { localStorage.setItem("hub_alerts", alerts ? "1" : "0"); } catch (e) {} paint(); if (alerts) chime(); toast(alerts ? "Sale alerts on: a chime and a notification for every sale" : "Sale alerts off");
      if (alerts && window.Notification && Notification.permission === "default") try { Notification.requestPermission(); } catch (e) {} }; }
})();
syncControls();
const start = (location.hash || "").slice(1);
go(PAGES[start] ? start : "overview"); S._first = true;
side();
setInterval(() => { if (document.visibilityState === "visible" && !$("input:focus") && !$("#pal-bg.on")) { render({ quiet: true, bg: true }); side(); } }, 60000);
