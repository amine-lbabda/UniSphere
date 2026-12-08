/* UniSphere — espace binôme : discussion en direct, notes auto-enregistrées, minuteur partagé. */
(function () {
  const root = document.getElementById("pair-space");
  if (!root) return;
  const active = root.dataset.active === "1";
  const csrf = () =>
    (document.querySelector("input[name=csrfmiddlewaretoken]") || {}).value ||
    (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";

  // ─── Discussion (rafraîchie toutes les 5 s) ───
  const log = document.getElementById("ps-chat-log");
  const form = document.getElementById("ps-chat-form");
  const presence = document.getElementById("partner-presence");
  let lastId = parseInt(root.dataset.lastId || "0", 10);
  let busy = false;

  function addMessage(m) {
    if (m.id <= lastId) return;
    lastId = m.id;
    document.getElementById("ps-chat-empty")?.remove();
    const div = document.createElement("div");
    div.className = "ps-msg" + (m.mine ? " mine" : "");
    const meta = document.createElement("span");
    meta.className = "ps-msg-meta";
    meta.textContent = `${m.author} · ${m.time}`;
    const p = document.createElement("p");
    p.textContent = m.text; // textContent : pas d'injection HTML
    div.append(meta, p);
    log.appendChild(div);
  }

  function scrollDown() { log.scrollTop = log.scrollHeight; }

  function setPresence(on) {
    if (!presence) return;
    presence.classList.toggle("on", on);
    presence.querySelector("span").textContent = on ? "Dans l’espace" : "Absent(e)";
  }

  async function sync(body) {
    if (busy && !body) return;
    busy = true;
    try {
      const url = root.dataset.chatUrl + "?after=" + lastId;
      const res = await fetch(url, body
        ? { method: "POST", headers: { "X-CSRFToken": csrf() }, body }
        : { headers: { "X-Requested-With": "fetch" } });
      if (!res.ok) return;
      const data = await res.json();
      const atBottom = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
      (data.messages || []).forEach(addMessage);
      if (atBottom || body) scrollDown();
      setPresence(!!data.partner_online);
      if (window.uPairTimer && data.timer) window.uPairTimer(data.timer, !!data.partner_online);
    } catch (e) { /* réseau momentanément indisponible */ }
    finally { busy = false; }
  }

  if (log) {
    scrollDown();
    setInterval(() => { if (!document.hidden) sync(); }, 5000);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) sync(); });
  }
  form?.addEventListener("submit", (e) => {
    e.preventDefault();
    const input = form.querySelector("input[name=text]");
    const text = input.value.trim();
    if (!text) return;
    const body = new FormData();
    body.append("text", text);
    body.append("after", lastId);
    input.value = "";
    sync(body);
  });

  // ─── Notes partagées (enregistrement automatique) ───
  const notes = document.getElementById("ps-notes");
  const notesStatus = document.getElementById("ps-notes-status");
  let notesTimer;
  if (notes && active) {
    notes.addEventListener("input", () => {
      notesStatus.textContent = "Modification…";
      clearTimeout(notesTimer);
      notesTimer = setTimeout(async () => {
        const body = new FormData();
        body.append("notes", notes.value);
        try {
          const res = await fetch(root.dataset.notesUrl, {
            method: "POST",
            headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" },
            body,
          });
          const data = await res.json();
          notesStatus.textContent = data.ok ? "✔ " + data.saved : "❌ " + (data.error || "Erreur");
        } catch (e) {
          notesStatus.textContent = "❌ Non enregistré (connexion perdue)";
        }
      }, 800);
    });
  }

  // ─── Copier le lien Meet ───
  document.querySelectorAll("[data-copy]").forEach((btn) =>
    btn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(btn.dataset.copy);
        btn.textContent = "✔";
        setTimeout(() => (btn.textContent = "📋"), 1500);
      } catch (e) { /* presse-papiers indisponible */ }
    })
  );

  // ─── Minuteur partagé (Pomodoro synchronisé) ───
  // L'état vit sur le serveur ; chaque rafraîchissement de la discussion
  // (toutes les 5 s) le renvoie, donc les deux membres voient le même décompte.
  const clock = document.getElementById("ps-clock");
  const bar = document.getElementById("ps-timer-bar");
  const startBtn = document.getElementById("ps-timer-start");
  const resetBtn = document.getElementById("ps-timer-reset");
  const statusBox = document.getElementById("ps-timer-status");
  const byLine = document.getElementById("ps-timer-by");
  const modes = document.querySelectorAll(".ps-timer-modes button");
  const meId = parseInt(root.dataset.me || "0", 10);
  const partnerName = root.dataset.partner || "Votre binôme";
  const dataEl = document.getElementById("ps-timer-data");
  let timer = dataEl ? JSON.parse(dataEl.textContent) : null;
  let endAt = null;            // horodatage local de fin (si en cours)
  let partnerOnline = !!(presence && presence.classList.contains("on"));
  let rungFor = null;          // version déjà annoncée comme terminée

  const fmt = (sec) => `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;

  function leftNow() {
    if (!timer) return 0;
    if (timer.status === "running" && endAt) return Math.max(0, Math.round((endAt - Date.now()) / 1000));
    return timer.left;
  }

  function ring() {
    if (rungFor === timer.version) return;
    rungFor = timer.version;
    clock.classList.add("ring");
    setTimeout(() => clock.classList.remove("ring"), 4000);
    try {   // petit signal sonore, sans fichier audio
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      [0, 0.25, 0.5].forEach((t) => {
        const o = ctx.createOscillator(), g = ctx.createGain();
        o.frequency.value = 880; o.connect(g); g.connect(ctx.destination);
        g.gain.setValueAtTime(0.15, ctx.currentTime + t);
        g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + t + 0.2);
        o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.2);
      });
    } catch (e) { /* audio indisponible */ }
  }

  function statusText(left) {
    const focus = timer.kind === "focus";
    if (timer.status === "running" && left > 0) {
      const icon = focus ? "🎯" : "☕";
      const what = focus ? "en focus" : "en pause";
      return partnerOnline
        ? [`${icon} ${partnerName} et vous êtes ${what}`, focus ? "focus" : "pause"]
        : [`${icon} Vous êtes ${what} · ${partnerName} n’est pas dans l’espace`, focus ? "focus" : "pause"];
    }
    if (timer.status === "running" || timer.status === "finished") return ["✅ Temps écoulé ! Pause ou tâche suivante.", "done"];
    if (timer.status === "paused") return [`⏸ Minuteur en pause${timer.by ? " (par " + (timer.by_id === meId ? "vous" : timer.by) + ")" : ""}`, "paused"];
    return [`Minuteur à l’arrêt — il démarrera aussi chez ${partnerName}`, "idle"];
  }

  function render() {
    if (!timer || !clock) return;
    const left = leftNow();
    clock.textContent = fmt(left);
    if (bar) bar.style.width = `${timer.total ? 100 * (1 - left / timer.total) : 0}%`;
    const running = timer.status === "running" && left > 0;
    document.title = running ? `${fmt(left)} — Espace binôme` : "Espace binôme — UniSphere";
    if (startBtn) startBtn.textContent = running ? "Pause" : timer.status === "paused" ? "Reprendre" : "Démarrer";
    modes.forEach((b) => b.classList.toggle("on", parseInt(b.dataset.min, 10) === timer.minutes));
    const [text, state] = statusText(left);
    if (statusBox) {
      statusBox.dataset.state = state;
      statusBox.querySelector(".ps-state-text").textContent = text;
    }
    if (byLine) {
      byLine.textContent = timer.by && timer.status !== "idle"
        ? (timer.by_id === meId ? "Dernière action : vous" : `Dernière action : ${timer.by}`)
        : "";
    }
    if ((timer.status === "finished" || (timer.status === "running" && left <= 0)) && timer.version) ring();
  }

  function applyTimer(t) {
    if (!t) return;
    const changed = !timer || t.version !== timer.version || t.status !== timer.status;
    timer = t;
    if (t.status === "running") {
      const target = Date.now() + t.left * 1000;
      // Recale seulement si l'écart dépasse 1,5 s (évite les sauts d'affichage)
      if (changed || !endAt || Math.abs(target - endAt) > 1500) endAt = target;
    } else {
      endAt = null;
    }
    render();
  }

  async function timerAction(action, minutes) {
    const body = new FormData();
    body.append("action", action);
    if (minutes) body.append("minutes", minutes);
    try {
      const res = await fetch(root.dataset.timerUrl, {
        method: "POST",
        headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" },
        body,
      });
      const data = await res.json();
      if (data.ok) applyTimer(data.timer);
    } catch (e) { /* réseau momentanément indisponible */ }
  }

  if (timer && clock) {
    applyTimer(timer);
    if (timer.status === "finished") rungFor = timer.version; // ne pas sonner au chargement
    setInterval(render, 500);
    window.uPairTimer = (t, online) => { partnerOnline = online; applyTimer(t); };
    if (active) {
      modes.forEach((b) => b.addEventListener("click", () => timerAction("mode", b.dataset.min)));
      startBtn?.addEventListener("click", () => {
        const running = timer.status === "running" && leftNow() > 0;
        timerAction(running ? "pause" : "start");
      });
      resetBtn?.addEventListener("click", () => timerAction("reset"));
    }
  }
})();
