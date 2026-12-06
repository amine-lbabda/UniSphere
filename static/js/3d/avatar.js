// Avatar 3D : médaillon (photo ou initiales) + anneau orbital aux couleurs de l'utilisateur.
import { THREE, stage, softLights, accent } from "./core.js";

function initialsTexture(text, color) {
  const c = document.createElement("canvas");
  c.width = c.height = 512;
  const g = c.getContext("2d");
  const grad = g.createLinearGradient(0, 0, 512, 512);
  grad.addColorStop(0, color);
  grad.addColorStop(1, "#0e7490");
  g.fillStyle = grad;
  g.fillRect(0, 0, 512, 512);
  g.fillStyle = "#fff";
  g.font = "800 230px Inter, system-ui, sans-serif";
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.fillText(text, 256, 270);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

function coverTexture(img) {
  // recadrage carré centré pour que la photo ne soit pas déformée sur le disque
  const s = Math.min(img.width, img.height);
  const c = document.createElement("canvas");
  c.width = c.height = 512;
  c.getContext("2d").drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 512, 512);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

document.querySelectorAll("[data-u3d='avatar']").forEach((el) => {
  const st = stage(el, { fov: 35, z: 5.2 });
  if (!st) return;
  const { scene } = st;
  const color = accent();
  softLights(scene, 1.1);

  const group = new THREE.Group();
  scene.add(group);
  const face = new THREE.MeshStandardMaterial({ map: initialsTexture(el.dataset.initials || "?", color), roughness: 0.45, metalness: 0.05 });
  const rim = new THREE.MeshStandardMaterial({ color, roughness: 0.25, metalness: 0.7 });
  // tranche + dos métalliques ; la face avant est un disque (UV droites : la photo n'est pas tournée)
  const coin = new THREE.Mesh(new THREE.CylinderGeometry(1.25, 1.25, 0.18, 96), rim);
  coin.rotation.x = Math.PI / 2;
  group.add(coin);
  const front = new THREE.Mesh(new THREE.CircleGeometry(1.22, 96), face);
  front.position.z = 0.091;
  group.add(front);
  // biseau brillant
  const bevel = new THREE.Mesh(new THREE.TorusGeometry(1.27, 0.06, 24, 120), rim);
  bevel.position.z = 0.09;
  group.add(bevel);

  if (el.dataset.photo) {
    const img = new Image();
    img.onload = () => { face.map = coverTexture(img); face.needsUpdate = true; };
    img.src = el.dataset.photo;
  }

  // anneau orbital (particules) — teinte selon le rôle
  const roleColor = { student: 0x22d3ee, teacher: 0xf59e0b, admin: 0xa78bfa }[el.dataset.role] || 0x22d3ee;
  const ring = new THREE.Group();
  const n = 90, pos = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) {
    const a = (i / n) * Math.PI * 2, r = 1.65 + Math.sin(i * 7.3) * 0.05;
    pos.set([Math.cos(a) * r, Math.sin(a) * r, Math.sin(i * 3.1) * 0.05], i * 3);
  }
  const pg = new THREE.BufferGeometry();
  pg.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  ring.add(new THREE.Points(pg, new THREE.PointsMaterial({ color: roleColor, size: 0.06, transparent: true, opacity: 0.9 })));
  const moon = new THREE.Mesh(new THREE.SphereGeometry(0.11, 24, 24), new THREE.MeshStandardMaterial({ color: roleColor, emissive: roleColor, emissiveIntensity: 0.6 }));
  ring.add(moon);
  ring.rotation.x = 1.15;
  scene.add(ring);

  let tx = 0, ty = 0;
  el.addEventListener("pointermove", (e) => {
    const r = el.getBoundingClientRect();
    tx = ((e.clientX - r.left) / r.width - 0.5) * 0.9;
    ty = ((e.clientY - r.top) / r.height - 0.5) * 0.7;
  });
  el.addEventListener("pointerleave", () => { tx = ty = 0; });

  st.onFrame((t, dt, motion) => {
    group.rotation.y += (tx - group.rotation.y) * 0.08;
    group.rotation.x += (ty - group.rotation.x) * 0.08;
    group.position.y = Math.sin(t * 1.4) * 0.06 * motion;
    ring.rotation.z += dt * 0.5;
    const a = t * 1.1 * motion;
    moon.position.set(Math.cos(a) * 1.65, Math.sin(a) * 1.65, 0);
  });
});
