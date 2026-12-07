// Organigramme 3D : administration (haut) → enseignants → groupes → étudiants (nuages de points).
import { THREE, stage, softLights, label, picker, jsonData, esc } from "./core.js";

const el = document.querySelector("[data-u3d='org']");
const data = jsonData("org-data");
const st = el && data ? stage(el, { fov: 45, z: 11, orbit: true, autoRotate: 0.4, minDist: 5, maxDist: 24 }) : null;

const COL = { root: 0x6366f1, admin: 0xa78bfa, teacher: 0xf59e0b, group: 0x06b6d4, student: 0x10b981 };

if (st) {
  const { scene, camera, controls } = st;
  camera.position.set(0, 1.5, 12.5);
  controls.target.set(0, 0.2, 0);
  softLights(scene, 1.1);

  const pickables = [];
  const Y = { root: 4, admin: 2.6, teacher: 0.6, group: -1.6, student: -3 };
  function ring(items, radius, y) {
    return items.map((_, i) => {
      const a = (i / Math.max(1, items.length)) * Math.PI * 2;
      return items.length === 1 ? new THREE.Vector3(0, y, 0) : new THREE.Vector3(Math.cos(a) * radius, y, Math.sin(a) * radius);
    });
  }
  function sphere(pos, r, color, payload) {
    const m = new THREE.Mesh(new THREE.SphereGeometry(r, 28, 28), new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: 0.25, roughness: 0.4 }));
    m.position.copy(pos);
    m.userData = { ...payload, onEnter: () => m.scale.setScalar(1.3), onLeave: () => m.scale.setScalar(1) };
    scene.add(m);
    if (payload) pickables.push(m);
    return m;
  }
  const lineMat = (color, opacity = 0.35) => new THREE.LineBasicMaterial({ color, transparent: true, opacity });
  function link(a, b, color, opacity) {
    scene.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([a, b]), lineMat(color, opacity)));
  }

  const root = new THREE.Vector3(0, Y.root, 0);
  sphere(root, 0.55, COL.root, { tip: "<strong>UniSphere</strong><small>Plateforme</small>" });
  const rootTag = label("UniSphere", { size: 0.45 });
  rootTag.position.set(1.6, Y.root, 0);
  scene.add(rootTag);

  const adminPos = ring(data.admins, 1.8, Y.admin);
  data.admins.forEach((a, i) => {
    sphere(adminPos[i], 0.3, COL.admin, { tip: `<strong>${esc(a.name)}</strong><small>Administrateur</small>`, url: a.url });
    link(root, adminPos[i], COL.admin, 0.5);
  });

  const tPos = ring(data.teachers, Math.max(3, data.teachers.length * 0.35), Y.teacher);
  const tIndex = {};
  data.teachers.forEach((t, i) => {
    tIndex[t.id] = tPos[i];
    sphere(tPos[i], 0.26, COL.teacher, { tip: `<strong>${esc(t.name)}</strong><small>Enseignant · cliquez pour la fiche</small>`, url: t.url });
    link(root, tPos[i], COL.teacher, 0.18);
    if (data.teachers.length <= 14) {
      const tag = label(t.name.split(" ")[0], { size: 0.34 });
      tag.position.copy(tPos[i]).add(new THREE.Vector3(0, 0.5, 0));
      scene.add(tag);
    }
  });

  const gPos = ring(data.groups, Math.max(3.5, data.groups.length * 0.6), Y.group);
  const clouds = [];
  data.groups.forEach((g, i) => {
    const p = gPos[i];
    const box = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.6, 0.6), new THREE.MeshStandardMaterial({ color: COL.group, emissive: COL.group, emissiveIntensity: 0.2, roughness: 0.35 }));
    box.position.copy(p);
    box.userData = {
      tip: `<strong>Groupe ${esc(g.name)}</strong><small>${esc(g.program)}</small>${g.students} étudiant${g.students > 1 ? "s" : ""} · ${g.teachers.length} référent${g.teachers.length > 1 ? "s" : ""}<small>Cliquez pour gérer le groupe</small>`,
      url: g.url, onEnter: () => box.scale.setScalar(1.25), onLeave: () => box.scale.setScalar(1),
    };
    scene.add(box);
    pickables.push(box);
    const tag = label(g.name, { size: 0.4 });
    tag.position.copy(p).add(new THREE.Vector3(0, 0.65, 0));
    scene.add(tag);
    // référents → groupe (sinon rattaché à la plateforme, en pointillé)
    if (g.teachers.length) g.teachers.forEach((tid) => tIndex[tid] && link(tIndex[tid], p, COL.group, 0.55));
    else {
      const l = new THREE.Line(new THREE.BufferGeometry().setFromPoints([root, p]), new THREE.LineDashedMaterial({ color: 0x94a3b8, dashSize: 0.2, gapSize: 0.15, transparent: true, opacity: 0.4 }));
      l.computeLineDistances();
      scene.add(l);
    }
    // étudiants : nuage de points sous le groupe
    const n = Math.min(g.students, 60), pts = [];
    for (let k = 0; k < n; k++) {
      const a = k * 2.399, r = 0.15 + Math.sqrt(k / Math.max(1, n)) * 0.9;
      pts.push(p.x + Math.cos(a) * r, Y.student + (Math.sin(k * 7.1) * 0.15), p.z + Math.sin(a) * r);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    const cloud = new THREE.Points(geo, new THREE.PointsMaterial({ color: COL.student, size: 0.12 }));
    scene.add(cloud);
    clouds.push(cloud);
    if (n) link(p, new THREE.Vector3(p.x, Y.student, p.z), COL.student, 0.3);
  });

  // étudiants sans groupe
  if (data.ungrouped) {
    const n = Math.min(data.ungrouped, 80), pts = [];
    for (let k = 0; k < n; k++) pts.push((Math.random() - 0.5) * 2, Y.student - 1.1 + Math.random() * 0.3, (Math.random() - 0.5) * 2);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
    scene.add(new THREE.Points(geo, new THREE.PointsMaterial({ color: 0x94a3b8, size: 0.1, transparent: true, opacity: 0.7 })));
    const tag = label(`${data.ungrouped} sans groupe`, { size: 0.34 });
    tag.position.set(1.8, Y.student - 0.9, 0);
    scene.add(tag);
  }

  st.onFrame((t, dt, motion) => {
    clouds.forEach((c, i) => { c.rotation.y += dt * 0.3; c.position.y = Math.sin(t + i) * 0.05 * motion; });
  });

  picker(st, el, pickables, {
    tip: (o) => o.userData.tip,
    click: (o) => { if (o.userData.url) window.location.href = o.userData.url; },
  });
}
