// Amphithéâtre 3D : un siège par étudiant attendu ; les sièges s'allument à l'arrivée (carte ou ajout manuel).
import { THREE, stage, softLights, picker, jsonData, esc, accent } from "./core.js";

const el = document.querySelector("[data-u3d='amphi']");
const data = jsonData("amphi-data");
const st = el && data ? stage(el, { fov: 42, z: 14, orbit: true, minDist: 7, maxDist: 24 }) : null;

if (st) {
  const { scene, camera, controls } = st;
  camera.position.set(0, 9, 13);
  controls.target.set(0, 1.2, -2);
  controls.maxPolarAngle = Math.PI / 2.1;
  softLights(scene, 1.05);
  const spot = new THREE.SpotLight(0xffffff, 40, 40, 0.6, 0.5);
  spot.position.set(0, 12, 6);
  scene.add(spot);

  // estrade + bureau de l'enseignant (la caméra est à sa place)
  const floor = new THREE.Mesh(new THREE.CircleGeometry(18, 64), new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.9 }));
  floor.rotation.x = -Math.PI / 2;
  floor.position.z = 2.4;
  scene.add(floor);
  const stageMesh = new THREE.Mesh(new THREE.BoxGeometry(6, 0.3, 2), new THREE.MeshStandardMaterial({ color: 0x94a3b8 }));
  stageMesh.position.set(0, 0.15, 2.4);
  scene.add(stageMesh);
  const desk = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.8, 0.8), new THREE.MeshStandardMaterial({ color: 0x8b5e34, roughness: 0.7 }));
  desk.position.set(0, 0.7, 2.6);
  scene.add(desk);

  // gradin = secteur d'anneau extrudé vers le haut (face au tableau)
  const tierMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.85 });
  function tierMesh(rIn, rOut, height) {
    const a0 = Math.PI * 0.03, a1 = Math.PI * 0.97;
    const sh = new THREE.Shape();
    sh.absarc(0, 0, rOut, a0, a1, false);
    sh.absarc(0, 0, rIn, a1, a0, true);
    const g = new THREE.ExtrudeGeometry(sh, { depth: height, bevelEnabled: false, curveSegments: 48 });
    const m = new THREE.Mesh(g, tierMat);
    m.rotation.x = -Math.PI / 2; // la forme (x, y) se couche : y devient -z, l'extrusion monte
    m.position.set(0, 0, 2.4);
    return m;
  }

  // rangées en arc de cercle, de plus en plus hautes
  const seats = [];
  const total = Math.min(data.seats, 160);
  let placed = 0, row = 0;
  while (placed < total) {
    const radius = 4 + row * 1.25;
    const perRow = Math.min(total - placed, Math.floor((Math.PI * 0.9 * radius) / 0.9));
    const h = row * 0.45;
    scene.add(tierMesh(radius - 0.62, radius + 0.62, h + 0.45));
    for (let i = 0; i < perRow; i++) {
      const a = Math.PI * 0.05 + (Math.PI * 0.9 * (i + 0.5)) / perRow;
      seats.push({ x: Math.cos(a) * radius, z: 2.4 - Math.sin(a) * radius, h: h + 0.45, row, front: Math.abs(i - (perRow - 1) / 2) });
    }
    placed += perRow;
    row += 1;
  }
  // devant au centre d'abord : les premiers arrivés s'assoient au plus près du tableau
  const order = seats.map((s, i) => i).sort((i, j) => seats[i].row - seats[j].row || seats[i].front - seats[j].front);

  const seatGeo = new THREE.BoxGeometry(0.55, 0.5, 0.5);
  const offMat = new THREE.MeshStandardMaterial({ color: 0x64748b, roughness: 0.7 });
  const onColor = new THREE.Color(0x10b981);
  const meshes = seats.map((s) => {
    const m = new THREE.Mesh(seatGeo, offMat);
    m.position.set(s.x, s.h + 0.25, s.z);
    m.lookAt(0, s.h + 0.25, 2.4);
    scene.add(m);
    return m;
  });

  const headGeo = new THREE.SphereGeometry(0.2, 18, 18), bodyGeo = new THREE.CapsuleGeometry(0.18, 0.3, 6, 12);
  const people = [];
  function seatStudent(p, k, animate) {
    const idx = order[k];
    if (idx === undefined) return;
    const m = meshes[idx];
    const mat = new THREE.MeshStandardMaterial({ color: onColor, emissive: onColor, emissiveIntensity: 0.5 });
    m.material = mat;
    const color = new THREE.Color(p.card ? accent() : "#f59e0b");
    const figure = new THREE.Group();
    const body = new THREE.Mesh(bodyGeo, new THREE.MeshStandardMaterial({ color }));
    body.position.y = 0.55;
    const head = new THREE.Mesh(headGeo, new THREE.MeshStandardMaterial({ color: 0xfcd9b6 }));
    head.position.y = 0.98;
    figure.add(body, head);
    figure.position.copy(m.position);
    scene.add(figure);
    m.userData = { p };
    body.userData = { p };
    head.userData = { p };
    people.push({ figure, mat, t0: animate ? -1 : 999, body, head });
  }
  data.present.forEach((p, k) => seatStudent(p, k, p.fresh || st.motion));

  let clockStart = null;
  st.onFrame((t, dt, motion) => {
    if (clockStart === null) clockStart = t;
    people.forEach((pp, i) => {
      if (pp.t0 === -1) pp.t0 = t + (data.present[i]?.fresh ? 0.2 : i * 0.06);
      const k = Math.min(1, Math.max(0, (t - pp.t0) / 0.6));
      const e = 1 - Math.pow(1 - k, 3);
      pp.figure.scale.setScalar(motion ? Math.max(0.001, e) : 1);
      pp.figure.position.y = meshes[order[i]].position.y + (motion ? (1 - e) * 1.5 : 0);
      pp.mat.emissiveIntensity = 0.35 + (data.present[i]?.fresh ? Math.abs(Math.sin(t * 4)) * 0.6 * motion : 0);
    });
  });

  picker(st, el, () => [...meshes, ...people.flatMap((p) => [p.body, p.head])], {
    tip: (o) => o.userData.p
      ? `<strong>${esc(o.userData.p.name)}</strong><small>Arrivé(e) à ${esc(o.userData.p.time)} · ${o.userData.p.card ? "🪪 carte" : "✍️ ajout manuel"}</small>`
      : "<small>Place libre</small>",
  });

  // exposé pour la mise à jour en direct (voir le script de la page)
  window.uAmphiArrive = () => {
    const k = people.length;
    seatStudent({ name: "Nouvel arrivant…", time: "maintenant", card: true, fresh: true }, k, true);
    data.present.push({ fresh: true });
  };
}
