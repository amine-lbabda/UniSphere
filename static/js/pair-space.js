/* UniSphere — espace binôme : discussion en direct, notes auto-enregistrées, minuteur. */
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
    } catch (e) { /* réseau momentanément indisponible */ }
    finally { busy = false; }
  }

  if (log) {
    scrollDown();
    setInterval(() => { if (!document.hidden) sync(); }, 5000);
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

  // ─── Minuteur de travail (Pomodoro) ───
  const clock = document.getElementById("ps-clock");
  const startBtn = document.getElementById("ps-timer-start");
  const resetBtn = document.getElementById("ps-timer-reset");
  const modes = document.querySelectorAll(".ps-timer-modes button");
  let total = 25 * 60, left = total, tick = null;

  const render = () => {
    const m = String(Math.floor(left / 60)).padStart(2, "0");
    const s = String(left % 60).padStart(2, "0");
    clock.textContent = `${m}:${s}`;
    document.title = tick ? `${m}:${s} — Espace binôme` : "Espace binôme — UniSphere";
  };
  const stop = () => { clearInterval(tick); tick = null; startBtn.textContent = "Démarrer"; render(); };

  modes.forEach((b) => b.addEventListener("click", () => {
    modes.forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    stop();
    total = left = parseInt(b.dataset.min, 10) * 60;
    render();
  }));
  startBtn?.addEventListener("click", () => {
    if (tick) return stop();
    startBtn.textContent = "Pause";
    tick = setInterval(() => {
      left -= 1;
      if (left <= 0) {
        left = 0;
        stop();
        clock.classList.add("ring");
        setTimeout(() => clock.classList.remove("ring"), 4000);
        alert("⏱ Temps écoulé ! Faites une pause ou passez à la tâche suivante.");
        return;
      }
      render();
    }, 1000);
  });
  resetBtn?.addEventListener("click", () => { stop(); left = total; render(); });
})();
