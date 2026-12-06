// Globe des connexions (7 jours). IP locales → campus ; IP publiques → satellites non localisés.
import { THREE, stage, picker, jsonData, esc, TONES } from "./core.js";

const el = document.querySelector("[data-u3d='globe']");
const data = jsonData("globe-data");
const st = el && data ? stage(el, { fov: 40, z: 7, orbit: true, autoRotate: 0.35, minDist: 3.6, maxDist: 12 }) : null;

function latLng(lat, lng, r) {
  const phi = ((90 - lat) * Math.PI) / 180, theta = ((lng + 180) * Math.PI) / 180;
  return new THREE.Vector3(-r * Math.sin(phi) * Math.cos(theta), r * Math.cos(phi), r * Math.sin(phi) * Math.sin(theta));
}
function hash(s) { let h = 2166136261; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return (h >>> 0) / 4294967295; }

if (st) {
  const { scene, camera } = st;
  const R = 2;
  scene.add(new THREE.AmbientLight(0xffffff, 1.6));
  const sun = new THREE.DirectionalLight(0xbcd4ff, 1.2);
  sun.position.set(5, 3, 5);
  scene.add(sun);

  const globe = new THREE.Group();
  scene.add(globe);
  const tex = new THREE.TextureLoader().load(el.dataset.texture);
  tex.colorSpace = THREE.SRGBColorSpace;
  globe.add(new THREE.Mesh(new THREE.SphereGeometry(R, 64, 64), new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0 })));
  // atmosphère
  globe.add(new THREE.Mesh(new THREE.SphereGeometry(R * 1.08, 48, 48), new THREE.MeshBasicMaterial({ color: 0x3b82f6, transparent: true, opacity: 0.12, side: THREE.BackSide })));
  // grille lat/long discrète
  globe.add(new THREE.Mesh(new THREE.SphereGeometry(R * 1.003, 36, 18), new THREE.MeshBasicMaterial({ color: 0x60a5fa, wireframe: true, transparent: true, opacity: 0.06 })));

  const campus = latLng(data.campus.lat, data.campus.lng, R);
  // marqueur du campus
  const base = new THREE.Mesh(new THREE.CircleGeometry(0.09, 32), new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide }));
  base.position.copy(campus.clone().multiplyScalar(1.002));
  base.lookAt(campus.clone().multiplyScalar(2));
  globe.add(base);

  const pickables = [], pulses = [], satellites = [];
  const local = data.points.filter((p) => p.local), remote = data.points.filter((p) => !p.local);

  // IP locales : colonnes plantées sur le campus (hauteur = nombre de connexions)
  local.forEach((p, i) => {
    const jitter = 1.6;
    const pos = latLng(data.campus.lat + (hash(p.ip) - 0.5) * jitter, data.campus.lng + (hash(p.ip + "x") - 0.5) * jitter, R);
    const h = 0.12 + Math.log2(1 + p.total) * 0.12;
    const color = TONES[p.tone];
    const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.025, 0.025, h, 10), new THREE.MeshBasicMaterial({ color }));
    bar.position.copy(pos.clone().normalize().multiplyScalar(R + h / 2));
    bar.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), pos.clone().normalize());
    bar.userData = { p };
    globe.add(bar);
    pickables.push(bar);
    if (p.tone === "danger") {
      const ring = new THREE.Mesh(new THREE.RingGeometry(0.05, 0.08, 32), new THREE.MeshBasicMaterial({ color, transparent: true, side: THREE.DoubleSide }));
      ring.position.copy(pos.clone().multiplyScalar(1.004));
      ring.lookAt(pos.clone().multiplyScalar(2));
      globe.add(ring);
      pulses.push({ ring, off: i });
    }
  });

  // IP publiques : satellites en orbite, reliés au campus par un arc (trafic vers la plateforme)
  remote.forEach((p, i) => {
    const color = TONES[p.tone];
    const sat = new THREE.Mesh(new THREE.OctahedronGeometry(0.13 + Math.log2(1 + p.total) * 0.03), new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.6 }));
    sat.userData = { p };
    scene.add(sat);
    pickables.push(sat);
    const arc = new THREE.Line(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color, transparent: true, opacity: p.tone === "success" ? 0.45 : 0.85 }));
    scene.add(arc);
    satellites.push({ sat, arc, a0: hash(p.ip) * Math.PI * 2, incl: 0.9 + (hash(p.ip + "i") - 0.5) * 0.8, r: R * 1.22 + hash(p.ip + "r") * 0.3, speed: 0.08 + hash(p.ip + "s") * 0.08 });
  });

  // caméra face au campus
  camera.position.copy(campus.clone().normalize().multiplyScalar(7.2).add(new THREE.Vector3(0, 1.2, 0)));

  const tmp = new THREE.Vector3();
  st.onFrame((t, dt, motion) => {
    pulses.forEach(({ ring, off }) => {
      const k = ((t * 0.8 + off * 0.3) % 1);
      ring.scale.setScalar(1 + k * (motion ? 3 : 1));
      ring.material.opacity = motion ? 1 - k : 0.8;
    });
    const campusWorld = globe.localToWorld(campus.clone());
    satellites.forEach((s) => {
      const a = s.a0 + t * s.speed * motion;
      tmp.set(Math.cos(a) * s.r, Math.sin(a) * s.r * Math.sin(s.incl), Math.sin(a) * s.r * Math.cos(s.incl));
      s.sat.position.copy(tmp);
      s.sat.rotation.y += dt * 2;
      const mid = tmp.clone().add(campusWorld).multiplyScalar(0.5).normalize().multiplyScalar(s.r * 1.1);
      s.arc.geometry.setFromPoints(new THREE.QuadraticBezierCurve3(tmp.clone(), mid, campusWorld).getPoints(32));
    });
  });

  picker(st, el, pickables, {
    tip: (o) => {
      const p = o.userData.p;
      return `<strong>${esc(p.ip)}</strong><small>${p.local ? "Réseau local (campus)" : "IP publique — non localisée"}</small>` +
        `${esc(p.status)}<small>${p.total} tentative${p.total > 1 ? "s" : ""} · ${p.failed} échec${p.failed > 1 ? "s" : ""} · ${p.accounts} compte${p.accounts > 1 ? "s" : ""}</small>`;
    },
  });
}
