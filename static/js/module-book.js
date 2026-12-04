/* Page module : liseuse intégrée — PDF, vidéo, image ou détails s’ouvrent sous le document,
   sans quitter la page. Le lecteur n’est construit qu’à la première ouverture. */
(function () {
  "use strict";
  const csrf = document.querySelector("[data-mb-csrf] input[name=csrfmiddlewaretoken]");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function build(panel) {
    const stage = panel.querySelector("[data-reader-stage]");
    if (!stage || stage.childElementCount) return;
    const kind = panel.dataset.kind;
    const src = panel.dataset.src;
    const title = panel.dataset.title || "";
    let el;
    if (kind === "video") {
      el = document.createElement("video");
      el.controls = true;
      el.preload = "metadata";
      el.src = src;
    } else if (kind === "image") {
      el = document.createElement("img");
      el.src = src;
      el.alt = title;
    } else {
      el = document.createElement("iframe");
      el.src = src;
      el.title = title;
      el.loading = "lazy";
      if (kind === "youtube" || kind === "vimeo") {
        el.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; fullscreen";
        el.allowFullscreen = true;
        el.referrerPolicy = "strict-origin-when-cross-origin";
      }
    }
    el.className = "mb-reader-media";
    stage.dataset.kind = kind;
    stage.appendChild(el);
  }

  function markSeen(panel, row) {
    const url = panel.dataset.seenUrl;
    if (!url || !csrf) return;
    delete panel.dataset.seenUrl;
    fetch(url, {
      method: "POST",
      headers: { "X-CSRFToken": csrf.value, "X-Requested-With": "fetch" },
      credentials: "same-origin",
    }).then((r) => {
      if (!r.ok) return;
      const chip = row.querySelector("[data-res-state]");
      if (chip) {
        chip.dataset.state = "opened";
        chip.textContent = "Ouvert";
      }
    }).catch(() => {});
  }

  function toggle(btn, force) {
    const panel = document.getElementById(btn.getAttribute("aria-controls"));
    if (!panel) return;
    const open = force !== undefined ? force : btn.getAttribute("aria-expanded") !== "true";
    btn.setAttribute("aria-expanded", String(open));
    const row = btn.closest(".mb-res");
    row.classList.toggle("is-open", open);
    if (open) {
      build(panel);
      panel.hidden = false;
      markSeen(panel, row);
    } else {
      panel.hidden = true;
      const v = panel.querySelector("video");
      if (v) v.pause();
    }
  }

  document.addEventListener("click", (e) => {
    const btn = e.target.closest(".mb-res-toggle");
    if (btn) { toggle(btn); return; }
    const next = e.target.closest("[data-open-reader]");
    if (next) {
      const trigger = document.querySelector(`.mb-res-toggle[aria-controls="${next.dataset.openReader}"]`);
      if (!trigger) return;
      e.preventDefault();
      toggle(trigger, true);
      trigger.closest(".mb-res").scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
      trigger.focus({ preventScroll: true });
    }
  });
})();
