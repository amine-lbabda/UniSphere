/* Salle de classe 3D : points de vue, rotation à la souris / au doigt / au clavier,
   et cadrage automatique de la scène (la hauteur suit la projection réelle). */
(() => {
  "use strict";
  const CAMS = {
    face: { rx: 54, rz: 0 },
    haut: { rx: 26, rz: 0 },
    cote: { rx: 50, rz: -26 },
  };
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

  document.querySelectorAll("[data-c3]").forEach((section) => {
    const stage = section.querySelector("[data-c3-stage]");
    const room = section.querySelector("[data-c3-room]");
    if (!stage || !room) return;
    const cams = section.querySelectorAll("[data-cam]");
    let rx = CAMS.face.rx;
    let rz = CAMS.face.rz;

    /* Cadrage : on mesure la projection, on remonte la salle et on ajuste la hauteur */
    function fit() {
      // mesure sans transition (sinon on lit une position intermédiaire)
      const moving = [room, ...section.querySelectorAll(".c3-tent")];
      moving.forEach((el) => { el.style.transition = "none"; });
      const parts = [room.querySelector(".c3-wall"), room.querySelector(".c3-floor"), ...room.querySelectorAll(".c3-tent")];
      for (let pass = 0; pass < 2; pass += 1) {
        const box = stage.getBoundingClientRect();
        let top = Infinity;
        let bottom = -Infinity;
        parts.forEach((el) => {
          if (!el) return;
          const r = el.getBoundingClientRect();
          top = Math.min(top, r.top);
          bottom = Math.max(bottom, r.bottom);
        });
        const dy = parseFloat(getComputedStyle(section).getPropertyValue("--dy-now")) || 220;
        const next = dy + (box.top + 28 - top);
        section.style.setProperty("--dy-now", String(next));
        room.style.setProperty("--dy", `${next}px`);
        stage.style.height = `${Math.round(bottom - top + 56)}px`;
      }
      requestAnimationFrame(() => moving.forEach((el) => { el.style.transition = ""; }));
    }

    function apply(refit) {
      section.style.setProperty("--rx", `${rx}deg`);
      section.style.setProperty("--rz", `${rz}deg`);
      if (refit) fit();
    }
    function press(name) {
      cams.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.cam === name)));
    }

    cams.forEach((btn) => {
      btn.addEventListener("click", () => {
        const c = CAMS[btn.dataset.cam];
        rx = c.rx;
        rz = c.rz;
        press(btn.dataset.cam);
        apply(false);
        window.setTimeout(fit, 340);
      });
    });

    /* Rotation à la main */
    let drag = null;
    let lastDrag = 0;
    stage.addEventListener("pointerdown", (e) => {
      if (e.button !== 0 || e.target.closest("a, button")) return;
      drag = { x: e.clientX, y: e.clientY, rx, rz, moved: false };
      stage.setPointerCapture(e.pointerId);
    });
    stage.addEventListener("pointermove", (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < 4) return;
      drag.moved = true;
      stage.classList.add("is-dragging");
      rz = clamp(drag.rz + dx * 0.18, -35, 35);
      rx = clamp(drag.rx - dy * 0.15, 20, 66);
      press("");
      apply(false);
    });
    const end = () => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      stage.classList.remove("is-dragging");
      if (moved) { lastDrag = Date.now(); fit(); }
    };
    stage.addEventListener("pointerup", end);
    stage.addEventListener("pointercancel", end);

    /* Clic sur une table (hors étiquette) = ouvrir la fiche de l'étudiant */
    stage.addEventListener("click", (e) => {
      if (e.target.closest("a, button")) return;
      const seat = e.target.closest(".c3-seat");
      if (seat && Date.now() - lastDrag > 250) seat.querySelector(".c3-tent")?.click();
    });

    /* Clavier : flèches sur la scène */
    stage.addEventListener("keydown", (e) => {
      if (e.target !== stage) return;
      const step = { ArrowLeft: [0, -6], ArrowRight: [0, 6], ArrowUp: [4, 0], ArrowDown: [-4, 0] }[e.key];
      if (!step) return;
      e.preventDefault();
      rx = clamp(rx + step[0], 20, 66);
      rz = clamp(rz + step[1], -35, 35);
      press("");
      apply(false);
      window.clearTimeout(stage._fitTimer);
      stage._fitTimer = window.setTimeout(fit, 340);
    });

    apply(true);
    let resizeTimer = null;
    window.addEventListener("resize", () => {
      window.clearTimeout(resizeTimer);
      resizeTimer = window.setTimeout(fit, 120);
    });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(fit);
  });
})();
