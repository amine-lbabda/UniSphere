// Fond 3D des pages de connexion : la sphère UniSphere et ses trois univers en orbite.
import { THREE, stage } from "./core.js";

document.querySelectorAll("[data-u3d='login']").forEach((el) => {
  const st = stage(el, { fov: 45, z: 9 });
  if (!st) return;
  el.closest(".auth-visual")?.classList.add("has-3d");
  const { scene } = st;
  scene.add(new THREE.AmbientLight(0xffffff, 0.8));
  const key = new THREE.PointLight(0x67e8f9, 30, 30);
  key.position.set(4, 3, 6);
  scene.add(key);

  const world = new THREE.Group();
  world.position.set(2.2, 0, 0);
  scene.add(world);

  // sphère de points (campus numérique)
  const N = 1400, pos = new Float32Array(N * 3), golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
    pos.set([Math.cos(th) * r * 2.6, y * 2.6, Math.sin(th) * r * 2.6], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  const dots = new THREE.Points(g, new THREE.PointsMaterial({ color: 0x67e8f9, size: 0.035, transparent: true, opacity: 0.85 }));
  world.add(dots);
  const core = new THREE.Mesh(new THREE.IcosahedronGeometry(2.35, 2), new THREE.MeshStandardMaterial({ color: 0x0e3a4f, emissive: 0x0b4f6c, emissiveIntensity: 0.4, wireframe: true, transparent: true, opacity: 0.35 }));
  world.add(core);
  const glow = new THREE.Mesh(new THREE.SphereGeometry(2.9, 32, 32), new THREE.MeshBasicMaterial({ color: 0x22d3ee, transparent: true, opacity: 0.05, side: THREE.BackSide }));
  world.add(glow);

  // trois univers : étudiant, enseignant, admin
  const orbits = [
    { color: 0x22d3ee, r: 3.4, tilt: 0.35, speed: 0.5 },
    { color: 0xf59e0b, r: 3.9, tilt: -0.6, speed: 0.35 },
    { color: 0xa78bfa, r: 4.4, tilt: 1.1, speed: 0.25 },
  ].map((o, i) => {
    const pivot = new THREE.Group();
    pivot.rotation.x = Math.PI / 2 + o.tilt;
    pivot.rotation.y = i * 0.7;
    world.add(pivot);
    pivot.add(new THREE.Mesh(new THREE.TorusGeometry(o.r, 0.01, 8, 200), new THREE.MeshBasicMaterial({ color: o.color, transparent: true, opacity: 0.45 })));
    const sat = new THREE.Mesh(new THREE.SphereGeometry(0.16, 24, 24), new THREE.MeshStandardMaterial({ color: o.color, emissive: o.color, emissiveIntensity: 0.9 }));
    pivot.add(sat);
    // traînée
    const trail = new THREE.Mesh(new THREE.TorusGeometry(o.r, 0.035, 8, 64, 0.9), new THREE.MeshBasicMaterial({ color: o.color, transparent: true, opacity: 0.35 }));
    pivot.add(trail);
    return { ...o, sat, trail, phase: i * 2.1 };
  });

  let mx = 0, my = 0;
  const host = el.closest(".auth-visual") || el;
  host.addEventListener("pointermove", (e) => {
    const r = host.getBoundingClientRect();
    mx = ((e.clientX - r.left) / r.width - 0.5);
    my = ((e.clientY - r.top) / r.height - 0.5);
  });

  st.onFrame((t, dt, motion) => {
    dots.rotation.y += dt * 0.08;
    core.rotation.y -= dt * 0.05;
    core.rotation.x += dt * 0.02;
    world.rotation.y += ((mx * 0.6) - world.rotation.y) * 0.04;
    world.rotation.x += ((my * 0.4) - world.rotation.x) * 0.04;
    orbits.forEach((o) => {
      const a = o.phase + t * o.speed * motion;
      o.sat.position.set(Math.cos(a) * o.r, Math.sin(a) * o.r, 0);
      o.trail.rotation.z = a - 0.9;
    });
  });
});
