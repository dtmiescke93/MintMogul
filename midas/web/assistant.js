/* MIDAS assistant: a chat panel like a modern AI assistant, on the right (full screen on phones). It talks to the
   MIDAS agent (/api/chat), which can use 90+ plugins (tools) on the live business: sales, stores, research teams,
   next winners, distributors, restock, and more. Plugins tab lists them (tap one to use it); Connectors tab shows
   which apps/keys are connected (names only, never values). Open: "Ask MIDAS", the Ask tab, Ctrl/Cmd+J, or the palette. */
(() => {
  const el = id => document.getElementById(id);
  const ai = el("ai"), log = el("ai-chat"), qbox = el("ai-q"), form = el("ai-form"), pop = el("ai-pop"), using = el("ai-using");
  const SESSION = "console";
  let plugins = [], connectors = null, busy = false, picked = null, loaded = false;
  const escH = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const buzz = ms => { try { navigator.vibrate && navigator.vibrate(ms); } catch (e) {} };
  const SUGGEST = ["How much did we make this week, by store?", "What are the next winning products?", "Which distributors fit our model, and what do I need to apply?",
    "What's selling on Walmart right now?", "What needs me today?", "Which Walmart items are out of stock that we could restock?"];
  const NICE = n => n.replace(/_/g, " ").replace(/^./, c => c.toUpperCase());

  // tiny, safe markdown: escape first, then bold, code, links, lists, paragraphs
  function md(t) {
    let s = escH(t);
    const blocks = [];
    s = s.replace(/```(?:\w+)?\n?([\s\S]*?)```/g, (_, c) => { blocks.push(`<pre><code>${c}</code></pre>`); return `\u0000${blocks.length - 1}\u0000`; });
    s = s.replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<b>$1</b>")
      .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/(^|\s)(https?:\/\/[^\s<]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
    const out = []; let list = null;
    for (const line of s.split("\n")) {
      const m = line.match(/^\s*(?:[-*•]|\d+[.)])\s+(.*)/);
      if (m) { if (!list) { list = []; } list.push(`<li>${m[1]}</li>`); continue; }
      if (list) { out.push(`<ul>${list.join("")}</ul>`); list = null; }
      if (/^#{1,4}\s/.test(line)) out.push(`<p><b>${line.replace(/^#+\s/, "")}</b></p>`);
      else if (line.trim()) out.push(`<p>${line}</p>`);
    }
    if (list) out.push(`<ul>${list.join("")}</ul>`);
    return out.join("").replace(/\u0000(\d+)\u0000/g, (_, i) => blocks[+i]);
  }

  function bubble(role, text, steps) {
    const d = document.createElement("div");
    d.className = "msg " + (role === "user" ? "me" : "bot");
    const tools = (steps || []).length ? `<details class="steps"><summary><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14.7 6.3a4 4 0 00-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 005.4-5.4l-2.5 2.5-2.5-.5-.5-2.5z"/></svg>Used ${steps.length} plugin${steps.length > 1 ? "s" : ""}: ${[...new Set(steps.map(s => NICE(s.tool)))].map(escH).join(", ")}</summary>${steps.map(s => `<div class="step"><b>${escH(NICE(s.tool))}</b>${s.args && Object.keys(s.args).length ? `<code>${escH(JSON.stringify(s.args))}</code>` : ""}</div>`).join("")}</details>` : "";
    d.innerHTML = role === "user" ? `<div class="b">${escH(text)}</div>` : `<div class="av" aria-hidden="true"><i></i></div><div class="b">${tools}${md(text)}<div class="acts"><button class="mini" data-acopy>Copy</button></div></div>`;
    const cp = d.querySelector("[data-acopy]"); if (cp) cp.onclick = () => { navigator.clipboard && navigator.clipboard.writeText(text); cp.textContent = "Copied"; setTimeout(() => cp.textContent = "Copy", 1500); };
    log.appendChild(d); log.scrollTop = log.scrollHeight; return d;
  }
  function welcome() {
    log.innerHTML = `<div class="ai-hello"><div class="ai-orb big" aria-hidden="true"><i></i></div><h3>What do you want to know?</h3>
      <p>I can see your stores, sales, research teams, next winners, distributors and restock finder,, and use ${plugins.length || "90+"} plugins to dig in.</p>
      <div class="sugs">${SUGGEST.map(s => `<button type="button" class="sug">${escH(s)}</button>`).join("")}</div></div>`;
    log.querySelectorAll(".sug").forEach(b => b.onclick = () => send(b.textContent));
  }
  async function history() {
    try { const h = await api("api/chat?session=" + SESSION); log.innerHTML = ""; if (!h.length) return welcome(); h.slice(-40).forEach(m => bubble(m.role, m.content)); } catch (e) { welcome(); }
  }
  async function meta() {
    try { const m = await api("api/hub/assistant"); plugins = m.tools || []; connectors = m.connectors;
      el("ai-np").textContent = plugins.length; el("ai-nc").textContent = `${connectors.connected}/${connectors.total}`; drawPlugins(); drawConnectors(); } catch (e) {}
  }
  function drawPlugins(filter = "") {
    const f = filter.toLowerCase(), rows = plugins.filter(p => !f || (p.name + " " + p.about).toLowerCase().includes(f));
    el("ai-plugins").innerHTML = `<input class="in ai-search" id="ai-psearch" placeholder="Search ${plugins.length} plugins" value="${escH(filter)}">
      <div class="plist">${rows.map(p => `<button type="button" class="pitem" data-tool="${escH(p.name)}"><b>${escH(NICE(p.name))}</b><span>${escH(p.about)}</span></button>`).join("") || `<div class="empty">No plugin matches "${escH(filter)}".</div>`}</div>`;
    const ps = el("ai-psearch"); ps.oninput = () => { const v = ps.value, pos = ps.selectionStart; drawPlugins(v); const n = el("ai-psearch"); n.focus(); n.setSelectionRange(pos, pos); };
    el("ai-plugins").querySelectorAll(".pitem").forEach(b => b.onclick = () => { pick(b.dataset.tool); tab("chat"); });
  }
  function drawConnectors() {
    if (!connectors) return;
    el("ai-connectors").innerHTML = `<p class="sub" style="margin:0 0 12px">${connectors.connected} of ${connectors.total} connected. A connector turns on when its key is in your GitHub secrets (or Settings). Key names only; values are never shown.</p>
      <div class="clist">${connectors.items.map(c => `<div class="citem ${c.connected ? "on" : ""}"><span class="dot"></span><div><b>${escH(c.name)}</b><span>${escH(c.what)}</span>${c.connected ? "" : `<small>Needs ${c.missing.map(escH).join(", ")}</small>`}</div><em>${c.connected ? "Connected" : "Not connected"}</em></div>`).join("")}</div>`;
  }
  function pick(tool) {
    picked = tool; using.hidden = !tool;
    using.innerHTML = tool ? `<span class="chip comm">Using ${escH(NICE(tool))}</span><button type="button" class="mini" id="ai-unpick" aria-label="Stop using this plugin">×</button>` : "";
    const u = el("ai-unpick"); if (u) u.onclick = () => pick(null);
    qbox.focus();
  }
  function tab(t) {
    ai.querySelectorAll(".ai-tabs button").forEach(b => { const on = b.dataset.t === t; b.classList.toggle("on", on); b.setAttribute("aria-selected", on); });
    ["chat", "plugins", "connectors"].forEach(k => el("ai-" + k).hidden = k !== t);
    form.hidden = t !== "chat";
  }
  ai.querySelectorAll(".ai-tabs button").forEach(b => b.onclick = () => tab(b.dataset.t));

  async function send(text) {
    text = (text || "").trim(); if (!text || busy) return;
    if (log.querySelector(".ai-hello")) log.innerHTML = "";
    const msg = picked ? `Use the ${picked} tool for this. ${text}` : text;
    bubble("user", text); qbox.value = ""; grow(); busy = true; el("ai-send").disabled = true; buzz(8);
    const t0 = Date.now(), think = document.createElement("div");
    think.className = "msg bot thinking"; think.innerHTML = `<div class="av" aria-hidden="true"><i></i></div><div class="b"><span class="dots"><i></i><i></i><i></i></span><span class="tt">Thinking</span></div>`;
    log.appendChild(think); log.scrollTop = log.scrollHeight;
    const tick = setInterval(() => { const s = Math.round((Date.now() - t0) / 1000); think.querySelector(".tt").textContent = s < 3 ? "Thinking" : s < 10 ? `Asking the fastest AI · ${s}s` : `Working through plugins · ${s}s`; }, 1000);
    try {
      const r = await api("api/chat", { message: msg, session: SESSION });
      think.remove(); const nb = bubble("assistant", r.reply || "No answer came back. Try asking again.", r.steps);
      const secs = ((r.ms != null ? r.ms : Date.now() - t0) / 1000), how = r.provider === "instant" ? "straight from your data" : r.provider === "direct" ? "plugin result" : r.provider === "cache" ? "remembered answer" : r.provider === "offline" ? "offline" : `AI${r.steps && r.steps.length ? `, ${r.steps.length} plugin${r.steps.length === 1 ? "" : "s"} used` : ""}`;
      const meta = document.createElement("div"); meta.className = "ai-meta"; meta.textContent = `${secs < 10 ? secs.toFixed(1) : Math.round(secs)} s · ${how}`;
      (nb.querySelector(".b") || nb).appendChild(meta);
      if (r.provider === "offline") toast("The AI brain is offline right now. Check Connectors for an AI key.");
    } catch (e) { think.remove(); bubble("assistant", `That didn't go through: ${e.message}. Check your connection and send it again.`); }
    clearInterval(tick); busy = false; el("ai-send").disabled = false; pick(null);
  }
  form.onsubmit = e => { e.preventDefault(); send(qbox.value); };
  const grow = () => { qbox.style.height = "auto"; qbox.style.height = Math.min(160, qbox.scrollHeight) + "px"; };
  qbox.addEventListener("input", grow);
  qbox.addEventListener("keydown", e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(qbox.value); } });

  // + menu: quick plugins
  const QUICK = ["store_stats", "store_research", "next_winners", "distributor_fit", "restock", "earnings", "browse"];
  el("ai-plus").onclick = () => {
    if (!pop.hidden) { pop.hidden = true; return; }
    const have = QUICK.filter(q => plugins.some(p => p.name === q));
    pop.innerHTML = have.map(q => `<button type="button" data-tool="${q}"><b>${escH(NICE(q))}</b><span>${escH((plugins.find(p => p.name === q) || {}).about || "")}</span></button>`).join("") +
      `<button type="button" data-all><b>All ${plugins.length} plugins</b><span>Search and pick any plugin</span></button><button type="button" data-conn><b>Connectors</b><span>See what's connected</span></button>`;
    pop.hidden = false;
    pop.querySelectorAll("[data-tool]").forEach(b => b.onclick = () => { pick(b.dataset.tool); pop.hidden = true; });
    pop.querySelector("[data-all]").onclick = () => { pop.hidden = true; tab("plugins"); };
    pop.querySelector("[data-conn]").onclick = () => { pop.hidden = true; tab("connectors"); };
  };
  document.addEventListener("click", e => { if (!pop.hidden && !pop.contains(e.target) && e.target !== el("ai-plus") && !el("ai-plus").contains(e.target)) pop.hidden = true; });

  el("ai-new").onclick = async () => { try { await api("api/chat/clear", { session: SESSION }); } catch (e) {} pick(null); welcome(); qbox.focus(); };
  function open(text) {
    ai.hidden = false; document.body.classList.add("ai-on"); requestAnimationFrame(() => ai.classList.add("on"));
    if (!loaded) { loaded = true; welcome(); meta().then(history); }
    tab("chat"); setTimeout(() => qbox.focus(), 60);
    if (text) setTimeout(() => send(text), 120);
  }
  function close() { ai.classList.remove("on"); document.body.classList.remove("ai-on"); setTimeout(() => { ai.hidden = true; }, 260); }
  el("ai-close").onclick = close;
  el("ask-open")?.addEventListener("click", () => open());
  addEventListener("keydown", e => {
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") { e.preventDefault(); ai.hidden ? open() : close(); }
    else if (e.key === "Escape" && !ai.hidden && !document.querySelector("#pal-bg.on")) close();
  });
  // voice: speak a question (the browser's own speech recognition, free; nothing is recorded by MIDAS)
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition, mic = el("ai-mic");
  if (SR && mic) {
    mic.hidden = false; let rec = null;
    mic.onclick = () => {
      if (rec) { rec.stop(); return; }
      rec = new SR(); rec.lang = navigator.language || "en-US"; rec.interimResults = true;
      mic.classList.add("on"); buzz(10);
      rec.onresult = e => { qbox.value = [...e.results].map(r => r[0].transcript).join(" "); grow(); };
      rec.onend = () => { mic.classList.remove("on"); const v = qbox.value.trim(); rec = null; if (v) send(v); };
      rec.onerror = () => { mic.classList.remove("on"); rec = null; toast("Couldn't hear that. Check the microphone permission and try again."); };
      rec.start();
    };
  }
  window.assistant = { open, close };
})();
