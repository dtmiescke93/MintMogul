// MIDAS hologram, 3D (three.js, MIT, from jsDelivr). A fresnel-shaded holographic globe with scanlines, a wire
// shell and point cloud, a gold core under bloom, and your four stores orbiting as glowing crystals with data beams
// to the core and live labels. Drag to orbit, tap a store to open it. Pauses off screen; still frame for reduced
// motion; holo.js (2D canvas) is the fallback when WebGL or the CDN isn't available.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { CSS2DRenderer, CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";

const css = n => getComputedStyle(document.documentElement).getPropertyValue(n).trim();
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export function mount(canvas, stores, onPick, onFail) {
  const stage = canvas.parentElement, reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const phone = innerWidth < 860, day = false;      // the hologram is a dark viewport in both themes
  const C = { cyan: new THREE.Color("#5ce1e6"), gold: new THREE.Color("#f2c14e"), good: new THREE.Color("#4ade9b"),
    warn: new THREE.Color("#ffb454"), dim: new THREE.Color("#8a90b8") };

  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, phone ? 1.75 : 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color("#121640");   // bloom needs an opaque frame; matches the card
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 200);
  camera.position.set(0, 1.7, phone ? 10.4 : 7.6);

  const labels = new CSS2DRenderer();
  labels.domElement.className = "holo-labels";
  stage.appendChild(labels.domElement);

  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.06, enablePan: false, autoRotate: !reduce, autoRotateSpeed: 0.55,
    minDistance: 5.5, maxDistance: 12, minPolarAngle: 0.5, maxPolarAngle: 2.2, enableZoom: !phone });

  // ---- globe: fresnel hologram shader with moving scanlines
  const uni = { uTime: { value: 0 }, uColor: { value: C.cyan }, uDay: { value: day ? 1 : 0 } };
  const holoMat = new THREE.ShaderMaterial({
    uniforms: uni, transparent: true, depthWrite: false, blending: day ? THREE.NormalBlending : THREE.AdditiveBlending, side: THREE.DoubleSide,
    vertexShader: `varying vec3 vN; varying vec3 vV; varying vec3 vP;
      void main(){ vec4 wp = modelMatrix * vec4(position,1.0); vP = wp.xyz; vN = normalize(mat3(modelMatrix) * normal);
        vV = normalize(cameraPosition - wp.xyz); gl_Position = projectionMatrix * viewMatrix * wp; }`,
    fragmentShader: `uniform float uTime; uniform vec3 uColor; uniform float uDay; varying vec3 vN; varying vec3 vV; varying vec3 vP;
      void main(){ float f = pow(1.0 - abs(dot(vN, vV)), 2.6);
        float scan = smoothstep(.55, 1., sin(vP.y * 38.0 - uTime * 2.4) * .5 + .5);
        float band = smoothstep(.0, .06, abs(fract(vP.y * .35 - uTime * .12) - .5) - .44);
        float flick = .92 + .08 * sin(uTime * 23.0);
        float a = (f * .7 + scan * .05 + band * .16) * flick;
        gl_FragColor = vec4(mix(uColor * .8, vec3(1.0), f * .2 * (1.0 - uDay)), a * (uDay > .5 ? .6 : .55)); }`,
  });
  const globe = new THREE.Mesh(new THREE.SphereGeometry(1.6, 64, 48), holoMat);
  scene.add(globe);
  const wire = new THREE.LineSegments(new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.63, 3)),
    new THREE.LineBasicMaterial({ color: C.cyan, transparent: true, opacity: day ? 0.22 : 0.13, blending: day ? THREE.NormalBlending : THREE.AdditiveBlending }));
  scene.add(wire);
  const N = phone ? 900 : 1600, pos = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) { const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), t = i * 2.399963;
    pos.set([Math.cos(t) * r * 1.66, y * 1.66, Math.sin(t) * r * 1.66], i * 3); }
  const cloud = new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(pos, 3)),
    new THREE.PointsMaterial({ color: C.cyan, size: phone ? 0.028 : 0.02, transparent: true, opacity: 0.55, blending: day ? THREE.NormalBlending : THREE.AdditiveBlending, depthWrite: false }));
  scene.add(cloud);

  // ---- gold core + halo
  const core = new THREE.Mesh(new THREE.IcosahedronGeometry(0.34, 4), new THREE.MeshBasicMaterial({ color: C.gold.clone().multiplyScalar(day ? 1 : 1.5) }));
  scene.add(core);
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex(), color: C.gold, transparent: true, opacity: 0.85, blending: THREE.AdditiveBlending, depthWrite: false }));
  halo.scale.set(1.5, 1.5, 1); halo.material.opacity = 0.6; scene.add(halo);

  // ---- orbit rings + floor grid + stars
  const rings = [];
  [[2.55, 0.25, 0], [2.95, -0.35, 0.6], [3.35, 0.12, 1.3]].forEach(([r, tx, tz]) => {
    const m = new THREE.Mesh(new THREE.TorusGeometry(r, 0.006, 6, 200), new THREE.MeshBasicMaterial({ color: C.gold, transparent: true, opacity: 0.35 }));
    m.rotation.set(Math.PI / 2 + tx, 0, tz); scene.add(m); rings.push(m); });
  const grid = new THREE.PolarGridHelper(3.8, 12, 6, 96, C.cyan, C.cyan);
  grid.material.transparent = true; grid.material.opacity = day ? 0.2 : 0.12; grid.position.y = -2.35; scene.add(grid);
  const S = 700, sp = new Float32Array(S * 3);
  for (let i = 0; i < S; i++) { const v = new THREE.Vector3().randomDirection().multiplyScalar(18 + Math.random() * 30); sp.set([v.x, v.y, v.z], i * 3); }
  if (!day) scene.add(new THREE.Points(new THREE.BufferGeometry().setAttribute("position", new THREE.BufferAttribute(sp, 3)),
    new THREE.PointsMaterial({ color: 0x9aa4ff, size: 0.06, transparent: true, opacity: 0.55, depthWrite: false })));

  // ---- the stores
  const maxRev = Math.max(1, ...stores.map(s => s.revenue || 0));
  const nodes = stores.map((s, i) => {
    const live = /live|connected/i.test(s.status), wait = /waiting|ready|draft/i.test(s.status);
    const col = live ? C.good : wait ? C.warn : C.dim;
    const ring = rings[i % rings.length], r = ring.geometry.parameters.radius;
    const size = 0.13 + 0.12 * ((s.revenue || 0) / maxRev);
    const gem = new THREE.Mesh(new THREE.OctahedronGeometry(size, 0), new THREE.MeshBasicMaterial({ color: col.clone().multiplyScalar(day ? 1 : 1.4) }));
    const shell = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.OctahedronGeometry(size * 1.7, 0)),
      new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.6 }));
    const glow = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex(), color: col, transparent: true, opacity: 0.7, blending: THREE.AdditiveBlending, depthWrite: false }));
    glow.scale.set(size * 5, size * 5, 1); glow.material.opacity = 0.45;
    const g = new THREE.Group(); g.add(gem, shell, glow); scene.add(g);
    const beam = new THREE.Line(new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]),
      new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.32 }));
    scene.add(beam);
    const pulse = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex(), color: col, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false }));
    pulse.scale.set(0.28, 0.28, 1); scene.add(pulse);
    const div = document.createElement("div");
    div.className = "holo-label" + (live ? " live" : wait ? " wait" : "");
    div.innerHTML = `<b>${esc(s.store)}</b><span>${s.revenue ? "$" + (+s.revenue).toLocaleString() : esc(s.status)}</span><em>${esc(s.status)}</em>`;
    div.onclick = () => onPick && onPick(s);
    const lab = new CSS2DObject(div); lab.center.set(-0.12, 0.5); g.add(lab);
    return { s, g, gem, shell, beam, pulse, ring, r, a: i / stores.length * Math.PI * 2, speed: 0.12 + i * 0.025, phase: Math.random(), div };
  });

  // ---- composer + bloom
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(256, 256), day ? 0.25 : phone ? 0.5 : 0.6, 0.45, 0.42);
  composer.addPass(bloom); composer.addPass(new OutputPass());

  function size() {
    const w = stage.clientWidth, h = stage.clientHeight; if (!w || !h) return;
    renderer.setSize(w, h, false); composer.setSize(w, h); labels.setSize(w, h);
    camera.aspect = w / h; camera.updateProjectionMatrix();
  }
  const ro = new ResizeObserver(size); ro.observe(stage); size();

  // ---- picking
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2(); let down = null, hover = null;
  const pick = e => { const r = canvas.getBoundingClientRect(); ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera); const hit = ray.intersectObjects(nodes.flatMap(n => [n.gem, n.shell]), false)[0];
    return hit ? nodes.find(n => n.gem === hit.object || n.shell === hit.object) : null; };
  canvas.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener("pointerup", e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) { const n = pick(e); if (n && onPick) onPick(n.s); } down = null; });
  canvas.addEventListener("pointermove", e => { const n = pick(e); if (n !== hover) { hover && hover.div.classList.remove("hot"); hover = n; hover && hover.div.classList.add("hot"); canvas.style.cursor = n ? "pointer" : "grab"; } });

  // ---- loop
  let raf = 0, visible = true, alive = true; const clock = new THREE.Clock(), tmp = new THREE.Vector3();
  function frame() {
    if (!canvas.isConnected) return dispose();
    try { step(); } catch (e) { console.warn("hologram 3D off:", e); dispose(); onFail && onFail(e); return; }
    if (alive && visible && !reduce && document.visibilityState === "visible") raf = requestAnimationFrame(frame);
  }
  function step() {
    const t = clock.getElapsedTime();
    uni.uTime.value = t; wire.rotation.y = t * 0.05; cloud.rotation.y = -t * 0.03;
    core.rotation.set(t * 0.4, t * 0.6, 0); const pulseK = 1 + Math.sin(t * 2) * 0.06; core.scale.setScalar(pulseK); halo.scale.setScalar(1.5 * pulseK);
    rings.forEach((m, i) => { m.rotation.z += (i % 2 ? -1 : 1) * 0.0009; });
    for (const n of nodes) {
      const a = n.a + (reduce ? 0 : t * n.speed);
      tmp.set(Math.cos(a) * n.r, Math.sin(a) * n.r, 0).applyEuler(n.ring.rotation);
      n.g.position.copy(tmp); n.gem.rotation.set(t * 0.8, t * 1.1, 0); n.shell.rotation.set(-t * 0.5, t * 0.3, 0);
      const s = n === hover ? 1.35 : 1; n.g.scale.lerp(tmp.set(s, s, s), 0.15);
      n.beam.geometry.setFromPoints([new THREE.Vector3(), n.g.position]);
      const k = ((t * 0.45 + n.phase) % 1); n.pulse.position.copy(n.g.position).multiplyScalar(1 - k); n.pulse.material.opacity = Math.sin(k * Math.PI);
    }
    controls.update(); composer.render(); labels.render(scene, camera);
    if ((tick = (tick + 1) % 8) === 0) declutter();
  }
  let tick = 0;
  function declutter() {        // labels never sit on top of each other: the farther one fades back
    const order = [...nodes].sort((a, b) => a.g.position.distanceTo(camera.position) - b.g.position.distanceTo(camera.position));
    const placed = [];
    for (const n of order) {
      const r = n.div.getBoundingClientRect(), hit = placed.some(p => r.left < p.right && r.right > p.left && r.top < p.bottom && r.bottom > p.top);
      n.div.classList.toggle("far", hit && n !== hover); if (!hit) placed.push(r);
    }
  }
  const io = new IntersectionObserver(es => { visible = es[0].isIntersecting; if (visible && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } });
  io.observe(stage);
  const vis = () => { if (document.visibilityState === "visible" && visible && !reduce) { cancelAnimationFrame(raf); raf = requestAnimationFrame(frame); } };
  document.addEventListener("visibilitychange", vis);
  if (reduce) controls.addEventListener("change", () => requestAnimationFrame(frame));
  function dispose() {
    alive = false; cancelAnimationFrame(raf); ro.disconnect(); io.disconnect(); document.removeEventListener("visibilitychange", vis);
    controls.dispose(); composer.dispose(); renderer.dispose(); labels.domElement.remove(); _glow = null;
    scene.traverse(o => { o.geometry && o.geometry.dispose(); o.material && (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => { m.map && m.map.dispose(); m.dispose(); }); });
  }
  raf = requestAnimationFrame(frame);
  return { dispose };
}

let _glow;
function glowTex() {
  if (_glow) return _glow;
  const c = document.createElement("canvas"); c.width = c.height = 128; const g = c.getContext("2d");
  const r = g.createRadialGradient(64, 64, 0, 64, 64, 64); r.addColorStop(0, "rgba(255,255,255,1)"); r.addColorStop(0.25, "rgba(255,255,255,.55)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r; g.fillRect(0, 0, 128, 128); _glow = new THREE.CanvasTexture(c); return _glow;
}
