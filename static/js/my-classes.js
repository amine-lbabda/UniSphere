(function () {
  if (!document.body.classList.contains("space-teacher")) return;

  // Class search
  const classCards = [...document.querySelectorAll("#mc-class-grid .mc-class-card")];
  const classQ = document.getElementById("mc-class-q");
  const classEmpty = document.getElementById("mc-class-empty-filter");
  classQ?.addEventListener("input", () => {
    const q = (classQ.value || "").trim().toLowerCase();
    let shown = 0;
    classCards.forEach((card) => {
      const hay = (card.getAttribute("data-search") || "").toLowerCase();
      const ok = !q || hay.includes(q);
      card.hidden = !ok;
      if (ok) shown += 1;
    });
    if (classEmpty) classEmpty.hidden = shown > 0 || !classCards.length;
  });

  // Course filters inside a class
  const cards = [...document.querySelectorAll("#mod-grid .studio-course-card")];
  const qInput = document.getElementById("mod-live-q");
  const empty = document.getElementById("mod-empty-filter");
  const statusInput = document.getElementById("filter-status");
  const visInput = document.getElementById("filter-visibility");
  let status = statusInput?.value || "";
  let vis = visInput?.value || "";

  const apply = () => {
    if (!cards.length) return;
    const q = (qInput?.value || "").trim().toLowerCase();
    let shown = 0;
    cards.forEach((card) => {
      const okStatus = !status || card.dataset.status === status;
      const okVis =
        !vis ||
        (vis === "visible" && card.dataset.visible === "1") ||
        (vis === "hidden" && card.dataset.visible === "0");
      const okQ = !q || (card.dataset.search || "").toLowerCase().includes(q);
      const show = okStatus && okVis && okQ;
      card.hidden = !show;
      if (show) shown += 1;
    });
    if (empty) empty.hidden = shown > 0;
    document.dispatchEvent(
      new CustomEvent("mc:filter", {
        detail: new Set(cards.filter((c) => !c.hidden).map((c) => c.dataset.courseId)),
      })
    );
  };

  qInput?.addEventListener("input", apply);
  document.querySelectorAll("#mod-status-chips .studio-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document
        .querySelectorAll("#mod-status-chips .studio-chip")
        .forEach((c) => c.classList.remove("is-on"));
      chip.classList.add("is-on");
      status = chip.dataset.status || "";
      vis = chip.dataset.vis || "";
      if (statusInput) statusInput.value = status;
      if (visInput) visInput.value = vis;
      apply();
    });
  });
  apply();

  document.addEventListener("click", (e) => {
    document.querySelectorAll(".studio-menu[open]").forEach((d) => {
      if (!d.contains(e.target)) d.removeAttribute("open");
    });
  });
})();
