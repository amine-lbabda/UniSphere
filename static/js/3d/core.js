/*
 * UniSphere 3D — socle commun (Three.js, chargé localement).
 * - stage(el) : moteur de rendu qui suit la taille du conteneur et se met en pause hors écran ;
 * - respecte « Réduire les animations » (Paramètres) et prefers-reduced-motion ;
 * - sans WebGL, le contenu de repli (.u3d-fallback) reste affiché.
 */
import * as THREE from "../../vendor/three/three.module.min.js";
import { OrbitControls } from "../../vendor/three/OrbitControls.js";

export { THREE, OrbitControls };

export const reduced = () =>
  document.body.dataset.motion === "reduce" || matchMedia("(prefers-reduced-motion: reduce)").matches;

export function webglOK() {
  try {
    const c = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (c.getContext("webgl2") || c.getContext("webgl")));
  } catch (e) {
    return false;
  }
}

/** Couleur principale choisie dans Paramètres → Apparence. */
export function accent(fallback = "#6366f1") {
  const v = getComputedStyle(document.body).getPropertyValue("--pref").trim();
  return v || fallback;
}

export const isDark = () => document.body.classList.contains("theme-study") ||
  document.documentElement.dataset.theme === "study" || document.body.dataset.theme === "study";

/** Lit un bloc {{ data|json_script:"id" }}. */
export function jsonData(id) {
  const n = document.getElementById(id);
  return n ? JSON.parse(n.textContent) : null;
}

/**
 * Crée une scène dans `el`. Renvoie { scene, camera, renderer, controls, onFrame(fn), render() }.
 */
export function stage(el, { fov = 45, z = 6, orbit = false, autoRotate = 0, minDist, maxDist } = {}) {
  if (!el || !webglOK()) return null;
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const canvas = renderer.domElement;
  canvas.className = "u3d-canvas";
  canvas.setAttribute("aria-hidden", "true");
  el.appendChild(canvas);
  el.classList.add("u3d-on");

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(fov, 1, 0.1, 1000);
  camera.position.set(0, 0, z);

  let controls = null;
  if (orbit) {
    controls = new OrbitControls(camera, canvas);
    controls.enableDamping = true;
    controls.enablePan = false;
    controls.autoRotate = !reduced() && autoRotate > 0;
    controls.autoRotateSpeed = autoRotate;
    if (minDist) controls.minDistance = minDist;
    if (maxDist) controls.maxDistance = maxDist;
  }

  const frames = [];
  const clock = new THREE.Clock();
  let visible = true, running = false, dirty = true;
  const api = {
    THREE, scene, camera, renderer, controls, canvas, motion: reduced() ? 0 : 1,
    onFrame(fn) { frames.push(fn); },
    render() { dirty = true; renderer.render(scene, api.camera); },
    get dirty() { return dirty; },
  };

  function resize() {
    const w = el.clientWidth || 300, h = el.clientHeight || 300;
    renderer.setSize(w, h, false);
    if (api.camera.isPerspectiveCamera) {
      api.camera.aspect = w / h;
      api.camera.updateProjectionMatrix();
    }
    dirty = true;
  }

  const motion = api.motion;
  function loop() {
    if (!visible) { running = false; return; }
    running = true;
    const dt = Math.min(clock.getDelta(), 0.05);
    const t = clock.elapsedTime;
    frames.forEach((fn) => fn(t, dt * motion, motion));
    if (controls) controls.update();
    renderer.render(scene, api.camera);
    dirty = false;
    requestAnimationFrame(loop);
  }
  new ResizeObserver(resize).observe(el);
  resize();
  new IntersectionObserver((entries) => {
    visible = entries[0].isIntersecting;
    if (visible && !running) { clock.getDelta(); loop(); }
  }).observe(el);

  return api;
}

/** Lumières douces standard. */
export function softLights(scene, intensity = 1) {
  scene.add(new THREE.AmbientLight(0xffffff, 0.65 * intensity));
  const key = new THREE.DirectionalLight(0xffffff, 1.1 * intensity);
  key.position.set(3, 4, 5);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0x88aaff, 0.5 * intensity);
  rim.position.set(-4, -2, -3);
  scene.add(rim);
}

/** Étiquette texte toujours face caméra (sprite à texture canvas). */
export function label(text, { size = 0.32, color = "#0f172a", bg = "rgba(255,255,255,.92)", bold = true } = {}) {
  const pad = 18, fontPx = 48;
  const c = document.createElement("canvas");
  const ctx = c.getContext("2d");
  const font = `${bold ? "700" : "500"} ${fontPx}px Inter, system-ui, sans-serif`;
  ctx.font = font;
  const w = Math.ceil(ctx.measureText(text).width) + pad * 2, h = fontPx + pad * 1.4;
  c.width = w; c.height = h;
  ctx.font = font;
  if (bg) {
    ctx.fillStyle = bg;
    const r = h / 2;
    ctx.beginPath();
    ctx.roundRect ? ctx.roundRect(0, 0, w, h, r) : ctx.rect(0, 0, w, h);
    ctx.fill();
  }
  ctx.fillStyle = color;
  ctx.textBaseline = "middle";
  ctx.fillText(text, pad, h / 2 + 2);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false }));
  sprite.scale.set(size * (w / h), size, 1);
  return sprite;
}

/**
 * Survol / clic sur des objets 3D : `tip(obj)` renvoie le texte de l'infobulle,
 * `click(obj)` est appelé au clic. Les objets portent leurs données dans userData.
 */
export function picker(st, el, objects, { tip, click } = {}) {
  const ray = new THREE.Raycaster();
  ray.params.Points = { threshold: 0.12 };
  const mouse = new THREE.Vector2();
  const box = document.createElement("div");
  box.className = "u3d-tip";
  box.hidden = true;
  el.appendChild(box);
  let hovered = null;
  function pick(e) {
    const r = st.canvas.getBoundingClientRect();
    mouse.x = ((e.clientX - r.left) / r.width) * 2 - 1;
    mouse.y = -((e.clientY - r.top) / r.height) * 2 + 1;
    ray.setFromCamera(mouse, st.camera);
    const list = typeof objects === "function" ? objects() : objects;
    const hit = ray.intersectObjects(list, false)[0];
    return hit ? hit.object : null;
  }
  st.canvas.addEventListener("pointermove", (e) => {
    const o = pick(e);
    if (o !== hovered) {
      if (hovered && hovered.userData.onLeave) hovered.userData.onLeave();
      hovered = o;
      if (o && o.userData.onEnter) o.userData.onEnter();
    }
    const text = o && tip ? tip(o) : "";
    if (text) {
      const r = el.getBoundingClientRect();
      box.innerHTML = text;
      box.hidden = false;
      box.style.left = `${e.clientX - r.left + 14}px`;
      box.style.top = `${e.clientY - r.top + 14}px`;
    } else {
      box.hidden = true;
    }
    st.canvas.style.cursor = o && click ? "pointer" : "";
  });
  st.canvas.addEventListener("pointerleave", () => { box.hidden = true; });
  if (click) {
    let down = null;
    st.canvas.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
    st.canvas.addEventListener("pointerup", (e) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return; // glisser ≠ cliquer
      const o = pick(e);
      if (o) click(o);
    });
  }
}

export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/** Couleurs de statut communes (texte + icône à côté, jamais la couleur seule). */
export const TONES = { success: 0x10b981, warn: 0xf59e0b, danger: 0xef4444, info: 0x6366f1, muted: 0x94a3b8 };

/** Texture ronde avec initiales (remplacée par la photo si fournie). */
export function faceTexture(initials, color = "#6366f1", photo = "") {
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const g = c.getContext("2d");
  const draw = (img) => {
    g.clearRect(0, 0, 256, 256);
    if (img) {
      const s = Math.min(img.width, img.height);
      g.drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 256, 256);
    } else {
      const grad = g.createLinearGradient(0, 0, 256, 256);
      grad.addColorStop(0, color);
      grad.addColorStop(1, "#1e1b4b");
      g.fillStyle = grad;
      g.fillRect(0, 0, 256, 256);
      g.fillStyle = "#fff";
      g.font = "800 104px Inter, system-ui, sans-serif";
      g.textAlign = "center";
      g.textBaseline = "middle";
      g.fillText(initials || "?", 128, 136);
    }
    tex.needsUpdate = true;
  };
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  draw(null);
  if (photo) {
    const img = new Image();
    img.onload = () => draw(img);
    img.src = photo;
  }
  return tex;
}
