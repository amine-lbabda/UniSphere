/* Mes modules — étagère : le livre le plus proche du centre se tourne de face ;
   flèches, molette, clavier et doigt font défiler ; un clic sur le livre de face l’ouvre. */
(function () {
  "use strict";
  const root = document.querySelector("[data-bookshelf]");
  if (!root) return;
  const rail = root.querySelector("[data-bs-rail]");
  const books = Array.from(rail.querySelectorAll(".bs-book"));
  const prev = root.querySelector('[data-bs-step="-1"]');
  const next = root.querySelector('[data-bs-step="1"]');
  const now = root.querySelector("[data-bs-now]");
  const dialog = document.getElementById("bs-dialog");
  const body = dialog && dialog.querySelector("[data-bs-body]");
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let front = -1;
  let lastOpener = null;

  function setFront(i) {
    if (i === front || i < 0 || i >= books.length) return;
    if (front >= 0) books[front].classList.remove("is-front");
    front = i;
    books[i].classList.add("is-front");
    // Les voisins s’écartent de la moitié de la couverture (transform seulement).
    const slot = books[i].parentElement;
    const cover = parseFloat(getComputedStyle(slot).getPropertyValue("--cw")) || 176;
    rail.style.setProperty("--shift", `${Math.max(0, (cover - books[i].offsetWidth) / 2 + 4)}px`);
    books.forEach((b, k) => {
      const s = b.parentElement;
      s.classList.toggle("is-before", k < i);
      s.classList.toggle("is-after", k > i);
      s.classList.toggle("is-front-slot", k === i);
    });
    if (now) now.textContent = books[i].dataset.bsLabel || "";
    prev.disabled = i === 0;
    next.disabled = i === books.length - 1;
  }

  function nearest() {
    // Position de mise en page (sans les translations des voisins).
    const mid = rail.scrollLeft + rail.clientWidth / 2;
    let best = 0;
    let dist = Infinity;
    books.forEach((b, i) => {
      const s = b.parentElement;
      const d = Math.abs(s.offsetLeft + s.offsetWidth / 2 - mid);
      if (d < dist) { dist = d; best = i; }
    });
    return best;
  }

  function center(i, focus) {
    i = Math.max(0, Math.min(books.length - 1, i));
    setFront(i);
    books[i].parentElement.scrollIntoView({ behavior: reduce ? "auto" : "smooth", inline: "center", block: "nearest" });
    if (focus) books[i].focus({ preventScroll: true });
  }

  let ticking = false;
  let settle;
  rail.addEventListener("scroll", () => {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(() => { ticking = false; setFront(nearest()); });
    }
    clearTimeout(settle);
    settle = setTimeout(() => setFront(nearest()), 120);
  }, { passive: true });

  rail.addEventListener("wheel", (e) => {
    if (Math.abs(e.deltaY) <= Math.abs(e.deltaX)) return;
    const max = rail.scrollWidth - rail.clientWidth;
    if ((e.deltaY < 0 && rail.scrollLeft <= 0) || (e.deltaY > 0 && rail.scrollLeft >= max - 1)) return;
    e.preventDefault();
    rail.scrollBy({ left: e.deltaY, behavior: "auto" });
  }, { passive: false });

  prev.addEventListener("click", () => center(front - 1));
  next.addEventListener("click", () => center(front + 1));

  books.forEach((b, i) => {
    b.addEventListener("click", () => {
      if (i !== front) { center(i); return; }
      openBook(b);
    });
    b.addEventListener("keydown", (e) => {
      const moves = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: books.length - 1 };
      if (!(e.key in moves)) return;
      e.preventDefault();
      center(moves[e.key], true);
    });
  });

  function openBook(btn) {
    const tpl = document.getElementById(btn.dataset.bsOpen);
    if (!tpl || !dialog) return;
    lastOpener = btn;
    body.replaceChildren(tpl.content.cloneNode(true));
    dialog.showModal();
    const primary = body.querySelector(".us-btn-primary");
    if (primary) primary.focus();
  }

  if (dialog) {
    dialog.addEventListener("click", (e) => {
      if (e.target.closest("[data-bs-close]") || e.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", () => {
      body.replaceChildren();
      if (lastOpener) lastOpener.focus({ preventScroll: true });
    });
  }

  // Au chargement, l’étagère s’ouvre sur le premier livre, de face.
  rail.scrollLeft = 0;
  setFront(0);
  window.addEventListener("resize", () => setFront(nearest()));
})();
