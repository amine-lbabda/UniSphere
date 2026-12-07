/* Atelier IA — interactions 3D : inclinaison des cartes, suivi des étapes, onglet glissant. */
(function () {
  "use strict";
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches || document.body.dataset.motion === "reduce";
  const fine = window.matchMedia("(pointer: fine)").matches;

  /* ─── Inclinaison qui suit la souris ─── */
  if (!reduce && fine) {
    document.querySelectorAll("[data-tilt]").forEach((el) => {
      const max = el.classList.contains("ai3d-stack") ? 18 : 9;
      el.addEventListener("pointermove", (e) => {
        const r = el.getBoundingClientRect();
        el.style.setProperty("--ry", (((e.clientX - r.left) / r.width - 0.5) * max).toFixed(2) + "deg");
        el.style.setProperty("--rx", ((0.5 - (e.clientY - r.top) / r.height) * max).toFixed(2) + "deg");
      });
      el.addEventListener("pointerleave", () => { el.style.removeProperty("--rx"); el.style.removeProperty("--ry"); });
    });
  }

  /* ─── Résumés : l'indicateur d'étapes suit le formulaire ─── */
  const steps = Array.from(document.querySelectorAll("[data-ai3d-step]"));
  const track = Array.from(document.querySelectorAll("[data-ai3d-track]"));
  if (steps.length && track.length) {
    const form = steps[0].closest("form");
    let current = 1;
    const sourceOk = () => {
      const src = form.querySelector('input[name="source"]:checked');
      if (!src) return false;
      if (src.value === "file") { const f = form.querySelector('input[name="file"]'); return !!(f && f.files.length); }
      return !!form.querySelector('select[name="chapter"]')?.value;
    };
    function render() {
      const done = { 1: sourceOk(), 2: !!form.querySelector('input[name="fmt"]:checked') && current >= 2 };
      track.forEach((li) => {
        const n = +li.dataset.ai3dTrack;
        li.classList.toggle("is-active", n === current);
        li.classList.toggle("is-done", n < current && (done[n] ?? true));
      });
      steps.forEach((s) => s.classList.toggle("is-current", +s.dataset.ai3dStep === current));
    }
    steps.forEach((s) => {
      const go = () => { current = +s.dataset.ai3dStep; render(); };
      s.addEventListener("focusin", go);
      s.addEventListener("pointerdown", go);
      s.addEventListener("change", render);
    });
    render();
  }

  /* ─── Détail : pastille qui glisse sous l'onglet actif ─── */
  const tabs = document.querySelector("[data-ai3d-tabs]");
  if (tabs) {
    const place = () => {
      const active = tabs.querySelector(".is-active");
      if (!active) return;
      tabs.style.setProperty("--x", active.offsetLeft + "px");
      tabs.style.setProperty("--w", active.offsetWidth + "px");
      tabs.classList.add("is-ready");
    };
    place();
    window.addEventListener("resize", place);
  }
})();
