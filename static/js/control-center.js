/* Academic Control Center — tables d'étudiants, blouses d'enseignants et fiches.
   Une seule fenêtre <dialog> : le contenu est cloné depuis <template id="card-…">,
   rendu côté serveur. Le mouvement précède l'ouverture, sauf en mouvement réduit. */
(() => {
  const dialog = document.getElementById("cc-dialog");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");

  if (dialog) {
    const body = dialog.querySelector("[data-cc-body]");
    let trigger = null;

    const open = (el, tpl) => {
      body.replaceChildren(tpl.content.cloneNode(true));
      const title = body.querySelector(".cc-card-name");
      if (title) title.id = "cc-dlg-title";
      const card = body.querySelector(".cc-card");
      dialog.dataset.kind = card && card.classList.contains("cc-card-teacher") ? "teacher" : "student";
      dialog.showModal();
      el.removeAttribute("data-busy");
    };

    document.addEventListener("click", (e) => {
      const el = e.target.closest("[data-card]");
      if (!el || el.hasAttribute("data-busy")) return;
      const tpl = document.getElementById("card-" + el.dataset.card);
      if (!tpl) return;
      e.preventDefault();
      trigger = el;
      document.querySelectorAll("[data-card].is-picked").forEach((n) => n.classList.remove("is-picked"));
      el.classList.add("is-picked");
      if (reduce.matches) return open(el, tpl);
      el.setAttribute("data-busy", "");
      window.setTimeout(() => open(el, tpl), 280);
    });

    dialog.addEventListener("close", () => {
      if (!trigger) return;
      trigger.classList.remove("is-picked");
      trigger.classList.add("is-back");
      window.setTimeout(() => trigger.classList.remove("is-back"), 320);
      const back = trigger;
      window.setTimeout(() => back.focus({ preventScroll: true }), 0);
    });
    dialog.addEventListener("click", (e) => {
      if (e.target === dialog || e.target.closest("[data-cc-close]")) dialog.close();
    });
  }

  /* Filtre du vestiaire par département */
  document.querySelectorAll("[data-cc-filter]").forEach((nav) => {
    const hooks = document.querySelectorAll(".cc-hook");
    const empty = document.querySelector("[data-cc-filter-empty]");
    nav.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-filter]");
      if (!btn) return;
      const value = btn.dataset.filter;
      nav.querySelectorAll("[data-filter]").forEach((b) => {
        const on = b === btn;
        b.classList.toggle("is-on", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
      let shown = 0;
      hooks.forEach((h) => {
        const ok = !value || (h.dataset.depts || "").split(" ").includes(value);
        h.hidden = !ok;
        if (ok) shown += 1;
      });
      if (empty) empty.hidden = shown > 0;
    });
  });
})();
