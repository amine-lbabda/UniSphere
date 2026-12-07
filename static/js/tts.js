/*
 * UniSphere — lecture vocale des pages (synthèse vocale du navigateur, voix française).
 * Lit le texte sélectionné, sinon le contenu de la page, paragraphe par paragraphe,
 * en surlignant le passage en cours.
 */
(function () {
  const synth = window.speechSynthesis;
  const widget = document.createElement("div");
  widget.className = "tts-widget";
  widget.innerHTML = `
    <button type="button" class="tts-fab" aria-expanded="false" aria-label="Lecture vocale" title="Lecture vocale (Alt + L)">🔊</button>
    <div class="tts-panel" role="group" aria-label="Commandes de lecture vocale">
      <button type="button" data-act="play">▶ Lire</button>
      <button type="button" data-act="pause">⏸ Pause</button>
      <button type="button" data-act="stop">⏹ Stop</button>
      <select aria-label="Vitesse de lecture">
        <option value="0.8">Lent</option><option value="1" selected>Normal</option>
        <option value="1.25">Rapide</option><option value="1.5">Très rapide</option>
      </select>
      <span class="tts-status" aria-live="polite"></span>
    </div>`;
  document.body.appendChild(widget);
  const fab = widget.querySelector(".tts-fab");
  const status = widget.querySelector(".tts-status");
  const speed = widget.querySelector("select");
  const pauseBtn = widget.querySelector("[data-act=pause]");

  if (!synth) {
    fab.disabled = true;
    fab.title = "Votre navigateur ne prend pas en charge la lecture vocale.";
    return;
  }

  const KEY = "unisphere-tts-rate";
  speed.value = localStorage.getItem(KEY) || "1";
  speed.addEventListener("change", () => localStorage.setItem(KEY, speed.value));

  let voice = null;
  function pickVoice() {
    const voices = synth.getVoices();
    voice = voices.find((v) => v.lang === "fr-FR" && /google|microsoft|natural/i.test(v.name))
      || voices.find((v) => v.lang && v.lang.startsWith("fr")) || null;
  }
  pickVoice();
  synth.onvoiceschanged = pickVoice;

  let queue = [];
  let current = null;
  let stopped = true;

  const SKIP = ".tts-widget, #ua-root, nav, script, style, svg, [aria-hidden=true], .sr-only";
  function pageBlocks() {
    const root = document.querySelector(".app-content") || document.body;
    const title = document.querySelector(".app-page-title");
    const els = [title, ...root.querySelectorAll("h1, h2, h3, h4, p, li, th, td, label, blockquote, .info-row, .tone-pill, .badge")];
    const seen = new Set();
    return els.filter((el) => {
      if (!el || el.closest(SKIP) || seen.has(el)) return false;
      if ([...seen].some((s) => s.contains(el))) return false; // évite de lire deux fois
      if (!el.offsetParent && el !== title) return false; // caché
      const t = (el.innerText || "").replace(/\s+/g, " ").trim();
      if (t.length < 2) return false;
      seen.add(el);
      return true;
    });
  }

  function chunks(text) {
    const parts = text.replace(/\s+/g, " ").match(/[^.!?…]+[.!?…]*\s*/g) || [text];
    const out = [];
    let buf = "";
    parts.forEach((p) => {
      if ((buf + p).length > 220 && buf) { out.push(buf); buf = ""; }
      buf += p;
    });
    if (buf.trim()) out.push(buf);
    return out;
  }

  function clearHighlight() {
    document.querySelectorAll(".tts-reading").forEach((e) => e.classList.remove("tts-reading"));
  }

  function next() {
    clearHighlight();
    if (stopped || !queue.length) {
      if (!stopped) status.textContent = "✔ Lecture terminée";
      stopped = true;
      return;
    }
    current = queue.shift();
    if (current.el) {
      current.el.classList.add("tts-reading");
      current.el.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    const u = new SpeechSynthesisUtterance(current.text);
    u.lang = "fr-FR";
    if (voice) u.voice = voice;
    u.rate = parseFloat(speed.value) || 1;
    u.onend = next;
    u.onerror = next;
    status.textContent = current.text.slice(0, 60);
    synth.speak(u);
  }

  function play() {
    synth.cancel();
    const sel = (window.getSelection && window.getSelection().toString().trim()) || "";
    if (sel.length > 1) {
      queue = chunks(sel).map((text) => ({ text, el: null }));
    } else {
      queue = [];
      pageBlocks().forEach((el) => chunks(el.innerText).forEach((text) => queue.push({ text, el })));
    }
    if (!queue.length) { status.textContent = "Rien à lire sur cette page."; return; }
    stopped = false;
    pauseBtn.textContent = "⏸ Pause";
    next();
  }

  function stop() {
    stopped = true;
    queue = [];
    synth.cancel();
    clearHighlight();
    status.textContent = "";
    pauseBtn.textContent = "⏸ Pause";
  }

  function togglePause() {
    if (synth.paused) { synth.resume(); pauseBtn.textContent = "⏸ Pause"; }
    else if (synth.speaking) { synth.pause(); pauseBtn.textContent = "▶ Reprendre"; }
  }

  fab.addEventListener("click", () => {
    const open = widget.classList.toggle("open");
    fab.setAttribute("aria-expanded", open ? "true" : "false");
    if (!open) stop();
  });
  widget.querySelector("[data-act=play]").addEventListener("click", play);
  widget.querySelector("[data-act=stop]").addEventListener("click", stop);
  pauseBtn.addEventListener("click", togglePause);

  // Raccourci clavier : Alt + L lit la page (ou la sélection), Échap arrête.
  document.addEventListener("keydown", (e) => {
    if (e.altKey && (e.key === "l" || e.key === "L")) {
      e.preventDefault();
      widget.classList.add("open");
      play();
    } else if (e.key === "Escape" && !stopped) {
      stop();
    }
  });
  window.addEventListener("beforeunload", () => synth.cancel());
})();
