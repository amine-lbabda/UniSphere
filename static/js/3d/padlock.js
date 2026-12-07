// Cadenas 3D : fermé (rouge) quand un compte est verrouillé ; s'ouvre (vert) au clic sur « Déverrouiller ».
import { THREE, stage, softLights } from "./core.js";

const RED = new THREE.Color(0xef4444), GREEN = new THREE.Color(0x10b981);

function build(el) {
  const st = stage(el, { fov: 35, z: 6 });
  if (!st) return null;
  const { scene } = st;
  softLights(scene, 1.2);
  const lock = new THREE.Group();
  scene.add(lock);

  const metal = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.9, roughness: 0.25 });
  const bodyMat = new THREE.MeshStandardMaterial({ color: RED.clone(), metalness: 0.4, roughness: 0.35, emissive: RED.clone(), emissiveIntensity: 0.15 });
  const sh = new THREE.Shape();
  const w = 1.5, h = 1.2, r = 0.22;
  sh.moveTo(-w / 2 + r, -h / 2);
  sh.lineTo(w / 2 - r, -h / 2); sh.quadraticCurveTo(w / 2, -h / 2, w / 2, -h / 2 + r);
  sh.lineTo(w / 2, h / 2 - r); sh.quadraticCurveTo(w / 2, h / 2, w / 2 - r, h / 2);
  sh.lineTo(-w / 2 + r, h / 2); sh.quadraticCurveTo(-w / 2, h / 2, -w / 2, h / 2 - r);
  sh.lineTo(-w / 2, -h / 2 + r); sh.quadraticCurveTo(-w / 2, -h / 2, -w / 2 + r, -h / 2);
  const bodyGeo = new THREE.ExtrudeGeometry(sh, { depth: 0.55, bevelEnabled: true, bevelSize: 0.06, bevelThickness: 0.06, bevelSegments: 4 });
  bodyGeo.center();
  const body = new THREE.Mesh(bodyGeo, bodyMat);
  body.position.y = -0.45;
  lock.add(body);
  // trou de serrure
  const holeMat = new THREE.MeshStandardMaterial({ color: 0x0f172a });
  const hole = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.1, 24), holeMat);
  hole.rotation.x = Math.PI / 2; hole.position.set(0, -0.35, 0.33);
  const slot = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.26, 0.1), holeMat);
  slot.position.set(0, -0.53, 0.33);
  lock.add(hole, slot);
  // anse : demi-tore + deux montants ; pivote autour du montant gauche
  const pivot = new THREE.Group();
  pivot.position.set(-0.45, 0.15, 0);
  lock.add(pivot);
  const arc = new THREE.Mesh(new THREE.TorusGeometry(0.45, 0.1, 20, 48, Math.PI), metal);
  arc.position.set(0.45, 0.45, 0);
  const legL = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.1, 0.5, 20), metal);
  legL.position.set(0, 0.2, 0);
  const legR = legL.clone();
  legR.position.set(0.9, 0.2, 0);
  pivot.add(arc, legL, legR);

  const state = { open: el.dataset.locked !== "1" ? 1 : 0, target: el.dataset.locked !== "1" ? 1 : 0 };
  let tx = 0;
  el.addEventListener("pointermove", (e) => { const rr = el.getBoundingClientRect(); tx = ((e.clientX - rr.left) / rr.width - 0.5) * 1.2; });
  el.addEventListener("pointerleave", () => { tx = 0; });

  st.onFrame((t, dt, motion) => {
    state.open += (state.target - state.open) * (motion ? Math.min(1, dt * 5) : 1);
    const k = state.open;
    pivot.position.y = 0.15 + k * 0.45;          // l'anse sort du corps…
    pivot.rotation.y = -k * 2.2 * Math.min(1, k * 1.4); // …puis pivote
    bodyMat.color.copy(RED).lerp(GREEN, k);
    bodyMat.emissive.copy(RED).lerp(GREEN, k);
    bodyMat.emissiveIntensity = 0.15 + (state.target === 0 ? Math.abs(Math.sin(t * 2.5)) * 0.25 * motion : 0.1);
    lock.rotation.y += ((motion ? Math.sin(t * 0.9) * 0.35 : 0) + tx - lock.rotation.y) * 0.06;
    // petite secousse tant que c'est verrouillé
    lock.rotation.z = state.target === 0 ? Math.sin(t * 20) * 0.02 * motion * (Math.sin(t * 0.7) > 0.85 ? 1 : 0) : 0;
  });
  return { open: () => { state.target = 1; }, motion: st.motion };
}

document.querySelectorAll("[data-u3d='padlock']").forEach((el) => {
  const lock = build(el);
  if (!lock || !el.id) return;
  // formulaires « Déverrouiller » liés à ce cadenas : animation, puis envoi
  document.querySelectorAll(`form[data-unlock-with='${el.id}']`).forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (form.dataset.sent) return;
      e.preventDefault();
      form.dataset.sent = "1";
      lock.open();
      setTimeout(() => form.submit(), lock.motion ? 900 : 150);
    });
  });
});
