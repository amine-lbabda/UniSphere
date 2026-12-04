/* Messagerie : envoi sans rechargement, pièces jointes, messages vocaux,
   arrivée des nouveaux messages (relève toutes les 5 s) et accusés de lecture réels. */
(function () {
  "use strict";
  const app = document.querySelector("[data-ms-app]");
  if (!app) return;
  const list = app.querySelector("[data-ms-messages]");
  const form = app.querySelector("[data-ms-composer]");
  const MAX_BYTES = 25 * 1024 * 1024;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let lastId = parseInt(app.dataset.lastId || "0", 10);

  const toBottom = (smooth) => {
    if (list) list.scrollTo({ top: list.scrollHeight, behavior: smooth && !reduce ? "smooth" : "auto" });
  };
  toBottom(false);

  /* ─── Recherche dans les discussions ─── */
  const filter = app.querySelector("[data-ms-filter]");
  if (filter) {
    const empty = app.querySelector("[data-ms-filter-empty]");
    filter.addEventListener("input", () => {
      const q = filter.value.trim().toLowerCase();
      let shown = 0;
      app.querySelectorAll("[data-ms-name]").forEach((li) => {
        const ok = !q || li.dataset.msName.includes(q);
        li.hidden = !ok;
        if (ok) shown += 1;
      });
      if (empty) empty.hidden = shown > 0;
    });
  }

  /* ─── Fiche du contact (tiroir sur écran moyen) ─── */
  const infoBtn = app.querySelector("[data-ms-info-toggle]");
  if (infoBtn) {
    infoBtn.addEventListener("click", () => {
      const open = !app.classList.contains("is-info-open");
      app.classList.toggle("is-info-open", open);
      infoBtn.setAttribute("aria-expanded", String(open));
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && app.classList.contains("is-info-open")) {
        app.classList.remove("is-info-open");
        infoBtn.setAttribute("aria-expanded", "false");
        infoBtn.focus();
      }
    });
  }

  /* ─── Lecteur des messages vocaux ─── */
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  app.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-voice-play]");
    if (!btn) return;
    const box = btn.closest("[data-voice]");
    const audio = box.querySelector("audio");
    app.querySelectorAll("[data-voice] audio").forEach((a) => { if (a !== audio) a.pause(); });
    if (audio.paused) audio.play().catch(() => {}); else audio.pause();
  });
  const iconHref = (name) => {
    const any = app.querySelector("use");
    return any ? any.getAttribute("href").replace(/#.*$/, `#${name}`) : `#${name}`;
  };
  ["play", "pause", "timeupdate", "ended"].forEach((type) => {
    app.addEventListener(type, (e) => {
      const audio = e.target;
      if (!(audio instanceof HTMLAudioElement)) return;
      const box = audio.closest("[data-voice]");
      if (!box) return;
      const playing = !audio.paused && !audio.ended;
      box.querySelector("[data-voice-play] use").setAttribute("href", iconHref(playing ? "pause" : "play"));
      box.querySelector("[data-voice-play]").setAttribute("aria-label", playing ? "Mettre en pause" : "Écouter le message vocal");
      const bars = box.querySelectorAll(".ms-voice-wave i");
      const ratio = audio.duration && isFinite(audio.duration) ? audio.currentTime / audio.duration : 0;
      bars.forEach((b, i) => b.classList.toggle("is-played", type !== "ended" && i / bars.length < ratio));
      if (playing) box.querySelector("[data-voice-time]").textContent = fmt(audio.currentTime);
    }, true);
  });

  if (!form) return;

  /* ─── Saisie ─── */
  const body = form.querySelector("[data-ms-body]");
  const fileInput = form.querySelector("[data-ms-file]");
  const attached = form.querySelector("[data-ms-attached]");
  const errorBox = form.querySelector("[data-ms-error]");
  const sendBtn = form.querySelector(".ms-send");
  const voiceField = form.querySelector("[data-ms-voice]");
  const durationField = form.querySelector("[data-ms-duration]");
  let voiceBlob = null;
  let voiceUrl = "";

  const showError = (msg) => { errorBox.textContent = msg; errorBox.hidden = !msg; };
  const autosize = () => { body.style.height = "auto"; body.style.height = `${Math.min(body.scrollHeight, 140)}px`; };
  body.addEventListener("input", autosize);
  body.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  const sizeLabel = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} Mo` : `${Math.max(1, Math.round(n / 1024))} Ko`);
  function clearAttachment() {
    fileInput.value = "";
    voiceBlob = null;
    if (voiceUrl) URL.revokeObjectURL(voiceUrl);
    voiceUrl = "";
    voiceField.value = "0";
    durationField.value = "";
    attached.replaceChildren();
    attached.hidden = true;
  }
  function chip(label, detail, extra) {
    attached.replaceChildren();
    const el = document.createElement("span");
    el.className = "ms-chip";
    const name = document.createElement("span");
    name.textContent = label;
    const small = document.createElement("small");
    small.textContent = detail;
    el.append(name, small);
    if (extra) el.append(extra);
    const rm = document.createElement("button");
    rm.type = "button";
    rm.setAttribute("aria-label", "Retirer la pièce jointe");
    rm.innerHTML = `<svg class="us-ico" aria-hidden="true"><use href="${iconHref("close")}"></use></svg>`;
    rm.addEventListener("click", () => { clearAttachment(); body.focus(); });
    el.append(rm);
    attached.append(el);
    attached.hidden = false;
  }
  fileInput.addEventListener("change", () => {
    const f = fileInput.files && fileInput.files[0];
    voiceBlob = null;
    voiceField.value = "0";
    if (!f) { clearAttachment(); return; }
    if (f.size > MAX_BYTES) { clearAttachment(); showError("Fichier trop lourd (maximum 25 Mo)."); return; }
    showError("");
    chip(f.name, sizeLabel(f.size));
  });

  /* ─── Message vocal ─── */
  const mic = form.querySelector("[data-ms-mic]");
  const rec = form.querySelector("[data-ms-rec]");
  const recTime = form.querySelector("[data-ms-rec-time]");
  const canRecord = !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  let recorder = null;
  let chunks = [];
  let started = 0;
  let timer = null;
  let cancelled = false;
  if (canRecord && mic) mic.hidden = false;

  function stopTracks() { if (recorder) recorder.stream.getTracks().forEach((t) => t.stop()); }
  async function startRecording() {
    showError("");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const type = ["audio/webm;codecs=opus", "audio/webm", "audio/ogg", "audio/mp4"].find((t) => MediaRecorder.isTypeSupported(t)) || "";
      recorder = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
    } catch (err) {
      showError("Micro indisponible : autorisez l’accès au micro dans le navigateur.");
      return;
    }
    chunks = [];
    cancelled = false;
    recorder.addEventListener("dataavailable", (e) => { if (e.data.size) chunks.push(e.data); });
    recorder.addEventListener("stop", () => {
      clearInterval(timer);
      stopTracks();
      rec.hidden = true;
      mic.hidden = false;
      if (cancelled || !chunks.length) { recorder = null; return; }
      const seconds = Math.max(1, Math.round((Date.now() - started) / 1000));
      const mime = recorder.mimeType || "audio/webm";
      voiceBlob = new Blob(chunks, { type: mime });
      recorder = null;
      fileInput.value = "";
      voiceField.value = "1";
      durationField.value = String(seconds);
      voiceUrl = URL.createObjectURL(voiceBlob);
      const audio = document.createElement("audio");
      audio.controls = true;
      audio.src = voiceUrl;
      chip("Message vocal", fmt(seconds), audio);
      sendBtn.focus();
    });
    recorder.start();
    started = Date.now();
    rec.hidden = false;
    mic.hidden = true;
    recTime.textContent = "0:00";
    timer = setInterval(() => {
      const s = (Date.now() - started) / 1000;
      recTime.textContent = fmt(s);
      if (s >= 300) recorder && recorder.stop(); // 5 min maximum
    }, 250);
    form.querySelector("[data-ms-rec-stop]").focus();
  }
  if (mic) mic.addEventListener("click", startRecording);
  form.querySelector("[data-ms-rec-stop]").addEventListener("click", () => recorder && recorder.stop());
  form.querySelector("[data-ms-rec-cancel]").addEventListener("click", () => {
    cancelled = true;
    if (recorder) recorder.stop();
    mic.focus();
  });

  /* ─── Envoi ─── */
  function append(html) {
    if (!html) return;
    const hello = list.querySelector(".ms-hello");
    if (hello) hello.remove();
    const tpl = document.createElement("template");
    tpl.innerHTML = html;
    tpl.content.querySelectorAll(".ms-msg").forEach((li) => {
      if (list.querySelector(`.ms-msg[data-id="${li.dataset.id}"]`)) li.remove();
    });
    list.append(tpl.content);
  }

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (recorder) { showError("Terminez d’abord l’enregistrement."); return; }
    const hasFile = fileInput.files && fileInput.files.length;
    if (!body.value.trim() && !hasFile && !voiceBlob) { showError("Écrivez un message ou joignez un fichier."); body.focus(); return; }
    showError("");
    const data = new FormData(form);
    if (voiceBlob) {
      const ext = (voiceBlob.type.includes("ogg") && "ogg") || (voiceBlob.type.includes("mp4") && "m4a") || "webm";
      data.set("attachment", new File([voiceBlob], `vocal-${Date.now()}.${ext}`, { type: voiceBlob.type }));
    }
    sendBtn.disabled = true;
    try {
      const resp = await fetch(form.action, {
        method: "POST",
        body: data,
        headers: { "X-Requested-With": "fetch" },
        credentials: "same-origin",
      });
      const json = await resp.json().catch(() => ({ ok: false, error: "Envoi impossible. Réessayez." }));
      if (!json.ok) { showError(json.error || "Envoi impossible. Réessayez."); return; }
      if (!app.dataset.pollUrl) { window.location.assign(json.thread_url); return; } // premier message
      append(json.html);
      lastId = Math.max(lastId, json.id);
      body.value = "";
      autosize();
      clearAttachment();
      toBottom(true);
      body.focus();
    } catch (err) {
      showError("Connexion perdue : le message n’est pas parti.");
    } finally {
      sendBtn.disabled = false;
    }
  });

  /* ─── Nouveaux messages et accusés de lecture ─── */
  const pollUrl = app.dataset.pollUrl;
  if (!pollUrl) return;
  async function poll() {
    if (document.hidden) return;
    try {
      const resp = await fetch(`${pollUrl}?after=${lastId}`, { credentials: "same-origin" });
      if (!resp.ok) return;
      const json = await resp.json();
      if (json.html) {
        const nearBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 120;
        append(json.html);
        if (nearBottom) toBottom(true);
      }
      lastId = Math.max(lastId, json.last_id || 0);
      if (json.seen_until) {
        const seen = new Date(json.seen_until);
        list.querySelectorAll('.ms-msg.is-mine .ms-tick[data-seen="0"]').forEach((t) => {
          if (new Date(t.closest(".ms-msg").dataset.at) <= seen) { t.dataset.seen = "1"; t.textContent = "Lu"; }
        });
      }
    } catch (err) { /* hors ligne : on réessaie au prochain tour */ }
  }
  setInterval(poll, 5000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) poll(); });
})();
