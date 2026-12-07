// Maillage 3D du visage pendant Face ID : suit les 68 points détectés par face-api.
import { THREE, stage, reduced } from "./core.js";

// Groupes de points du modèle 68 points (contours à relier)
const PATHS = [
  [0, 16], [17, 21], [22, 26], [27, 30], [31, 35], // mâchoire, sourcils, arête du nez, base du nez
  [36, 41, true], [42, 47, true], [48, 59, true], [60, 67, true], // yeux, lèvres
];
// profondeur approximative de chaque point (le nez avance, la mâchoire recule)
function depth(i) {
  if (i <= 16) return -0.35 + Math.sin((i / 16) * Math.PI) * 0.25;
  if (i >= 27 && i <= 30) return 0.15 + (i - 27) * 0.12;
  if (i >= 31 && i <= 35) return 0.32 - Math.abs(i - 33) * 0.06;
  if (i >= 48) return 0.18;
  return 0.05;
}

document.querySelectorAll("[data-u3d='face-scan']").forEach((el) => {
  const video = el.parentElement.querySelector("video");
  const st = stage(el, { fov: 30, z: 10 });
  if (!st || !video) return;
  const { scene } = st;
  // caméra orthographique : 1 unité = 1 pixel de l'élément vidéo
  const ortho = new THREE.OrthographicCamera(0, 1, 0, 1, -1000, 1000);
  ortho.position.z = 100;
  st.camera = ortho;

  const color = new THREE.Color(0x22d3ee);
  const lines = [];
  PATHS.forEach(([a, b, closed]) => {
    const n = b - a + 1 + (closed ? 1 : 0);
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(n * 3), 3));
    const line = new THREE.Line(geo, new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.85 }));
    line.userData = { a, b, closed };
    scene.add(line);
    lines.push(line);
  });
  // rayons du nez vers le contour : donnent le volume
  const spokesGeo = new THREE.BufferGeometry();
  spokesGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(17 * 2 * 3), 3));
  const spokes = new THREE.LineSegments(spokesGeo, new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.25 }));
  scene.add(spokes);
  const ptsGeo = new THREE.BufferGeometry();
  ptsGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(68 * 3), 3));
  const points = new THREE.Points(ptsGeo, new THREE.PointsMaterial({ color: 0xffffff, size: 4, sizeAttenuation: false }));
  scene.add(points);
  // plan de balayage
  const scan = new THREE.Mesh(new THREE.PlaneGeometry(1, 4), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.35, side: THREE.DoubleSide }));
  scene.add(scan);

  let target = null, current = null, lastSeen = 0, box = null;
  window.addEventListener("uniface:landmarks", (e) => {
    const { positions, ok } = e.detail;
    target = positions;
    lastSeen = performance.now();
    color.set(ok ? 0x10b981 : 0x22d3ee);
    el.parentElement.classList.toggle("scan-ok", ok);
  });

  function toScreen(p) {
    // vidéo en object-fit: cover + miroir horizontal
    const vw = video.videoWidth || 640, vh = video.videoHeight || 480;
    const W = el.clientWidth, H = el.clientHeight;
    const s = Math.max(W / vw, H / vh), ox = (W - vw * s) / 2, oy = (H - vh * s) / 2;
    return [W - (p.x * s + ox), p.y * s + oy];
  }

  st.onFrame((t) => {
    const W = el.clientWidth, H = el.clientHeight;
    ortho.left = 0; ortho.right = W; ortho.top = 0; ortho.bottom = H;
    ortho.updateProjectionMatrix();
    const visible = target && performance.now() - lastSeen < 900;
    scene.visible = !!visible;
    if (!visible) return;
    const pts = target.map(toScreen);
    if (!current || reduced()) current = pts.map((p) => [...p]);
    else current.forEach((c, i) => { c[0] += (pts[i][0] - c[0]) * 0.35; c[1] += (pts[i][1] - c[1]) * 0.35; });
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    current.forEach(([x, y]) => { minX = Math.min(minX, x); maxX = Math.max(maxX, x); minY = Math.min(minY, y); maxY = Math.max(maxY, y); });
    box = { minX, maxX, minY, maxY, w: maxX - minX };
    const z = (i) => depth(i) * box.w;
    const pa = ptsGeo.attributes.position;
    current.forEach(([x, y], i) => pa.setXYZ(i, x, y, z(i)));
    pa.needsUpdate = true;
    lines.forEach((line) => {
      const { a, b, closed } = line.userData, la = line.geometry.attributes.position;
      let k = 0;
      for (let i = a; i <= b; i++) la.setXYZ(k++, current[i][0], current[i][1], z(i));
      if (closed) la.setXYZ(k, current[a][0], current[a][1], z(a));
      la.needsUpdate = true;
    });
    const sa = spokesGeo.attributes.position, nose = current[30];
    for (let i = 0; i <= 16; i++) {
      sa.setXYZ(i * 2, nose[0], nose[1], z(30));
      sa.setXYZ(i * 2 + 1, current[i][0], current[i][1], z(i));
    }
    sa.needsUpdate = true;
    // balayage vertical du front au menton
    const k = reduced() ? 0.5 : (Math.sin(t * 2.2) + 1) / 2;
    scan.scale.set(box.w * 1.1, 1, 1);
    scan.position.set((minX + maxX) / 2, minY - box.w * 0.25 + (maxY - minY + box.w * 0.25) * k, 50);
  });
});
