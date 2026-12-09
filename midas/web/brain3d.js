// MIDAS Brain: the business as a 3D knowledge graph (three.js). Stores, what's selling on each, top sellers, next
// winners, companies, our products, distributors and the categories they supply, laid out by a small 3D force
// simulation. Drag to orbit, scroll/pinch to zoom, tap a node to fly to it and see what it connects to.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";

export const COLORS = { core: "#F2C14E", store: "#4E79A7", winner: "#59A14F", seller: "#B07AA1", next: "#E15759",
  company: "#FF9DA7", product: "#EDC948", distributor: "#76B7B2", category: "#9C9AB5" };
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function mount(stage, data, ui) {
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches, phone = innerWidth < 860;
  const canvas = document.createElement("canvas"); stage.appendChild(canvas);
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, phone ? 1.75 : 2)); renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene(); scene.background = new THREE.Color("#0c0f2a"); scene.fog = new THREE.FogExp2(0x0c0f2a, 0.0035);
  const camera = new THREE.PerspectiveCamera(50, 1, 1, 4000); camera.position.set(0, 60, phone ? 420 : 320);
  const labels = new CSS2DRenderer(); labels.domElement.className = "holo-labels"; stage.appendChild(labels.domElement);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.07, autoRotate: !reduce, autoRotateSpeed: 0.35, enablePan: true, minDistance: 40, maxDistance: 1200 });

  // ---- layout: 3D force simulation (repulsion + springs + centering), core pinned at the origin
  const N = data.nodes, idx = new Map(N.map((n, i) => [n.id, i]));
  const L = data.links.map(l => [idx.get(l.source), idx.get(l.target)]).filter(([a, b]) => a != null && b != null);
  const P = N.map((n, i) => { const r = n.type === "core" ? 0 : n.type === "store" ? 70 : 120 + Math.random() * 120, t = i * 2.399963, y = 1 - (i / N.length) * 2;
    return new THREE.Vector3(Math.cos(t) * Math.sqrt(1 - y * y) * r, y * r * 0.7, Math.sin(t) * Math.sqrt(1 - y * y) * r); });
  const V = N.map(() => new THREE.Vector3());
  const rest = (a, b) => (N[a].type === "core" || N[b].type === "core") ? 85 : (N[a].type === "store" || N[b].type === "store") ? 55 : 38;
  function simulate(iter) {
    const d = new THREE.Vector3();
    for (let it = 0; it < iter; it++) {
      const alpha = 1 - it / iter;
      for (let i = 0; i < N.length; i++) for (let j = i + 1; j < N.length; j++) {
        d.subVectors(P[i], P[j]); let dist2 = d.lengthSq() + 0.01; if (dist2 > 90000) continue;
        const f = 900 / dist2 * alpha; d.multiplyScalar(f / Math.sqrt(dist2)); V[i].add(d); V[j].sub(d);
      }
      for (const [a, b] of L) { d.subVectors(P[b], P[a]); const len = d.length() || 1, k = (len - rest(a, b)) * 0.06 * alpha;
        d.multiplyScalar(k / len); V[a].add(d); V[b].sub(d); }
      for (let i = 0; i < N.length; i++) { if (N[i].type === "core") { P[i].set(0, 0, 0); V[i].set(0, 0, 0); continue; }
        V[i].addScaledVector(P[i], -0.004 * alpha); V[i].multiplyScalar(0.82); P[i].add(V[i]); }
    }
  }
  simulate(N.length > 200 ? 260 : 340);
  const dists = P.map(p => p.length()).sort((a, b) => a - b), R = Math.max(80, dists[Math.floor(dists.length * 0.92)] || 120);
  const home = new THREE.Vector3(0, R * 0.35, R * (phone ? 2.9 : 2.2)); camera.position.copy(home);
  controls.maxDistance = R * 5;

  // ---- nodes
  const glow = glowTex(), meshes = [];
  const geo = new THREE.SphereGeometry(1, 20, 14);
  N.forEach((n, i) => {
    const col = new THREE.Color(COLORS[n.type] || "#8a90b8"), r = n.type === "core" ? 9 : n.type === "store" ? 6 : 1.6 + Math.sqrt(n.val || 1) * 1.1;
    const m = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({ color: col.clone().multiplyScalar(n.type === "core" ? 1.6 : 1.15) }));
    m.scale.setScalar(r); m.position.copy(P[i]); m.userData.i = i; scene.add(m); meshes.push(m);
    const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glow, color: col, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false }));
    s.scale.setScalar(r * 5); m.add(s); s.scale.divideScalar(r);
    if (n.type === "core" || n.type === "store") {
      const el = document.createElement("div"); el.className = "holo-label brain-label " + n.type; el.innerHTML = `<b>${esc(n.name)}</b>`;
      const lab = new CSS2DObject(el); lab.center.set(0.5, 1.35); lab.position.set(0, 1.1, 0); m.add(lab);
    }
  });
  // ---- links
  const lp = new Float32Array(L.length * 6), lc = new Float32Array(L.length * 6);
  L.forEach(([a, b], k) => { lp.set([P[a].x, P[a].y, P[a].z, P[b].x, P[b].y, P[b].z], k * 6);
    const ca = new THREE.Color(COLORS[N[a].type]), cb = new THREE.Color(COLORS[N[b].type]); lc.set([ca.r, ca.g, ca.b, cb.r, cb.g, cb.b], k * 6); });
  const lg = new THREE.BufferGeometry(); lg.setAttribute("position", new THREE.BufferAttribute(lp, 3)); lg.setAttribute("color", new THREE.BufferAttribute(lc, 3));
  const lines = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({ vertexColors: true, transparent: true, opacity: 0.22, blending: THREE.AdditiveBlending, depthWrite: false }));
  scene.add(lines);
  // stars
  const sp = new Float32Array(900 * 3); for (let i = 0; i < 900; i++) { const v = new THREE.Vector3().randomDirection().multiplyScalar(900 + Math.random() * 900); sp.set([v.x, v.y, v.z], i * 3); }
  scene.add(new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(sp, 3)), new THREE.PointsMaterial({ color: 0x9aa4ff, size: 2, transparent: true, opacity: 0.5 })));

  const composer = new EffectComposer(renderer); composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(256, 256), phone ? 0.55 : 0.7, 0.5, 0.3)); composer.addPass(new OutputPass());
  function size() { const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return;
    renderer.setSize(w, h, false); composer.setSize(w, h); labels.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); }
  const ro = new ResizeObserver(size); ro.observe(stage); size();

  // ---- hover + select + fly-to
  const tip = document.createElement("div"); tip.className = "brain-tip"; stage.appendChild(tip);
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2(); let hover = -1, sel = -1, fly = null, down = null;
  const neigh = i => L.filter(([a, b]) => a === i || b === i).map(([a, b]) => a === i ? b : a);
  const pick = e => { const r = canvas.getBoundingClientRect(); ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera); const h = ray.intersectObjects(meshes.filter(m => m.visible), false)[0]; return h ? h.object.userData.i : -1; };
  function highlight(i) {
    const keep = i < 0 ? null : new Set([i, ...neigh(i)]);
    meshes.forEach((m, k) => { m.material.transparent = true; m.material.opacity = !keep || keep.has(k) ? 1 : 0.15; });
    lines.material.opacity = keep ? 0.08 : 0.22;
  }
  function select(i, flyTo = true) {
    sel = i; highlight(i); controls.autoRotate = i < 0 && !reduce;
    if (i >= 0 && flyTo) { const to = P[i].clone(), dir = camera.position.clone().sub(controls.target).normalize();
      fly = { t0: performance.now(), from: camera.position.clone(), tfrom: controls.target.clone(), to: to.clone().add(dir.multiplyScalar(N[i].type === "core" ? 260 : 120)), tto: to }; }
    ui && ui.onSelect && ui.onSelect(i < 0 ? null : { ...N[i], neighbors: neigh(i).map(k => N[k]) });
  }
  canvas.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("pointerup", e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) select(pick(e)); down = null; });
  canvas.addEventListener("pointermove", e => {
    const i = pick(e); canvas.style.cursor = i >= 0 ? "pointer" : "grab";
    if (i !== hover) { hover = i; if (sel < 0) highlight(i); }
    if (i >= 0) { const r = stage.getBoundingClientRect(); tip.innerHTML = `<b>${esc(N[i].name)}</b><span>${esc(N[i].type)}${N[i].info ? " · " + esc(N[i].info) : ""}</span>`;
      tip.style.opacity = 1; tip.style.left = Math.min(r.width - 260, e.clientX - r.left + 14) + "px"; tip.style.top = (e.clientY - r.top + 14) + "px"; }
    else tip.style.opacity = 0;
  });
  canvas.addEventListener("pointerleave", () => { tip.style.opacity = 0; });

  let raf = 0, alive = true, visible = true; const clock = new THREE.Clock();
  function frame() {
    if (!stage.isConnected) return dispose();
    const t = clock.getElapsedTime();
    if (fly) { const k = Math.min(1, (performance.now() - fly.t0) / 900), e = 1 - Math.pow(1 - k, 3);
      camera.position.lerpVectors(fly.from, fly.to, e); controls.target.lerpVectors(fly.tfrom, fly.tto, e); if (k >= 1) fly = null; }
    meshes.forEach((m, i) => { if (N[i].type === "core") m.rotation.y = t * 0.4; });
    controls.update(); composer.render(); labels.render(scene, camera);
    if (alive && visible && document.visibilityState === "visible") raf = requestAnimationFrame(frame);
  }
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } }); io.observe(stage);
  const vis = () => { if (document.visibilityState === "visible" && visible) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } };
  document.addEventListener("visibilitychange", vis);
  function dispose() { if (!alive) return; alive = false; labels.domElement.remove(); tip.remove(); canvas.remove(); cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", vis);
    controls.dispose(); composer.dispose(); renderer.dispose(); scene.traverse(o => { o.geometry && o.geometry.dispose(); o.material && o.material.dispose && o.material.dispose(); }); }
  raf = requestAnimationFrame(frame);

  return {
    select: id => select(idx.has(id) ? idx.get(id) : -1),
    find: q => { q = q.trim().toLowerCase(); if (!q) return select(-1); const i = N.findIndex(n => n.name.toLowerCase().includes(q)); if (i >= 0) select(i); return i >= 0; },
    filter: types => { meshes.forEach((m, i) => { m.visible = types.has(N[i].type); });
      const pos = lg.attributes.position; L.forEach(([a, b], k) => { const on = types.has(N[a].type) && types.has(N[b].type);
        const A = on ? P[a] : P[0], B = on ? P[b] : P[0]; pos.setXYZ(k * 2, A.x, A.y, A.z); pos.setXYZ(k * 2 + 1, B.x, B.y, B.z); }); pos.needsUpdate = true; },
    reset: () => { select(-1, false); fly = { t0: performance.now(), from: camera.position.clone(), tfrom: controls.target.clone(), to: home.clone(), tto: new THREE.Vector3() }; },
    dispose,
  };
}

let _g;
function glowTex() {
  if (_g) return _g; const c = document.createElement("canvas"); c.width = c.height = 64; const g = c.getContext("2d");
  const r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, "rgba(255,255,255,.9)"); r.addColorStop(0.3, "rgba(255,255,255,.35)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r; g.fillRect(0, 0, 64, 64); return (_g = new THREE.CanvasTexture(c));
}
