/*
 * UniSphere — reconnaissance faciale côté navigateur (face-api.js).
 * Aucune image n'est envoyée au serveur : seule la signature de 128 valeurs l'est.
 */
window.UniFace = (function () {
  // Modèles servis par le projet (static/vendor/face-api/model/) : pas de CDN externe,
  // donc pas de blocage par la prévention du suivi du navigateur ni d'attente réseau.
  const MODEL_URL = new URL("../vendor/face-api/model/", document.currentScript.src).href;
  let modelsReady = null;
  let stream = null;

  function loadModels() {
    if (!modelsReady) {
      modelsReady = Promise.all([
        faceapi.nets.ssdMobilenetv1.loadFromUri(MODEL_URL),
        faceapi.nets.faceLandmark68Net.loadFromUri(MODEL_URL),
        faceapi.nets.faceRecognitionNet.loadFromUri(MODEL_URL),
      ]);
    }
    return modelsReady;
  }

  // Lance le chargement en arrière-plan sans bloquer (erreur gérée au moment du clic).
  function preload() { loadModels().catch(() => { modelsReady = null; }); }

  async function startCamera(video) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      throw new Error("Votre navigateur ne permet pas l’accès à la caméra.");
    }
    stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 640, height: 480, facingMode: "user" },
      audio: false,
    });
    video.srcObject = stream;
    await new Promise((resolve) => (video.onloadedmetadata = resolve));
    await video.play();
  }

  function stopCamera() {
    if (stream) stream.getTracks().forEach((t) => t.stop());
    stream = null;
  }

  // SSD MobileNet : cadrage du visage plus précis que TinyFaceDetector,
  // donc des signatures beaucoup plus stables d'une capture à l'autre.
  const detectorOptions = () => new faceapi.SsdMobilenetv1Options({ minConfidence: 0.5 });

  /** Vérifie que le visage est assez grand et de face (signature fiable). */
  function quality(r, video) {
    const box = r.detection.box;
    const vw = video.videoWidth || 640;
    if (box.width < vw * 0.22) return "far";
    const nose = r.landmarks.getNose()[3];
    const jaw = r.landmarks.getJawOutline();
    const left = nose.x - jaw[0].x;
    const right = jaw[16].x - nose.x;
    const ratio = Math.min(left, right) / Math.max(left, right);
    if (ratio < 0.6) return "turned";
    return "ok";
  }

  /** Analyse une image : renvoie {status, descriptor, landmarks}. */
  async function analyse(video) {
    const results = await faceapi
      .detectAllFaces(video, detectorOptions())
      .withFaceLandmarks()
      .withFaceDescriptors();
    if (results.length === 0) return { status: "none" };
    if (results.length > 1) return { status: "many" };
    const r = results[0];
    const q = r.detection.score < 0.7 ? "weak" : quality(r, video);
    // maillage 3D (face-scan.js) : on publie les 68 points, sans jamais les envoyer au serveur
    window.dispatchEvent(new CustomEvent("uniface:landmarks", {
      detail: { positions: r.landmarks.positions.map((p) => ({ x: p.x, y: p.y })), ok: q === "ok" },
    }));
    if (q !== "ok") return { status: q };
    return { status: "ok", descriptor: Array.from(r.descriptor), landmarks: r.landmarks };
  }

  // Eye Aspect Ratio : chute nette quand les yeux se ferment (clignement).
  function ear(eye) {
    const d = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
    return (d(eye[1], eye[5]) + d(eye[2], eye[4])) / (2 * d(eye[0], eye[3]));
  }

  function eyeRatio(landmarks) {
    return (ear(landmarks.getLeftEye()) + ear(landmarks.getRightEye())) / 2;
  }

  /**
   * Détection de vivacité : attend un clignement des yeux (une photo ne cligne pas).
   * Appelle onStatus(message) pendant l'attente ; renvoie la signature capturée.
   */
  async function captureWithBlink(video, onStatus, timeoutMs = 20000) {
    const start = Date.now();
    let baseline = 0;
    let closed = false;
    let lastDescriptor = null;
    while (Date.now() - start < timeoutMs) {
      const a = await analyse(video);
      if (a.status === "none") onStatus("Placez votre visage dans le cadre…");
      else if (a.status === "many") onStatus("Une seule personne doit être face à la caméra.");
      else if (a.status !== "ok") onStatus(MESSAGES[a.status] || MESSAGES.weak);
      else {
        lastDescriptor = a.descriptor;
        const ratio = eyeRatio(a.landmarks);
        baseline = Math.max(baseline * 0.98, ratio);
        if (!closed) {
          onStatus("Visage détecté 👀 Clignez des yeux pour confirmer.");
          if (baseline > 0 && ratio < baseline * 0.72) closed = true;
        } else if (ratio > baseline * 0.88) {
          return lastDescriptor; // yeux fermés puis rouverts = clignement
        }
      }
      await new Promise((r) => setTimeout(r, 60));
    }
    throw new Error("Clignement non détecté. Réessayez avec un meilleur éclairage.");
  }

  const MESSAGES = {
    none: "Placez votre visage dans le cadre…",
    many: "Une seule personne doit être face à la caméra.",
    weak: "Améliorez l’éclairage (lumière devant vous, pas derrière)…",
    far: "Rapprochez-vous de la caméra…",
    turned: "Regardez bien en face de la caméra…",
  };

  /** Capture simple : renvoie une signature quand un visage net et de face est visible. */
  async function captureOnce(video, onStatus, timeoutMs = 20000) {
    const start = Date.now();
    while (Date.now() - start < timeoutMs) {
      const a = await analyse(video);
      if (a.status === "ok") return a.descriptor;
      onStatus(MESSAGES[a.status] || MESSAGES.none);
      await new Promise((r) => setTimeout(r, 120));
    }
    throw new Error("Aucun visage net détecté. Vérifiez la caméra et l’éclairage.");
  }

  /**
   * Enrôlement : attend que la caméra règle sa luminosité, puis prend
   * `count` captures de qualité. L'utilisateur reste immobile, de face.
   */
  async function captureSamples(video, onStatus, onCapture, count = 5) {
    onStatus("Réglage de la caméra… regardez l’écran sans bouger.");
    await new Promise((r) => setTimeout(r, 1500));
    const samples = [];
    for (let i = 1; i <= count; i++) {
      samples.push(await captureOnce(video, onStatus));
      if (onCapture) onCapture(i, count);
      onStatus(`Capture ${i}/${count} ✔ — ne bougez pas…`);
      await new Promise((r) => setTimeout(r, 400));
    }
    return samples;
  }

  function csrf() {
    const input = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (input) return input.value;
    return (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";
  }

  async function postJSON(url, payload) {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrf() },
      body: JSON.stringify(payload),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { /* réponse vide */ }
    return data;
  }

  return { loadModels, preload, startCamera, stopCamera, captureWithBlink, captureOnce, captureSamples, postJSON };
})();
