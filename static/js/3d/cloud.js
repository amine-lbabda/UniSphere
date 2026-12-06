// Nuage 3D « Mes étudiants » : un point par étudiant, couleur = statut, taille = besoin d'accompagnement.
import { THREE, stage, softLights, picker, jsonData, esc, TONES } from "./core.js";

const el = document.querySelector("[data-u3d='cloud']");
const data = jsonData("cloud-data") || [];
let st = null;

function build() {
  st = stage(el, { fov: 45, z: 9, orbit: true, autoRotate: 0.8, minDist: 4, maxDist: 16 });
  if (!st) return;
  const { scene } = st;
  softLights(scene, 1.1);
  // ordre : les plus à risque en haut du globe
  const list = [...data].sort((a, b) => b.score - a.score);
  const n = list.length, R = 3 + Math.min(1.5, n / 80);
  const golden = Math.PI * (3 - Math.sqrt(5));
  const dots = [];
  // sphère guide
  scene.add(new THREE.Mesh(new THREE.SphereGeometry(R * 0.97, 24, 16),
    new THREE.MeshBasicMaterial({ color: 0x6366f1, wireframe: true, transparent: true, opacity: 0.035 })));
  list.forEach((s, i) => {
    const y = n === 1 ? 0 : 1 - (i / (n - 1)) * 2;
    const rad = Math.sqrt(1 - y * y), th = golden * i;
    const pos = new THREE.Vector3(Math.cos(th) * rad, y, Math.sin(th) * rad).multiplyScalar(R);
    const color = TONES[s.tone] ?? TONES.info;
    const size = 0.12 + (s.score / 100) * 0.22;
    const m = new THREE.Mesh(new THREE.SphereGeometry(size, 20, 20),
      new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: s.tone === "danger" ? 0.45 : 0.2, roughness: 0.4 }));
    m.position.copy(pos);
    m.userData = { s, base: size, onEnter: () => m.scale.setScalar(1.6), onLeave: () => m.scale.setScalar(1) };
    if (s.absent) {
      const halo = new THREE.Mesh(new THREE.TorusGeometry(size + 0.07, 0.02, 6, 32), new THREE.MeshBasicMaterial({ color: 0x38bdf8 }));
      m.add(halo);
      m.userData.halo = halo;
    }
    scene.add(m);
    dots.push(m);
  });
  st.onFrame((t, dt, motion) => {
    dots.forEach((d, i) => {
      if (d.userData.s.tone === "danger") d.material.emissiveIntensity = 0.35 + Math.sin(t * 3 + i) * 0.2 * motion;
      if (d.userData.halo) d.userData.halo.lookAt(st.camera.position);
    });
  });
  picker(st, el, dots, {
    tip: (o) => {
      const s = o.userData.s;
      return `<strong>${esc(s.name)}</strong><small>${esc(s.program)}</small>${esc(s.status)} · score ${s.score}` +
        (s.absent ? "<small>🏖️ En absence</small>" : "") + (s.followup ? `<small>Suivi : ${esc(s.followup)}</small>` : "") +
        "<small>Cliquez pour ouvrir la fiche</small>";
    },
    click: (o) => { window.location.href = o.userData.s.url; },
  });
}

// bascule Liste / Vue 3D (mémorisée)
const KEY = "unisphere.students.view";
const list = document.getElementById("ts-list-view");
const wrap = document.getElementById("ts-cloud-view");
const buttons = document.querySelectorAll("[data-view]");
function show(view) {
  const is3d = view === "3d" && data.length;
  if (list) list.hidden = is3d;
  if (wrap) wrap.hidden = !is3d;
  buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.view === (is3d ? "3d" : "list"))));
  if (is3d && !st) build();
  try { localStorage.setItem(KEY, is3d ? "3d" : "list"); } catch (e) { /* stockage indisponible */ }
}
buttons.forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
let saved = "list";
try { saved = localStorage.getItem(KEY) || "list"; } catch (e) { /* stockage indisponible */ }
const forced = new URLSearchParams(location.search).get("vue"); // lien direct : ?vue=3d
show(forced === "3d" || forced === "liste" ? (forced === "3d" ? "3d" : "list") : saved);
