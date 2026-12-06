// Graphiques 3D du tableau de bord : anneau des rôles et barres des connexions (14 jours).
import { THREE, stage, softLights, label, picker, jsonData, esc } from "./core.js";

const ROLE_COLORS = [0x06b6d4, 0xf59e0b, 0xa78bfa];

function donut(el, d) {
  const st = stage(el, { fov: 38, z: 7 });
  if (!st) return;
  const { scene, camera } = st;
  // distance calculée pour que l'anneau (et ses étiquettes) tienne aussi en largeur
  const fit = () => {
    const half = Math.tan((camera.fov * Math.PI) / 360);
    const need = Math.max(3.4 / half, 3.4 / (half * camera.aspect));
    const dir = new THREE.Vector3(0, 0.6, 0.8).normalize();
    camera.position.copy(dir.multiplyScalar(need));
    camera.lookAt(0, 0.2, 0);
  };
  softLights(scene, 1.15);
  const total = d.data.reduce((a, b) => a + b, 0) || 1;
  const group = new THREE.Group();
  scene.add(group);
  const segs = [];
  let start = Math.PI / 2;
  d.data.forEach((v, i) => {
    if (!v) return;
    const angle = (v / total) * Math.PI * 2;
    const gap = d.data.filter(Boolean).length > 1 ? 0.03 : 0;
    const sh = new THREE.Shape();
    sh.absarc(0, 0, 2, start + gap, start + angle - gap, false);
    sh.absarc(0, 0, 1.15, start + angle - gap, start + gap, true);
    const h = 0.35 + (v / total) * 0.55; // la part la plus grande est aussi la plus haute
    const geo = new THREE.ExtrudeGeometry(sh, { depth: h, bevelEnabled: true, bevelThickness: 0.03, bevelSize: 0.03, bevelSegments: 3, curveSegments: 64 });
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: ROLE_COLORS[i % 3], roughness: 0.35, metalness: 0.1 }));
    m.rotation.x = -Math.PI / 2;
    const mid = start + angle / 2;
    m.userData = {
      dir: new THREE.Vector3(Math.cos(mid), 0, -Math.sin(mid)), lift: 0,
      tip: `<strong>${esc(d.labels[i])}</strong>${v} compte${v > 1 ? "s" : ""} · ${Math.round((100 * v) / total)} %`,
      onEnter: () => { m.userData.lift = 1; }, onLeave: () => { m.userData.lift = 0; },
    };
    group.add(m);
    segs.push(m);
    const tag = label(`${Math.round((100 * v) / total)} %`, { size: 0.3 });
    tag.position.set(Math.cos(mid) * 2.55, h + 0.25, -Math.sin(mid) * 2.55);
    group.add(tag);
    start += angle;
  });
  const center = label(String(total), { size: 0.55, bg: null });
  center.position.set(0, 0.35, 0);
  group.add(center);
  st.onFrame((t, dt, motion) => {
    fit();
    group.rotation.y += dt * 0.15;
    segs.forEach((m) => {
      const target = m.userData.dir.clone().multiplyScalar(m.userData.lift * 0.25);
      m.position.lerp(target, 0.15);
    });
  });
  picker(st, el, segs, { tip: (o) => o.userData.tip });
}

function bars(el, d) {
  const st = stage(el, { fov: 35, z: 12 });
  if (!st) return;
  const { scene, camera } = st;
  const n = d.data.length, max = Math.max(1, ...d.data), W = 0.5, gap = 0.22, span = n * (W + gap);
  const fit = () => {
    const half = Math.tan((camera.fov * Math.PI) / 360);
    const dist = Math.max((span / 2 + 1) / (half * camera.aspect), 3.2 / half);
    camera.position.set(0, dist * 0.32, dist);
    camera.lookAt(0, 1.2, 0);
  };
  softLights(scene, 1.15);
  const group = new THREE.Group();
  scene.add(group);
  const floor = new THREE.Mesh(new THREE.BoxGeometry(span + 0.6, 0.08, 1.4), new THREE.MeshStandardMaterial({ color: 0xe2e8f0 }));
  floor.position.y = -0.04;
  group.add(floor);
  const items = [];
  d.data.forEach((v, i) => {
    const h = Math.max(0.04, (v / max) * 3.2);
    const today = i === n - 1;
    const color = today ? 0x6366f1 : 0x10b981;
    const geo = new THREE.BoxGeometry(W, 1, W);
    geo.translate(0, 0.5, 0); // pousse depuis le sol
    const m = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.35, emissive: color, emissiveIntensity: 0.08 }));
    m.position.x = -span / 2 + W / 2 + i * (W + gap) + gap / 2;
    m.scale.y = st.motion ? 0.001 : h;
    m.userData = {
      h, delay: i * 0.05,
      tip: `<strong>${esc(d.labels[i])}${today ? " (aujourd’hui)" : ""}</strong>${v} connexion${v > 1 ? "s" : ""}`,
      onEnter: () => m.material.emissiveIntensity = 0.45, onLeave: () => m.material.emissiveIntensity = 0.08,
    };
    group.add(m);
    items.push(m);
    if (i % 4 === 1 || today) {
      const tag = label(d.labels[i], { size: 0.42, bg: null, color: "#64748b", bold: false });
      tag.position.set(m.position.x, -0.35, 0.6);
      group.add(tag);
    }
    if (v === max && v > 0) {
      const tag = label(`max ${v}`, { size: 0.45 });
      tag.position.set(m.position.x, h + 0.4, 0);
      group.add(tag);
    }
  });
  let tx = 0;
  el.addEventListener("pointermove", (e) => { const r = el.getBoundingClientRect(); tx = ((e.clientX - r.left) / r.width - 0.5) * 0.5; });
  el.addEventListener("pointerleave", () => { tx = 0; });
  st.onFrame((t) => {
    fit();
    group.rotation.y += (tx - group.rotation.y) * 0.05;
    items.forEach((m) => {
      if (m.scale.y < m.userData.h) {
        const k = Math.min(1, Math.max(0, (t - m.userData.delay) / 0.8));
        m.scale.y = Math.max(0.001, m.userData.h * (1 - Math.pow(1 - k, 3)));
      }
    });
  });
  picker(st, el, items, { tip: (o) => o.userData.tip });
}

const roles = document.querySelector("[data-u3d='roles']");
if (roles) donut(roles, jsonData("raw-roles"));
const logins = document.querySelector("[data-u3d='logins']");
if (logins) bars(logins, jsonData("raw-logins"));
