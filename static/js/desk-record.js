/* Relevé de notes : filtre client (Tout / À retenter / À faire / Réussi ou noté). */
(() => {
  const nav = document.querySelector("[data-rr-filter]");
  if (!nav) return;
  const modules = [...document.querySelectorAll(".rr-module")];
  const empty = document.querySelector("[data-rr-empty]");
  nav.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-filter]");
    if (!btn) return;
    const value = btn.dataset.filter;
    nav.querySelectorAll("[data-filter]").forEach((b) => {
      const on = b === btn;
      b.classList.toggle("is-on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
    let any = 0;
    modules.forEach((m) => {
      let shown = 0;
      m.querySelectorAll(":scope > .rr-lines > .rr-line, :scope > .rr-shelf > [data-group]").forEach((line) => {
        const ok = !value || line.dataset.group === value;
        line.hidden = !ok;
        if (ok) shown += 1;
      });
      const practice = m.querySelector(".rr-practice");
      if (practice) practice.hidden = !!value;
      m.hidden = shown === 0;
      any += shown;
    });
    if (empty) empty.hidden = any > 0;
  });
})();
