// Bouclier de sécurité 3D : se remplit selon le score (0–100), couleur selon le niveau.
import { THREE, stage, softLights, TONES } from "./core.js";

function shieldShape() {
  const s = new THREE.Shape();
  s.moveTo(0, 1.25);
  s.bezierCurveTo(0.45, 1.05, 0.85, 1.0, 1.05, 1.0);
  s.bezierCurveTo(1.05, 0.2, 0.95, -0.7, 0, -1.3);
  s.bezierCurveTo(-0.95, -0.7, -1.05, 0.2, -1.05, 1.0);
  s.bezierCurveTo(-0.85, 1.0, -0.45, 1.05, 0, 1.25);
  return s;
}

document.querySelectorAll("[data-u3d='shield']").forEach((el) => {
  const st = stage(el, { fov: 35, z: 6 });
  if (!st) return;
  const { scene, renderer } = st;
  renderer.localClippingEnabled = true;
  softLights(scene, 1.15);
  const score = Math.max(0, Math.min(100, Number(el.dataset.score) || 0));
  const color = TONES[el.dataset.tone] ?? TONES.info;

  const group = new THREE.Group();
  scene.add(group);
  const shape = shieldShape();
  const geo = new THREE.ExtrudeGeometry(shape, { depth: 0.28, bevelEnabled: true, bevelThickness: 0.08, bevelSize: 0.07, bevelSegments: 6, curveSegments: 48 });
  geo.center();

  // coque vide (verre)
  const shell = new THREE.Mesh(geo, new THREE.MeshPhysicalMaterial({ color: 0xcbd5e1, roughness: 0.15, metalness: 0.1, transmission: 0.6, transparent: true, opacity: 0.45, thickness: 0.4 }));
  group.add(shell);
  // remplissage coupé par un plan qui monte jusqu'au score
  geo.computeBoundingBox();
  const { min, max } = geo.boundingBox;
  const plane = new THREE.Plane(new THREE.Vector3(0, -1, 0), min.y);
  const fill = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color, roughness: 0.3, metalness: 0.35, emissive: color, emissiveIntensity: 0.18, clippingPlanes: [plane] }));
  fill.scale.setScalar(0.995);
  group.add(fill);
  // contour métallique
  const edges = new THREE.LineSegments(new THREE.EdgesGeometry(geo, 30), new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.55 }));
  group.add(edges);
  // coche ou point d'exclamation en relief
  const mark = new THREE.Group();
  const markMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.3, metalness: 0.2 });
  if (score >= 80) {
    const a = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.55, 0.12), markMat); a.position.set(-0.2, -0.1, 0); a.rotation.z = 0.8;
    const b = new THREE.Mesh(new THREE.BoxGeometry(0.18, 1.0, 0.12), markMat); b.position.set(0.18, 0.08, 0); b.rotation.z = -0.62;
    mark.add(a, b);
  } else {
    const a = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.7, 0.12), markMat); a.position.y = 0.2;
    const b = new THREE.Mesh(new THREE.SphereGeometry(0.12, 20, 20), markMat); b.position.y = -0.4;
    mark.add(a, b);
  }
  mark.position.z = 0.32;
  group.add(mark);

  const target = min.y + (max.y - min.y) * (score / 100);
  let t0 = null;
  let tx = 0;
  el.addEventListener("pointermove", (e) => { const r = el.getBoundingClientRect(); tx = ((e.clientX - r.left) / r.width - 0.5) * 1.2; });
  el.addEventListener("pointerleave", () => { tx = 0; });

  st.onFrame((t, dt, motion) => {
    // remplissage en 1,4 s selon le temps écoulé (indépendant du nombre d'images)
    if (t0 === null) t0 = t;
    const k = motion ? Math.min(1, (t - t0) / 1.4) : 1;
    plane.constant = min.y + (target - min.y) * (1 - Math.pow(1 - k, 3)); // on garde ce qui est sous le plan
    group.rotation.y += ((motion ? Math.sin(t * 0.8) * 0.35 : 0) + tx - group.rotation.y) * 0.06;
    group.position.y = Math.sin(t * 1.5) * 0.05 * motion;
  });
});
