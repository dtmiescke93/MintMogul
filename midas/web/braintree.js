// MIDAS Brain, tree view: a calm radial mind map with focus mode (one branch open at a time, camera glides to it). MIDAS in the middle; one branch per store, plus What's next and
// Suppliers; each branch fans out its own items with readable radial labels. Big branches start folded (tap to open),
// so it never turns into a hairball. Tap an item for its details. Wheel/pinch to zoom, drag to pan. SVG, no libraries.
const BR = { store: "#4E79A7", next: "#E15759", supply: "#76B7B2" };
const DOT = { core: "#0f7b5f", store: "#4E79A7", winner: "#59A14F", seller: "#B07AA1", next: "#E15759", company: "#FF9DA7",
  product: "#EDC948", distributor: "#76B7B2", category: "#9C9AB5" };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const KIND = { winner: "Selling now", seller: "Top seller", product: "Our product", next: "Next winner", company: "Growing company",
  distributor: "Distributor", category: "Category", store: "Store", core: "MIDAS" };

export function mount(stage, data, ui) {
  const byId = new Map(data.nodes.map(n => [n.id, n])), adj = new Map(data.nodes.map(n => [n.id, []]));
  data.links.forEach(l => { adj.get(l.source)?.push(l.target); adj.get(l.target)?.push(l.source); });
  const nb = id => (adj.get(id) || []).map(x => byId.get(x)).filter(Boolean);
  const order = { winner: 0, product: 1, seller: 2, next: 0, company: 1, distributor: 0, category: 1 };
  const sortK = (a, b) => (order[a.type] ?? 5) - (order[b.type] ?? 5) || (b.val || 0) - (a.val || 0);
  // branches
  const branches = data.nodes.filter(n => n.type === "store").map(s => ({ key: s.id, name: s.name, color: BR.store, node: s,
    items: nb(s.id).filter(x => ["winner", "seller", "product", "next"].includes(x.type)).sort(sortK) }));
  branches.push({ key: "next", name: "What's next", color: BR.next, items: data.nodes.filter(n => n.type === "next" || n.type === "company").sort(sortK) });
  branches.push({ key: "supply", name: "Suppliers", color: BR.supply, items: data.nodes.filter(n => n.type === "distributor").sort((a, b) => (b.val || 0) - (a.val || 0)) });
  const listedNowhere = data.nodes.filter(n => n.type === "product" && !nb(n.id).some(x => x.type === "store"));
  if (listedNowhere.length) branches.push({ key: "unlisted", name: "Not listed yet", color: "#EDC948", items: listedNowhere });
  const B = branches.filter(b => b.items.length || b.node);
  const open = new Set();               // focus mode: at most one branch open; start on the calm overview
  const SHOW = 10;
  let justOpened = null;
  const mix = b => { const m = {}; b.items.forEach(x => m[x.type] = (m[x.type] || 0) + 1); return m; };
  const LABEL = { winner: "selling", seller: "top sellers", product: "ours", next: "next", company: "growing", distributor: "suppliers" };
  const sub = b => { const m = mix(b); return Object.keys(m).sort((x, y) => m[y] - m[x]).slice(0, 2).map(k => `${m[k]} ${LABEL[k] || k}`).join(" · "); };
  // HUD: one calm line that explains what you're looking at
  if (getComputedStyle(stage).position === "static") stage.style.position = "relative";
  const hud = document.createElement("div"); hud.className = "bt-hud"; stage.appendChild(hud);
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;                      // items shown per open branch before "+N more"
  const more = new Set();

  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "btree"); svg.setAttribute("role", "img"); svg.setAttribute("aria-label", "MIDAS knowledge as a tree");
  stage.appendChild(svg);
  let view = { x: -600, y: -460, w: 1200, h: 920 }, sel = null;
  const setView = () => svg.setAttribute("viewBox", `${view.x} ${view.y} ${view.w} ${view.h}`);

  function layout() {
    const R1 = 170, R2 = 330, out = [];
    // each branch gets a sector sized by what it shows
    const shown = b => open.has(b.key) ? Math.min(b.items.length, more.has(b.key) ? 60 : SHOW) + (b.items.length > SHOW && !more.has(b.key) ? 1 : 0) : 0;
    const weights = B.map(b => Math.max(4.6, 1.4 + shown(b))), total = weights.reduce((a, b) => a + b, 0);
    let a0 = -Math.PI / 2 - (weights[0] / total) * Math.PI;
    B.forEach((b, k) => {
      const span = weights[k] / total * Math.PI * 2, mid = a0 + span / 2;
      b.a = mid; b.x = Math.cos(mid) * R1; b.y = Math.sin(mid) * R1; b.kids = [];
      const n = shown(b);
      if (n) {
        const list = b.items.slice(0, more.has(b.key) ? 60 : SHOW);
        const pad = Math.min(0.08, span * 0.08), s0 = a0 + pad, s1 = a0 + span - pad;
        const all = list.map(x => ({ node: x })); if (b.items.length > list.length) all.push({ more: b.items.length - list.length });
        all.forEach((c, i) => { const t = all.length === 1 ? mid : s0 + (s1 - s0) * (i / (all.length - 1));
          c.a = t; const r = R2 + (all.length > 14 ? (i % 2) * 70 : 0); c.x = Math.cos(t) * r; c.y = Math.sin(t) * r; b.kids.push(c); });
      }
      a0 += span; out.push(b);
    });
    return out;
  }

  function draw() {
    const L = layout(), parts = [];
    parts.push(`<defs><radialGradient id="bt-core"><stop offset="0" stop-color="#7fe0bb"/><stop offset=".55" stop-color="#0f7b5f"/><stop offset="1" stop-color="#0a4f3c"/></radialGradient>
      <filter id="bt-glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6"/></filter></defs>`);
    // guide rings
    parts.push(`<circle r="170" class="bt-ring"/>${open.size ? `<circle r="330" class="bt-ring"/>` : ""}`);
    for (const b of L) {
      const on = !sel || sel.branch === b.key;
      // trunk
      parts.push(`<path d="M0,0 Q${b.x * 0.45},${b.y * 0.45 + 0} ${b.x},${b.y}" class="bt-trunk" stroke="${b.color}" opacity="${on ? 0.8 : 0.15}"/>`);
      for (const c of b.kids) {
        const cx1 = Math.cos(b.a) * 250, cy1 = Math.sin(b.a) * 250, cx2 = Math.cos(c.a) * 250, cy2 = Math.sin(c.a) * 250;
        const hot = sel && c.node && sel.id === c.node.id;
        parts.push(`<path d="M${b.x},${b.y} C${cx1},${cy1} ${cx2},${cy2} ${c.x},${c.y}" class="bt-twig" stroke="${b.color}" opacity="${hot ? 1 : on ? 0.45 : 0.08}" stroke-width="${hot ? 2.2 : 1.2}"/>`);
      }
    }
    if (sel) { const from = L.flatMap(b => b.kids).find(c => c.node && c.node.id === sel.id);
      if (from) nb(sel.id).forEach(x => { const t = L.find(b => b.node && b.node.id === x.id && b.key !== sel.branch);
        if (t) parts.push(`<path d="M${from.x},${from.y} Q${(from.x + t.x) * 0.2},${(from.y + t.y) * 0.2} ${t.x},${t.y}" class="bt-cross"/>`); }); }
    for (const b of L) {
      const on = !sel || sel.branch === b.key || (sel && nb(sel.id).some(x => b.node && x.id === b.node.id));
      for (const c of b.kids) {
        const deg = c.a * 180 / Math.PI, left = Math.cos(c.a) < 0, rot = left ? deg + 180 : deg, anchor = left ? "end" : "start", dx = left ? -12 : 12;
        if (c.more) { parts.push(`<g class="bt-more${justOpened === b.key ? " bt-in" : ""}" data-more="${b.key}" transform="translate(${c.x},${c.y})" opacity="${on ? 1 : 0.2}"><circle r="9"/><text transform="rotate(${rot})" x="${dx}" dy="4" text-anchor="${anchor}">+${c.more} more</text></g>`); continue; }
        const n = c.node, hot = sel && sel.id === n.id, multi = n.type === "winner" ? nb(n.id).filter(x => x.type === "store").length : 0;
        const name = n.name.length > 30 ? n.name.slice(0, 29) + "…" : n.name;
        const ent = justOpened === b.key ? ` bt-in" style="--d:${(b.kids.indexOf(c) * 28)}ms` : "";
        parts.push(`<g class="bt-leaf${hot ? " hot" : ""}${ent}" data-id="${esc(n.id)}" data-b="${b.key}" transform="translate(${c.x},${c.y})" opacity="${on ? 1 : 0.18}" tabindex="0" role="button" aria-label="${esc(KIND[n.type] || n.type)}: ${esc(n.name)}">
          <circle r="${hot ? 8 : 6}" fill="${DOT[n.type] || "#888"}"/>
          <text transform="rotate(${rot})" x="${dx}" dy="4" text-anchor="${anchor}">${esc(name)}${multi > 1 ? ` <tspan class="bt-badge">· ${multi} stores</tspan>` : ""}</text></g>`);
      }
      const cnt = b.items.length, isOpen = open.has(b.key), m = mix(b);
      let ring = "", acc = 0; const C = 2 * Math.PI * 27;
      Object.keys(m).forEach(k => { const f = m[k] / Math.max(1, cnt); ring += `<circle r="27" class="bt-mix" stroke="${DOT[k] || "#888"}" stroke-dasharray="${Math.max(0, f * C - 2)} ${C}" stroke-dashoffset="${-acc * C}" transform="rotate(-90)"/>`; acc += f; });
      parts.push(`<g class="bt-branch${isOpen ? " open" : ""}" data-branch="${b.key}" transform="translate(${b.x},${b.y})" opacity="${on ? 1 : 0.25}" tabindex="0" role="button" aria-expanded="${isOpen}" aria-label="${esc(b.name)}, ${cnt} items">
        <circle r="34" fill="${b.color}" opacity="${isOpen ? .35 : .16}" filter="url(#bt-glow)"/><circle r="22" class="bt-bnode" stroke="${b.color}"/>
        ${ring}<text class="bt-bcount" dy="5">${cnt}</text>
        <text class="bt-bname" y="${(b.y < 0) !== isOpen ? -46 : 56}">${esc(b.name)}</text>
        ${!open.size ? `<text class="bt-bsub" y="${b.y < 0 ? -28 : 74}">${esc(sub(b))}</text>` : ""}</g>`);
    }
    parts.push(`<g class="bt-core" data-core="1"><circle r="58" fill="#0f7b5f" opacity=".25" filter="url(#bt-glow)"/><circle r="40" fill="url(#bt-core)"/><text dy="6">MIDAS</text></g>`);
    svg.innerHTML = parts.join("");
    svg.querySelectorAll(".bt-branch").forEach(g => { const go = e => { e.stopPropagation(); focus(open.has(g.dataset.branch) ? null : g.dataset.branch); };
      g.onclick = go; g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(e); } }; });
    justOpened = null; hudText();
    svg.querySelectorAll(".bt-more").forEach(g => g.onclick = e => { e.stopPropagation(); more.add(g.dataset.more); draw(); });
    svg.querySelectorAll(".bt-leaf").forEach(g => { const go = e => { e.stopPropagation(); pick(g.dataset.id, g.dataset.b); };
      g.onclick = go; g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(e); } }; });
  }
  function focus(k, keepSel) {
    open.clear(); more.clear(); if (k) { open.add(k); justOpened = k; }
    if (!keepSel) { sel = null; ui && ui.onSelect && ui.onSelect(null); }
    draw(); k ? frame(k) : fit(true);
  }
  function hudText() {
    const b = B.find(b => open.has(b.key));
    if (!b) { const st = B.filter(b => b.node), all = st.reduce((a, b) => a + b.items.length, 0);
      hud.innerHTML = `<b>${st.length} stores</b> · ${all} things tracked · tap a circle to open it`; return; }
    const top = b.items[0];
    hud.innerHTML = `<button class="bt-back" aria-label="Back to overview">‹ All</button><b>${esc(b.name)}</b> · ${esc(sub(b))}${top ? ` · top: <i>${esc(top.name)}</i>` : ""}`;
    hud.querySelector(".bt-back").onclick = () => focus(null);
  }
  // camera: glide the view to what matters
  function glide(t) {
    if (reduce) { view = t; setView(); return; }
    const f = { ...view }, t0 = performance.now(), D = 520;
    const step = now => { const p = Math.min(1, (now - t0) / D), e = 1 - Math.pow(1 - p, 3);
      view = { x: f.x + (t.x - f.x) * e, y: f.y + (t.y - f.y) * e, w: f.w + (t.w - f.w) * e, h: f.h + (t.h - f.h) * e }; setView(); if (p < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }
  function frame(k) {
    const b = layout().find(b => b.key === k); if (!b) return;
    const narrow = stage.getBoundingClientRect().width < 600, xs = narrow ? [b.x] : [0, b.x], ys = narrow ? [b.y] : [0, b.y];
    b.kids.forEach(c => { const L2 = narrow ? 150 : 230; xs.push(c.x + Math.cos(c.a) * L2); ys.push(c.y + Math.sin(c.a) * L2); xs.push(c.x); ys.push(c.y); });
    const r = stage.getBoundingClientRect(), ar = r.width / Math.max(1, r.height);
    let x0 = Math.min(...xs) - 50, x1 = Math.max(...xs) + 50, y0 = Math.min(...ys) - 80, y1 = Math.max(...ys) + 90;
    let w = x1 - x0, h = y1 - y0; if (w / h < ar) { const nw = h * ar; x0 -= (nw - w) / 2; w = nw; } else { const nh = w / ar; y0 -= (nh - h) / 2; h = nh; }
    glide({ x: x0, y: y0, w, h });
  }
  function pick(id, branch) {
    const n = byId.get(id); if (!n) return;
    if (!branch) { const b = B.find(b => b.items.some(x => x.id === id) || (b.node && b.node.id === id)); branch = b && b.key;
      if (b && !open.has(b.key)) { open.clear(); open.add(b.key); justOpened = b.key; sel = { id, branch }; if (b.items.indexOf(n) >= SHOW) more.add(b.key); draw(); frame(b.key); ui && ui.onSelect && ui.onSelect({ ...n, neighbors: nb(id) }); return; }
      if (b && b.items.indexOf(n) >= SHOW) more.add(b.key); }
    sel = { id, branch }; draw();
    ui && ui.onSelect && ui.onSelect({ ...n, neighbors: nb(id) });
  }

  // pan + zoom
  let drag = null; const pts = new Map();
  const toV = (px, py) => { const r = svg.getBoundingClientRect(); return [view.x + px / r.width * view.w, view.y + py / r.height * view.h]; };
  svg.addEventListener("pointerdown", e => { pts.set(e.pointerId, [e.clientX, e.clientY]); if (pts.size === 1) drag = { x: e.clientX, y: e.clientY, v: { ...view }, moved: false }; });
  svg.addEventListener("pointermove", e => {
    if (pts.size === 2 && pts.has(e.pointerId)) { const [a, b] = [...pts.values()], d0 = Math.hypot(a[0] - b[0], a[1] - b[1]); pts.set(e.pointerId, [e.clientX, e.clientY]);
      const [c, d] = [...pts.values()], d1 = Math.hypot(c[0] - d[0], c[1] - d[1]); zoom(d0 / (d1 || d0), (c[0] + d[0]) / 2, (c[1] + d[1]) / 2); return; }
    if (!drag) return; const r = svg.getBoundingClientRect(), dx = (e.clientX - drag.x) / r.width * view.w, dy = (e.clientY - drag.y) / r.height * view.h;
    if (Math.abs(e.clientX - drag.x) + Math.abs(e.clientY - drag.y) > 4) { drag.moved = true; svg.setPointerCapture(e.pointerId); }
    if (drag.moved) { view.x = drag.v.x - dx; view.y = drag.v.y - dy; setView(); } });
  svg.addEventListener("pointerup", e => { pts.delete(e.pointerId); if (drag && !drag.moved && e.target === svg) { sel = null; ui && ui.onSelect && ui.onSelect(null); draw(); } drag = null; });
  function zoom(f, cx, cy) { const r = svg.getBoundingClientRect(), [vx, vy] = toV(cx - r.left, cy - r.top), w = Math.max(300, Math.min(3200, view.w * f)), h = w * view.h / view.w;
    view.x = vx - (vx - view.x) * w / view.w; view.y = vy - (vy - view.y) * h / view.h; view.w = w; view.h = h; setView(); }
  svg.addEventListener("wheel", e => { e.preventDefault(); zoom(Math.exp(e.deltaY * 0.0012), e.clientX, e.clientY); }, { passive: false });
  function fit(animate) { const r = stage.getBoundingClientRect(), ar = r.width / Math.max(1, r.height), H = 0, Wd = ar < 0.8 ? 540 : Math.max(640 * ar, 820);
    const t = { x: -Wd / 2, y: -Wd / ar / 2, w: Wd, h: Wd / ar }; animate ? glide(t) : (view = t, setView()); }
  new ResizeObserver(() => { const k = [...open][0]; k ? frame(k) : fit(); }).observe(stage); fit(); draw();
  stage.addEventListener("keydown", e => { const i = B.findIndex(b => open.has(b.key));
    if (e.key === "Escape") { e.preventDefault(); focus(null); }
    else if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); const n = B.length, j = i < 0 ? 0 : (i + (e.key === "ArrowRight" ? 1 : n - 1)) % n; focus(B[j].key); stage.querySelector(`.bt-branch[data-branch="${B[j].key}"]`)?.focus(); } });

  return {
    select: id => pick(id),
    find: q => { q = q.trim().toLowerCase(); if (!q) { sel = null; draw(); return false; } const n = data.nodes.find(n => n.type !== "core" && n.name.toLowerCase().includes(q));
      if (!n) return false; if (n.type === "store") { focus(n.id); ui && ui.onSelect && ui.onSelect({ ...n, neighbors: nb(n.id) }); } else pick(n.id); return true; },
    filter: () => {},
    reset: () => focus(null),
    dispose: () => { svg.remove(); hud.remove(); },
  };
}
