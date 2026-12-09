// MIDAS Brain, tree view: a clean radial mind map. MIDAS in the middle; one branch per store, plus What's next and
// Suppliers; each branch fans out its own items with readable radial labels. Big branches start folded (tap to open),
// so it never turns into a hairball. Tap an item for its details. Wheel/pinch to zoom, drag to pan. SVG, no libraries.
const BR = { store: "#4E79A7", next: "#E15759", supply: "#76B7B2" };
const DOT = { core: "#F2C14E", store: "#4E79A7", winner: "#59A14F", seller: "#B07AA1", next: "#E15759", company: "#FF9DA7",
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
  const open = new Set(B.filter(b => b.items.length <= 10).map(b => b.key));
  const SHOW = 12;                      // items shown per open branch before "+N more"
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
    parts.push(`<defs><radialGradient id="bt-core"><stop offset="0" stop-color="#fff3c4"/><stop offset=".55" stop-color="#F2C14E"/><stop offset="1" stop-color="#b8820f"/></radialGradient>
      <filter id="bt-glow" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="6"/></filter></defs>`);
    // guide rings
    parts.push(`<circle r="170" class="bt-ring"/><circle r="330" class="bt-ring"/>`);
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
    for (const b of L) {
      const on = !sel || sel.branch === b.key;
      for (const c of b.kids) {
        const deg = c.a * 180 / Math.PI, left = Math.cos(c.a) < 0, rot = left ? deg + 180 : deg, anchor = left ? "end" : "start", dx = left ? -12 : 12;
        if (c.more) { parts.push(`<g class="bt-more" data-more="${b.key}" transform="translate(${c.x},${c.y})" opacity="${on ? 1 : 0.2}"><circle r="9"/><text transform="rotate(${rot})" x="${dx}" dy="4" text-anchor="${anchor}">+${c.more} more</text></g>`); continue; }
        const n = c.node, hot = sel && sel.id === n.id, multi = n.type === "winner" ? nb(n.id).filter(x => x.type === "store").length : 0;
        const name = n.name.length > 30 ? n.name.slice(0, 29) + "…" : n.name;
        parts.push(`<g class="bt-leaf${hot ? " hot" : ""}" data-id="${esc(n.id)}" data-b="${b.key}" transform="translate(${c.x},${c.y})" opacity="${on ? 1 : 0.18}" tabindex="0" role="button" aria-label="${esc(KIND[n.type] || n.type)}: ${esc(n.name)}">
          <circle r="${hot ? 8 : 6}" fill="${DOT[n.type] || "#888"}"/>
          <text transform="rotate(${rot})" x="${dx}" dy="4" text-anchor="${anchor}">${esc(name)}${multi > 1 ? ` <tspan class="bt-badge">· ${multi} stores</tspan>` : ""}</text></g>`);
      }
      const cnt = b.items.length, isOpen = open.has(b.key);
      parts.push(`<g class="bt-branch${isOpen ? " open" : ""}" data-branch="${b.key}" transform="translate(${b.x},${b.y})" opacity="${on ? 1 : 0.25}" tabindex="0" role="button" aria-expanded="${isOpen}" aria-label="${esc(b.name)}, ${cnt} items">
        <circle r="30" fill="${b.color}" opacity=".18" filter="url(#bt-glow)"/><circle r="22" class="bt-bnode" stroke="${b.color}"/>
        <text class="bt-bcount" dy="5">${cnt}</text>
        <text class="bt-bname" y="${b.y < 0 ? -36 : 48}">${esc(b.name)}</text>
        ${cnt && !isOpen ? `<circle r="28" class="bt-folded" stroke="${b.color}"/>` : ""}</g>`);
    }
    parts.push(`<g class="bt-core" data-core="1"><circle r="58" fill="#F2C14E" opacity=".25" filter="url(#bt-glow)"/><circle r="40" fill="url(#bt-core)"/><text dy="6">MIDAS</text></g>`);
    svg.innerHTML = parts.join("");
    svg.querySelectorAll(".bt-branch").forEach(g => g.onclick = e => { e.stopPropagation(); const k = g.dataset.branch; open.has(k) ? open.delete(k) : open.add(k); more.delete(k); sel = null; ui && ui.onSelect && ui.onSelect(null); draw(); });
    svg.querySelectorAll(".bt-more").forEach(g => g.onclick = e => { e.stopPropagation(); more.add(g.dataset.more); draw(); });
    svg.querySelectorAll(".bt-leaf").forEach(g => { const go = e => { e.stopPropagation(); pick(g.dataset.id, g.dataset.b); };
      g.onclick = go; g.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(e); } }; });
  }
  function pick(id, branch) {
    const n = byId.get(id); if (!n) return;
    if (!branch) { const b = B.find(b => b.items.some(x => x.id === id) || (b.node && b.node.id === id)); branch = b && b.key;
      if (b && !open.has(b.key)) open.add(b.key); if (b && b.items.indexOf(n) >= SHOW) more.add(b.key); }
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
  function fit() { const r = stage.getBoundingClientRect(), ar = r.width / Math.max(1, r.height), H = ar < 0.8 ? 760 / ar * 0.62 : 980, Wd = ar < 0.8 ? 840 : Math.max(H * ar, 1060);
    view = { x: -Wd / 2, y: -Wd / ar / 2, w: Wd, h: Wd / ar }; setView(); }
  new ResizeObserver(fit).observe(stage); fit(); draw();

  return {
    select: id => pick(id),
    find: q => { q = q.trim().toLowerCase(); if (!q) { sel = null; draw(); return false; } const n = data.nodes.find(n => n.type !== "core" && n.name.toLowerCase().includes(q));
      if (!n) return false; if (n.type === "store") { open.add(n.id); sel = { id: n.id, branch: n.id }; draw(); ui && ui.onSelect && ui.onSelect({ ...n, neighbors: nb(n.id) }); } else pick(n.id); return true; },
    filter: () => {},
    reset: () => { sel = null; fit(); draw(); ui && ui.onSelect && ui.onSelect(null); },
    dispose: () => svg.remove(),
  };
}
