/* MIDAS hologram: a 3D holographic globe of points with every store orbiting as a node (size = revenue, or listings
   when there's no revenue yet; colour = status). Drag to turn it, tap a store to open its stats. Plain canvas, no
   libraries; pauses when off screen or the tab is hidden; a still frame for reduced motion. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

  function webgl() { try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (e) { return false; } }
  function mount(canvas, stores, onPick) {
    if (!canvas || canvas._holo) return;
    canvas._holo = true;
    if (webgl() && !window.HOLO_2D) {
      const fallback = () => { if (!canvas.isConnected) return; window.HOLO_2D = true;
        const fresh = canvas.cloneNode(false); canvas.replaceWith(fresh); fresh.parentElement.querySelectorAll(".holo-labels").forEach(x => x.remove()); mount2d(fresh, stores, onPick); };
      import(new URL("holo3d.js", document.baseURI).href).then(m => { if (canvas.isConnected) m.mount(canvas, stores, onPick, fallback); }).catch(fallback);
      return;
    }
    canvas._holo = false; mount2d(canvas, stores, onPick);
  }
  function mount2d(canvas, stores, onPick) {
    if (!canvas || canvas._holo) return;
    const ctx = canvas.getContext("2d"), dpr = Math.min(2, devicePixelRatio || 1);
    let W = 0, H = 0, R = 0, rotY = 0.6, rotX = -0.35, vy = reduce ? 0 : 0.0035, drag = null, hover = -1, raf = 0, visible = true;
    // Fibonacci sphere of points
    const N = 420, pts = [];
    for (let i = 0; i < N; i++) { const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), t = i * 2.399963; pts.push([Math.cos(t) * r, y, Math.sin(t) * r]); }
    const maxV = Math.max(1, ...stores.map(s => s.revenue || 0)), maxL = Math.max(1, ...stores.map(s => s.listings || 0));
    const nodes = stores.map((s, i) => {
      const a = i / stores.length * Math.PI * 2, tilt = (i % 3 - 1) * 0.42;
      const weight = s.revenue ? 0.45 + 0.55 * s.revenue / maxV : 0.25 + 0.35 * (s.listings || 0) / maxL;
      return { s, a, tilt, orbit: 1.42 + (i % 2) * 0.22, size: 5 + weight * 9, live: /live|connected|selling/i.test(s.status), wait: /waiting|ready|draft|no books/i.test(s.status) };
    });
    function size() {
      const r = canvas.getBoundingClientRect(); W = r.width; H = r.height; R = Math.min(W, H) * (W < 520 ? 0.24 : 0.3);
      canvas.width = W * dpr; canvas.height = H * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    const rot = (p, ry, rx) => { let [x, y, z] = p; const cy = Math.cos(ry), sy = Math.sin(ry); [x, z] = [x * cy - z * sy, x * sy + z * cy];
      const cx = Math.cos(rx), sx = Math.sin(rx); [y, z] = [y * cx - z * sx, y * sx + z * cx]; return [x, y, z]; };
    const proj = ([x, y, z]) => { const f = 3.2 / (3.2 + z); return [W / 2 + x * R * f, H / 2 + y * R * f, f, z]; };
    let screen = [];
    function frame(t) {
      const gold = css("--gold") || "#f2c14e", cyan = css("--cyan") || "#5ce1e6", good = css("--good") || "#4ade9b", warn = css("--warn") || "#ffb454", dim = css("--text-3") || "#8a90b8", text = css("--text") || "#e9ecff";
      ctx.clearRect(0, 0, W, H);
      // floor glow + scan rings
      const g = ctx.createRadialGradient(W / 2, H / 2 + R * 1.15, 4, W / 2, H / 2 + R * 1.15, R * 1.4);
      g.addColorStop(0, cyan + "33"); g.addColorStop(1, "transparent"); ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      ctx.strokeStyle = cyan + "22"; ctx.lineWidth = 1;
      for (let k = 0; k < 3; k++) { ctx.beginPath(); ctx.ellipse(W / 2, H / 2 + R * 1.15, R * (0.6 + k * 0.35), R * (0.12 + k * 0.07), 0, 0, Math.PI * 2); ctx.stroke(); }
      // globe points
      for (const p of pts) {
        const q = proj(rot(p, rotY, rotX)), front = q[3] < 0;
        ctx.fillStyle = front ? cyan : dim; ctx.globalAlpha = front ? 0.25 + 0.6 * (-q[3]) : 0.12;
        ctx.fillRect(q[0], q[1], front ? 1.8 : 1.2, front ? 1.8 : 1.2);
      }
      ctx.globalAlpha = 1;
      // equator + meridian rings
      ctx.strokeStyle = gold + "55"; ctx.lineWidth = 1.2;
      for (const ring of [0, 1]) { ctx.beginPath(); for (let k = 0; k <= 64; k++) { const a = k / 64 * Math.PI * 2; const p = ring ? [Math.cos(a), Math.sin(a), 0] : [Math.cos(a), 0, Math.sin(a)];
        const q = proj(rot(p.map(v => v * 1.02), rotY, rotX)); k ? ctx.lineTo(q[0], q[1]) : ctx.moveTo(q[0], q[1]); } ctx.stroke(); }
      // stores orbiting
      screen = nodes.map((n, i) => {
        const a = n.a + (reduce ? 0 : t * 0.00012);
        const p = rot([Math.cos(a) * n.orbit, Math.sin(a) * n.tilt, Math.sin(a) * n.orbit], rotY * 0.35, rotX);
        const q = proj(p); return { i, x: q[0], y: q[1], f: q[2], z: q[3], n };
      }).sort((a, b) => b.z - a.z);
      for (const o of screen) {
        const c = o.n.live ? good : o.n.wait ? warn : dim, r = o.n.size * o.f, hot = o.i === hover;
        ctx.strokeStyle = c + "33"; ctx.beginPath(); ctx.moveTo(W / 2, H / 2); ctx.lineTo(o.x, o.y); ctx.stroke();
        const gl = ctx.createRadialGradient(o.x, o.y, 0, o.x, o.y, r * 2.6); gl.addColorStop(0, c + (hot ? "aa" : "66")); gl.addColorStop(1, "transparent");
        ctx.fillStyle = gl; ctx.beginPath(); ctx.arc(o.x, o.y, r * 2.6, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = c; ctx.beginPath(); ctx.arc(o.x, o.y, r * (hot ? 0.75 : 0.6), 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = text; ctx.globalAlpha = o.z < 0.3 || hot ? 1 : 0.55; ctx.font = `${hot ? 700 : 600} ${hot ? 13 : 12}px Manrope, system-ui, sans-serif`;
        const label = o.n.s.store, lw = ctx.measureText(label).width, left = o.x + r + 6 + lw > W - 6;
        const lx = left ? o.x - r - 6 - lw : o.x + r + 6;
        ctx.fillText(label, Math.max(4, lx), o.y + 4);
        if (hot) { ctx.fillStyle = dim; ctx.font = "600 11.5px Manrope, system-ui, sans-serif";
          const sub = o.n.s.revenue ? "$" + (+o.n.s.revenue).toLocaleString() + ", " + o.n.s.status : o.n.s.status, sw = ctx.measureText(sub).width;
          ctx.fillText(sub, Math.max(4, Math.min(W - sw - 4, lx)), o.y + 20); }
        ctx.globalAlpha = 1;
      }
      // core
      const cg = ctx.createRadialGradient(W / 2, H / 2, 0, W / 2, H / 2, R * 0.3); cg.addColorStop(0, "#fff3c4"); cg.addColorStop(0.35, gold); cg.addColorStop(1, "transparent");
      ctx.fillStyle = cg; ctx.beginPath(); ctx.arc(W / 2, H / 2, R * 0.3, 0, Math.PI * 2); ctx.fill();
      // scanline sweep
      if (!reduce) { const sy = (t * 0.05) % (H + 60) - 30; const sg = ctx.createLinearGradient(0, sy - 30, 0, sy + 30); sg.addColorStop(0, "transparent"); sg.addColorStop(0.5, cyan + "14"); sg.addColorStop(1, "transparent"); ctx.fillStyle = sg; ctx.fillRect(0, sy - 30, W, 60); }
      if (!drag) rotY += vy;
      if (visible && !reduce && document.visibilityState === "visible") raf = requestAnimationFrame(frame);
    }
    const hit = e => { const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      let best = -1, bd = 26; for (const o of screen) { const d = Math.hypot(o.x - x, o.y - y); if (d < bd) { bd = d; best = o.i; } } return best; };
    canvas.addEventListener("pointerdown", e => { drag = { x: e.clientX, y: e.clientY, ry: rotY, rx: rotX, moved: false }; canvas.setPointerCapture(e.pointerId); });
    canvas.addEventListener("pointermove", e => {
      if (drag) { const dx = e.clientX - drag.x, dy = e.clientY - drag.y; if (Math.abs(dx) + Math.abs(dy) > 4) drag.moved = true;
        rotY = drag.ry + dx * 0.008; rotX = Math.max(-1.2, Math.min(1.2, drag.rx + dy * 0.006)); if (reduce) frame(0); }
      else { const h = hit(e); if (h !== hover) { hover = h; canvas.style.cursor = h >= 0 ? "pointer" : "grab"; if (reduce) frame(0); } }
    });
    canvas.addEventListener("pointerup", e => { const d = drag; drag = null; if (d && !d.moved) { const h = hit(e); if (h >= 0 && onPick) onPick(nodes[h].s); } });
    canvas.addEventListener("pointerleave", () => { hover = -1; });
    new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } }).observe(canvas);
    document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && visible && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } });
    addEventListener("resize", () => { size(); if (reduce) frame(0); });
    size(); canvas._holo = true; raf = requestAnimationFrame(frame);
  }
  window.holo = { mount };
})();
