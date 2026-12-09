// MIDAS Brain, map view: a crisp 2D knowledge graph in the style of graphify's graph.html (force-directed, dots sized
// by connections, coloured by kind, thin curved links, labels on the important nodes, hover tooltips, tap to focus
// on a node and its neighbours). Plain canvas, no libraries. Wheel/pinch to zoom, drag the background to pan, drag
// a node to move it.
export const COLORS = { core: "#F2C14E", store: "#4E79A7", winner: "#59A14F", seller: "#B07AA1", next: "#E15759",
  company: "#FF9DA7", product: "#EDC948", distributor: "#76B7B2", category: "#9C9AB5" };

export function mount(stage, data, ui) {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const cv = document.createElement("canvas"); cv.className = "brain2d"; stage.appendChild(cv);
  const ctx = cv.getContext("2d");
  const tip = document.createElement("div"); tip.className = "brain-tip"; stage.appendChild(tip);
  const N = data.nodes.map((n, i) => ({ ...n, i, x: 30 * Math.sqrt(i) * Math.cos(i * 2.4), y: 30 * Math.sqrt(i) * Math.sin(i * 2.4), vx: 0, vy: 0 }));
  const idx = new Map(N.map(n => [n.id, n]));
  const E = data.links.map(l => [idx.get(l.source), idx.get(l.target), l.kind]).filter(e => e[0] && e[1]);
  const deg = new Map(); E.forEach(([a, b]) => { deg.set(a, (deg.get(a) || 0) + 1); deg.set(b, (deg.get(b) || 0) + 1); });
  const maxDeg = Math.max(1, ...N.map(n => deg.get(n) || 0));
  N.forEach(n => { const d = deg.get(n) || 0; n.r = n.type === "core" ? 22 : n.type === "store" ? 15 : 4.5 + 13 * Math.sqrt(d / maxDeg);
    n.label = n.type !== "category" && n.type !== "distributor" || d >= Math.max(3, maxDeg * 0.12); });
  const adj = new Map(N.map(n => [n, new Set()])); E.forEach(([a, b]) => { adj.get(a).add(b); adj.get(b).add(a); });
  const core = N.find(n => n.type === "core"); if (core) { core.x = 0; core.y = 0; }
  // neighbourhoods (like graphify's communities): one per store, one for what's next, one for suppliers
  const stores = N.filter(n => n.type === "store");
  const GROUPS = [...stores.map(n => ({ key: n.id, name: n.name, color: "#4E79A7" })),
    { key: "next", name: "What's next", color: "#E15759" }, { key: "supply", name: "Suppliers", color: "#76B7B2" }];
  const RING = 330;
  GROUPS.forEach((g, k) => { const a = -Math.PI / 2 + k / GROUPS.length * Math.PI * 2; g.ax = Math.cos(a) * RING * (g.key === "supply" ? 1.15 : 1); g.ay = Math.sin(a) * RING * 0.8; });
  const G = new Map(GROUPS.map(g => [g.key, g]));
  N.forEach(n => {
    if (n.type === "core") return;
    if (n.type === "store") n.g = n.id;
    else if (n.type === "next" || n.type === "company") n.g = "next";
    else if (n.type === "distributor" || n.type === "category") n.g = "supply";
    else { const st = [...(adj.get(n) || [])].filter(m => m.type === "store"); n.g = st.length === 1 ? st[0].id : st.length ? null : "next"; }
    const g = G.get(n.g); if (g) { n.x = g.ax + (Math.random() - 0.5) * 120; n.y = g.ay + (Math.random() - 0.5) * 120; }
  });

  // ---- force layout (forceAtlas2-like: degree-weighted repulsion, springs, light gravity, no overlap)
  let alpha = 1, hidden = new Set();
  function tick() {
    const vis = N.filter(n => !hidden.has(n.type));
    for (let i = 0; i < vis.length; i++) { const a = vis[i];
      for (let j = i + 1; j < vis.length; j++) { const b = vis[j]; let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy + 0.01;
        const min = a.r + b.r + (a.g && a.g === b.g ? 26 : 12); const ka = (deg.get(a) || 1) + 1, kb = (deg.get(b) || 1) + 1;
        let f = 140 * ka * kb / d2; if (d2 < min * min) f += (min - Math.sqrt(d2)) * 0.5;
        const d = Math.sqrt(d2); dx /= d; dy /= d; a.vx += dx * f / ka; a.vy += dy * f / ka; b.vx -= dx * f / kb; b.vy -= dy * f / kb; } }
    for (const [a, b] of E) { if (hidden.has(a.type) || hidden.has(b.type)) continue;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, rest = (a.type === "store" || b.type === "store" ? 70 : 95) + a.r + b.r, k = (d - rest) * 0.035;
      a.vx += dx / d * k; a.vy += dy / d * k; b.vx -= dx / d * k; b.vy -= dy / d * k; }
    for (const n of vis) { if (n === core || n === dragN) { n.vx = n.vy = 0; continue; }
      const g = G.get(n.g);
      if (g) { const k = n.type === "store" ? 0.08 : 0.022; n.vx += (g.ax - n.x) * k; n.vy += (g.ay - n.y) * k; }
      else { n.vx -= n.x * 0.003; n.vy -= n.y * 0.003; }
      n.vx *= 0.6; n.vy *= 0.6;
      const sp = Math.hypot(n.vx, n.vy), cap = 30 * alpha + 2; if (sp > cap) { n.vx *= cap / sp; n.vy *= cap / sp; }
      n.x += n.vx * alpha; n.y += n.vy * alpha; }
    alpha = Math.max(0, alpha - 0.008);
  }
  if (reduce) { while (alpha > 0) tick(); }

  // ---- view
  let W = 0, H = 0, dpr = 1, scale = 1, ox = 0, oy = 0, hover = null, sel = null, dragN = null, pan = null, moved = false, fitted = false;
  function size() { const r = stage.getBoundingClientRect(); W = r.width; H = r.height; dpr = Math.min(2, devicePixelRatio || 1);
    cv.width = W * dpr; cv.height = H * dpr; cv.style.width = W + "px"; cv.style.height = H + "px"; draw(); }
  function fit(anim) {
    const vis = N.filter(n => !hidden.has(n.type)); if (!vis.length) return;
    const xs = vis.map(n => n.x), ys = vis.map(n => n.y), minX = Math.min(...xs) - 60, maxX = Math.max(...xs) + 60, minY = Math.min(...ys) - 40, maxY = Math.max(...ys) + 40;
    const s = Math.min(W / (maxX - minX), H / (maxY - minY), 1.6), tx = W / 2 - (minX + maxX) / 2 * s, ty = H / 2 - (minY + maxY) / 2 * s;
    if (!anim || reduce) { scale = s; ox = tx; oy = ty; return draw(); }
    const s0 = scale, x0 = ox, y0 = oy, t0 = performance.now();
    const step = t => { const k = Math.min(1, (t - t0) / 600), e = 1 - Math.pow(1 - k, 3); scale = s0 + (s - s0) * e; ox = x0 + (tx - x0) * e; oy = y0 + (ty - y0) * e; draw(); if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  }
  const toScreen = n => [n.x * scale + ox, n.y * scale + oy];
  const at = (px, py) => { let best = null, bd = 1e9; for (const n of N) { if (hidden.has(n.type)) continue; const [x, y] = toScreen(n), d = Math.hypot(x - px, y - py);
    if (d < Math.max(8, n.r * scale + 4) && d < bd) { bd = d; best = n; } } return best; };

  function draw() {
    const dark = true, focus = sel || hover, near = focus ? new Set([focus, ...adj.get(focus)]) : null;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    // neighbourhood hulls with their names (graphify-style communities)
    for (const g of GROUPS) {
      const pts = N.filter(n => n.g === g.key && !hidden.has(n.type)).map(toScreen); if (pts.length < 3) continue;
      const h = hull(pts), cx = pts.reduce((a, p) => a + p[0], 0) / pts.length, cy = pts.reduce((a, p) => a + p[1], 0) / pts.length;
      const pad = 26 * Math.min(1.3, Math.max(0.6, scale)), ex = h.map(([x, y]) => { const dx = x - cx, dy = y - cy, d = Math.hypot(dx, dy) || 1; return [x + dx / d * pad, y + dy / d * pad]; });
      const dim = near && !N.some(n => n.g === g.key && near.has(n));
      ctx.beginPath(); ex.forEach(([x, y], i) => { const [px, py] = ex[(i + ex.length - 1) % ex.length], mx = (px + x) / 2, my = (py + y) / 2; i ? ctx.quadraticCurveTo(px, py, mx, my) : ctx.moveTo(mx, my); });
      const [lx, ly] = ex[ex.length - 1], [fx, fy] = ex[0]; ctx.quadraticCurveTo(lx, ly, (lx + fx) / 2, (ly + fy) / 2); ctx.closePath();
      ctx.fillStyle = g.color + (dim ? "05" : "12"); ctx.fill(); ctx.strokeStyle = g.color + (dim ? "15" : "55"); ctx.lineWidth = 1.2; ctx.setLineDash([5, 5]); ctx.stroke(); ctx.setLineDash([]);
      const top = ex.reduce((a, p) => p[1] < a[1] ? p : a, ex[0]);
      ctx.font = "700 12px Unbounded, Manrope, system-ui, sans-serif"; ctx.textAlign = "center"; ctx.fillStyle = g.color + (dim ? "44" : "ee");
      ctx.fillText(g.name, Math.max(50, Math.min(W - 50, cx)), Math.max(14, top[1] - 10)); ctx.textAlign = "start";
    }
    // links: thin, slightly curved, coloured by the source
    for (const [a, b] of E) { if (hidden.has(a.type) || hidden.has(b.type)) continue;
      const on = !near || (near.has(a) && near.has(b) && (a === focus || b === focus));
      const [x1, y1] = toScreen(a), [x2, y2] = toScreen(b), mx = (x1 + x2) / 2 + (y2 - y1) * 0.12, my = (y1 + y2) / 2 - (x2 - x1) * 0.12;
      ctx.strokeStyle = (COLORS[a.type === "core" ? b.type : a.type] || "#888") + (on ? (near ? "dd" : "3a") : "0c");
      ctx.lineWidth = on && near ? 1.8 : 1; ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(mx, my, x2, y2); ctx.stroke(); }
    // nodes
    for (const n of N) { if (hidden.has(n.type)) continue;
      const [x, y] = toScreen(n), r = Math.max(2.5, n.r * Math.min(1.4, Math.max(0.55, scale))), on = !near || near.has(n), c = COLORS[n.type] || "#888";
      ctx.globalAlpha = on ? 1 : 0.18;
      if (n.type === "core" || n.type === "store" || n === sel || n === hover) { const gl = ctx.createRadialGradient(x, y, r * 0.6, x, y, r * 2.4);
        gl.addColorStop(0, c + "55"); gl.addColorStop(1, c + "00"); ctx.fillStyle = gl; ctx.beginPath(); ctx.arc(x, y, r * 2.4, 0, Math.PI * 2); ctx.fill(); }
      ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fillStyle = n === sel ? "#ffffff" : c; ctx.fill();
      ctx.lineWidth = n === sel || n === hover ? 3 : 1.4; ctx.strokeStyle = n === sel ? c : "rgba(255,255,255,.7)"; ctx.stroke();
      ctx.globalAlpha = 1; }
    // labels: important nodes always, neighbours of the focus, everything when zoomed in; no overlaps
    const boxes = [], order = N.filter(n => !hidden.has(n.type)).sort((a, b) => (b === focus) - (a === focus) || b.r - a.r);
    ctx.textBaseline = "middle";
    for (const n of order) {
      const show = n === focus || (near ? near.has(n) : n.label || scale > 1.25); if (!show) continue;
      const [x, y] = toScreen(n), r = n.r * Math.min(1.4, Math.max(0.55, scale)), big = n.type === "core" || n.type === "store";
      ctx.font = `${big ? 700 : 600} ${big ? 13 : 11.5}px Manrope, system-ui, sans-serif`;
      const t = n.name.length > 34 ? n.name.slice(0, 33) + "…" : n.name, w = ctx.measureText(t).width, bx = x - w / 2, by = y + r + 5;
      const box = [bx - 3, by - 1, w + 6, 16]; if (n !== focus && boxes.some(b => b[0] < box[0] + box[2] && box[0] < b[0] + b[2] && b[1] < box[1] + box[3] && box[1] < b[1] + b[3])) continue;
      boxes.push(box); ctx.globalAlpha = near && !near.has(n) ? 0.25 : 1;
      ctx.lineJoin = "round"; ctx.lineWidth = 4; ctx.strokeStyle = "rgba(12,15,42,.9)"; ctx.strokeText(t, bx, by + 7);
      ctx.fillStyle = big ? (n.type === "core" ? "#FFDC7A" : "#BFD7F2") : "#E9ECFF"; ctx.fillText(t, bx, by + 7); ctx.globalAlpha = 1;
    }
  }

  // ---- interaction
  let raf = 0, alive = true;
  function loop() { if (!stage.isConnected) { alive = false; return; } if (alpha > 0) { tick(); tick(); if (!fitted || alpha > 0.4) fit(false); draw(); }
    if (alpha > 0 && alive) raf = requestAnimationFrame(loop); else if (!fitted) { fitted = true; fit(true); } }
  const pts = new Map();
  cv.addEventListener("pointerdown", e => { cv.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.offsetX, e.offsetY]); moved = false;
    const n = at(e.offsetX, e.offsetY); if (n) dragN = n; else pan = [e.offsetX, e.offsetY, ox, oy]; });
  cv.addEventListener("pointermove", e => {
    const prev = pts.get(e.pointerId);
    if (pts.size === 2 && prev) {           // pinch zoom
      const [a, b] = [...pts.values()], d0 = Math.hypot(a[0] - b[0], a[1] - b[1]); pts.set(e.pointerId, [e.offsetX, e.offsetY]);
      const [c, d] = [...pts.values()], d1 = Math.hypot(c[0] - d[0], c[1] - d[1]); zoomAt((c[0] + d[0]) / 2, (c[1] + d[1]) / 2, d1 / (d0 || d1)); return; }
    if (prev) pts.set(e.pointerId, [e.offsetX, e.offsetY]);
    if (dragN) { moved = true; dragN.x = (e.offsetX - ox) / scale; dragN.y = (e.offsetY - oy) / scale; alpha = Math.max(alpha, 0.12); if (!raf || alpha) { cancelAnimationFrame(raf); raf = requestAnimationFrame(loop); } draw(); return; }
    if (pan) { if (Math.hypot(e.offsetX - pan[0], e.offsetY - pan[1]) > 3) moved = true; ox = pan[2] + e.offsetX - pan[0]; oy = pan[3] + e.offsetY - pan[1]; draw(); return; }
    const n = at(e.offsetX, e.offsetY); cv.style.cursor = n ? "pointer" : "grab";
    if (n !== hover) { hover = n; draw(); }
    if (n) { tip.innerHTML = `<b>${esc(n.name)}</b><span>${esc(n.info || n.type)}</span>`; tip.style.opacity = 1;
      tip.style.left = Math.min(W - 260, e.offsetX + 14) + "px"; tip.style.top = (e.offsetY + 14) + "px"; } else tip.style.opacity = 0;
  });
  cv.addEventListener("pointerup", e => { pts.delete(e.pointerId); const n = at(e.offsetX, e.offsetY);
    if (!moved) select(n); dragN = null; pan = null; });
  cv.addEventListener("pointerleave", () => { hover = null; tip.style.opacity = 0; draw(); });
  function zoomAt(px, py, f) { const s = Math.max(0.15, Math.min(5, scale * f)); ox = px - (px - ox) * s / scale; oy = py - (py - oy) * s / scale; scale = s; draw(); }
  cv.addEventListener("wheel", e => { e.preventDefault(); zoomAt(e.offsetX, e.offsetY, Math.exp(-e.deltaY * 0.0015)); }, { passive: false });
  function select(n, center) {
    sel = n || null; draw();
    ui && ui.onSelect && ui.onSelect(sel ? { ...sel, neighbors: [...adj.get(sel)] } : null);
    if (sel && center) { const tx = W / 2 - sel.x * Math.max(scale, 1.2), ty = H / 2 - sel.y * Math.max(scale, 1.2), s1 = Math.max(scale, 1.2);
      const s0 = scale, x0 = ox, y0 = oy, t0 = performance.now();
      const step = t => { const k = Math.min(1, (t - t0) / 500), e = 1 - Math.pow(1 - k, 3); scale = s0 + (s1 - s0) * e; ox = x0 + (tx - x0) * e; oy = y0 + (ty - y0) * e; draw(); if (k < 1) requestAnimationFrame(step); };
      requestAnimationFrame(step); }
  }
  const ro = new ResizeObserver(() => { size(); if (fitted) fit(false); }); ro.observe(stage); size();
  raf = requestAnimationFrame(loop);
  return {
    select: id => select(idx.get(id), true),
    find: q => { q = q.trim().toLowerCase(); if (!q) { select(null); return false; } const n = N.find(n => !hidden.has(n.type) && n.name.toLowerCase().includes(q)); select(n, true); return !!n; },
    filter: types => { hidden = new Set(Object.keys(COLORS).filter(t => !types.has(t))); if (sel && hidden.has(sel.type)) select(null); alpha = Math.max(alpha, 0.3); cancelAnimationFrame(raf); fitted = false; raf = requestAnimationFrame(loop); },
    reset: () => { select(null); fit(true); },
    dispose: () => { alive = false; cancelAnimationFrame(raf); ro.disconnect(); },
  };
}
function hull(p) {            // monotone chain convex hull
  const pts = p.map(q => [q[0], q[1]]).sort((a, b) => a[0] - b[0] || a[1] - b[1]); if (pts.length < 3) return pts;
  const cr = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]), lo = [], up = [];
  for (const q of pts) { while (lo.length >= 2 && cr(lo[lo.length - 2], lo[lo.length - 1], q) <= 0) lo.pop(); lo.push(q); }
  for (const q of pts.slice().reverse()) { while (up.length >= 2 && cr(up[up.length - 2], up[up.length - 1], q) <= 0) up.pop(); up.push(q); }
  return lo.slice(0, -1).concat(up.slice(0, -1));
}
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
