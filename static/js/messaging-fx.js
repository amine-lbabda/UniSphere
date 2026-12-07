/* Messagerie — effets (inclinaison 3D, avion en papier, reflets) et envoi d'e-mail au contact. */
(function () {
  "use strict";
  const app = document.querySelector("[data-ms-app]");
  if (!app) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches || document.body.dataset.motion === "reduce";
  const finePointer = window.matchMedia("(pointer: fine)").matches;

  /* ─── Inclinaison 3D qui suit la souris ─── */
  function tilt(el, max) {
    el.addEventListener("pointermove", (e) => {
      const r = el.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width - 0.5;
      const y = (e.clientY - r.top) / r.height - 0.5;
      el.style.setProperty("--ry", (x * max).toFixed(2) + "deg");
      el.style.setProperty("--rx", (-y * max).toFixed(2) + "deg");
    });
    el.addEventListener("pointerleave", () => { el.style.removeProperty("--rx"); el.style.removeProperty("--ry"); });
  }
  const list = app.querySelector("[data-ms-messages]");
  if (!reduce && finePointer) {
    const card = app.querySelector(".ms-info-card");
    if (card) tilt(card, 14);
    if (list) {
      const seen = new WeakSet();
      list.addEventListener("pointerover", (e) => {
        const b = e.target.closest(".ms-bubble");
        if (b && !seen.has(b)) { seen.add(b); tilt(b, 8); }
      });
    }
  }

  /* ─── Messages qui arrivent : reflet ─── */
  if (list && !reduce) {
    new MutationObserver((records) => {
      records.forEach((r) => r.addedNodes.forEach((n) => {
        if (n.nodeType === 1 && n.classList.contains("ms-msg")) {
          n.classList.add("is-fresh");
          setTimeout(() => n.classList.remove("is-fresh"), 1300);
        }
      }));
    }).observe(list, { childList: true });
  }

  /* ─── Envoi : avion en papier ─── */
  const form = app.querySelector("[data-ms-composer]");
  const send = form && form.querySelector(".ms-send");
  if (form && send && !reduce) {
    form.addEventListener("submit", () => {
      const body = form.querySelector("[data-ms-body]");
      const file = form.querySelector("[data-ms-file]");
      if (!(body && body.value.trim()) && !(file && file.files.length) && !form.querySelector(".ms-chip")) return;
      send.classList.remove("is-launch");
      void send.offsetWidth;
      send.classList.add("is-launch");
      const r = send.getBoundingClientRect();
      const plane = document.createElement("span");
      plane.className = "msfx-plane";
      plane.setAttribute("aria-hidden", "true");
      plane.innerHTML = send.innerHTML;
      plane.style.left = r.left + r.width / 2 - 11 + "px";
      plane.style.top = r.top + r.height / 2 - 11 + "px";
      document.body.appendChild(plane);
      plane.addEventListener("animationend", () => plane.remove());
      setTimeout(() => send.classList.remove("is-launch"), 650);
    });
  }

  /* ─── E-mail au contact ─── */
  const dialog = document.querySelector("[data-ms-mail]");
  const opener = app.querySelector("[data-ms-mail-open]");
  if (!dialog || !opener || typeof dialog.showModal !== "function") return;
  const mailForm = dialog.querySelector("[data-ms-mail-form]");
  const mailErr = dialog.querySelector("[data-ms-mail-error]");
  const mailSend = dialog.querySelector("[data-ms-mail-send]");
  const original = mailForm.innerHTML;

  function wire() {
    dialog.querySelectorAll("[data-ms-mail-close]").forEach((b) => b.addEventListener("click", () => dialog.close()));
  }
  wire();
  opener.addEventListener("click", () => {
    dialog.showModal();
    const subject = dialog.querySelector('input[name="subject"]');
    if (subject) subject.focus();
  });
  dialog.addEventListener("click", (e) => { if (e.target === dialog) dialog.close(); });
  dialog.addEventListener("close", () => {
    if (mailForm.dataset.sent) {
      mailForm.innerHTML = original;
      delete mailForm.dataset.sent;
      wire();
    }
    opener.focus();
  });

  mailForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const err = dialog.querySelector("[data-ms-mail-error]") || mailErr;
    const btn = dialog.querySelector("[data-ms-mail-send]") || mailSend;
    err.hidden = true;
    btn.disabled = true;
    try {
      const resp = await fetch(mailForm.action, {
        method: "POST",
        body: new FormData(mailForm),
        headers: { "X-Requested-With": "fetch" },
        credentials: "same-origin",
      });
      const json = await resp.json().catch(() => ({ ok: false, error: "Envoi impossible. Réessayez." }));
      if (!json.ok) { err.textContent = json.error || "Envoi impossible."; err.hidden = false; return; }
      mailForm.dataset.sent = "1";
      const done = document.createElement("div");
      done.className = "ms-mail-sent";
      done.setAttribute("role", "status");
      done.innerHTML = '<span class="ms-mail-ico" aria-hidden="true"></span><h2></h2><p></p><button type="button" class="ms-mail-send" data-ms-mail-close>Fermer</button>';
      done.querySelector(".ms-mail-ico").innerHTML = dialog.querySelector(".ms-mail-ico").innerHTML;
      done.querySelector("h2").textContent = json.preview ? "E-mail préparé" : "E-mail envoyé";
      done.querySelector("p").textContent = json.message;
      mailForm.replaceChildren(done);
      wire();
      done.querySelector("button").focus();
    } catch (ex) {
      err.textContent = "Connexion perdue : l’e-mail n’est pas parti.";
      err.hidden = false;
    } finally {
      if (btn.isConnected) btn.disabled = false;
    }
  });
})();
