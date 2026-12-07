/* Bibliothèque des modules : recherche instantanée dans toutes les étagères. */
(() => {
  "use strict";
  const lib = document.querySelector("[data-ml-library]");
  if (!lib) return;
  const q = lib.querySelector("[data-ml-q]");
  const empty = lib.querySelector("[data-ml-empty]");
  if (!q) return;
  const shelves = [...lib.querySelectorAll("[data-ml-shelf]")];
  q.addEventListener("input", () => {
    const term = q.value.trim().toLowerCase();
    let any = 0;
    shelves.forEach((shelf) => {
      const shelfHit = !term || (shelf.dataset.search || "").toLowerCase().includes(term);
      let books = 0;
      shelf.querySelectorAll("[data-ml-book]").forEach((b) => {
        const ok = shelfHit || (b.dataset.search || "").toLowerCase().includes(term);
        b.hidden = !ok;
        if (ok) books += 1;
      });
      const show = shelfHit || books > 0;
      shelf.hidden = !show;
      if (show) any += 1;
    });
    if (empty) empty.hidden = any > 0;
  });
})();
