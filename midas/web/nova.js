/* MIDAS console, "Orbit" layer: page swaps, loading skeleton, count-up numbers, chart hover, live status,
   light/dark switch and the command palette (Ctrl/Cmd+K, or the gold button on phones). Works on top of hub.js:
   hub.js renders pages, this makes them feel instant. No libraries, no tracking. */
(() => {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const buzz = ms => { try { navigator.vibrate && navigator.vibrate(ms); } catch (e) {} };
  let lastSync = Date.now(), arrived = true;
  // free open-source libraries from jsDelivr, loaded only when a page needs them
  const LIBS = { echarts: "https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js", gsap: "https://cdn.jsdelivr.net/npm/gsap@3.12.5/dist/gsap.min.js" };
  const _lib = {};
  const load = name => _lib[name] || (_lib[name] = new Promise((ok, no) => { if (window[name]) return ok(window[name]);
    const sc = document.createElement("script"); sc.src = LIBS[name]; sc.async = true; sc.crossOrigin = "anonymous";
    sc.onload = () => window[name] ? ok(window[name]) : no(new Error(name)); sc.onerror = () => { _lib[name] = null; no(new Error(name)); }; document.head.appendChild(sc); }));
  const cssv = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();

  // ---------- page swap + skeleton
  const skeleton = () => `<div class="skel" aria-hidden="true"><div class="row"><i></i><i></i><i></i><i></i></div><i class="tall"></i><div class="row"><i></i><i></i></div></div>`;
  async function swap(el, html, opts) {
    const quiet = opts && opts.quiet;
    const y = scrollY;
    arrived = !quiet;
    if (quiet) { el.classList.add("swap"); el.innerHTML = html; scrollTo(0, y); return; }
    el.classList.remove("swap"); void el.offsetWidth;            // restart the arrival animation
    el.innerHTML = html;
  }

  // ---------- after every render
  function after(el) {
    lastSync = Date.now(); tickLive();
    if (arrived && !reduce) { countUp(el); enter(el); }
    charts(el);
  }

  // numbers count up from zero when a page arrives (money keeps its format)
  function countUp(el) {
    el.querySelectorAll(".kpi .v, .minis b, .stage .n, .money .big").forEach(n => {
      const txt = n.textContent.trim(), m = txt.match(/-?[\d,]*\.?\d+/);
      if (!m || n.children.length) return;
      const target = parseFloat(m[0].replace(/,/g, "")); if (!isFinite(target) || target === 0) return;
      const dec = (m[0].split(".")[1] || "").length, pre = txt.slice(0, m.index), post = txt.slice(m.index + m[0].length);
      const fmt = v => pre + v.toLocaleString(undefined, { minimumFractionDigits: dec, maximumFractionDigits: dec }) + post;
      const t0 = performance.now(), dur = 900;
      const step = t => { const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3); n.textContent = fmt(target * e); if (k < 1) requestAnimationFrame(step); else n.textContent = txt; };
      requestAnimationFrame(step);
    });
  }

  // one orchestrated arrival per page (GSAP): panels rise in, in reading order
  function enter(el) {
    load("gsap").then(g => { document.documentElement.classList.add("gs");
      const items = [...el.querySelectorAll(":scope > section, :scope > div, .kpis > .kpi, .drops > .drop-card")].filter(n => n.offsetParent !== null).slice(0, 24);
      g.fromTo(items, { y: 18, autoAlpha: 0 }, { y: 0, autoAlpha: 1, duration: 0.55, ease: "power3.out", stagger: 0.035, clearProps: "transform,opacity,visibility" });
    }).catch(() => {});
  }

  // tilt + glare on the number cards, following the pointer
  if (!reduce && matchMedia("(hover: hover)").matches) {
    document.addEventListener("pointermove", e => { const c = e.target.closest && e.target.closest(".kpi, .holo-stats > div, .minis > div");
      document.querySelectorAll(".tilt").forEach(t => { if (t !== c) { t.classList.remove("tilt"); t.style.removeProperty("--rx"); t.style.removeProperty("--ry"); } });
      if (!c) return; const r = c.getBoundingClientRect(), x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      c.classList.add("tilt"); c.style.setProperty("--rx", ((0.5 - y) * 7).toFixed(2) + "deg"); c.style.setProperty("--ry", ((x - 0.5) * 9).toFixed(2) + "deg");
      c.style.setProperty("--mx", (x * 100).toFixed(1) + "%"); c.style.setProperty("--my", (y * 100).toFixed(1) + "%"); }, { passive: true });
  }

  // charts: Apache ECharts (smooth lines, gradient areas, axis tooltip, zoom); the SVG chart stays as the fallback
  function echart(w, d) {
    return load("echarts").then(ec => {
      if (!w.isConnected || w.querySelector(".echart")) return;
      const box = document.createElement("div"); box.className = "echart"; w.prepend(box); w.classList.add("ec");
      const t3 = cssv("--text-3"), grid = cssv("--grid"), card = cssv("--card-solid"), text = cssv("--text"), line = cssv("--line-2");
      const ch = ec.init(box, null, { renderer: "canvas" });
      const fmt = v => "$" + (+v || 0).toLocaleString(undefined, { maximumFractionDigits: v % 1 ? 2 : 0 });
      ch.setOption({
        backgroundColor: "transparent", animationDuration: reduce ? 0 : 1100, animationEasing: "cubicOut",
        textStyle: { fontFamily: "Manrope, system-ui, sans-serif", color: t3 },
        grid: { left: 8, right: 12, top: 14, bottom: innerWidth < 860 ? 8 : 34, containLabel: true },
        tooltip: { trigger: "axis", backgroundColor: card, borderColor: line, textStyle: { color: text, fontSize: 12.5 }, padding: [8, 11],
          axisPointer: { type: "line", lineStyle: { color: line } }, valueFormatter: fmt },
        xAxis: { type: "category", boundaryGap: false, data: d.days.map(x => new Date(x + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })),
          axisLine: { lineStyle: { color: grid } }, axisTick: { show: false }, axisLabel: { color: t3, hideOverlap: true } },
        yAxis: { type: "value", splitLine: { lineStyle: { color: grid } }, axisLabel: { color: t3, formatter: v => fmt(v) } },
        dataZoom: innerWidth < 860 || d.n < 15 ? [] : [{ type: "inside" }, { type: "slider", height: 16, bottom: 4, borderColor: "transparent", backgroundColor: "transparent",
          fillerColor: "rgba(15,123,95,.10)", handleStyle: { color: cssv("--gold") }, textStyle: { color: t3 }, dataBackground: { lineStyle: { color: line }, areaStyle: { color: "transparent" } } }],
        series: d.lines.map(l => ({ name: l.store, type: "line", smooth: 0.35, showSymbol: false, symbolSize: 7, data: l.values,
          lineStyle: { width: 2.6, color: l.color, shadowBlur: 12, shadowColor: l.color + "88" }, itemStyle: { color: l.color },
          areaStyle: { color: new ec.graphic.LinearGradient(0, 0, 0, 1, [{ offset: 0, color: l.color + "55" }, { offset: 1, color: l.color + "00" }]) },
          emphasis: { focus: "series" } })),
      });
      new ResizeObserver(() => ch.resize()).observe(box);
    }).catch(() => {});
  }

  // chart hover: crosshair + tooltip with every store's value for that day (SVG fallback)
  function charts(el) {
    el.querySelectorAll(".chart-wrap[data-chart]").forEach(w => {
      let d; try { d = JSON.parse(w.dataset.chart); } catch (e) { return; }
      if (w.offsetParent !== null) echart(w, d); else if (!w._watch) { w._watch = true; const dt = w.closest("details"); dt && dt.addEventListener("toggle", () => dt.open && echart(w, d)); }
      const svg = w.querySelector("svg"), xh = w.querySelector(".xhair"), tip = w.querySelector(".tip");
      const fmt = v => "$" + (+v || 0).toLocaleString(undefined, { maximumFractionDigits: v % 1 ? 2 : 0 });
      const show = ev => {
        const r = svg.getBoundingClientRect(), px = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
        const vx = px / r.width * d.W, i = Math.max(0, Math.min(d.n - 1, Math.round((vx - d.L) / ((d.W - d.L - 10) / Math.max(1, d.n - 1)))));
        const cx = (d.L + (d.n === 1 ? 0 : i * (d.W - d.L - 10) / (d.n - 1))) / d.W * r.width;
        xh.style.left = cx + "px"; xh.style.opacity = 1;
        const day = new Date(d.days[i] + "T12:00").toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
        tip.innerHTML = `<b>${day}</b>` + d.lines.map(l => `<div><span><i style="background:${l.color}"></i>${String(l.store).replace(/[<>&]/g, "")}</span><span>${fmt(l.values[i])}</span></div>`).join("");
        tip.style.opacity = 1; const tw = tip.offsetWidth;
        tip.style.left = Math.min(r.width - tw - 4, Math.max(4, cx + 12 > r.width - tw ? cx - tw - 12 : cx + 12)) + "px"; tip.style.top = "8px";
      };
      const hide = () => { xh.style.opacity = 0; tip.style.opacity = 0; };
      svg.addEventListener("pointermove", show); svg.addEventListener("pointerleave", hide);
      svg.addEventListener("touchstart", show, { passive: true }); svg.addEventListener("touchmove", show, { passive: true }); svg.addEventListener("touchend", () => setTimeout(hide, 1500));
    });
  }

  // ---------- live status + engine core
  function tickLive() {
    const s = Math.round((Date.now() - lastSync) / 1000), t = document.getElementById("live-t");
    if (t) t.textContent = s < 10 ? "Live" : s < 90 ? `Updated ${s}s ago` : `Updated ${Math.round(s / 60)}m ago`;
  }
  setInterval(tickLive, 5000);
  function engine(running) {
    const c = document.getElementById("core"), l = document.getElementById("live");
    if (c) { c.classList.toggle("paused", !running); c.title = running ? "MIDAS engine running" : "MIDAS engine paused"; }
    if (l) l.classList.toggle("off", !running);
  }
  addEventListener("online", () => { document.getElementById("live")?.classList.remove("off"); });
  addEventListener("offline", () => { document.getElementById("live")?.classList.add("off"); const t = document.getElementById("live-t"); if (t) t.textContent = "Offline"; });

  // ---------- light / dark
  const themeBtn = document.getElementById("theme");
  function setTheme(t) {
    if (t === "dusk") document.documentElement.dataset.theme = "dusk"; else delete document.documentElement.dataset.theme;
    try { localStorage.setItem("hub_theme", t === "dusk" ? "dusk" : ""); } catch (e) {}
    document.querySelector('meta[name="theme-color"]').content = t === "dusk" ? "#0e1915" : "#edf2ef";
  }
  if (themeBtn) themeBtn.onclick = () => { const dusk = document.documentElement.dataset.theme !== "dusk"; const go = () => { setTheme(dusk ? "dusk" : "day"); setTimeout(() => render({ quiet: true }), 50); };
    document.startViewTransition && !reduce ? document.startViewTransition(go) : go(); buzz(8); };

  // ---------- command palette
  const ICON = {
    page: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M9 6l6 6-6 6"/></svg>',
    run: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><path d="M6 4l14 8-14 8z"/></svg>',
    set: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3"/></svg>',
  };
  const post = (path, body, ok) => async () => { try { await api(path, body); toast(ok); buzz(12); render(); } catch (e) { toast("That didn't run: " + e.message); } };
  const view = v => () => { S.view = v; try { localStorage.setItem("hub_view", v); } catch (e) {} syncControls(); render(); };
  const days = d => () => { S.days = d; try { localStorage.setItem("hub_days", d); } catch (e) {} syncControls(); render(); };
  const commands = () => [
    ...Object.entries(PAGES).map(([k, v]) => ({ grp: "Pages", t: v[0], s: v[1], icon: "page", run: () => go(k) })),
    { grp: "Ask", t: q.value.trim() ? `Ask MIDAS: "${q.value.trim().replace(/[<>&"]/g, "")}"` : "Ask MIDAS", s: "Chat with your business assistant", icon: "run", always: true, run: () => window.assistant && assistant.open(q.value.trim()) },
    { grp: "Do", t: "Check distributors now", s: "Does each one do exactly our model?", icon: "run", run: () => { go("distributors"); post("api/hub/distributor", { action: "fitcheck" }, "Checking distributors. Results show in a few minutes.")(); } },
    { grp: "Do", t: "Run the distributor scouts", s: "Find and triple-check new suppliers", icon: "run", run: post("api/hub/distributor", { action: "scout" }, "Scouts are running") },
    { grp: "Do", t: "Run one engine cycle", s: "Everything MIDAS does, once, now", icon: "run", run: post("api/engine", { action: "tick" }, "Cycle finished") },
    { grp: "Do", t: "Pause the engine", s: "Stops all automatic work", icon: "run", run: () => post("api/engine", { action: "pause" }, "Engine paused")().then(side) },
    { grp: "Do", t: "Resume the engine", s: "Starts automatic work again", icon: "run", run: () => post("api/engine", { action: "resume" }, "Engine running")().then(side) },
    { grp: "View", t: "Show real money", icon: "set", run: view("real") },
    { grp: "View", t: "Show practice numbers", icon: "set", run: view("practice") },
    { grp: "View", t: "Today", icon: "set", run: days(1) }, { grp: "View", t: "Last 7 days", icon: "set", run: days(7) },
    { grp: "View", t: "Last 30 days", icon: "set", run: days(30) }, { grp: "View", t: "All time", icon: "set", run: days(0) },
    { grp: "View", t: "Switch light or dark", icon: "set", run: () => themeBtn && themeBtn.click() },
  ];
  const bg = document.getElementById("pal-bg"), q = document.getElementById("pal-q"), list = document.getElementById("pal-list");
  let items = [], idx = 0, prevFocus = null;
  const score = (c, s) => { if (!s) return 1; const h = (c.t + " " + (c.s || "")).toLowerCase(); let p = 0, sc = 0;
    for (const ch of s) { const f = h.indexOf(ch, p); if (f < 0) return 0; sc += f === p ? 2 : 1; p = f + 1; } return sc + (h.startsWith(s) ? 5 : 0); };
  function draw() {
    const s = q.value.trim().toLowerCase();
    items = commands().map(c => ({ c, sc: c.always && s ? Math.max(0.5, score(c, s)) : score(c, s) })).filter(x => x.sc).sort((a, b) => s ? b.sc - a.sc : 0).map(x => x.c);
    idx = Math.min(idx, Math.max(0, items.length - 1));
    if (!items.length) { list.innerHTML = `<div class="none">Nothing matches "${q.value.replace(/[<>&]/g, "")}". Try a page name like Research.</div>`; return; }
    let g = "";
    list.innerHTML = items.map((c, i) => { const head = !s && c.grp !== g ? `<div class="grp">${(g = c.grp)}</div>` : "";
      return head + `<li role="option" id="pal-${i}" class="${i === idx ? "on" : ""}" data-i="${i}" aria-selected="${i === idx}">${ICON[c.icon]}<span>${c.t}</span>${c.s ? `<small>${c.s}</small>` : ""}</li>`; }).join("");
    q.setAttribute("aria-activedescendant", "pal-" + idx);
    list.querySelector("li.on")?.scrollIntoView({ block: "nearest" });
  }
  function open() { prevFocus = document.activeElement; bg.classList.add("on"); q.value = ""; idx = 0; draw(); setTimeout(() => q.focus(), 10); buzz(8); }
  function close() { bg.classList.remove("on"); prevFocus && prevFocus.focus && prevFocus.focus(); }
  function pick(i) { const c = items[i]; if (!c) return; close(); setTimeout(() => c.run(), 30); }
  q.addEventListener("input", () => { idx = 0; draw(); });
  q.addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { e.preventDefault(); idx = (idx + 1) % items.length; draw(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); idx = (idx - 1 + items.length) % items.length; draw(); }
    else if (e.key === "Enter") { e.preventDefault(); pick(idx); }
    else if (e.key === "Escape") { close(); }
  });
  list.addEventListener("click", e => { const li = e.target.closest("li[data-i]"); if (li) pick(+li.dataset.i); });
  list.addEventListener("pointermove", e => { const li = e.target.closest("li[data-i]"); if (li && +li.dataset.i !== idx) { idx = +li.dataset.i; draw(); } });
  bg.addEventListener("click", e => { if (e.target === bg) close(); });
  addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); bg.classList.contains("on") ? close() : open(); }
    else if (e.key === "/" && !/input|select|textarea/i.test(document.activeElement.tagName) && !bg.classList.contains("on")) { e.preventDefault(); open(); }
  });
  document.getElementById("cmdk")?.addEventListener("click", open);
  document.getElementById("fab")?.addEventListener("click", open);
  const kbd = document.getElementById("kbd"); if (kbd && /Mac|iPhone|iPad/.test(navigator.platform)) kbd.textContent = "⌘K";

  // smooth page changes where the browser supports it
  const _go = window.go;
  window.go = p => { if (p === "ask") { window.assistant && assistant.open(); return; } if (document.startViewTransition && !reduce && p !== "more") document.startViewTransition(() => _go(p)); else _go(p); };
  document.querySelectorAll("#nav button, #tabbar button").forEach(b => b.onclick = () => { buzz(6); window.go(b.dataset.p); });

  window.nova = { skeleton, swap, after, engine, charts };
})();
